"""Stage 1: list every file, and leave alone what must be left alone."""

from __future__ import annotations

import os
import sys
import time
from collections import deque
from collections.abc import Callable, Iterable
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

from . import paths as P
from . import table
from .store import Store
from .table import KIND_OF, blocks

# Left by file managers. A folder can move without them.
JUNK = {"desktop.ini", "thumbs.db", "ehthumbs.db", ".ds_store", ".picasa.ini", ".nomedia"}

# Folders that stay whole are only measured for the map, so all of that together may take this many seconds.
ALL = 90.0
CLOSED = 90.0  # and for the system, programs and hidden folders: these are only shown
ROOMS = 3000  # folders in one whole folder that the map keeps apart

# Folders inside a project that its own tools make again, and what has to lie beside them to be sure.
REBUILT = {"node_modules": (), "bower_components": (), ".venv": (), "venv": (), ".tox": (), ".next": (), ".nuxt": (), ".parcel-cache": (),
           ".turbo": (), ".dart_tool": (), ".gradle": (), "deriveddata": (), "pods": ("podfile",), "target": ("cargo.toml", "pom.xml"),
           "build": ("pubspec.yaml", "build.gradle", "build.gradle.kts", "cmakelists.txt")}

Progress = Callable[..., None]


OURS_NOT = ("belongs to the system or to a program", "hidden")  # why a folder is only shown


class Cancelled(Exception):
    pass


class RootRefused(ValueError):
    """The chosen folder is one this tool must not reorganise."""

    instead = ""  # a folder that can be opened


class NotThere(RootRefused):
    def __init__(self, folder: Path):
        super().__init__(f"There is no folder at {folder}.")
        self.instead = next((str(p) for p in folder.parents if p.is_dir()), "")


def real(path: str) -> Path:
    if not path or not path.strip():
        raise RootRefused("Choose a drive or a folder first.")
    # The real path: no short names (PROGRA~1), no junctions, no \\?\ in front.
    root = Path(os.path.realpath(os.path.expanduser(path.strip().strip('"'))).removeprefix("\\\\?\\"))
    if not root.is_dir():
        raise NotThere(root)
    return root


def check_root(path: str) -> Path:
    root = real(path)
    if P.is_synced(str(root)) or any(os.path.lexists(d / m) for d in (root, *root.parents) for m in P.SYNC_MARKS):
        raise RootRefused(f"{root} is synced with the cloud. A move there is a move on every device, "
                          "so this version leaves it alone.")
    for part in root.parts[1:]:
        if (part.lower() in P.SYSTEM_DIRS and P.WINDOWS) or P.is_posix_system(root):
            raise RootRefused(f"{root} belongs to the system or to an app, so it is left alone.")
    for folder in (root, *root.parents):
        if os.path.lexists(folder / ".git"):
            raise RootRefused(f"{folder} is a code project. Its files depend on where they are, "
                              "so choose a folder outside it.")
    for folder in (root, *root.parents):
        if folder.parent == folder or folder == Path.home():
            break
        try:
            names = os.listdir(folder)
        except OSError as e:
            if folder == root:
                raise RootRefused(f"{root} cannot be opened: {e.strerror}.") from e
            continue
        if why := project_reason(folder.name, [], names):
            raise RootRefused(f"{folder} is a {why}. Its files depend on where they are, so choose a folder outside it.")
    return root


def project_reason(name: str, dirs: list[str], files: list[str]) -> str | None:
    lower = {n.lower() for n in dirs} | {n.lower() for n in files}
    if ".git" in lower:
        return "git repository"
    if lower & P.SYNC_MARKS:
        return "folder synced with the cloud"
    if P.is_heap(name):  # one stray file must not freeze all of Downloads
        return None
    hit = lower & P.PROJECT_FILES
    if hit:
        return f"project ({sorted(hit)[0]})"
    dull = P.MESSY.match(name)
    for n in sorted(lower):
        ext = os.path.splitext(n)[1]
        if ext in P.PROJECT_EXTS and not (dull and ext in P.STRAYS):
            return f"project or app ({ext} inside)"
    return None


def _entries(folder: str) -> list[os.DirEntry]:
    with os.scandir(folder) as it:
        found = list(it)
    for e in found if not P.WINDOWS else ():  # there the listing itself brings size and date; elsewhere that is a read each
        try:
            e.stat(follow_symlinks=False)
        except OSError:
            pass
    return found


class Ahead:
    """Lists folders a little before their turn. A hard disk that knows the next thirty questions
    answers them in the order they lie on the disk, instead of running back and forth."""

    def __init__(self, pool: ThreadPoolExecutor, far: int = 32):
        self.pool, self.far = pool, far
        self.asked: dict[str, Future] = {}

    def list(self, folder: str, next_up: Iterable[str] = ()) -> list[os.DirEntry]:
        """The entries of a folder. next_up: the folders whose turn comes after it, the first ones first."""
        mine = self.asked.pop(folder, None) or self.pool.submit(_entries, folder)
        for f, _ in zip(next_up, range(self.far)):
            if f not in self.asked:
                self.asked[f] = self.pool.submit(_entries, f)
        return mine.result()


def _state(name: str, ext: str, saved_page: bool = False) -> str:
    """May this file move? “beside” is what macOS keeps next to a file on a foreign disk."""
    if name.startswith("._"):
        return "beside"
    return "pinned" if ext in P.PINNED_EXTS or not ext or name.lower() in P.PROJECT_FILES or saved_page else "ok"


def add_up(store: Store) -> None:
    store.db.execute("DELETE FROM totals")
    store.db.execute("INSERT INTO totals SELECT substr(path, 1, max(0, length(path)-length(name)-1)), kind, SUM(size), COUNT(*) FROM files GROUP BY 1, 2")


def follow(store: Store, went: list[tuple[str, str, bool]], stayed: list[str] = ()) -> None:
    """Make the index match the drive after a move, without reading the whole drive again.
    went: (from, to, a whole folder?). stayed: files that did not move, as they may have changed."""
    with store.db as db:
        for src, dst, whole in went:
            if not whole:
                name = dst.rpartition("/")[2]
                state = "sorted" if P.is_sorted(dst) else _state(name, os.path.splitext(name)[1].lower())
                db.execute("UPDATE OR REPLACE files SET path=?, name=?, state=? WHERE path=?", (dst, name, state, src))
                for kept in ("judged", "looks", "alike"):
                    db.execute(f"UPDATE OR REPLACE {kept} SET path=? WHERE path=?", (dst, src))
                continue
            inside = db.execute("SELECT path,name,ext FROM files WHERE path>? AND path<?", (src + "/", src + "0")).fetchall()
            db.executemany("UPDATE OR REPLACE files SET path=?, state=? WHERE path=?", [
                (dst + r["path"][len(src):], "sorted" if P.is_sorted(dst + "/x") else _state(r["name"], r["ext"]), r["path"]) for r in inside])
            for kept in ("units", "spare"):
                rows = db.execute(f"SELECT path FROM {kept} WHERE path=? OR path>? AND path<?", (src, src + "/", src + "0")).fetchall()
                db.executemany(f"UPDATE OR REPLACE {kept} SET path=? WHERE path=?", [(dst + r[0][len(src):], r[0]) for r in rows])
        for path in stayed:
            try:
                st = os.lstat(os.path.join(P.native(store.root), *path.split("/")))
            except OSError:
                db.execute("DELETE FROM files WHERE path=?", (path,))  # a row of the index: the file itself is gone
                continue
            db.execute("UPDATE files SET size=?, mtime=?, partial=NULL, full=NULL, text=NULL, year=NULL, taken=NULL WHERE path=? AND (size<>? OR mtime<>?)",
                       (st.st_size, st.st_mtime_ns, path, st.st_size, st.st_mtime_ns))
        # An answer was about the file that moved, not about the next one that gets its old place.
        db.executemany("DELETE FROM choices WHERE path=?", [(src,) for src, _, _ in went])
        db.execute("DELETE FROM moves")
        add_up(store)


def scan(store: Store, progress: Progress = lambda **_: None,
         cancelled: Callable[[], bool] = lambda: False, quick: bool = False) -> dict:
    """quick: read the drive's own list of files, if Windows and the person allow it. The rules are the same either way."""
    root = store.root
    store.check()
    listed = table.read(root, P.native(root), _entries, progress, cancelled) if quick and table.can(root) else None
    if cancelled():
        raise Cancelled
    gen, began = (store.get("gen") or 0) + 1, time.time_ns()
    base = P.native(root)
    seen = seen_bytes = unreadable = 0
    batch: list[tuple] = []
    units: list[tuple] = []
    spare: list[tuple] = []
    catalogues: list[str] = []  # projects with a Lightroom catalogue, which finds its photos by path
    closed: list = []  # what is only shown
    big: list[tuple] = []  # hidden files that take real space, such as the one Windows keeps its memory in
    inside: list[tuple] = []
    held: list[str] = []  # folders holding something that is skipped, so they cannot move whole

    def flush():
        # A file that has not changed keeps its hashes and extracted text.
        same = "size=excluded.size AND mtime=excluded.mtime"
        store.db.executemany(
            "INSERT INTO files(path,name,ext,kind,size,mtime,state,gen,begins) VALUES(?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(path) DO UPDATE SET state=excluded.state, gen=excluded.gen, kind=excluded.kind, begins=COALESCE(excluded.begins, begins),"
            f" partial=CASE WHEN {same} THEN partial END, full=CASE WHEN {same} THEN full END,"
            f" text=CASE WHEN {same} THEN text END, year=CASE WHEN {same} THEN year END, taken=CASE WHEN {same} THEN taken END,"
            " size=excluded.size, mtime=excluded.mtime", batch)
        batch.clear()

    found: dict[tuple[str, str, str], list[int]] = {}  # (top folder, folder in it, kind): bytes, files. For the map that grows
    told = 0.0

    def tell(where: str, size: int = 0, count: int = 0):
        """Once in a while, all that was found so far. In between, only the counts."""
        nonlocal told
        top = where.partition("/")[0]
        if listed:  # the map is there already. Now each folder on it is gone through
            return progress(stage="Checking every folder", done=min(seen + count, listed.files), total=listed.files or None, at=where or str(root), top=top)
        extra = {}
        if time.monotonic() > told:
            began = time.monotonic()
            extra["found"] = blocks(found)
            told = time.monotonic() + max(.5, 10 * (time.monotonic() - began))
        progress(top=top, stage="Listing files", files=seen + count, bytes=seen_bytes + size, at=where or str(root), **extra)

    def note(rel: str, kind: str, size: int, count: int):
        top, _, below = rel.partition("/")
        cell = found.setdefault((top, below.partition("/")[0], kind), [0, 0])
        cell[0] += size
        cell[1] += count

    def tick(where: str, size: int = 0, count: int = 0):
        if cancelled():
            raise Cancelled
        tell(where, size, count)

    class Whole:
        """A folder that stays whole, and what was counted in it so far. Nothing inside it is indexed."""

        def __init__(self, rel: str, why: str, rebuilt: dict = REBUILT):
            self.rel, self.why, self.rebuilt = rel, why, rebuilt
            self.rooms: dict[str, list[int]] = {}
            self.size = self.count = self.newest = 0
            self.again: list[list] = []  # what its tools can make again: [path, size, files, last change]
            self.todo = deque([(os.path.join(base, *rel.split("/")), rel, None, rel, 0)])

        def measure(self, seconds: float) -> bool:
            """Count on for a while. Is all of it counted now?"""
            until = time.monotonic() + seconds
            while self.todo:
                if cancelled():
                    raise Cancelled
                full, here, part, room, deep = self.todo.pop()
                try:
                    entries = ahead.list(full, (t[0] for t in reversed(self.todo)))
                except OSError:
                    continue
                names = {e.name.lower() for e in entries} if part is None else ()
                before = self.size, self.count
                for e in entries:
                    try:
                        if P.is_door(e):
                            continue
                        if e.is_dir(follow_symlinks=False):
                            next_ = (f"{room}/{e.name}", deep + 1) if deep < table.DEEP else (room, deep)
                            beside = self.rebuilt.get(e.name.lower()) if part is None else None
                            if beside is not None and (not beside or names & set(beside)):
                                self.again.append([f"{here}/{e.name}", 0, 0, 0])
                                self.todo.appendleft((e.path, "", self.again[-1], *next_))  # the person's own files first
                            elif part is None:
                                self.todo.append((e.path, f"{here}/{e.name}", None, *next_))
                            else:
                                self.todo.appendleft((e.path, "", part, *next_))
                        else:
                            st = e.stat(follow_symlinks=False)
                            self.size += st.st_size
                            self.count += 1
                            if part is None:
                                self.newest = max(self.newest, st.st_mtime_ns)
                            else:
                                part[1:] = part[1] + st.st_size, part[2] + 1, max(part[3], st.st_mtime_ns)
                    except OSError:
                        continue
                if self.count > before[1]:
                    cell = self.rooms.setdefault(room, [0, 0])
                    cell[0], cell[1] = cell[0] + self.size - before[0], cell[1] + self.count - before[1]
                tell(self.rel, self.size, self.count)
                if time.monotonic() > until:
                    break
            return not self.todo

    whole: list[Whole] = []
    boxes: list[tuple] = []
    shown = shown_bytes = 0

    def keep_whole(rel: str, why: str):
        tick(rel)
        whole.append(Whole(rel, why))

    def measure_all(whole: list[Whole], seconds: float):
        """In rounds that get longer, so that a few giants do not use up the time of all the others."""
        end, left = time.monotonic() + seconds, []
        whole.sort(key=lambda w: w.rel.count("/"))  # the ones a person sees first
        for i in range(0, len(whole), 50):
            batch, turn = whole[i:i + 50], .1
            until = time.monotonic() + (end - time.monotonic()) / (1 if len(whole) <= 50 else 4)
            while batch and time.monotonic() < until:
                batch, turn = [w for w in batch if time.monotonic() > until or not w.measure(min(turn, until - time.monotonic()))], turn * 4
            left += batch
        turn = 1.0
        while left and time.monotonic() < end:  # the others were quick, so there is time for the giants
            left, turn = [w for w in left if time.monotonic() > end or not w.measure(min(turn, end - time.monotonic()))], turn * 2
        short = {w.rel for w in left}
        for w in whole:
            finish(w, w.rel in short)

    def weigh_all():
        """The same with the drive's own list. That is quick, so all of it is counted."""
        for w in [*whole, *closed]:
            w.size, w.count, w.newest, w.again = listed.weigh(os.path.join(base, *w.rel.split("/")), w.rel, w.rebuilt, lambda *n: tick(w.rel, *n), w.rooms)
            finish(w)

    def finish(w: Whole, short: bool = False):
        nonlocal seen, seen_bytes, shown, shown_bytes
        why, system = w.why + ", bigger than shown" * short, w.why.startswith(OURS_NOT)
        if system:
            boxes.append((w.rel, why, w.size, w.count, gen))
            shown, shown_bytes = shown + w.count, shown_bytes + w.size
        else:
            units.append((w.rel, why, w.size, w.count, gen, w.newest or None))
            spare.extend((path, "rebuilt", size, n, when, gen) for path, size, n, when in w.again)
        rooms = w.rooms
        for _ in range(table.DEEP):  # too many: the small ones count for the folder above
            for path in sorted(rooms, key=lambda p: -rooms[p][0])[ROOMS:]:
                size, n = rooms.pop(path)
                above = rooms.setdefault(path if path == w.rel else path.rpartition("/")[0], [0, 0])
                above[0], above[1] = above[0] + size, above[1] + n
        inside.extend((path, w.rel, size, n, gen) for path, (size, n) in rooms.items())
        w.rooms = {}
        seen, seen_bytes = seen + w.count, seen_bytes + w.size
        note(w.rel, "system" if system else "project", w.size, w.count)

    if fresh := not store.rows("SELECT 1 FROM files LIMIT 1"):
        store.index(False)
    # A Mac shows its system and its files as one drive, though they are two.
    same = {os.stat(p).st_dev for p in ([base, "/Users"] if sys.platform == "darwin" and base == "/" else [base])}
    stack = [("", base)]
    pool = ThreadPoolExecutor(16, "list")
    ahead = listed or Ahead(pool)
    try:
        while stack:
            rel, here = stack.pop()
            try:
                entries = ahead.list(here, (full for _, full in reversed(stack)))
            except OSError:
                unreadable += 1
                held.append(rel)
                continue
            dirs, files = [], []
            for e in entries:
                try:
                    e.name.encode("utf-8")
                    if P.is_door(e):
                        held.append(rel)
                        continue
                    st = e.stat(follow_symlinks=False)
                    (dirs if e.is_dir(follow_symlinks=False) else files).append((e.name, st))
                except (OSError, UnicodeEncodeError):
                    unreadable += 1
                    held.append(rel)
            why = rel and project_reason(rel.rsplit("/", 1)[-1], [d for d, _ in dirs], [f for f, _ in files])
            if why:
                if any(f.lower().endswith(".lrcat") for f, _ in files):
                    catalogues.append(rel)
                keep_whole(rel, why)
                continue

            pages = {os.path.splitext(n)[0].lower() for n, _ in files if n.lower().endswith((".html", ".htm"))}
            saved_pages = set()
            already_sorted = P.is_sorted(rel + "/x")
            for name, st in reversed(dirs):  # so that the first one is on top: rows in the order of their paths are written faster
                child = f"{rel}/{name}" if rel else name
                if not rel and name.lower() == P.LOG.lower():  # this tool's own lists
                    continue
                ours_not = P.is_system(name, lambda: {d.lower() for d, _ in dirs}, os.path.join(here, name))
                if ours_not or P.is_hidden(name, st):
                    held.append(rel)
                    if (P.WINDOWS or listed or st.st_dev in same) and not (sys.platform == "darwin" and child in ("System/Volumes", "Volumes")):
                        closed.append(Whole(child, OURS_NOT[0] if ours_not else OURS_NOT[1], {}))
                    continue
                if not (P.WINDOWS or listed) and st.st_dev not in same:  # another drive, seen through a folder of this one
                    held.append(rel)
                elif P.is_synced(os.path.join(here, name).removeprefix("\\\\?\\")):
                    keep_whole(child, "synced with the cloud")
                elif os.path.splitext(name)[1].lower() in P.PACKAGES:
                    keep_whole(child, "app or document made of many files")
                elif name.lower().endswith("_files") and name[:-6].lower() in pages:
                    saved_pages.add(name[:-6].lower())
                    keep_whole(child, "saved web page")
                else:
                    stack.append((child, os.path.join(here, name)))
            for name, st in files:
                beside = name.startswith("._")  # what macOS keeps beside a file on a foreign disk
                if P.is_hidden(name, st) and not beside:
                    if name.lower() not in JUNK:
                        held.append(rel)
                    if st.st_size >= 10 << 20 and not P.is_cloud_only(st):
                        big.append((f"{rel}/{name}" if rel else name, OURS_NOT[1], st.st_size, 1, gen))
                    continue
                stem, ext = os.path.splitext(name)
                ext = ext.lower()
                state = ("sorted" if already_sorted else "cloud" if P.is_cloud_only(st) and not beside
                         else _state(name, ext, ext in (".html", ".htm") and stem.lower() in saved_pages))
                batch.append((f"{rel}/{name}" if rel else name, name, ext, KIND_OF.get(ext, "other"),
                              st.st_size, st.st_mtime_ns, state, gen, getattr(st, "begins", None)))
                seen += 1
                seen_bytes += st.st_size
                note(rel, batch[-1][3], st.st_size, 1)
            if len(batch) > 5000:
                flush()
            tick(rel)
        for path, _, size, n, _ in big:
            seen, seen_bytes, shown, shown_bytes = seen + n, seen_bytes + size, shown + n, shown_bytes + size
            note(path, "system", size, n)
        if listed:
            weigh_all()
        else:
            measure_all(whole, ALL)
            measure_all(closed, CLOSED)
        flush()
        if fresh:
            store.index()
        store.db.executemany("INSERT OR REPLACE INTO units(path,why,size,count,gen,newest) VALUES(?,?,?,?,?,?)", units)
        store.db.executemany("INSERT OR REPLACE INTO spare VALUES(?,?,?,?,?,?)", spare)
        store.db.executemany("INSERT OR REPLACE INTO closed VALUES(?,?,?,?,?)", boxes + big)
        store.db.executemany("INSERT OR REPLACE INTO inside VALUES(?,?,?,?,?)", inside)
        # Rows of the index only: forget files that are no longer on the drive.
        store.db.execute("DELETE FROM files WHERE gen<>?", (gen,))
        store.db.execute("DELETE FROM units WHERE gen<>?", (gen,))
        store.db.execute("DELETE FROM spare WHERE gen<>?", (gen,))
        store.db.execute("DELETE FROM closed WHERE gen<>?", (gen,))
        store.db.execute("DELETE FROM inside WHERE gen<>?", (gen,))
        store.db.execute("DELETE FROM moves")
        add_up(store)
        store.db.commit()
    except BaseException:
        store.db.rollback()
        raise
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    progress(stage="Listing files", files=seen, bytes=seen_bytes)  # counted now, not estimated
    result = {"files": seen, "bytes": seen_bytes, "unreadable": unreadable, "units": len(units), "quick": bool(listed),
              "closed": shown, "closedBytes": shown_bytes, "whole": sum(u[3] for u in units),
              "short": sum("bigger" in r[1] for r in units + boxes)}
    store.set("gen", gen)
    store.set("root", str(root))
    store.set("catalogues", catalogues)
    store.set("at", began)
    store.set("held", sorted(set(held)))
    store.set("scan", result)
    return result
