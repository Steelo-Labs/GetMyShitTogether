"""Stage 1: list every file, and leave alone what must be left alone."""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from pathlib import Path

from . import paths as P
from .store import Store

KINDS = {
    "photo": "jpg jpeg png gif webp heic heif tif tiff bmp raw cr2 cr3 nef arw dng orf rw2 raf svg psd ai xcf avif",
    "video": "mp4 mov mkv avi wmv m4v webm mpg mpeg 3gp mts m2ts flv",
    "audio": "mp3 wav flac aac m4a ogg opus wma aiff aif mid midi",
    "document": "pdf doc docx odt rtf txt md pages xls xlsx ods csv numbers ppt pptx odp key epub mobi azw3 "
                "html htm eml msg ics vcf json xml yaml yml log",
    "archive": "zip rar 7z tar gz bz2 xz tgz iso dmg exe msi msix apk pkg deb rpm appimage jar",
}
KIND_OF = {"." + e: kind for kind, exts in KINDS.items() for e in exts.split()}

# Left by file managers. A folder can move without them.
JUNK = {"desktop.ini", "thumbs.db", "ehthumbs.db", ".ds_store", ".picasa.ini", ".nomedia"}

# Folders that stay whole are only measured for the map, so that may not take long:
# seconds for one folder, and for all of them.
ONE, ALL = 2.0, 20.0

Progress = Callable[..., None]


class Cancelled(Exception):
    pass


class RootRefused(ValueError):
    """The chosen folder is one this tool must not reorganise."""


def check_root(path: str) -> Path:
    if not path or not path.strip():
        raise RootRefused("Choose a drive or a folder first.")
    # The real path: no short names (PROGRA~1), no junctions, no \\?\ in front.
    root = Path(os.path.realpath(os.path.expanduser(path.strip().strip('"'))).removeprefix("\\\\?\\"))
    if not root.is_dir():
        raise RootRefused(f"There is no folder at {root}.")
    if P.is_synced(str(root)) or any((d / m).exists() for d in (root, *root.parents) for m in P.SYNC_MARKS):
        raise RootRefused(f"{root} is synced with the cloud. A move there is a move on every device, "
                          "so this version leaves it alone.")
    for part in root.parts[1:]:
        if (part.lower() in P.SYSTEM_DIRS and P.WINDOWS) or P.is_posix_system(root):
            raise RootRefused(f"{root} belongs to the system or to an app, so it is left alone.")
    for folder in (root, *root.parents):
        if (folder / ".git").exists():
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


def _biggest(found: dict, most: int = 80) -> list[dict]:
    """The blocks of the map so far, in the shape the page draws."""
    out: dict[tuple[str, str], list[int]] = {}
    for i, ((top, kind), (size, n)) in enumerate(sorted(found.items(), key=lambda f: -f[1][0])):
        cell = out.setdefault((top, kind) if i < most else ("…", "other"), [0, 0])
        cell[0] += size
        cell[1] += n
    return [{"now": [top, "", ""], "kind": kind, "dupe": False, "bytes": b, "n": n} for (top, kind), (b, n) in out.items() if b]


def scan(store: Store, progress: Progress = lambda **_: None,
         cancelled: Callable[[], bool] = lambda: False) -> dict:
    root = store.root
    gen = (store.get("gen") or 0) + 1
    base = P.native(root)
    seen = seen_bytes = unreadable = 0
    batch: list[tuple] = []
    units: list[tuple] = []
    held: list[str] = []  # folders holding something that is skipped, so they cannot move whole

    def flush():
        # A file that has not changed keeps its hashes and extracted text.
        same = "size=excluded.size AND mtime=excluded.mtime"
        store.db.executemany(
            "INSERT INTO files(path,name,ext,kind,size,mtime,state,gen) VALUES(?,?,?,?,?,?,?,?) "
            "ON CONFLICT(path) DO UPDATE SET state=excluded.state, gen=excluded.gen, kind=excluded.kind,"
            f" partial=CASE WHEN {same} THEN partial END, full=CASE WHEN {same} THEN full END,"
            f" text=CASE WHEN {same} THEN text END, year=CASE WHEN {same} THEN year END,"
            " size=excluded.size, mtime=excluded.mtime", batch)
        batch.clear()

    found: dict[tuple[str, str], list[int]] = {}  # (top folder, kind): bytes, files. For the map that grows
    told = 0.0

    def tell(where: str, size: int = 0, count: int = 0):
        """Once in a while, all that was found so far. In between, only the counts."""
        nonlocal told
        extra = {}
        if time.monotonic() - told > .5:
            told = time.monotonic()
            extra["found"] = _biggest(found)
        progress(stage="Listing files", files=seen + count, bytes=seen_bytes + size, at=where or str(root), **extra)

    def note(rel: str, kind: str, size: int, count: int):
        cell = found.setdefault((rel.partition("/")[0], kind), [0, 0])
        cell[0] += size
        cell[1] += count

    def tick(where: str):
        if cancelled():
            raise Cancelled
        tell(where)

    spent = 0.0

    def measure(rel: str) -> tuple[int, int, bool]:
        """Size of a folder that stays whole. Nothing inside it is indexed.
        The last value says whether all of it was counted."""
        nonlocal spent
        start = time.monotonic()
        until = start + min(ONE, ALL - spent)
        size = count = 0
        todo = [os.path.join(base, *rel.split("/"))]
        while todo and time.monotonic() < until:
            if cancelled():
                raise Cancelled
            tell(rel, size, count)
            try:
                with os.scandir(todo.pop()) as it:
                    for e in it:
                        try:
                            if P.is_door(e):
                                continue
                            if e.is_dir(follow_symlinks=False):
                                todo.append(e.path)
                            else:
                                size += e.stat(follow_symlinks=False).st_size
                                count += 1
                        except OSError:
                            continue
            except OSError:
                continue
        spent += time.monotonic() - start
        return size, count, not todo

    def keep_whole(rel: str, why: str):
        nonlocal seen, seen_bytes
        tick(rel)
        size, count, full = measure(rel)
        why += "" if full else ", bigger than shown"
        units.append((rel, why, size, count, gen))
        seen, seen_bytes = seen + count, seen_bytes + size
        note(rel, "project", size, count)

    stack = [""]
    try:
        while stack:
            rel = stack.pop()
            here = os.path.join(base, *rel.split("/")) if rel else base
            try:
                with os.scandir(here) as it:
                    entries = list(it)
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
                keep_whole(rel, why)
                continue

            pages = {os.path.splitext(n)[0].lower() for n, _ in files if n.lower().endswith((".html", ".htm"))}
            saved_pages = set()
            already_sorted = P.is_sorted(rel + "/x")
            for name, st in dirs:
                child = f"{rel}/{name}" if rel else name
                if name.lower() in P.SYSTEM_DIRS or P.is_hidden(name, st):
                    held.append(rel)
                    continue
                if P.is_synced(os.path.join(here, name).removeprefix("\\\\?\\")):
                    keep_whole(child, "synced with the cloud")
                elif name.lower().endswith("_files") and name[:-6].lower() in pages:
                    saved_pages.add(name[:-6].lower())
                    keep_whole(child, "saved web page")
                else:
                    stack.append(child)
            for name, st in files:
                beside = name.startswith("._")  # what macOS keeps beside a file on a foreign disk
                if P.is_hidden(name, st) and not beside:
                    if name.lower() not in JUNK:
                        held.append(rel)
                    continue
                stem, ext = os.path.splitext(name)
                ext = ext.lower()
                state = ("sorted" if already_sorted else "beside" if beside else "cloud" if P.is_cloud_only(st)
                         else "pinned" if ext in P.PINNED_EXTS or not ext or name.lower() in P.PROJECT_FILES
                         or (ext in (".html", ".htm") and stem.lower() in saved_pages) else "ok")
                batch.append((f"{rel}/{name}" if rel else name, name, ext, KIND_OF.get(ext, "other"),
                              st.st_size, st.st_mtime_ns, state, gen))
                seen += 1
                seen_bytes += st.st_size
                note(rel, batch[-1][3], st.st_size, 1)
            if len(batch) > 5000:
                flush()
            tick(rel)
        flush()
        store.db.executemany("INSERT OR REPLACE INTO units VALUES(?,?,?,?,?)", units)
        # Rows of the index only: forget files that are no longer on the drive.
        store.db.execute("DELETE FROM files WHERE gen<>?", (gen,))
        store.db.execute("DELETE FROM units WHERE gen<>?", (gen,))
        store.db.execute("DELETE FROM moves")
        store.db.commit()
    except BaseException:
        store.db.rollback()
        raise
    result = {"files": seen, "bytes": seen_bytes, "unreadable": unreadable, "units": len(units)}
    store.set("gen", gen)
    store.set("held", sorted(set(held)))
    store.set("scan", result)
    return result
