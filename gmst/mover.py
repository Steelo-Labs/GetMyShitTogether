"""The only module that changes the user's drive.

It can create a folder, rename a file or a whole folder inside one drive, and write
new lists of what it did. The operating system itself refuses a rename that would overwrite a
file or cross to another drive, so neither can happen through a race or a bug
here. There is no delete, and tests/test_no_delete.py keeps it that way.
"""

from __future__ import annotations

import csv
import ctypes
import errno
import json
import os
import sys
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import paths as P
from . import where
from .scan import JUNK, Ahead, Progress
from .store import Store


class Refused(Exception):
    """A move that would not be safe. The file stays where it is."""


def _rename(src: str, dst: str) -> None:
    """Rename without ever replacing dst, enforced by the OS in one step."""
    if P.WINDOWS:
        os.rename(src, dst)  # MoveFileExW with no flags: no replace, no cross-drive copy
        return
    libc = ctypes.CDLL(None, use_errno=True)
    a, b = os.fsencode(src), os.fsencode(dst)
    if sys.platform == "darwin":
        if os.path.lexists(_beside(dst)):  # on a stick without room for a Mac's extras, macOS would clear this one away
            raise FileExistsError
        code = libc.renamex_np(a, b, 0x4)  # RENAME_EXCL
    elif hasattr(libc, "renameat2"):
        code = libc.renameat2(-100, a, -100, b, 1)  # RENAME_NOREPLACE
    else:
        raise Refused("this system has no rename that is safe against overwriting")
    if code:
        err = ctypes.get_errno()
        if err in (errno.ENOTSUP, errno.EOPNOTSUPP, errno.EINVAL):  # such as an exFAT stick on a Mac
            raise Refused(
                "this drive has no way to move a file that is sure never to overwrite another, so nothing moves on it"
            )
        raise OSError(err, os.strerror(err), dst)


def _beside(path: str) -> str:
    """Where a Mac keeps the extras of a file, on a disk that has no room for them in the file itself."""
    folder, name = os.path.split(path)
    return os.path.join(folder, "._" + name)


def _free(path: str) -> bool:
    """Would Windows let this file move now? Only asks for the right to, and gives it back at once."""
    if not P.WINDOWS:
        return True  # an open file moves there like any other
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = ctypes.c_void_p
    # 0x10000: the right that a rename needs. 7: others keep all of theirs. 3: only a file that is there. 0x02200000: a folder or a link as it is
    h = k.CreateFileW(ctypes.c_wchar_p(path), 0x10000, 7, None, 3, 0x02200000, None)
    if h in (None, ctypes.c_void_p(-1).value):
        return False
    k.CloseHandle(ctypes.c_void_p(h))
    return True


def _full(root: Path, rel: str) -> str:
    parts = rel.split("/")
    if any(p in ("", ".", "..") or (P.WINDOWS and ("\\" in p or ":" in p)) for p in parts):
        raise Refused("the path leaves the chosen folder")
    return os.path.join(P.native(root), *parts)


def _check_parents(root: Path, rel: str, create: bool = False) -> None:
    here = P.native(root)
    for part in rel.split("/")[:-1]:
        here = os.path.join(here, part)
        if P.is_link(here):
            raise Refused("a folder on the way is a link to another place")
        if create and not os.path.isdir(here):
            try:
                os.mkdir(here)
            except FileExistsError:
                raise Refused("a file has the name of a folder that is needed") from None


def _same(path: str, size: int, mtime: int) -> bool:
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return st.st_size == size and st.st_mtime_ns == mtime and not P.is_link(path)


def _identical(a: str, b: str) -> bool:
    """Byte for byte. A size, a date and an old hash can all be right about a file that changed."""
    with open(a, "rb") as f, open(b, "rb") as g:
        while True:
            x, y = f.read(16 << 20), g.read(16 << 20)  # long reads, as a hard disk jumps between the two
            if x != y:
                return False
            if not x:
                return True


def _reason(e: Exception) -> str:
    if isinstance(e, Refused):
        return str(e)
    if isinstance(e, FileExistsError):
        return "a file with that name is already there"
    if isinstance(e, PermissionError):
        return "open in another program, or no permission"
    return getattr(e, "strerror", None) or str(e)


class Journal:
    """One line per step, on disk before the step happens."""

    def __init__(self, path: Path):
        self.f = open(path, "x", encoding="utf-8", newline="\n")  # noqa: SIM115 - open until the last step is written

    def write(self, sync: bool = True, **record) -> None:
        self.f.write(json.dumps(record, ensure_ascii=False) + "\n")
        self.f.flush()
        if sync:
            os.fsync(self.f.fileno())

    def done(self, n: int) -> None:
        """The file has moved. If that cannot be written, it still has: undo looks at the drive."""
        try:
            self.write(sync=False, op="done", n=n)
        except OSError:
            pass

    def close(self) -> None:
        self.f.close()


def read_journal(path: Path) -> list[dict]:
    out = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                out.append(json.loads(line))
            except ValueError:
                break  # power loss mid-line: the step it announced never began
    return out


def _new_run(store: Store, suffix: str = "") -> tuple[str, Path]:
    base = time.strftime("%Y%m%d-%H%M%S")
    for n in range(1000):
        run = f"{base}-{n:03d}{suffix}"
        path = store.dir / "runs" / f"{run}.jsonl"
        if not path.exists():
            return run, path
    raise Refused("too many runs in one second")


# Duplicates go first, while the copies they are compared with are still in place. A photo goes before its edits, and
# what a Mac keeps beside a file (._name) after that file: on some sticks macOS takes it along by itself.
ORDER = """SELECT m.* FROM moves m LEFT JOIN moves l ON l.src=m.lead WHERE instr(?, m.job)
           ORDER BY m.job<>'dupe', m.job<>'clear', m.dst LIKE '._%' OR instr(m.dst, '/._'), COALESCE(l.dst, m.dst), m.lead IS NOT NULL, m.dst"""
PARTS = ("dupe", "clear", "tidy", "review")


def planned(store: Store, parts=PARTS) -> list:
    """The moves of the plan in the order they go; or only some of it, such as the duplicates."""
    return store.rows(ORDER, (" ".join(p for p in PARTS if p in parts),))


def _untouched(folder: str, since: int, cancelled: Callable[[], bool], shown: int | None = None) -> bool:
    """Did nothing in this folder change after that moment? shown: how many files the person was told are in it."""
    if (
        not os.path.isdir(folder) or P.is_link(folder) or os.lstat(folder).st_mtime_ns > since
    ):  # its own date: something came in or went out
        return False
    todo, files = [folder], 0
    with ThreadPoolExecutor(16) as pool:
        ahead = Ahead(pool)
        while todo:
            if cancelled():
                pool.shutdown(wait=False, cancel_futures=True)
                raise Refused("you stopped before it was checked")
            for e in ahead.list(todo.pop(), reversed(todo)):
                if e.stat(follow_symlinks=False).st_mtime_ns > since:
                    return False
                if P.is_door(e):
                    continue
                if e.is_dir(follow_symlinks=False):
                    todo.append(e.path)
                elif e.name.lower() not in JUNK:
                    files += 1  # a stick does not always write down when something came in
    return shown is None or files <= shown


def _count(store: Store, m) -> int | None:
    """The number of files that must be in a whole folder, if the scan could count every one."""
    here = m["src"]
    if any(h == here or h.startswith(here + "/") for h in store.get("held") or []):  # something in it was skipped
        return None
    n = store.rows("SELECT COUNT(*) FROM files WHERE path>? AND path<?", (here + "/", here + "0"))[0][0]
    return n if n == m["n"] else None


def _kept(store: Store, m) -> bool:
    """Is the copy that is kept still the one that was scanned?"""
    k = store.rows("SELECT size,mtime FROM files WHERE path=?", (m["keeper"],))
    return bool(k) and _same(_full(store.root, m["keeper"]), k[0]["size"], k[0]["mtime"])


def _ready(store: Store, m, cancelled: Callable[[], bool] = lambda: False) -> tuple[str, str]:
    """Every check there is before a move. Changes nothing. Returns both full paths."""
    root = store.root
    src, dst = _full(root, m["src"]), _full(root, m["dst"])
    _check_parents(root, m["src"])
    if not (
        _untouched(src, m["mtime"], cancelled, _count(store, m)) if m["whole"] else _same(src, m["size"], m["mtime"])
    ):
        raise Refused("it changed since the scan")
    if m["job"] == "dupe":
        if not _kept(store, m) or not _identical(src, _full(root, m["keeper"])):
            raise Refused("it is not identical to the copy that is kept")
    _check_parents(root, m["dst"])
    if os.path.lexists(dst):
        raise FileExistsError
    return src, dst


class _Together:
    """A photo and its edits, a film and its subtitles: they go together or not at all."""

    def __init__(self, moves: list):
        self.with_it: dict[str, list] = {}
        self.stay: set[str] = set()  # the first of those that stay
        for m in moves:
            if m["lead"]:
                self.with_it.setdefault(m["lead"], []).append(m)

    def check(self, store: Store, m) -> None:
        root = store.root
        if m["lead"] in self.stay:
            raise Refused("a file that belongs with it stays")
        for other in self.with_it.get(m["src"], ()):
            if not _same(_full(root, other["src"]), other["size"], other["mtime"]):
                raise Refused("a file that belongs with it changed since the scan")
            if other["job"] == "dupe" and not _kept(store, other):
                raise Refused("the kept copy of a file that belongs with it changed since the scan")
            if not _free(_full(root, other["src"])):
                raise Refused("a file that belongs with it is open in another program")
            if os.path.lexists(_full(root, other["dst"])):
                raise Refused("a file that belongs with it cannot go there: the name is taken")

    def stays(self, m) -> None:
        if m["src"] in self.with_it:
            self.stay.add(m["src"])


def rehearse(
    store: Store, progress: Progress = lambda **_: None, cancelled: Callable[[], bool] = lambda: False, parts=PARTS
) -> dict:
    """The whole plan with every check, but without a single move, folder or list."""
    store.check()
    ready = 0
    skipped: list[dict] = []
    moves = planned(store, parts)
    together = _Together(moves)
    for i, m in enumerate(moves):
        if cancelled():
            break
        try:
            together.check(store, m)
            _ready(store, m, cancelled)
            ready += m["n"]
        except (OSError, Refused) as e:
            together.stays(m)
            skipped.append({"path": m["src"], "why": _reason(e)})
        progress(stage="Checking each move", done=i + 1, total=len(moves), at=m["src"])
    return {"ready": ready, "skipped": skipped}


def apply(
    store: Store, progress: Progress = lambda **_: None, cancelled: Callable[[], bool] = lambda: False, parts=PARTS
) -> dict:
    """Carry out the approved plan, or the parts of it that were approved."""
    root = store.root
    store.check()
    moves = planned(store, parts)
    together = _Together(moves)
    run, path = _new_run(store)
    journal = Journal(path)
    moved = moved_bytes = 0
    skipped: list[dict] = []
    manifest: list[list] = []
    went: list = []
    stopped = False
    try:
        journal.write(op="start", root=str(root), id=P.identity(root), moves=len(moves), at=time.time())
        for i, m in enumerate(moves):
            if cancelled():
                stopped = True
                break
            ok = False
            try:
                together.check(store, m)
                src, dst = _ready(store, m, cancelled)
                _check_parents(root, m["dst"], create=True)
                journal.write(
                    op="move",
                    n=i,
                    src=m["src"],
                    dst=m["dst"],
                    size=m["size"],
                    mtime=m["mtime"],
                    **({"whole": m["n"]} if m["whole"] else {}),
                )
                _rename(src, dst)
                journal.done(i)
            except (OSError, Refused) as e:
                why = _reason(e)
                together.stays(m)
                journal.write(op="skip", n=i, src=m["src"], why=why)
                skipped.append({"path": m["src"], "why": why})
            else:
                ok = True
                moved += m["n"]
                moved_bytes += m["size"]
                went.append(m)
            progress(
                stage="Moving files",
                done=i + 1,
                total=len(moves),
                at=m["src"],
                to=m["dst"],
                ok=ok,
                skipped=len(skipped),
            )
        now_at = {m["src"]: m["dst"] for m in went}
        manifest = [
            [m["dst"], m["src"], now_at.get(m["keeper"], m["keeper"]), m["size"]] for m in went if m["job"] == "dupe"
        ]
        if manifest:
            _write_manifest(root, run, manifest)
        journal.write(op="end", moved=moved, bytes=moved_bytes, skipped=len(skipped), stopped=stopped)
    finally:
        journal.close()
    _write_log(root, run, [(m["src"], m["dst"], m["n"], bool(m["whole"]), m["why"]) for m in went])
    return {
        "run": run,
        "moved": moved,
        "bytes": moved_bytes,
        "skipped": skipped,
        "stopped": stopped,
        "journal": str(path),
        "empty": _emptied(root, now_at),
        "went": [(m["src"], m["dst"], bool(m["whole"])) for m in went],
    }


def _emptied(root: Path, moved: dict[str, str]) -> list[str]:
    """Folders with nothing left in them. They are named to the user, never removed."""
    out = []
    for rel in sorted({p.rpartition("/")[0] for p in moved} - {""}):
        try:
            if not os.listdir(_full(root, rel)):
                out.append(rel)
        except (OSError, Refused):
            pass
    return out


def _write_manifest(root: Path, run: str, rows: list[list]) -> None:
    """A list for whoever reviews the duplicates. A new file each run; an old one never changes."""
    try:
        with open(_full(root, f"{P.DUPES}/manifest-{run}.csv"), "x", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["duplicate now at", "it was at", "identical to the copy kept at", "bytes"])
            w.writerows([["'" + c if isinstance(c, str) and c[:1] in "=+-@" else c for c in r] for r in rows])
    except (OSError, Refused):
        pass  # the journal holds the same facts


def _write_log(root: Path, run: str, went: list[tuple], undoes: str | None = None) -> None:
    """What went where, on the drive itself, for whoever looks for a file later. Always new files."""
    if not went:
        return
    for name, text in where.log(root, run, went, undoes):
        try:
            _check_parents(root, f"{P.LOG}/{name}", create=True)
            with open(_full(root, f"{P.LOG}/{name}"), "x", encoding="utf-8", newline="\n") as f:
                f.write(text)
        except (OSError, Refused):
            pass  # the guide is there already, or the drive is full: the journal holds the same facts


def _pending(root: Path, log: list[dict]) -> list[dict]:
    """The moves of a run that are still in effect, last first.

    This looks at the drive, not only at the log, so it is also right for a run
    that lost power between a move and its 'done' line, or one already undone.
    """
    skipped = {r["n"] for r in log if r["op"] == "skip"}
    out = []
    for r in reversed(log):
        if r["op"] == "move":
            # A rename on a network drive can report a failure and yet have worked.
            if r["n"] in skipped and (
                os.path.lexists(_full(root, r["src"]))
                or not (
                    os.path.isdir(_full(root, r["dst"]))
                    if r.get("whole")
                    else _same(_full(root, r["dst"]), r["size"], r["mtime"])
                )
            ):
                continue
            if os.path.lexists(_full(root, r["src"])) and not os.path.lexists(_full(root, r["dst"])):
                continue
            out.append(r)
    return out


def _journals(store: Store) -> list[Path]:
    """The runs of this root and what was put back, oldest first. Also those made when it had another drive letter or
    name, but none of another disk that had this one."""
    out = []
    me = P.identity(store.root)
    for path in P.home().glob("*/runs/*.jsonl"):
        with open(path, encoding="utf-8", errors="replace") as f:
            try:
                first = json.loads(f.readline())
            except ValueError:
                continue
        its = str(first.get("id") or "")
        if not P.another(its, me) if path.parent.parent == store.dir else me and its == me:
            out.append((first.get("at") or 0, path.stem, path))
    return [path for _, _, path in sorted(out)]


def _low(path: str) -> str:
    return path.lower() if P.WINDOWS or sys.platform == "darwin" else path


def _in_place(logs: list[list[dict]]) -> set[tuple[int, int]]:
    """Of every move in these runs, oldest first: is what it moved still where it put it, as far as the later runs know?
    Another file can lie there since. Returns (which run, which move)."""
    at: dict[str, list[tuple[int, int]]] = {}
    for i, log in enumerate(logs):
        skipped = {r["n"] for r in log if r["op"] == "skip"}
        moves = [r for r in log if r["op"] == "move"]
        folders = {_low(r["src"]): _low(r["dst"]) for r in moves if r.get("whole") and r["n"] not in skipped}
        went: dict[str, list[tuple[int, int]]] = {}
        for path in list(at) if folders else ():
            above = path
            while above and above not in folders:
                above = above.rpartition("/")[0]
            if above and above != path:  # it went along in a folder
                went[folders[above] + path[len(above) :]] = at.pop(path)
        at |= went
        for r in moves:
            if (
                r["n"] in skipped
            ):  # a network drive can report a failure and yet have done it: _pending looks at the file
                at.setdefault(_low(r["dst"]), []).append((i, r["n"]))
                continue
            at[_low(r["dst"])] = [*at.pop(_low(r["src"]), []), (i, r["n"])]  # what lay there before is gone
    dst = {(i, r["n"]): _low(r["dst"]) for i, log in enumerate(logs) for r in log if r["op"] == "move"}
    return {m for path, ms in at.items() for m in ms if dst[m] == path}


def runs(store: Store) -> list[dict]:
    out = []
    paths = _journals(store)
    logs = [read_journal(p) for p in paths]
    there = _in_place(logs)
    for i, (path, log) in reversed(list(enumerate(zip(paths, logs)))):
        if not log or path.stem.endswith("-undo"):
            continue
        end = next((r for r in log if r["op"] == "end"), None)
        done = {r["n"] for r in log if r["op"] == "done"}
        out.append(
            {
                "run": path.stem,
                "at": log[0]["at"],
                "finished": bool(end),
                "moved": sum(r.get("whole", 1) for r in log if r["op"] == "move" and r["n"] in done),
                "bytes": sum(r["size"] for r in log if r["op"] == "move" and r["n"] in done),
                "skipped": sum(r["op"] == "skip" for r in log),
                "undoable": sum(r.get("whole", 1) for r in _pending(store.root, log) if (i, r["n"]) in there),
            }
        )
    return out


def _find(store: Store, run: str | Path) -> tuple[Path, list[dict]]:
    """The journal of a run, and its moves that an undo looks at. “other”: a later run put another file in that place, or took this one on."""
    paths = _journals(store)
    path = (
        run
        if isinstance(run, Path)
        else next((p for p in reversed(paths) if p.stem == run and not run.endswith("-undo")), None)
    )
    if not path or not path.is_file():
        raise Refused("there is no such run")
    log = read_journal(path)
    began = log[0].get("at") or 0 if log else 0
    logs = [
        log,
        *(
            x
            for p in paths
            if p.resolve() != path.resolve() and (x := read_journal(p)) and (x[0].get("at") or 0) >= began
        ),
    ]
    there = _in_place(logs)
    return path, [r | {"other": (0, r["n"]) not in there} for r in _pending(store.root, log)]


def to_undo(store: Store, run: str | Path) -> list[tuple[str, str, int, int]]:
    """What an undo would put back: (where it is, where it was, size, how many files)."""
    return [(r["dst"], r["src"], r["size"], r.get("whole", 1)) for r in _find(store, run)[1] if not r["other"]]


def undo(
    store: Store, run: str | Path, progress: Progress = lambda **_: None, cancelled: Callable[[], bool] = lambda: False
) -> dict:
    """Put every file of a run back, last move first. Safe to repeat.

    run: a name from runs(), or the Path of a journal from another computer.
    """
    store.check()
    path, todo = _find(store, run)
    todo = sorted(
        todo, key=lambda r: r["src"].rpartition("/")[2].startswith("._")
    )  # after the file it is beside, as in ORDER
    root = store.root
    undo_run, undo_path = _new_run(store, "-undo")
    journal = Journal(undo_path)
    back = 0
    went: list[tuple] = []
    skipped: list[dict] = []
    stopped = False
    try:
        journal.write(op="start", root=str(root), id=P.identity(root), undoes=path.stem, at=time.time())
        for i, r in enumerate(todo):
            if cancelled():
                stopped = True
                break
            ok = False
            try:
                now, was = _full(root, r["dst"]), _full(root, r["src"])
                _check_parents(root, r["dst"])
                if r["other"] or not os.path.lexists(now):
                    raise Refused("it is no longer where it was put")
                if P.is_link(now):
                    raise Refused("a link now has its name")
                _check_parents(root, r["src"], create=True)
                journal.write(
                    op="move",
                    n=i,
                    src=r["dst"],
                    dst=r["src"],
                    size=r["size"],
                    mtime=r["mtime"],
                    **({"whole": r["whole"]} if "whole" in r else {}),
                )
                _rename(now, was)
                journal.done(i)
                back += r.get("whole", 1)
                went.append((r["dst"], r["src"], r.get("whole", 1), "whole" in r, "put back"))
                ok = True
            except (OSError, Refused) as e:
                why = _reason(e)
                journal.write(op="skip", n=i, src=r["dst"], why=why)
                skipped.append({"path": r["dst"], "why": why})
            progress(
                stage="Putting files back",
                done=i + 1,
                total=len(todo),
                at=r["dst"],
                to=r["src"],
                ok=ok,
                skipped=len(skipped),
            )
        journal.write(op="end", moved=back, skipped=len(skipped), stopped=stopped)
    finally:
        journal.close()
    _write_log(root, undo_run, went, undoes=path.stem)
    return {
        "run": path.stem,
        "moved": back,
        "skipped": skipped,
        "stopped": stopped,
        "went": [(a, b, w) for a, b, _, w, _ in went],
    }
