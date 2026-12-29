"""Duplicates: same size, then the same beginning, then the same content.

Files up to BIG are read in full. A bigger one is read at many points: on a hard disk that is
the difference between hours and minutes. It is still never taken on trust, as the mover
compares every copy byte for byte with the one that is kept, right before it moves.
"""

from __future__ import annotations

import hashlib
import os
import re
import threading
import time
from collections import Counter, defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from . import hold
from . import paths as P
from .scan import Cancelled, Progress
from .store import Store

EDGE = 128 * 1024
BIG = 32 << 20
POINTS = 24  # places looked at in a big file, its beginning and its end among them
SMALL = 1 << 20
READS = 2  # raise it when what is read changes, so that remembered hashes are dropped
_COPY = re.compile(r"(\(\d+\)|\bcopy\b|\bkopie\b)", re.I)


def _cost(size: int, whole: bool) -> int:
    return min(size, EDGE) if not whole else size if size <= BIG else POINTS * EDGE


def _digest(
    path: str,
    size: int,
    whole: bool,
    cancelled: Callable[[], bool],
    read: Callable[[int], None] = lambda n: None,
    ids: dict[str, str] | None = None,
) -> str | None:
    h = hashlib.blake2b(digest_size=32)
    try:
        with open(path, "rb", buffering=0) as f:
            if ids is not None:  # known now, so that finding hard links need not visit every file again
                st = os.fstat(f.fileno())
                ids[path] = f"{st.st_dev}:{st.st_ino}"
            if whole and size > BIG:
                for i in range(POINTS):
                    if cancelled():
                        return None
                    f.seek(i * (size - EDGE) // (POINTS - 1))
                    h.update(f.read(EDGE))
                read(POINTS * EDGE)
                return "~" + h.hexdigest()
            left = size if whole else min(size, EDGE)
            while left > 0 and (chunk := f.read(min(left, 4 << 20))):
                if cancelled():
                    return None
                h.update(chunk)
                left -= len(chunk)
                read(len(chunk))
    except OSError:
        return None  # locked or gone: never called a duplicate
    return h.hexdigest()


def _counts(store: Store) -> Callable:
    """row → can this file be one of a set of copies? If not, it is not read either."""
    alone, stays = P.holds(hold.alone(store)), hold.held(store)

    def test(r) -> bool:
        path = r["path"]
        if alone(path) or P.is_home_copy(path) or stays(path, r["kind"]):
            return False
        # Two programs may each need their own copy of the same data file.
        return P.is_loose(path) or not (r["kind"] == "other" or r["ext"] in P.TECHNICAL)

    return test


def find(store: Store, progress: Progress = lambda **_: None, cancelled: Callable[[], bool] = lambda: False) -> None:
    root, slow = P.native(store.root), P.spins(store.root)
    if store.get("reads") != READS:
        with store.db:
            store.db.execute("UPDATE files SET partial=NULL, full=NULL")
        store.set("reads", READS)
    next_tell = [0.0]
    counts = _counts(store)

    def tell(**now):
        """The copies so far, by the same rules as at the end, so that no number has to be taken back."""
        began = time.monotonic()
        sets, blocks = [g for g in groups(store, counts=counts) if g["extra"]], defaultdict(lambda: [0, 0])
        for g in sets:
            for path in g["extra"]:
                cell = blocks[(*P.three(path), g["kind"])]
                cell[0] += g["size"]
                cell[1] += 1
        progress(
            **({"stage": "Looking for copies"} | now),
            same=sum(len(g["extra"]) for g in sets),
            sameBytes=sum(g["waste"] for g in sets),
            copies=[
                {k: g[k] for k in ("keep", "size", "kind", "waste")} | {"extra": g["extra"][:3], "n": len(g["extra"])}
                for g in sets[:40]
            ],
            hatched=[{"now": k[:3], "kind": k[3], "bytes": b, "n": n} for k, (b, n) in blocks.items()],
        )
        next_tell[0] = time.monotonic() + max(1, 10 * (time.monotonic() - began))

    def fill(column: str, rows: list, label: str) -> None:
        whole = column == "full"
        total, done, latest = sum(_cost(r["size"], whole) for r in rows), 0, ""
        lock = threading.Lock()

        def read(n: int):
            nonlocal done
            with lock:
                done += n
                progress(stage=label, done=min(done, total), total=total, at=latest)

        # Short reads: many at once, so that a hard disk can pick the best order. Long ones: one after the other there.
        with ThreadPoolExecutor(8 if not whole else 1 if slow else 4) as pool:
            step = 40 if whole else 200  # what is found is shown after each of these
            for start in range(0, len(rows), step):
                part = rows[start : start + step]
                base, latest = done, part[0]["path"]
                read(0)
                paths, ids = [os.path.join(root, *r["path"].split("/")) for r in part], {}
                got = list(pool.map(lambda r, path: _digest(path, r["size"], whole, cancelled, read, ids), part, paths))
                if cancelled():
                    raise Cancelled
                with store.db:
                    # A small file was read whole already, so it can be known as a copy right away.
                    store.db.executemany(
                        f"UPDATE files SET {column}=?1, ino=?2{f', full=CASE WHEN size<={EDGE} THEN ?1 END' if not whole else ''} WHERE path=?3",
                        [(h, ids.get(path), r["path"]) for h, r, path in zip(got, part, paths)],
                    )
                done = base + sum(
                    _cost(r["size"], whole) for r in part
                )  # also right when a file was locked or shorter than listed
                if time.monotonic() > next_tell[0]:
                    tell(stage=label, done=done, total=total, at=latest)

    # Files already in _Duplicates are read too: the plan must know what their last twin is.
    rows = [
        r
        for r in store.rows(
            "SELECT path,ext,kind,size,state,begins FROM files WHERE state IN ('ok','sorted') AND size>0 AND size IN "
            "(SELECT size FROM files WHERE state IN ('ok','sorted') AND size>0 GROUP BY size HAVING COUNT(*)>1) "
            "ORDER BY path"
        )
        if r["state"] == "sorted" or counts(r)
    ]
    known = {r["path"]: r for r in store.rows("SELECT path,partial,full FROM files WHERE partial IS NOT NULL")}
    alike = {
        r["path"]: (r["size"], "" if r["size"] >= SMALL else r["kind"] if r["kind"] == "photo" else r["ext"])
        for r in rows
    }
    sets = Counter(alike.values())
    # A set that lies entirely in folders with a name stays anyway. Small ones are not worth hours of reading.
    # Among a million small files many have the same size by chance: those are only compared with their own type.
    could = {alike[r["path"]] for r in rows if r["state"] == "sorted" or P.is_loose(r["path"])}
    rows = [r for r in rows if sets[alike[r["path"]]] > 1 and (r["size"] >= SMALL or alike[r["path"]] in could)]
    rows = by_folder(rows)
    fill("partial", [r for r in rows if r["path"] not in known], "Comparing likely twins")
    with store.db:  # also those from before
        store.db.execute("UPDATE files SET full=partial WHERE size<=? AND partial IS NOT NULL", (EDGE,))
    known = {r["path"]: r for r in store.rows("SELECT path,partial,full FROM files WHERE partial IS NOT NULL")}
    heads = Counter((r["size"], known[r["path"]]["partial"]) for r in rows if r["path"] in known)
    fill(
        "full",
        [
            r
            for r in rows
            if r["path"] in known
            and not known[r["path"]]["full"]
            and heads[(r["size"], known[r["path"]]["partial"])] > 1
        ],
        "Reading twins",
    )
    tell()


def by_folder(rows: list) -> list:
    """Folder by folder, in the order the folders lie on the disk when that is known. File by file is slower on a hard
    disk: opening a file costs more than reading its beginning, and files of one folder are opened together cheaply."""
    first: dict[str, int] = {}
    for r in rows:
        folder = r["path"].rpartition("/")[0]
        first[folder] = min(first.get(folder, r["begins"] or 0), r["begins"] or 0)
    return sorted(rows, key=lambda r: (first[r["path"].rpartition("/")[0]], r["path"]))


def messiness(path: str) -> int:
    """How little a file's place says about it. Lower is a better home."""
    *folders, name = path.split("/")
    score = 2 * bool(_COPY.search(name)) + 2 * P.is_loose(path)
    # “Videos” says more than “Desktop”, though both are loose.
    return score + any(P.is_dump(f) for f in folders) + any(P.MESSY.match(f) or _COPY.search(f) for f in folders)


def groups(
    store: Store, without: Callable[[str], bool] = lambda path: False, counts: Callable | None = None
) -> list[dict]:
    """Duplicate groups, biggest saving first.

    keep: the copy that is kept. extra: copies in loose places, which can go.
    also: copies in folders a person named, which stay, as three client folders may
    each need the same logo. Choosing a copy to keep by hand turns those into extras.
    without: files that will be gone. None of them may be the copy that is kept.
    """
    chosen = {r[0] for r in store.rows("SELECT path FROM keepers")}
    counts = counts or _counts(store)
    by_hash: dict[tuple, list] = defaultdict(list)
    for r in store.rows(
        "SELECT path,ext,size,mtime,kind,full,ino FROM files WHERE state='ok' AND full IN "
        "(SELECT full FROM files WHERE state='ok' AND full IS NOT NULL GROUP BY full HAVING COUNT(*)>1)"
    ):
        if not without(r["path"]) and counts(r):
            by_hash[(r["full"], r["size"])].append(r)
    out = []
    root = P.native(store.root)
    for rows in by_hash.values():
        distinct, ids = [], set()
        for r in sorted(
            rows, key=lambda r: (r["path"] not in chosen, messiness(r["path"]), r["mtime"], len(r["path"]), r["path"])
        ):
            ino = r["ino"]
            if not ino:
                try:
                    st = os.lstat(os.path.join(root, *r["path"].split("/")))
                except OSError:
                    continue
                ino = f"{st.st_dev}:{st.st_ino}"
            if ino in ids:  # a hard link: the same file, not a copy
                continue
            ids.add(ino)
            distinct.append(r)
        if len(distinct) > 1:
            keep, *rest = distinct
            by_hand = keep["path"] in chosen
            extra = [r["path"] for r in rest if by_hand or P.is_loose(r["path"])]
            out.append(
                {
                    "keep": keep["path"],
                    "extra": extra,
                    "size": keep["size"],
                    "kind": keep["kind"],
                    "also": [r["path"] for r in rest if r["path"] not in extra],
                    "waste": keep["size"] * len(extra),
                }
            )
    out.sort(key=lambda g: (-g["waste"], -g["size"] * len(g["also"]), g["keep"]))
    return out


def _keep(db, group: list[str], keep: list[str]) -> None:
    db.executemany("DELETE FROM keepers WHERE path=?", [(p,) for p in group])
    db.execute("INSERT OR REPLACE INTO keepers VALUES(?)", (keep[0],))
    db.executemany("DELETE FROM overrides WHERE path=? AND folder='stay'", [(p,) for p in set(group) - set(keep)])
    db.executemany("INSERT OR REPLACE INTO overrides VALUES(?,'stay')", [(p,) for p in keep[1:]])


def keep(store: Store, group: list[str], keep: list[str]) -> None:
    """The first of keep is the one that is kept. The others of keep stay too, and what is left of the set is set aside."""
    with store.db as db:
        _keep(db, group, keep)
    store.set("by_rule", sorted(set(store.get("by_rule") or []) - set(group)))  # from now on it was chosen by hand


def places(sets: list[dict]) -> list[dict]:
    """The folders with a copy of most sets, for whoever wants to say it once: keep what is in there."""
    count: dict[str, int] = defaultdict(int)
    for g in sets:
        for top in {"/".join(p.split("/")[:-1][:2]) for p in (g["keep"], *g["extra"], *g["also"])} - {""}:
            count[top] += 1
    return [{"folder": f, "n": n} for f, n in sorted(count.items(), key=lambda x: (-x[1], x[0]))[:20] if n > 1]


def keep_in(store: Store, folder: str) -> dict:
    """Keep the copy in this folder, in every set that has one there. A copy that the person chose by hand, or that is in a
    folder with a name, is not let go because of this: it stays as well."""
    rule = set(store.get("by_rule") or [])  # chosen by an earlier rule, not by hand
    was = {
        "keepers": [r[0] for r in store.rows("SELECT path FROM keepers")],
        "stay": [r[0] for r in store.rows("SELECT path FROM overrides WHERE folder='stay'")],
        "rule": sorted(rule),
        "sets": 0,
    }
    hold = set(was["stay"]) | set(was["keepers"]) - rule
    sets = groups(store)
    with store.db as db:
        for g in sets:
            every = [g["keep"], *g["extra"], *g["also"]]
            if here := [p for p in every if p.startswith(folder + "/")]:
                first = next((p for p in here if p in hold), here[0])
                _keep(
                    db,
                    every,
                    [first, *(p for p in every if p != first and (p in g["also"] or p in hold or not P.is_loose(p)))],
                )
                rule = rule - set(every) | ({first} - hold)
                was["sets"] += 1
    store.set("by_rule", sorted(rule))
    return was


def restore(store: Store, was: dict) -> None:
    now = {r[0] for r in store.rows("SELECT path FROM overrides WHERE folder='stay'")}
    old = {str(p) for p in was.get("stay", [])}
    with store.db as db:
        db.execute("DELETE FROM keepers")
        db.executemany("INSERT OR REPLACE INTO keepers VALUES(?)", [(str(p),) for p in was.get("keepers", [])])
        db.executemany("DELETE FROM overrides WHERE path=? AND folder='stay'", [(p,) for p in now - old])
        db.executemany("INSERT OR REPLACE INTO overrides VALUES(?,'stay')", [(p,) for p in old - now])
    store.set("by_rule", [str(p) for p in was.get("rule", [])])
