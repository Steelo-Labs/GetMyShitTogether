"""Photos that look the same but are not the same file: a smaller copy, one that a chat app
saved again, or three shots of one moment.

It only ever asks. Which one is best is a matter of taste, so nothing is chosen beforehand, one
of every set must stay, and the others go to _SetAside, never to _Duplicates: that folder is
for copies that were compared byte for byte.

Each picture is read once and kept as a tiny grey square, a tinier coloured one, and a hash of
its light and dark. The hash finds candidates among a hundred thousand pictures without
comparing all pairs. The squares then decide.

For cropped copies the hashes of some parts of a picture are kept as well. When one is close to
the hash of another picture, both are opened again and laid over each other. With OpenCV any part
of a photo is found, whatever its shape: see points.py.

Films of the same length and shape are compared by the picture that Windows shows for them, and
only when asked, since another program opens the film for that.
"""

from __future__ import annotations

import os
import re
import time
from collections import defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from functools import lru_cache

from . import dupes, films, points
from . import paths as P
from .scan import Cancelled, Progress
from .store import Store

EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
PHONE = {".heic", ".heif"}  # these need one more reader
# What a file may turn out to be, whatever its name says. Pillow knows more, and hands some of it (EPS) to other programs.
FORMATS = ("JPEG", "PNG", "WEBP", "BMP", "TIFF")
LEAST = 20 * 1024  # bytes. Below that it is an icon, not a photo
SIDE, HUES = 32, 8  # the grey square and the coloured one
NEAR = 12  # of the 128 bits, how many may differ
NEAR_PART = 22  # the same for a part: its edges are never quite those of the crop
TRIES = 8  # of the bigger photos, how many a possible crop is laid over. A burst may hold ten that nearly fit
LONGER = 250  # thousandths of a second that the length of a film may differ after it was saved again


def _reads() -> int:
    """What is kept of a picture. Raise both when that changes, so that every photo is looked at again."""
    return 4 if points.ready() else 3


def readable() -> set[str]:
    """The kinds of picture that can be looked at here. Empty without Pillow."""
    from importlib.util import find_spec

    if not find_spec("PIL"):
        return set()
    return EXTS | (PHONE if find_spec("pi_heif") else set())


def open_picture(path: str, side: int):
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
        return int(
            (datetime.strptime(str(when).strip("\0 ")[:19], "%Y:%m:%d %H:%M:%S") - datetime(1970, 1, 1)).total_seconds()
        )
    except Exception:  # what a camera or a program wrote there can be anything, and the photo itself may be fine
        return None


def look(path: str, corners: int = points.KEEP) -> tuple | None:
    """(width, height, taken, hash, grey, hues, crops, points), or None if it cannot be read or shows next to nothing."""
    try:
        im, (w, h), taken = open_picture(path, points.SIDE if points.ready() else SIDE * 4)
        if min(w, h) < 200:
            return None
        seen = _squares(im)
        return seen and (
            w,
            h,
            taken,
            *seen,
            _parts(im.convert("L")),
            points.note(im, corners) if points.ready() else None,
        )
    except Exception:  # a broken or odd picture must not stop a search through a hundred thousand
        return None


def _flat(grey: bytes) -> bool:
    """A blank page or a black frame looks like every other one."""
    mean = sum(grey) / len(grey)
    return sum(abs(g - mean) for g in grey) / len(grey) < 6


def _hash(grey, box: tuple | None = None) -> int:
    tall, wide = (
        grey.resize((9, 8), 4, box).tobytes(),
        grey.resize((8, 9), 4, box).tobytes(),
    )  # 4: the average of all that a pixel covers
    bits = 0
    for y in range(8):
        for x in range(8):
            bits = bits << 2 | (tall[y * 9 + x] > tall[y * 9 + x + 1]) << 1 | (wide[y * 8 + x] > wide[y * 8 + 8 + x])
    return bits


def _squares(im) -> tuple[str, bytes, bytes] | None:
    small = im.resize((SIDE, SIDE), 4)
    grey, hues = small.convert("L").tobytes(), small.resize((HUES, HUES), 4).tobytes()
    return None if _flat(grey) else (f"{_hash(im.convert('L')):032x}", grey, hues)


SHAPES = (1, 4 / 3, 3 / 4, 16 / 9, 9 / 16, 4 / 5, 3 / 2, 2 / 3)


def _windows(w: int, h: int) -> list[tuple[float, float, float, float]]:
    """The parts of a picture that people keep: the middle of it, a corner, or another shape."""
    out = []
    for s, places in ((0.9, (0.5,)), (0.8, (0, 0.5, 1)), (0.68, (0, 0.5, 1))):
        out += [
            (w * (1 - s) * x, h * (1 - s) * y, w * ((1 - s) * x + s), h * ((1 - s) * y + s))
            for x in places
            for y in places
        ]
    for shape in SHAPES:
        if abs(shape * h / w - 1) > 0.05:
            pw, ph = (w, w / shape) if w / h < shape else (h * shape, h)
            for s in (1, 0.85):
                out += [
                    ((w - pw * s) * at, (h - ph * s) / 2, (w - pw * s) * at + pw * s, (h - ph * s) / 2 + ph * s)
                    if pw < w
                    else ((w - pw * s) / 2, (h - ph * s) * at, (w - pw * s) / 2 + pw * s, (h - ph * s) * at + ph * s)
                    for at in ((0, 0.5, 1) if s == 1 else (0.5,))
                ]
    return out


def _parts(grey) -> bytes:
    return b"".join(_hash(grey, box).to_bytes(16, "big") for box in _windows(*grey.size))


def is_part(whole: str, part: str) -> bool:
    try:
        return _is_part(whole, part)
    except Exception:  # gone or broken since it was looked at
        return False


def _covers(whole: str, part: str, seen: Callable | None, likely: bool) -> float:
    """How much of the whole the part shows, or 0 if it is not a part of it. likely: the hashes say that it may be one."""
    if seen:
        try:
            share = points.lies_in(seen(part), seen(whole))
        except Exception:  # gone or broken since it was looked at
            return 0
        if share is not None:  # laid over each other, so that is the answer
            return share
    return 0.5 if likely and is_part(whole, part) else 0


def _shared(
    store: Store, rows: list, firsts: list[int], progress: Progress, cancelled: Callable[[], bool]
) -> list[tuple[int, int, int]]:
    """[(how many corners agree, the bigger photo, the smaller one)], as places in rows."""
    mine = [i for i in firsts if rows[i]["ms"] is None]
    notes = {r["path"]: r["points"] for r in store.rows("SELECT path, points FROM looks WHERE points IS NOT NULL")}
    found = points.pairs(
        [notes.get(rows[i]["path"]) for i in mine],
        lambda done, total: progress(stage="Comparing the corners of photos", done=done, total=total),
        cancelled,
    )
    if cancelled():
        raise Cancelled
    return [(n, mine[a], mine[b]) for n, a, b in found]


def _is_part(whole: str, part: str) -> bool:
    """Is one photo a cropped copy of the other? Both are opened, and the small one is moved over the big one until it fits best."""
    big, small = (open_picture(p, 256)[0] for p in (whole, part))
    big.thumbnail((256, 256))
    w, h = big.size
    aspect = small.size[0] / small.size[1]
    tiny = small.resize((SIDE, SIDE), 4)
    grey, hues = tiny.convert("L").tobytes(), tiny.resize((HUES, HUES), 4).tobytes()
    flat, looks = big.convert("L"), _hash(small.convert("L"))
    if _flat(grey):
        return False
    rough = tiny.convert("L").resize((12, 12), 4).tobytes()

    def box(x, y, s):  # s: the width of the part, in shares of the widest one that fits
        pw = min(w, h * aspect) * s
        return (w - pw) * x, (h - pw / aspect) * y, (w - pw) * x + pw, (h - pw / aspect) * y + pw / aspect

    def off(at, side, against):
        return _apart(against, flat.resize((side, side), 4, box(*at)).tobytes())[0]

    grid = [(x / 6, y / 6, s) for s in (1, 0.92, 0.85, 0.78, 0.7, 0.62, 0.55) for x in range(7) for y in range(7)]
    near = sorted(grid, key=lambda at: (_hash(flat, box(*at)) ^ looks).bit_count())[:4]
    best, at = min((off(a, 12, rough), a) for a in near)
    step = 0.08
    while step > 0.004:
        tries = [
            tuple(min(1, max(low, v + d * step)) for v, d, low in zip(at, way, (0, 0, 0.5)))
            for way in (
                (1, 0, 0),
                (-1, 0, 0),
                (0, 1, 0),
                (0, -1, 0),
                (0, 0, 1),
                (0, 0, -1),
                (1, 1, 0),
                (-1, -1, 0),
                (1, -1, 0),
                (-1, 1, 0),
            )
        ]
        side, mine = (12, rough) if step > 0.03 else (SIDE, grey)
        best = off(at, side, mine)
        better, where = min((off(t, side, mine), t) for t in tries)
        if better < best:
            at = where
        else:
            step /= 2
    found = big.resize((SIDE, SIDE), 4, box(*at))
    mean, worst = _apart(grey, found.convert("L").tobytes())
    return mean < 3.5 and worst < 12 and _tints(hues, found.resize((HUES, HUES), 4).tobytes()) < 7


def _colourless(hues: bytes) -> bool:
    return max(max(hues[i : i + 3]) - min(hues[i : i + 3]) for i in range(0, len(hues), 3)) < 8


def _tints(a: bytes, b: bytes) -> float:
    """How far the colours differ. A black and white copy of a colour photo has none to compare."""
    return 0 if _colourless(a) != _colourless(b) else _apart(a, b)[0]


def _apart(a: bytes, b: bytes) -> tuple[float, int]:
    """How far two squares differ: on average, and in all but the worst twentieth. A picture that was
    made brighter or flatter as a whole counts a little, not in full."""
    n = len(a)
    ma, mb = sum(a) / n, sum(b) / n
    va, vb = sum(abs(x - ma) for x in a) / n, sum(abs(x - mb) for x in b) / n
    gain = min(1.35, max(0.74, va / vb)) if va and vb else 1
    d = sorted(abs(x - ma - (y - mb) * gain) for x, y in zip(a, b))
    return sum(d) / n + abs(ma - mb) / 12, int(d[n * 19 // 20])


def _printed(a: bytes, b: bytes) -> tuple[float, float]:
    """How far two squares differ when one may be a brighter or darker print of the other: on average, and in all but the
    worst twentieth. In a print every grey becomes one other grey, and never a darker one than what was darker before it."""
    n, order = len(a), sorted(range(len(a)), key=lambda i: a[i])
    steps, i = [], 0  # [sum, how many] of the greys in b, always rising
    while i < n:
        j, total = i, 0
        while j < n and a[order[j]] == a[order[i]]:
            total += b[order[j]]
            j += 1
        steps.append([total, j - i])
        while len(steps) > 1 and steps[-2][0] * steps[-1][1] >= steps[-1][0] * steps[-2][1]:
            total, many = steps.pop()
            steps[-1][0] += total
            steps[-1][1] += many
        i = j
    wanted = [total / many for total, many in steps for _ in range(many)]
    d = sorted(abs(b[i] - w) for i, w in zip(order, wanted))
    return sum(d) / n, d[n * 19 // 20]


def _shaped(a, b) -> bool:
    return abs(a["w"] * b["h"] - b["w"] * a["h"]) <= 0.03 * a["w"] * b["h"]


_NUMBER = re.compile(r"\d[\d.,:/-]*\d|\d")


def _other_paper(a, b) -> bool:
    """Two invoices of one shop look alike, and their numbers tell them apart. Only when both were read. b may be a part of a."""
    texts = [(r["text"] or "").split() for r in (a, b)]
    if min(map(len, texts)) < 10:
        return False
    whole, part = (set(_NUMBER.findall(" ".join(t))) for t in texts)
    return len(part - whole) > 1  # one may have been misread


def same(a, b) -> bool:
    if (
        (a["ms"] is None) != (b["ms"] is None)
        or a["ms"] is not None
        and abs(a["ms"] - b["ms"]) > LONGER
        or not _shaped(a, b)
    ):
        return False
    mean, worst = _apart(a["grey"], b["grey"])
    # Measured on 259 real photos, each saved again in five ways: the copies stayed under 3.1, and two different
    # papers on the same desk began at 6.2. Missing a pair costs nothing; a wrong one may cost a photo.
    if mean < 3.5 and worst < 12 and _tints(a["hues"], b["hues"]) < 7:
        return True
    # The same photo made much brighter or darker. On 200 real ones, 19 in 20 of the copies stayed under 3.2 and 11.
    # Two different photos began at 4.7 and 15. Both ways round, as a black frame is a print of anything.
    return _tints(a["hues"], b["hues"]) < 9 and all(
        m < 3 and w < 10 for m, w in (_printed(a["grey"], b["grey"]), _printed(b["grey"], a["grey"]))
    )


def _rows(store: Store) -> list:
    """The photos that may be asked about: the same ones that may be a duplicate, one for each set of identical copies."""
    counts, kinds = dupes._counts(store), readable()
    gone = {p for g in dupes.groups(store) for p in g["extra"]}
    out, seen = [], set()
    for r in store.rows(
        "SELECT path,ext,kind,size,mtime,full,begins FROM files WHERE state='ok' AND kind='photo' AND size>=? ORDER BY path",
        (LEAST,),
    ):
        if r["ext"] in kinds and r["path"] not in gone and counts(r) and not (r["full"] and r["full"] in seen):
            seen.add(r["full"])
            out.append(r)
    return out


def _films(store: Store) -> list:
    """The films that may be asked about. None where nothing can show a picture of a film."""
    if not P.WINDOWS or not readable():
        return []
    counts = dupes._counts(store)
    gone = {p for g in dupes.groups(store) for p in g["extra"]}
    return [
        r
        for r in store.rows(
            "SELECT path,ext,kind,size,mtime,full,begins FROM files WHERE state='ok' AND kind='video' AND size>=? ORDER BY path",
            (LEAST,),
        )
        if r["ext"] in films.EXTS and r["path"] not in gone and counts(r)
    ]


def _frame(path: str) -> tuple | None:
    """(hash, grey, hues) of the picture that Windows shows for a film."""
    from .preview import explorer

    try:
        return _squares(explorer(path, SIDE * 8, True))
    except Exception:  # no codec for it, or a broken film
        return None


def _look_at_films(store: Store, rows: list, progress: Progress, cancelled: Callable[[], bool]) -> None:
    """Note how long each film is. Only those as long as another one are opened for a picture."""
    root = P.native(store.root)
    known = {
        (r["path"], r["size"], r["mtime"])
        for r in store.rows("SELECT path,size,mtime FROM looks WHERE reads=?", (_reads(),))
    }
    for k, r in enumerate(rows):
        if cancelled():
            raise Cancelled
        if (r["path"], r["size"], r["mtime"]) not in known:
            progress(stage="Reading how long the films are", done=k, total=len(rows), at=r["path"])
            w, h, ms = films.measure(os.path.join(root, *r["path"].split("/"))) or (None,) * 3
            with store.db:
                store.db.execute(
                    "INSERT OR REPLACE INTO looks(path,size,mtime,reads,w,h,ms) VALUES(?,?,?,?,?,?,?)",
                    (r["path"], r["size"], r["mtime"], _reads(), w, h, ms),
                )
    here = {r["path"] for r in rows}
    long = [
        r
        for r in store.rows("SELECT path,w,h,ms,hash FROM looks WHERE ms IS NOT NULL ORDER BY ms, path")
        if r["path"] in here
    ]
    ask = set()
    for i, a in enumerate(long):
        for b in long[i + 1 :]:
            if b["ms"] - a["ms"] > LONGER:
                break
            if _shaped(a, b):
                ask |= {r["path"] for r in (a, b) if not r["hash"]}
    todo = sorted(ask)
    with ThreadPoolExecutor(3) as pool:
        for start in range(0, len(todo), 6):
            part = todo[start : start + 6]
            progress(stage="Looking at the films", done=start, total=len(todo), at=part[0])
            got = list(pool.map(lambda p: None if cancelled() else _frame(os.path.join(root, *p.split("/"))), part))
            if cancelled():
                raise Cancelled
            with store.db:
                store.db.executemany(
                    "UPDATE looks SET hash=?, grey=?, hues=? WHERE path=?", [(*g, p) for p, g in zip(part, got) if g]
                )


def waiting(store: Store) -> dict:
    """How many photos and films there are, and how many were not looked at yet."""
    rows = _rows(store)
    known = {
        (r["path"], r["size"], r["mtime"])
        for r in store.rows("SELECT path,size,mtime FROM looks WHERE reads=?", (_reads(),))
    }
    new = [r for r in rows if (r["path"], r["size"], r["mtime"]) not in known]
    seen = _films(store)
    return {
        "photos": len(rows),
        "new": len(new),
        "newBytes": sum(r["size"] for r in new),
        "films": len(seen),
        "newFilms": sum((r["path"], r["size"], r["mtime"]) not in known for r in seen),
        "unread": store.rows(
            "SELECT COUNT(*) FROM files WHERE state='ok' AND kind='photo' AND size>=? AND ext IN ('.heic','.heif')",
            (LEAST,),
        )[0][0]
        if PHONE - readable()
        else 0,
    }


def find(
    store: Store,
    progress: Progress = lambda **_: None,
    cancelled: Callable[[], bool] = lambda: False,
    films: bool = False,
) -> dict:
    """Look at every photo that was not looked at before, and at the films when asked, then put the ones that match in sets."""
    if not readable():
        raise ValueError('This needs a reader for pictures: pip install "getmyshittogether[photos,scans]"')
    progress(stage="Counting the photos")
    rows = _rows(store)
    known = {
        (r["path"], r["size"], r["mtime"])
        for r in store.rows("SELECT path,size,mtime FROM looks WHERE reads=?", (_reads(),))
    }
    new = dupes.by_folder([r for r in rows if (r["path"], r["size"], r["mtime"]) not in known])
    root, corners = P.native(store.root), min(points.KEEP, max(60, points.ALL // max(1, len(rows))))
    with ThreadPoolExecutor(min(8, os.cpu_count() or 4)) as pool:
        for start in range(0, len(new), 64):  # saved every 64, so that a stopped search goes on where it was
            part = new[start : start + 64]
            progress(stage="Looking at the photos", done=start, total=len(new), at=part[0]["path"])
            got = list(
                pool.map(
                    lambda r: None if cancelled() else look(os.path.join(root, *r["path"].split("/")), corners), part
                )
            )
            if cancelled():
                raise Cancelled
            with store.db:
                store.db.executemany(
                    "INSERT OR REPLACE INTO looks(path,size,mtime,reads,w,h,taken,hash,grey,hues,crops,points) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    [(r["path"], r["size"], r["mtime"], _reads(), *(g or (None,) * 8)) for r, g in zip(part, got)],
                )
    moving = _films(store)
    if films:
        _look_at_films(store, moving, progress, cancelled)
    progress(stage="Finding the ones that match")
    return _match(store, {r["path"] for r in (*rows, *moving)}, progress, cancelled)


def _match(store: Store, paths: set[str], progress: Progress, cancelled: Callable[[], bool]) -> dict:
    rows = [
        r
        for r in store.rows(
            "SELECT l.path,l.size,l.w,l.h,l.ms,l.hash,l.grey,l.hues,l.crops,f.text FROM looks l JOIN files f ON f.path=l.path AND f.size=l.size AND f.mtime=l.mtime WHERE l.hash IS NOT NULL"
        )
        if r["path"] in paths
    ]
    # The best one first: it is what the others are measured against, so that A like B like C never makes A like C.
    rows.sort(key=lambda r: (-r["w"] * r["h"], -r["size"], dupes.messiness(r["path"]), len(r["path"]), r["path"]))
    bits = [int(r["hash"], 16) for r in rows]
    # If at most 7 of 128 bits differ, one of 8 pieces is the same. With a few more it nearly always is.
    shelves: list[dict[int, list[int]]] = [defaultdict(list) for _ in range(8)]
    for i, b in enumerate(bits):
        for s in range(8):
            shelves[s][b >> 16 * s & 0xFFFF].append(i)
    root = P.native(store.root)
    taken, sets, firsts = set(), [], []
    for i, r in enumerate(rows):
        if i in taken:
            continue
        if cancelled():
            raise Cancelled
        firsts.append(i)
        close = {j for s in range(8) for j in shelves[s][bits[i] >> 16 * s & 0xFFFF] if j > i and j not in taken}
        mine = [
            j
            for j in sorted(close)
            if (bits[i] ^ bits[j]).bit_count() <= NEAR and same(r, rows[j]) and not _other_paper(r, rows[j])
        ]
        if mine:
            taken.update(mine)
            sets.append([r, *(rows[j] for j in mine)])
    # Cropped copies. Only photos that have no match yet are tried, each against the bigger ones.
    of = {s[0]["path"]: s for s in sets}
    alone = {i for i in firsts if rows[i]["path"] not in of and rows[i]["ms"] is None}
    parts: dict[int, list[tuple[int, int, bool]]] = defaultdict(list)
    for k, i in enumerate(firsts):
        if cancelled():
            raise Cancelled
        if k % 500 == 0:
            progress(stage="Looking for cropped copies", done=k, total=len(firsts))
        crops, near = rows[i]["crops"] or b"", {}
        for at in range(0, len(crops), 16):
            b = int.from_bytes(crops[at : at + 16], "big")
            for s in range(8):
                for j in shelves[s].get(b >> 16 * s & 0xFFFF, ()):
                    if j > i and j in alone and (d := (b ^ bits[j]).bit_count()) <= NEAR_PART and d < near.get(j, 99):
                        near[j] = d
        for j, d in near.items():
            parts[j].append((d, i, True))
    seen = None
    if points.ready():
        seen = lru_cache(256)(lambda path: points.seen(open_picture(path, points.SIDE)[0]))
        for n, i, j in _shared(store, rows, firsts, progress, cancelled):
            if j in alone:  # before the others, as they agree on where it lies
                parts[j] = [(-n, i, any(t[1] == i for t in parts[j])), *(t for t in parts[j] if t[1] != i)]
    real = [os.path.join(root, *r["path"].split("/")) for r in rows]
    cut = set()
    todo = [
        (j, sorted(tries)[:TRIES]) for j, tries in sorted(parts.items(), reverse=True)
    ]  # the smallest first, as it cannot hold another
    with ThreadPoolExecutor(min(6, os.cpu_count() or 4)) as pool:
        for at in range(0, len(todo), 24):
            if cancelled():
                raise Cancelled
            progress(stage="Comparing cropped copies", done=at, total=len(todo))
            some = [
                (i, j, likely)
                for j, tries in todo[at : at + 24]
                for _, i, likely in tries
                if not _other_paper(rows[i], rows[j])
            ]
            shares = dict(
                zip(
                    ((i, j) for i, j, _ in some),
                    pool.map(lambda t: 0 if cancelled() else _covers(real[t[0]], real[t[1]], seen, t[2]), some),
                )
            )
            for j, tries in todo[at : at + 24]:
                for _, i, likely in tries:
                    if (i, j) not in shares:
                        continue
                    if cancelled():
                        raise Cancelled
                    # The first of a set may be the one that was made brighter, so two others of it are tried as well.
                    home = of.get(rows[i]["path"], [rows[i]])
                    fits, share = rows[i]["path"], shares[i, j]
                    for other in home[1:3]:
                        if share:
                            break
                        fits, share = (
                            other["path"],
                            _covers(os.path.join(root, *other["path"].split("/")), real[j], seen, likely),
                        )
                    if not share:
                        continue
                    if rows[i]["path"] not in of:
                        of[rows[i]["path"]] = home
                        sets.append(home)
                    mine = of.pop(rows[j]["path"], [rows[j]])  # with what was found to be like this one before
                    if share <= 0.97 or fits in cut:
                        cut.update(m["path"] for m in mine)
                    home += mine
                    break
    sets = [s for s in sets if of.get(s[0]["path"]) is s]
    with store.db:
        store.db.execute("DELETE FROM alike")
        store.db.executemany(
            "INSERT INTO alike(path,grp,rank,how) VALUES(?,?,?,?)",
            [
                (m["path"], n, k, "crop" if m["path"] in cut else None)
                for n, s in enumerate(sets)
                for k, m in enumerate(s)
            ],
        )
    store.set(
        "alike",
        {
            "at": time.time_ns(),
            "photos": sum(r["ms"] is None for r in rows),
            "films": sum(r["ms"] is not None for r in rows),
            "sets": len(sets),
            "more": sum(len(s) - 1 for s in sets),
        },
    )
    return store.get("alike")


def groups(store: Store) -> list[dict]:
    """The sets, the most to gain first. Only files that are still there and unchanged."""
    by_set = defaultdict(list)
    for r in store.rows(
        "SELECT a.grp, a.path, a.how, l.ms, l.size, l.w, l.h, l.taken, o.folder, c.choice FROM alike a JOIN looks l ON l.path=a.path "
        "JOIN files f ON f.path=a.path AND f.size=l.size AND f.mtime=l.mtime AND f.state='ok' "
        "LEFT JOIN overrides o ON o.path=a.path LEFT JOIN choices c ON c.path=a.path ORDER BY a.grp, a.rank"
    ):
        by_set[r["grp"]].append(r)
    out = []
    for n, rows in by_set.items():
        if len(rows) < 2:
            continue
        film = rows[0]["ms"] is not None
        times = {r["taken"] for r in rows if r["taken"] is not None}
        spread = max(times) - min(times) if times else 0
        items = [
            {
                "path": r["path"],
                "size": r["size"],
                "w": r["w"],
                "h": r["h"],
                "crop": r["how"] == "crop",
                "choice": "discard" if r["folder"] == "clear" else "keep" if r["choice"] == "keep" else None,
            }
            for r in rows
        ]
        out.append(
            {
                "id": n,
                "best": rows[0]["path"],
                "moment": spread > 0,
                "apart": spread,
                "film": film,
                "ms": rows[0]["ms"],
                "items": items,
                "more": sum(r["size"] for r in rows[1:]),
                "answered": all(i["choice"] for i in items),
            }
        )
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
            store.db.executemany(
                "INSERT INTO choices(path,choice) VALUES(?,'keep')", [(p,) for p in set(group) & set(keep)]
            )
            store.db.executemany(
                "INSERT OR REPLACE INTO overrides VALUES(?,'clear')", [(p,) for p in set(group) - set(keep)]
            )
