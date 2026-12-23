"""Photos that look the same but are not the same file: a smaller copy, one that a chat app
saved again, or three shots of one moment.

It only ever asks. Which one is best is a matter of taste, so nothing is chosen beforehand, one
of every set must stay, and the others go to _ToDelete, never to _Duplicates: that folder is
for copies that were compared byte for byte.

Each picture is read once and kept as a tiny grey square, a tinier coloured one, and a hash of
its light and dark. The hash finds candidates among a hundred thousand pictures without
comparing all pairs. The squares then decide.
"""

from __future__ import annotations

import base64
import io
import os
import time
from collections import defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from . import dupes
from . import paths as P
from .scan import Cancelled, Progress
from .store import Store

EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
PHONE = {".heic", ".heif"}  # these need one more reader
# What a file may turn out to be, whatever its name says. Pillow knows more, and hands some of it (EPS) to other programs.
FORMATS = ("JPEG", "PNG", "WEBP", "BMP", "TIFF")
READS = 1            # raise it when what is kept of a picture changes
LEAST = 20 * 1024    # bytes. Below that it is an icon, not a photo
SIDE, HUES = 32, 8   # the grey square and the coloured one
NEAR = 12            # of the 128 bits, how many may differ
MOMENT = 60          # seconds between shots that count as one moment


def readable() -> set[str]:
    """The kinds of picture that can be looked at here. Empty without Pillow."""
    from importlib.util import find_spec
    if not find_spec("PIL"):
        return set()
    return EXTS | (PHONE if find_spec("pi_heif") else set())


def _open(path: str, side: int):
    """The picture, turned the right way up and not much bigger than asked, and its real size."""
    from PIL import Image, ImageOps
    formats = FORMATS
    if os.path.splitext(path)[1].lower() in PHONE:
        import pi_heif
        pi_heif.register_heif_opener()
        formats += ("HEIF",)
    im = Image.open(path, formats=formats)
    full, taken = im.size, _taken(im)
    im.draft("RGB", (side, side))  # a JPEG can be unpacked at an eighth of its size, many times faster
    im = ImageOps.exif_transpose(im)
    if im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info:
        im = im.convert("RGBA")
        im = Image.alpha_composite(Image.new("RGBA", im.size, "white"), im)
    turned = (im.size[0] > im.size[1]) != (full[0] > full[1])
    return im.convert("RGB"), full[::-1] if turned else full, taken


def _taken(im) -> int | None:
    """When the camera says it was taken, in seconds."""
    try:
        exif = im.getexif()
        when = exif.get_ifd(0x8769).get(0x9003) or exif.get(0x0132)
        return int((datetime.strptime(str(when).strip("\0 ")[:19], "%Y:%m:%d %H:%M:%S") - datetime(1970, 1, 1)).total_seconds())
    except Exception:
        return None


def look(path: str) -> tuple | None:
    """(width, height, taken, hash, grey, hues), or None if it cannot be read or shows next to nothing."""
    try:
        im, (w, h), taken = _open(path, SIDE * 4)
        if min(w, h) < 200:
            return None
        small = im.resize((SIDE, SIDE), 4)  # 4: the average of all that a pixel covers
        grey, hues = small.convert("L").tobytes(), small.resize((HUES, HUES), 4).tobytes()
        mean = sum(grey) / len(grey)
        if sum(abs(g - mean) for g in grey) / len(grey) < 6:
            return None  # a blank page or a black frame looks like every other one
        tall, wide = im.resize((9, 8), 4).convert("L").tobytes(), im.resize((8, 9), 4).convert("L").tobytes()
        bits = 0
        for y in range(8):
            for x in range(8):
                bits = bits << 2 | (tall[y * 9 + x] > tall[y * 9 + x + 1]) << 1 | (wide[y * 8 + x] > wide[y * 8 + 8 + x])
        return w, h, taken, f"{bits:032x}", grey, hues
    except Exception:  # a broken or odd picture must not stop a search through a hundred thousand
        return None


def _apart(a: bytes, b: bytes) -> tuple[float, int]:
    """How far two squares differ: on average, and in all but the worst twentieth. A picture that was
    made brighter or flatter as a whole counts a little, not in full."""
    n = len(a)
    ma, mb = sum(a) / n, sum(b) / n
    va, vb = sum(abs(x - ma) for x in a) / n, sum(abs(x - mb) for x in b) / n
    gain = min(1.35, max(.74, va / vb)) if va and vb else 1
    d = sorted(abs(x - ma - (y - mb) * gain) for x, y in zip(a, b))
    return sum(d) / n + abs(ma - mb) / 12, int(d[n * 19 // 20])


def same(a, b) -> bool:
    if abs(a["w"] * b["h"] - b["w"] * a["h"]) > .03 * a["w"] * b["h"]:  # not the same shape
        return False
    mean, worst = _apart(a["grey"], b["grey"])
    # Measured on 259 real photos, each saved again in five ways: the copies stayed under 3.1, and two different
    # papers on the same desk began at 6.2. Missing a pair costs nothing; a wrong one may cost a photo.
    return mean < 3.5 and worst < 12 and _apart(a["hues"], b["hues"])[0] < 7


def _rows(store: Store) -> list:
    """The photos that may be asked about: the same ones that may be a duplicate, one for each set of identical copies."""
    counts, kinds = dupes._counts(store), readable()
    gone = {p for g in dupes.groups(store) for p in g["extra"]}
    out, seen = [], set()
    for r in store.rows("SELECT path,ext,kind,size,mtime,full,begins FROM files WHERE state='ok' AND kind='photo' AND size>=? ORDER BY path", (LEAST,)):
        if r["ext"] in kinds and r["path"] not in gone and counts(r) and not (r["full"] and r["full"] in seen):
            seen.add(r["full"])
            out.append(r)
    return out


def waiting(store: Store) -> dict:
    """How many photos there are, and how many were not looked at yet."""
    rows = _rows(store)
    known = {(r["path"], r["size"], r["mtime"]) for r in store.rows("SELECT path,size,mtime FROM looks WHERE reads=?", (READS,))}
    new = [r for r in rows if (r["path"], r["size"], r["mtime"]) not in known]
    return {"photos": len(rows), "new": len(new), "newBytes": sum(r["size"] for r in new),
            "unread": store.rows("SELECT COUNT(*) FROM files WHERE state='ok' AND kind='photo' AND size>=? AND ext IN ('.heic','.heif')", (LEAST,))[0][0]
            if PHONE - readable() else 0}


def find(store: Store, progress: Progress = lambda **_: None, cancelled: Callable[[], bool] = lambda: False) -> dict:
    """Look at every photo that was not looked at before, then put the ones that match in sets."""
    if not readable():
        raise ValueError("This needs a reader for pictures: pip install \"getmyshittogether[photos]\"")
    progress(stage="Counting the photos")
    rows = _rows(store)
    known = {(r["path"], r["size"], r["mtime"]) for r in store.rows("SELECT path,size,mtime FROM looks WHERE reads=?", (READS,))}
    new = dupes.by_folder([r for r in rows if (r["path"], r["size"], r["mtime"]) not in known])
    root = P.native(store.root)
    with ThreadPoolExecutor(min(8, os.cpu_count() or 4)) as pool:
        for start in range(0, len(new), 64):  # saved every 64, so that a stopped search goes on where it was
            part = new[start:start + 64]
            progress(stage="Looking at the photos", done=start, total=len(new), at=part[0]["path"])
            got = list(pool.map(lambda r: None if cancelled() else look(os.path.join(root, *r["path"].split("/"))), part))
            if cancelled():
                raise Cancelled
            with store.db:
                store.db.executemany("INSERT OR REPLACE INTO looks VALUES(?,?,?,?,?,?,?,?,?,?)",
                                     [(r["path"], r["size"], r["mtime"], READS, *(g or (None,) * 6)) for r, g in zip(part, got)])
    progress(stage="Finding the ones that match")
    return _match(store, {r["path"] for r in rows}, cancelled)


def _match(store: Store, paths: set[str], cancelled: Callable[[], bool]) -> dict:
    rows = [r for r in store.rows("SELECT l.* FROM looks l JOIN files f ON f.path=l.path AND f.size=l.size AND f.mtime=l.mtime WHERE l.hash IS NOT NULL")
            if r["path"] in paths]
    # The best one first: it is what the others are measured against, so that A like B like C never makes A like C.
    rows.sort(key=lambda r: (-r["w"] * r["h"], -r["size"], dupes.messiness(r["path"]), len(r["path"]), r["path"]))
    bits = [int(r["hash"], 16) for r in rows]
    # If at most 7 of 128 bits differ, one of 8 pieces is the same. With a few more it nearly always is.
    shelves: list[dict[int, list[int]]] = [defaultdict(list) for _ in range(8)]
    for i, b in enumerate(bits):
        for s in range(8):
            shelves[s][b >> 16 * s & 0xFFFF].append(i)
    taken, sets = set(), []
    for i, r in enumerate(rows):
        if i in taken:
            continue
        if cancelled():
            raise Cancelled
        close = {j for s in range(8) for j in shelves[s][bits[i] >> 16 * s & 0xFFFF] if j > i and j not in taken}
        mine = [j for j in sorted(close) if (bits[i] ^ bits[j]).bit_count() <= NEAR and same(r, rows[j])]
        if mine:
            taken.update(mine)
            sets.append([r, *(rows[j] for j in mine)])
    with store.db:
        store.db.execute("DELETE FROM alike")
        store.db.executemany("INSERT INTO alike VALUES(?,?,?)", [(m["path"], n, k) for n, s in enumerate(sets) for k, m in enumerate(s)])
    store.set("alike", {"at": time.time_ns(), "photos": len(rows), "sets": len(sets), "more": sum(len(s) - 1 for s in sets)})
    return store.get("alike")


def groups(store: Store) -> list[dict]:
    """The sets, the most to gain first. Only files that are still there and unchanged."""
    by_set = defaultdict(list)
    for r in store.rows("SELECT a.grp, a.path, l.size, l.w, l.h, l.taken, o.folder, c.choice FROM alike a JOIN looks l ON l.path=a.path "
                        "JOIN files f ON f.path=a.path AND f.size=l.size AND f.mtime=l.mtime AND f.state='ok' "
                        "LEFT JOIN overrides o ON o.path=a.path LEFT JOIN choices c ON c.path=a.path ORDER BY a.grp, a.rank"):
        by_set[r["grp"]].append(r)
    out = []
    for n, rows in by_set.items():
        if len(rows) < 2:
            continue
        times = {r["taken"] for r in rows if r["taken"] is not None}
        spread = max(times) - min(times) if times else 0
        items = [{"path": r["path"], "size": r["size"], "w": r["w"], "h": r["h"],
                  "choice": "discard" if r["folder"] == "clear" else "keep" if r["choice"] == "keep" else None} for r in rows]
        out.append({"id": n, "best": rows[0]["path"], "moment": spread > 0, "apart": spread, "items": items,
                    "more": sum(r["size"] for r in rows[1:]), "answered": all(i["choice"] for i in items)})
    out.sort(key=lambda g: (-g["more"], g["best"]))
    return out


def choose(store: Store, group: list[str], keep: list[str] | None) -> None:
    """Keep these, discard the rest of the set. None: take the answer back."""
    if not any({i["path"] for i in g["items"]} == set(group) for g in groups(store)):
        raise ValueError("These photos are not a set any more. Reload the page.")
    if keep is not None and not set(keep) & set(group):
        raise ValueError("Keep at least one of them.")
    with store.db:
        store.db.executemany("DELETE FROM overrides WHERE path=? AND folder='clear'", [(p,) for p in group])
        store.db.executemany("DELETE FROM choices WHERE path=?", [(p,) for p in group])
        if keep is not None:
            store.db.executemany("INSERT INTO choices VALUES(?,'keep')", [(p,) for p in set(group) & set(keep)])
            store.db.executemany("INSERT OR REPLACE INTO overrides VALUES(?,'clear')", [(p,) for p in set(group) - set(keep)])


def picture(store: Store, path: str, side: int = 320) -> str:
    """A small version for the page. Made in memory; only of photos that are in the index."""
    if not store.rows("SELECT 1 FROM alike a JOIN files f ON f.path=a.path AND f.state='ok' WHERE a.path=?", (path,)):
        raise ValueError("That photo is not on the list any more.")
    try:
        im, *_ = _open(os.path.join(P.native(store.root), *path.split("/")), side)
        im.thumbnail((side, side))
        out = io.BytesIO()
        im.save(out, "JPEG", quality=82)
    except Exception as e:
        raise ValueError("That photo cannot be shown.") from e
    return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode()
