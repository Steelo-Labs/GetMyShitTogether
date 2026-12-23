"""The only module that changes the user's drive.

It can create a folder, rename a file inside one drive, and write a new list of
duplicates. The operating system itself refuses a rename that would overwrite a
file or cross to another drive, so neither can happen through a race or a bug
here. There is no delete, and tests/test_no_delete.py keeps it that way.
"""

from __future__ import annotations

import csv
import ctypes
import json
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path

from . import paths as P
from .scan import Progress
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
        code = libc.renamex_np(a, b, 0x4)  # RENAME_EXCL
    elif hasattr(libc, "renameat2"):
        code = libc.renameat2(-100, a, -100, b, 1)  # RENAME_NOREPLACE
    else:
        raise Refused("this system has no rename that is safe against overwriting")
    if code:
        err = ctypes.get_errno()
        raise OSError(err, os.strerror(err), dst)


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
            x, y = f.read(4 << 20), g.read(4 << 20)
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
        self.f = open(path, "x", encoding="utf-8", newline="\n")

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


# Duplicates go first, while the copies they are compared with are still in place.
ORDER = "SELECT * FROM moves ORDER BY job<>'dupe', dst"


def apply(store: Store, progress: Progress = lambda **_: None,
          cancelled: Callable[[], bool] = lambda: False) -> dict:
    """Carry out the approved plan. Duplicates go first, while their keepers are in place."""
    root = store.root
    moves = store.rows(ORDER)
    run, path = _new_run(store)
    journal = Journal(path)
    moved = moved_bytes = 0
    skipped: list[dict] = []
    manifest: list[list] = []
    now_at: dict[str, str] = {}
    stopped = False
    try:
        journal.write(op="start", root=str(root), id=P.identity(root), moves=len(moves), at=time.time())
        for i, m in enumerate(moves):
            if cancelled():
                stopped = True
                break
            ok = False
            try:
                src, dst = _full(root, m["src"]), _full(root, m["dst"])
                _check_parents(root, m["src"])
                if not _same(src, m["size"], m["mtime"]):
                    raise Refused("it changed since the scan")
                if m["job"] == "dupe":
                    k = store.rows("SELECT size,mtime FROM files WHERE path=?", (m["keeper"],))
                    keeper = _full(root, m["keeper"])
                    if not k or not _same(keeper, k[0]["size"], k[0]["mtime"]) or not _identical(src, keeper):
                        raise Refused("it is no longer identical to the copy that is kept")
                _check_parents(root, m["dst"], create=True)
                journal.write(op="move", n=i, src=m["src"], dst=m["dst"], size=m["size"], mtime=m["mtime"])
                _rename(src, dst)
                journal.done(i)
            except (OSError, Refused) as e:
                why = _reason(e)
                journal.write(op="skip", n=i, src=m["src"], why=why)
                skipped.append({"path": m["src"], "why": why})
            else:
                ok = True
                moved += 1
                moved_bytes += m["size"]
                now_at[m["src"]] = m["dst"]
                if m["job"] == "dupe":
                    manifest.append([m["dst"], m["src"], m["keeper"], m["size"]])
            progress(stage="Moving files", done=i + 1, total=len(moves), at=m["src"], to=m["dst"], ok=ok, skipped=len(skipped))
        if manifest:
            _write_manifest(root, run, [[a, b, now_at.get(k, k), n] for a, b, k, n in manifest])
        journal.write(op="end", moved=moved, bytes=moved_bytes, skipped=len(skipped), stopped=stopped)
    finally:
        journal.close()
    return {"run": run, "moved": moved, "bytes": moved_bytes, "skipped": skipped, "stopped": stopped,
            "journal": str(path), "empty": _emptied(root, now_at)}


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
            if r["n"] in skipped and (os.path.lexists(_full(root, r["src"])) or
                                      not _same(_full(root, r["dst"]), r["size"], r["mtime"])):
                continue
            if os.path.lexists(_full(root, r["src"])) and not os.path.lexists(_full(root, r["dst"])):
                continue
            out.append(r)
    return out


def _journals(store: Store) -> list[Path]:
    """The runs of this root, also those made when it had another drive letter or name."""
    out = list((store.dir / "runs").glob("*.jsonl"))
    me = P.identity(store.root)
    for path in P.home().glob("*/runs/*.jsonl"):
        if path.parent.parent == store.dir:
            continue
        with open(path, encoding="utf-8", errors="replace") as f:
            try:
                first = json.loads(f.readline())
            except ValueError:
                continue
        if me and first.get("id") == me and first.get("root") != str(store.root):
            out.append(path)
    return sorted((p for p in out if not p.stem.endswith("-undo")), key=lambda p: p.stem, reverse=True)


def runs(store: Store) -> list[dict]:
    out = []
    for path in _journals(store):
        log = read_journal(path)
        if not log:
            continue
        end = next((r for r in log if r["op"] == "end"), None)
        out.append({"run": path.stem, "at": log[0]["at"], "finished": bool(end),
                    "moved": sum(r["op"] == "done" for r in log),
                    "bytes": sum(r["size"] for r in log if r["op"] == "move"),
                    "skipped": sum(r["op"] == "skip" for r in log),
                    "undoable": len(_pending(store.root, log))})
    return out


def _find(store: Store, run: str | Path) -> Path:
    path = run if isinstance(run, Path) else next((p for p in _journals(store) if p.stem == run), None)
    if not path or not path.is_file():
        raise Refused("there is no such run")
    return path


def to_undo(store: Store, run: str) -> list[tuple[str, str, int]]:
    """The files an undo would put back: (where it is, where it was, size)."""
    return [(r["dst"], r["src"], r["size"]) for r in _pending(store.root, read_journal(_find(store, run)))]


def undo(store: Store, run: str | Path, progress: Progress = lambda **_: None,
         cancelled: Callable[[], bool] = lambda: False) -> dict:
    """Put every file of a run back, last move first. Safe to repeat.

    run: a name from runs(), or the Path of a journal from another computer.
    """
    path = _find(store, run)
    root = store.root
    todo = _pending(root, read_journal(path))
    _, undo_path = _new_run(store, "-undo")
    journal = Journal(undo_path)
    back = 0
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
                if not os.path.lexists(now):
                    raise Refused("it is no longer where it was put")
                if P.is_link(now):
                    raise Refused("a link now has its name")
                _check_parents(root, r["src"], create=True)
                journal.write(op="move", n=i, src=r["dst"], dst=r["src"], size=r["size"], mtime=r["mtime"])
                _rename(now, was)
                journal.done(i)
                back += 1
                ok = True
            except (OSError, Refused) as e:
                why = _reason(e)
                journal.write(op="skip", n=i, src=r["dst"], why=why)
                skipped.append({"path": r["dst"], "why": why})
            progress(stage="Putting files back", done=i + 1, total=len(todo), at=r["dst"], to=r["src"], ok=ok, skipped=len(skipped))
        journal.write(op="end", moved=back, skipped=len(skipped), stopped=stopped)
    finally:
        journal.close()
    return {"run": path.stem, "moved": back, "skipped": skipped, "stopped": stopped}
