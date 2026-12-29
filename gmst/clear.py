"""What could go: leftovers, and big things nobody touched for years.

These are only questions. Each comes with a reason that can be checked, starts without an
answer, and stays where it is until the person says “discard”. Then the plan moves it to
_SetAside. Age alone is no reason: an old photo or letter is not rubbish, so those are never here.
"""

from __future__ import annotations

import datetime as dt
import os
import re
import time
import zipfile
from collections import Counter, defaultdict
from collections.abc import Callable

from . import mess
from . import paths as P
from .scan import Cancelled, Progress
from .store import Store

DAY = 86_400 * 10**9
YEAR = 365 * DAY
MB = 1 << 20

# What the page asks about, the safest first: (id, title, what to know before saying yes).
GROUPS = [
    (
        "leftover",
        "Leftovers",
        "Temporary files, downloads that never finished, crash reports and caches. Nothing touched them for a while.",
    ),
    (
        "pile",
        "Piles of working files",
        "The folder's own name says temporary, scratch or cache. It goes in one piece, with all that is in it, so look inside first.",
    ),
    (
        "unpacked",
        "Zip files you already unpacked",
        "Every file inside was found beside the zip file, with the same size.",
    ),
    (
        "rebuilt",
        "Parts of old projects that can be made again",
        "Downloaded or built by the project's own tools. Your own files in the project stay. You need the internet to get them back.",
    ),
    ("installer", "Old installers", "The program itself stays installed. Look for ones you cannot download again."),
    (
        "project",
        "Projects you left years ago",
        "Nothing in them changed for three years. This may be your only copy, so look before you decide.",
    ),
    (
        "old",
        "Old folders without personal files",
        "Nothing in them changed for three years. No pictures, music or documents in sight, but a zip file can hide some, so look before you decide.",
    ),
    (
        "big",
        "Big files from years ago",
        "Over 500 MB and unchanged for two years. Only you know if you still want them.",
    ),
]

LEFT = {
    ".tmp": "Temporary file",
    ".temp": "Temporary file",
    ".crdownload": "Download that never finished",
    ".part": "Download that never finished",
    ".partial": "Download that never finished",
    ".download": "Download that never finished",
    ".dmp": "Crash report",
    ".mdmp": "Crash report",
    ".hdmp": "Crash report",
    ".etl": "System trace",
    ".chk": "Piece of a repaired disk",
    ".ipsw": "System update for an iPhone or iPad, fetched again when needed,",
}
_LEFT_DIR = re.compile(
    r"^(te?mp|temporary files?|cache|caches|\w+[-_ ]?cache|crash[-_ ]?(dumps?|reports?)|logs?|thumbnails?)$", re.I
)
_GARBAGE = re.compile(
    r"(^|/)pytest-of-[^/]+/garbage-[0-9a-f-]{36}$", re.I
)  # pytest gives a folder this name when it is done with it
_PILE = re.compile(r"(^|[-_ .])(te?mp|scratch|cache|quarantine)([-_ .]|$)", re.I)
INSTALLERS = {".exe", ".msi", ".msix", ".appx", ".dmg", ".pkg", ".deb", ".rpm", ".appimage", ".apk", ".iso"}
_INSTALL_DIR = re.compile(r"^(installers?|setups?|drivers?|software)$", re.I)
# Used for years without a change, so their age says nothing: sound libraries, models, programs, databases.
STILL = {
    ".nkx",
    ".nkc",
    ".nki",
    ".nkr",
    ".nkm",
    ".nks",
    ".nksf",
    ".nicnt",
    ".ncw",
    ".sf2",
    ".sfz",
    ".exs",
    ".xpak",
    ".spitfire",
    ".zmulti",
    ".mlt_omn",
    ".prt_omn",
    ".gguf",
    ".safetensors",
    ".ckpt",
    ".onnx",
    ".pt",
    ".vst",
    ".vst3",
    ".aaxplugin",
    ".dll",
    ".sys",
    ".so",
    ".dylib",
    ".db",
    ".sqlite",
}
_CAMERA = re.compile(
    r"^(c\d{4}|mah\d+|dsc|img|mvi|vid|mov|gopr|g[xhp]\d{4}|dji|pxl)[-_\d.]", re.I
)  # nobody else has this film
_HASHED = re.compile(r"(^|/)[0-9a-f]{2}$")
QUICK = {"leftover", "unpacked", "rebuilt", "installer"}  # may get one answer for all; the rest need a look each
PILE = (1 << 30, 5000)  # bytes or files: smaller ones are not worth a question
MANY = 12  # so many folders side by side are one question
PERSONAL = {"photo", "video", "audio", "document"}


def _when(ns: int) -> str:
    return f"{dt.datetime.fromtimestamp(max(0, ns) / 1e9):%B %Y}".replace(" 0", " ")


def _unpacked(store: Store, path: str, beside: list[str]) -> int:
    """How many files a zip has, if every one of them lies beside it with the same size. Else 0."""
    try:
        with zipfile.ZipFile(os.path.join(P.native(store.root), *path.split("/"))) as z:
            inside = [i for i in z.infolist() if not i.is_dir()]
    except (OSError, zipfile.BadZipFile, ValueError, NotImplementedError, RuntimeError):
        return 0
    if not inside or len(inside) > 20_000:
        return 0
    for folder in (*beside, path.rpartition("/")[0]):
        base = folder + "/" * bool(folder)
        if all(
            (r := store.db.execute("SELECT size FROM files WHERE path=?", (base + i.filename,)).fetchone())
            and r[0] == i.file_size
            for i in inside
        ):
            return len(inside)
    return 0


def _weigh(folder: str, until: float) -> tuple[int, int, int, bool]:
    """Bytes, files, last change, and was all of it counted?"""
    size = n = newest = 0
    todo = [folder]
    while todo and time.monotonic() < until:
        try:
            with os.scandir(todo.pop()) as it:
                for e in it:
                    if P.is_door(e):
                        continue
                    if e.is_dir(follow_symlinks=False):
                        todo.append(e.path)
                    else:
                        st = e.stat(follow_symlinks=False)
                        size, n, newest = size + st.st_size, n + 1, max(newest, st.st_mtime_ns)
        except OSError:
            continue
    return size, n, newest, not todo


def look(
    store: Store,
    stays: Callable[[str, str], bool],
    alone: list[str],
    progress: Progress = lambda **_: None,
    cancelled: Callable[[], bool] = lambda: False,
) -> None:
    """Fill the table of offers. stays(path, kind): must this stay for another reason?"""
    progress(stage="Looking for things you may not need")
    now = store.get("at") or time.time_ns()
    known = mess.under(store.root)  # caches of developer programs have a check of their own
    in_known = P.holds(known)

    def off_limits(path: str, kind: str) -> bool:
        return in_known(path) or stays(path, kind)

    # The last copy outside _Duplicates is never offered, and neither is what someone chose to keep.
    last = {r[0] for r in store.rows("SELECT full FROM files WHERE state='sorted' AND full IS NOT NULL")}
    offers: dict[str, tuple] = {}
    rows = []

    # A clock that was wrong, or a test that set its own, leaves dates in the future. Those say nothing about when.
    def dated(ns: int) -> int:
        return ns if ns <= now + DAY else 0

    # folder: bytes, files, last change, what makes it personal, what holds it, what age says nothing about, dates in the future
    own: dict[str, list] = defaultdict(lambda: [0] * 7)
    for path, ext, kind, size, mtime, state, full in store.db.execute(
        "SELECT path,ext,kind,size,mtime,state,full FROM files"
    ):
        no = state not in ("ok", "pinned", "beside") or (full and full in last) or off_limits(path, kind)
        cell = own[path.rpartition("/")[0]]
        cell[0] += size
        cell[1] += 1
        if mtime > cell[2]:
            if dated(mtime):
                cell[2] = mtime
            else:
                cell[6] += 1
        if kind in PERSONAL and ext not in P.TECHNICAL:
            cell[3] += 1
        if no:
            cell[4] += 1
        elif state != "beside" and (
            ext in LEFT or size >= MB and (ext in INSTALLERS or ext == ".zip" or size >= 500 * MB)
        ):
            rows.append((path, ext, kind, size, mtime, state))
        if ext in STILL or state == "pinned" or not ext and size >= MB:
            cell[5] += 1
    if cancelled():
        raise Cancelled

    # Add the folders up, from the deepest.
    units = store.rows("SELECT path,why,size,count,newest FROM units")
    for p in [*(store.get("held") or []), *alone, *(u["path"] for u in units)]:
        own["" if p == "." else p][3] += 1
    for p in [
        *alone,
        *(u["path"] for u in units if not u["why"].startswith(("project", "git", "saved"))),
    ]:  # synced, or asked for
        own["" if p == "." else p][4] += 1
    for p in known:  # and no folder around one goes in one piece
        own["" if p == "." else p][4] += 1
    for u in units:
        cell = own[u["path"]]
        cell[:3] = cell[0] + u["size"], cell[1] + u["count"], max(cell[2], dated(u["newest"] or 0))
        cell[6] += not dated(u["newest"] or 0)
    tree: dict[str, list] = {}
    for folder, cell in own.items():
        tree[folder] = cell[:]
        while folder and (folder := folder.rpartition("/")[0]) not in tree:
            tree[folder] = cell[:] if folder in own else [0] * 7
    for folder in sorted(tree, key=lambda f: -f.count("/") - (f != "")):
        if folder:
            up, here = tree[folder.rpartition("/")[0]], tree[folder]
            up[2] = max(up[2], here[2])
            for i in (0, 1, 3, 4, 5, 6):
                up[i] += here[i]

    def offer(path: str, group: str, why: str, size: int, n: int, newest: int, whole: bool):
        offers[path] = (path, group, why, size, n, newest, int(whole))

    taken: set[str] = set()
    under: set[str] = set()  # taken, or in a taken one
    whole: set[str] = set()  # a part of something with programs or libraries in it: all of it or nothing
    # 00, 01 … ff: how a phone's backup is kept, among others. No name in there says what a file is.
    hashed = {f for f, k in Counter(f.rpartition("/")[0] for f in tree if _HASHED.search(f)).items() if k >= MANY}
    for folder in sorted(tree, key=lambda f: f.count("/")):
        size, n, newest, personal, held, still, odd = tree[folder]
        parent, _, name = folder.rpartition("/")
        if parent in under:
            under.add(folder)
            continue
        if (
            folder
            and not still
            and (
                parent in whole
                or folder in hashed
                or parent in hashed
                or parent
                and tree[parent][5]
                and not P.is_loose(folder)
            )
        ):
            whole.add(folder)
        if not folder or held or not n:
            continue
        if _GARBAGE.search(folder):
            offer(folder, "leftover", "pytest was done with it, and named it “garbage” itself", size, n, newest, True)
        elif not newest:  # no date to go by
            continue
        elif parent and _PILE.search(name) and (size >= PILE[0] or n >= PILE[1]) and now - newest > 30 * DAY:
            offer(folder, "pile", f"Last changed {_when(newest)}", size, n, newest, True)
        elif personal:
            continue
        elif _LEFT_DIR.match(name) and size >= MB and now - newest > 90 * DAY:
            offer(
                folder,
                "leftover",
                f"Only {'logs' if name.lower().startswith('log') else 'temporary files'}, last changed {_when(newest)}",
                size,
                n,
                newest,
                True,
            )
        elif (
            not odd
            and not still
            and folder not in whole
            and not P.MESSY.match(name)
            and size >= 50 * MB
            and now - newest > 3 * YEAR
        ):
            offer(folder, "old", f"Last changed {_when(newest)}", size, n, newest, True)
        else:
            continue
        taken.add(folder)
        under.add(folder)
    inside = P.holds(taken)

    until = time.monotonic() + 30
    old_projects = set()
    for u in units:
        if (
            off_limits(u["path"], "project")
            or inside(u["path"])
            or not u["newest"]
            or not u["why"].startswith(("project", "git"))
            or "bigger than shown" in u["why"]
        ):
            continue
        if now - u["newest"] > 3 * YEAR and u["size"] >= 20 * MB:
            offer(u["path"], "project", f"Last changed {_when(u['newest'])}", u["size"], u["count"], u["newest"], True)
            old_projects.add(u["path"])
    for s in store.rows(
        "SELECT s.path, s.size, s.count, u.path unit, u.newest FROM spare s JOIN units u ON s.path>u.path||'/' AND s.path<u.path||'0' "
        "ORDER BY s.size DESC"
    ):
        if (
            s["unit"] in old_projects
            or inside(s["path"])
            or not s["newest"]
            or now - s["newest"] < YEAR
            or off_limits(s["path"], "project")
        ):
            continue
        if cancelled():
            raise Cancelled
        progress(stage="Looking for things you may not need", at=s["path"])
        size, n, newest, full = _weigh(os.path.join(P.native(store.root), *s["path"].split("/")), until)
        if size >= 5 * MB and newest <= now:
            offer(
                s["path"],
                "rebuilt",
                f"The project last changed in {_when(s['newest'])}" + ("" if full else ". Bigger than shown"),
                size,
                n,
                newest,
                True,
            )

    beside: dict[str, list[str]] = defaultdict(list)
    for folder in tree:
        beside[folder.lower()].append(folder)
    for path, ext, kind, size, mtime, state in rows:
        if inside(path):
            continue
        folders = path.split("/")[:-1]
        if ext in LEFT:
            if now - mtime > 30 * DAY:
                offer(path, "leftover", f"{LEFT[ext]} from {_when(mtime)}", size, 1, mtime, False)
        elif state == "pinned" and ext not in (".vhd", ".vhdx", ".vmdk", ".vdi", ".qcow2"):
            continue
        elif ext == ".zip" and (there := beside.get(path[:-4].lower())) and (n := _unpacked(store, path, there)):
            offer(
                path,
                "unpacked",
                f"All {n:,} files are in the folder beside it" if n > 1 else "The file in it is beside it",
                size,
                1,
                mtime,
                False,
            )
        elif (
            ext in INSTALLERS
            and now - mtime > YEAR // 2
            and (P.is_loose(path) or folders and _INSTALL_DIR.match(folders[-1]))
        ):
            offer(path, "installer", f"From {_when(mtime)}", size, 1, mtime, False)
        elif (
            size < 500 * MB
            or now - mtime < 2 * YEAR
            or ext in STILL
            or kind == "video"
            and _CAMERA.match(path.rpartition("/")[2])
        ):
            continue
        elif (
            kind == "video"
            or kind in ("archive", "other")
            and (path.rpartition("/")[0] not in whole or kind == "archive" and ext != ".pkg")
        ):
            offer(path, "big", f"Last changed {_when(mtime)}", size, 1, mtime, False)

    with store.db:
        store.db.execute("DELETE FROM offers")
        store.db.executemany("INSERT INTO offers VALUES(?,?,?,?,?,?,?)", offers.values())
        # What changed since the answer is asked about again.
        store.db.execute(
            f"DELETE FROM choices WHERE choice='discard' AND EXISTS(SELECT 1 FROM offers o WHERE o.path=choices.path AND choices.sig IS NOT {_SIG})"
        )


_SIG = "(o.size||':'||o.n||':'||o.newest)"


def discarded(store: Store) -> list:
    """What the person said may go, as far as it is still on offer."""
    return store.rows(
        "SELECT o.* FROM offers o JOIN choices c ON c.path=o.path WHERE c.choice='discard' ORDER BY o.path"
    )


def of_group(store: Store, group: str, choice: str | None) -> list[str]:
    if choice == "discard" and group not in QUICK:
        raise ValueError("These need a look each. Choose them one by one.")
    return [r[0] for r in store.rows("SELECT path FROM offers WHERE grp=?", (group,))]


def choose(store: Store, paths: list[str], choice: str | None) -> None:
    if choice not in ("discard", "keep", None):
        raise ValueError("Say keep or discard.")
    known = {r[0] for r in store.rows("SELECT path FROM offers")}
    beside: dict[str, list[str]] = defaultdict(list)
    for r in store.rows("SELECT path FROM offers WHERE whole=1"):
        beside[r[0].rpartition("/")[0]].append(r[0])
    paths = [p for asked in paths for p in ([asked] if asked in known or len(beside[asked]) < MANY else beside[asked])]
    if not set(paths) <= known:
        raise ValueError("That is not on the list any more. Reload the page.")
    with store.db:
        store.db.executemany("DELETE FROM choices WHERE path=?", [(p,) for p in paths])
        if choice:
            store.db.executemany(
                f"INSERT INTO choices(path,choice,sig) SELECT o.path, ?, {_SIG} FROM offers o WHERE o.path=?",
                [(choice, p) for p in dict.fromkeys(paths)],
            )


def forget(store: Store, paths: list[str]) -> None:
    """These were put back, which means: not to be thrown out after all."""
    with store.db:
        store.db.executemany("DELETE FROM choices WHERE path=?", [(p,) for p in paths])
        store.db.executemany("DELETE FROM overrides WHERE path=? AND folder='clear'", [(p,) for p in paths])


def offers(store: Store, most: int = 200) -> dict:
    """For the page: each group with its biggest things and what was said about them."""
    out = []
    for gid, title, about in GROUPS:
        rows = store.rows(
            "SELECT o.*, c.choice FROM offers o LEFT JOIN choices c ON c.path=o.path WHERE o.grp=? ORDER BY o.size DESC, o.path",
            (gid,),
        )
        if rows:
            # A program's store can be hundreds of folders side by side: that is one question, not hundreds.
            near: dict[str, list] = defaultdict(list)
            for r in rows:
                near[r["path"].rpartition("/")[0] if r["whole"] else r["path"]].append(r)
            items = []
            for folder, rs in near.items():
                r = rs[0]
                if len(rs) < MANY:
                    items += [
                        {
                            "path": r["path"],
                            "why": r["why"],
                            "size": r["size"],
                            "n": r["n"],
                            "whole": bool(r["whole"]),
                            "choice": r["choice"],
                        }
                        for r in rs
                    ]
                else:
                    said = {r["choice"] for r in rs}
                    items.append(
                        {
                            "path": folder,
                            "why": f"{len(rs):,} folders in it, last changed {_when(max(r['newest'] for r in rs))}",
                            "size": sum(r["size"] for r in rs),
                            "n": sum(r["n"] for r in rs),
                            "whole": True,
                            "choice": said.pop() if len(said) == 1 else None,
                            "paths": [r["path"] for r in rs],
                        }
                    )
            items.sort(key=lambda i: (-i["size"], i["path"]))
            out.append(
                {
                    "id": gid,
                    "title": title,
                    "about": about,
                    "n": len(items),
                    "bytes": sum(r["size"] for r in rows),
                    "quick": gid in QUICK,
                    "items": items,
                }
            )
    return {
        "groups": [{**g, "items": g["items"][:most]} for g in out],
        **{
            k: {
                "n": sum(i["choice"] == k for g in out for i in g["items"]),
                "bytes": sum(i["size"] for g in out for i in g["items"] if i["choice"] == k),
            }
            for k in ("discard", "keep")
        },
    }
