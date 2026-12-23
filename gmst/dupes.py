"""Exact duplicates: same size, then same ends, then the same 256-bit hash."""

from __future__ import annotations

import hashlib
import os
import re
import threading
import time
from collections import defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from . import hold
from . import paths as P
from .scan import Cancelled, Progress
from .store import Store

EDGE = 64 * 1024
_COPY = re.compile(r"(\(\d+\)|\bcopy\b|\bkopie\b)", re.I)


def _digest(path: str, size: int, whole: bool, cancelled: Callable[[], bool],
            read: Callable[[int], None] = lambda n: None) -> str | None:
    h = hashlib.blake2b(digest_size=32)
    try:
        with open(path, "rb") as f:
            if whole or size <= 2 * EDGE:
                while chunk := f.read(4 << 20):
                    if cancelled():
                        return None
                    h.update(chunk)
                    read(len(chunk))
            else:
                h.update(f.read(EDGE))
                f.seek(size - EDGE)
                h.update(f.read(EDGE))
                read(2 * EDGE)
    except OSError:
        return None  # locked or gone: never called a duplicate
    return h.hexdigest()


def find(store: Store, progress: Progress = lambda **_: None,
         cancelled: Callable[[], bool] = lambda: False, workers: int = 4) -> None:
    root = P.native(store.root)
    told = [0.0]

    def tell(**now):
        """How many files are proven to be the same as another one so far."""
        n, size = store.rows("SELECT COALESCE(SUM(c-1),0), COALESCE(SUM((c-1)*size),0) FROM (SELECT COUNT(*) c, size FROM files "
                             "WHERE state='ok' AND full IS NOT NULL GROUP BY full, size HAVING c>1)")[0]
        progress(**({"stage": "Looking for copies"} | now), same=n, sameBytes=size)
        told[0] = time.monotonic()

    def fill(column: str, rows: list, label: str) -> None:
        def cost(r) -> int:
            return min(r["size"], 2 * EDGE) if column == "partial" else r["size"]

        total, done, latest = sum(map(cost, rows)), 0, ""
        lock = threading.Lock()

        def read(n: int):
            nonlocal done
            with lock:
                done += n
                progress(stage=label, done=min(done, total), total=total, at=latest)

        with ThreadPoolExecutor(workers) as pool:
            for start in range(0, len(rows), 100):
                part = rows[start:start + 100]
                base, latest = done, part[0]["path"]
                read(0)
                got = list(pool.map(lambda r: _digest(os.path.join(root, *r["path"].split("/")), r["size"],
                                                      column == "full", cancelled, read), part))
                if cancelled():
                    raise Cancelled
                with store.db:
                    store.db.executemany(f"UPDATE files SET {column}=? WHERE path=?",
                                         [(h, r["path"]) for h, r in zip(got, part)])
                done = base + sum(map(cost, part))  # also right when a file was locked or shorter than listed
                if time.monotonic() - told[0] > 1:
                    tell(stage=label, done=done, total=total, at=latest)

    # Files already in _Duplicates are read too: the plan must know what their last twin is.
    fill("partial", store.rows(
        "SELECT path,size FROM files WHERE state IN ('ok','sorted') AND size>0 AND partial IS NULL AND size IN "
        "(SELECT size FROM files WHERE state IN ('ok','sorted') AND size>0 GROUP BY size HAVING COUNT(*)>1)"),
        "Comparing likely twins")
    with store.db:  # a small file was read whole already
        store.db.execute("UPDATE files SET full=partial WHERE size<=? AND partial IS NOT NULL", (2 * EDGE,))
    fill("full", store.rows(
        "SELECT f.path,f.size FROM files f JOIN (SELECT size s,partial p FROM files WHERE state IN ('ok','sorted') "
        "AND partial IS NOT NULL GROUP BY size,partial HAVING COUNT(*)>1) g ON f.size=g.s AND f.partial=g.p "
        "WHERE f.state IN ('ok','sorted') AND f.full IS NULL"), "Reading twins in full")
    tell()


def messiness(path: str) -> int:
    """How little a file's place says about it. Lower is a better home."""
    *folders, name = path.split("/")
    score = 2 * bool(_COPY.search(name)) + 2 * P.is_loose(path)
    return score + any(P.MESSY.match(f) or _COPY.search(f) for f in folders)


def groups(store: Store) -> list[dict]:
    """Duplicate groups, biggest saving first.

    keep: the copy that is kept. extra: copies in loose places, which can go.
    also: copies in folders a person named, which stay, as three client folders may
    each need the same logo. Choosing a copy to keep by hand turns those into extras.
    """
    chosen = {r[0] for r in store.rows("SELECT path FROM keepers")}
    alone, stays = P.holds(hold.alone(store)), hold.held(store)
    by_hash: dict[tuple, list] = defaultdict(list)
    for r in store.rows(
            "SELECT path,ext,size,mtime,kind,full FROM files WHERE state='ok' AND full IN "
            "(SELECT full FROM files WHERE state='ok' AND full IS NOT NULL GROUP BY full HAVING COUNT(*)>1)"):
        if alone(r["path"]) or P.is_home_copy(r["path"]) or stays(r["path"], r["kind"]):
            continue
        # Two programs may each need their own copy of the same data file.
        if P.is_loose(r["path"]) or not (r["kind"] == "other" or r["ext"] in P.TECHNICAL):
            by_hash[(r["full"], r["size"])].append(r)
    out = []
    root = P.native(store.root)
    for rows in by_hash.values():
        distinct, ids = [], set()
        for r in sorted(rows, key=lambda r: (r["path"] not in chosen, messiness(r["path"]), r["mtime"],
                                             len(r["path"]), r["path"])):
            try:
                st = os.lstat(os.path.join(root, *r["path"].split("/")))
            except OSError:
                continue
            if (st.st_dev, st.st_ino) in ids:  # a hard link: the same file, not a copy
                continue
            ids.add((st.st_dev, st.st_ino))
            distinct.append(r)
        if len(distinct) > 1:
            keep, *rest = distinct
            by_hand = keep["path"] in chosen
            extra = [r["path"] for r in rest if by_hand or P.is_loose(r["path"])]
            out.append({"keep": keep["path"], "extra": extra, "size": keep["size"], "kind": keep["kind"],
                        "also": [r["path"] for r in rest if r["path"] not in extra],
                        "waste": keep["size"] * len(extra)})
    out.sort(key=lambda g: (-g["waste"], g["keep"]))
    return out
