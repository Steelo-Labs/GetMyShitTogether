"""Finds a photo again in a part of it, or in a copy that was made much brighter or darker.

Every photo gives its sharpest corners, a few hundred, each with a short note of what it looks like (ORB, from OpenCV).
Photos that share enough of them in the same arrangement are opened once more and laid over each other, and only what
fits everywhere counts. Two shots of one moment share nearly all their corners too: the one thing that moved tells them apart.
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

SIDE = 512  # the longest side of what is looked at
KEEP, ALL = (
    300,
    8_000_000,
)  # corners kept of each photo, and of all together: with very many photos each one keeps fewer
TABLES, TOP = 24, 32  # how often it is looked up, and how many photos are tried for each one
RARE, ROOM = (
    5,
    4_000_000,
)  # a corner that more photos have, such as one of grass, says little. And how many pairs are remembered at once
LEAST = 1.5  # what has to speak for a pair. Among 12,700 photos this keeps nearly all the right ones and leaves a second or two of work for each thousand
AGREE, SURE = 8, 12  # corners that must be in the same arrangement: in what was kept, and in the photos themselves
ALIKE = 0.6  # of 1, for the worst square of a photo
PART = 0.05  # of the whole. A smaller part has too little in it to be sure of
_NOTE = 36  # bytes for each corner: 32 for its looks, 2 for each side of its place


@lru_cache
def ready() -> bool:
    """Is OpenCV there, and does it start? A broken one must not stop the search that works without it."""
    try:
        _cv()
        import numpy  # noqa: F401
    except Exception:  # it can fail in many ways on a computer that lacks a part, and each of them means no
        return False
    return True


@lru_cache
def _cv():
    import cv2

    cv2.setNumThreads(1)  # several photos are done at once already
    cv2.ocl.setUseOpenCL(False)  # else it wakes the graphics card, for half a gigabyte and no gain
    return cv2


def _grey(im):
    import numpy as np

    small = im.convert("L")
    small.thumbnail((SIDE, SIDE))
    return np.asarray(small)


def _corners(grey, many: int):
    """(places, looks)"""
    import numpy as np

    if min(grey.shape) < 32:  # OpenCV cannot look at a mere line
        return np.zeros((0, 2), "f4"), np.zeros((0, 32), "u1")
    cv2 = _cv()
    even = cv2.createCLAHE(2.0, (8, 8)).apply(grey)  # so that a dark copy has the same corners
    k, looks = cv2.ORB_create(many, 1.2, 8, fastThreshold=8).detectAndCompute(even, None)
    if looks is None:
        return np.zeros((0, 2), "f4"), np.zeros((0, 32), "u1")
    return np.array([p.pt for p in k], "f4"), looks


def note(im, many: int = KEEP) -> bytes:
    """What is kept of a photo."""
    import numpy as np

    places, looks = _corners(_grey(im), many)
    return np.hstack([(places * 100).astype("<u2").view("u1").reshape(-1, 4), looks]).tobytes()


def _arranged(a, b, near: int = 70):
    """(how many corners of a lie on b in the same arrangement, how to lay a on b)"""
    import numpy as np

    cv2 = _cv()
    if len(a[0]) < AGREE or len(b[0]) < AGREE:
        return 0, None
    far, which = cv2.batchDistance(a[1], b[1], cv2.CV_32S, normType=cv2.NORM_HAMMING, K=2)
    good = (far[:, 0] < near) & (far[:, 0] < 0.8 * far[:, 1])  # the nearest one, and no other one nearly as near
    if np.count_nonzero(good) < AGREE:
        return 0, None
    lay, fits = cv2.estimateAffinePartial2D(a[0][good], b[0][which[good, 0]], ransacReprojThreshold=4)
    return (0, None) if lay is None else (int(np.count_nonzero(fits)), lay)


def _often(looks, owner, count: int, cancelled: Callable[[], bool]):
    """The pairs of photos that share the most looks of corners. Each as one number: the first photo * count + the second."""
    import numpy as np

    chance = np.random.RandomState(7)  # the same bits every time
    bits = int(min(26, max(18, np.ceil(np.log2(max(2, len(looks)))) + 4)))
    codes, score = np.zeros(0, "i8"), np.zeros(0, "f4")  # each pair as one number, and how much speaks for it
    for _ in range(TABLES):
        if cancelled():
            break
        key = np.zeros(len(looks), "u4")
        for at, bit in enumerate(chance.choice(256, bits, replace=False)):
            key |= ((looks[:, bit >> 3] >> (bit & 7)) & 1).astype("u4") << at
        order = np.argsort(key, kind="stable")
        key, who = key[order], owner[order]
        size = np.diff(np.append(np.flatnonzero(np.r_[True, key[1:] != key[:-1]]), len(key)))
        size = np.repeat(size, size)
        new, worth = [codes], [score]
        for d in range(1, RARE):
            hit = np.flatnonzero((key[d:] == key[:-d]) & (size[d:] <= RARE)) if len(key) > d else []
            if not len(hit):
                break
            a, b = who[hit], who[hit + d]
            other = a != b
            new.append(np.minimum(a, b)[other].astype("i8") * count + np.maximum(a, b)[other])
            worth.append((1 / size[hit][other]).astype("f4"))
        codes, score = np.concatenate(new), np.concatenate(worth)
        order = np.argsort(codes, kind="stable")
        codes, score = codes[order], score[order]
        if len(codes):
            first = np.flatnonzero(np.r_[True, codes[1:] != codes[:-1]])
            codes, score = codes[first], np.add.reduceat(score, first)
        if len(codes) > ROOM:  # the ones that hardly anything speaks for so far
            stay = np.sort(np.argpartition(-score, ROOM // 2)[: ROOM // 2])
            codes, score = codes[stay], score[stay]
    # The best of each photo, seen from both sides.
    codes, score = codes[score >= LEAST], score[score >= LEAST]
    order = np.argsort(-score, kind="stable")
    codes = codes[order]
    keep = np.zeros(len(codes), bool)
    for side in (codes // count, codes % count):
        by = np.argsort(side, kind="stable")
        begins = (
            np.maximum.accumulate(np.where(np.r_[True, side[by][1:] != side[by][:-1]], np.arange(len(by)), 0))
            if len(by)
            else by
        )
        keep[by[np.arange(len(by)) - begins < TOP]] = True
    return np.sort(codes[keep])


def pairs(
    notes: list[bytes],
    progress: Callable[[int, int], None] = lambda *_: None,
    cancelled: Callable[[], bool] = lambda: False,
) -> list[tuple[int, int, int]]:
    """[(corners in the same arrangement, photo, photo)] of the notes, without opening a photo."""
    import numpy as np

    all_ = [np.frombuffer(n or b"", "u1").reshape(-1, _NOTE) for n in notes]
    owner = np.repeat(np.arange(len(all_), dtype="i4"), [len(x) for x in all_])
    if not len(owner):
        return []
    todo = _often(np.concatenate(all_)[:, 4:], owner, len(all_), cancelled)

    def split(i):
        return all_[i][:, :4].copy().view("<u2").astype("f4") / 100, all_[i][:, 4:]

    out = []
    with ThreadPoolExecutor(6) as pool:
        for at in range(0, len(todo), 2000):
            if cancelled():
                break
            progress(at, len(todo))
            part = [divmod(int(c), len(all_)) for c in todo[at : at + 2000]]
            out += [
                (n, i, j)
                for (i, j), (n, _) in zip(part, pool.map(lambda p: _arranged(split(p[1]), split(p[0])), part))
                if n >= AGREE
            ]
    return out


def seen(im) -> tuple:
    """What lies_in needs of a picture: (its greys, its corners)."""
    grey = _grey(im)
    return grey, _corners(grey, 800)


def _closer(a, b, lay):
    """The same lay, moved by a few pixels at most until the greys fit. None when they say nothing better.
    With few corners it can be a pixel or two off, and on which computer it is differs: enough to make fine lines look different."""
    import numpy as np

    cv2 = _cv()
    until = (cv2.TERM_CRITERIA_COUNT | cv2.TERM_CRITERIA_EPS, 50, 1e-4)
    try:
        _, new = cv2.findTransformECC(a, b, lay.astype("f4"), cv2.MOTION_AFFINE, until, None, 5)
    except cv2.error:  # nothing in the greys to go by
        return None
    h, w = a.shape
    ends = np.array([[0, w, 0, w], [0, 0, h, h], [1, 1, 1, 1]], "f4")
    return new if np.abs(new @ ends - lay @ ends).max() <= 4 else None


def lies_in(part, whole) -> float | None:
    """How much of the whole the part covers, when all of it lies in there and looks the same everywhere. 0: it lies there
    and something in it is different. None: that cannot be told, as they share too little. Both come from seen."""
    import numpy as np

    cv2 = _cv()
    (a, corners), (b, others) = part, whole
    n, lay = _arranged(corners, others)
    h, w = a.shape
    share = abs(np.linalg.det(lay[:, :2])) * h * w / (b.shape[0] * b.shape[1]) if n >= SURE else 0
    if share < PART:
        return None

    def like(lay) -> float | None:
        under = cv2.warpAffine(b, lay, (w, h), flags=cv2.INTER_AREA | cv2.WARP_INVERSE_MAP)
        on = cv2.warpAffine(np.full_like(b, 255), lay, (w, h), flags=cv2.INTER_NEAREST | cv2.WARP_INVERSE_MAP) > 0
        return None if on.mean() < 0.95 else worst(a, under, on)

    how = like(lay)
    if how is None:
        return None
    if how < ALIKE and (new := _closer(a, b, lay)) is not None:
        how = like(new) or 0
    return float(min(1, share)) if how >= ALIKE else 0


def worst(a, b, on) -> float:
    """How alike the least alike square is, from -1 to 1. As one thing that moved is all that tells two shots of a moment apart."""
    import numpy as np

    cv2 = _cv()
    a, b = (cv2.GaussianBlur(x, (0, 0), 2) for x in (a, b))
    # A copy that was made much brighter has white where the other has detail. So each is also given the greys of the other.
    # Something white that moved stays as odd as it was.
    tries = [(x.astype("f4"), y.astype("f4")) for x, y in ((a, b), (a, _greys(b, a, on)), (_greys(a, b, on), b))]
    least = [1.0] * len(
        tries
    )  # one of the ways must do for all squares: else a dark thing before a pale sky is lost in one of them
    for r in np.array_split(np.arange(a.shape[0]), 8):
        for c in np.array_split(np.arange(a.shape[1]), 8):
            box = slice(r[0], r[-1] + 1), slice(c[0], c[-1] + 1)
            if on[box].mean() < 0.98:
                continue
            least = [min(so_far, _like(x[box], y[box])) for so_far, (x, y) in zip(least, tries)]
    return max(least)


def _greys(a, b, on):
    """a, with for each of its greys what b has there, on average over the whole photo. Never a darker one for a brighter one."""
    import numpy as np

    many = np.bincount(a[on], minlength=256)
    known = np.flatnonzero(many)
    if not len(known):
        return a
    mean = np.bincount(a[on], b[on], 256)[known] / many[known]
    return np.interp(np.arange(256), known, np.maximum.accumulate(mean))[a]


def _like(a, b) -> float:
    sa, sb = a.std(), b.std()
    if max(sa, sb) < 5:  # a piece of sky has nothing to compare
        return 1
    return float(((a - a.mean()) * (b - b.mean())).mean() / max(1e-3, sa * sb))
