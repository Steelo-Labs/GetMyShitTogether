"""What goes where, gathered into a few wide lanes for the page to draw.

A lane runs from one folder to another and holds one kind of file. The counts
come from the files as they arrive, so the picture shows what happened and not
what was planned.
"""

from __future__ import annotations

import os
from collections import Counter, defaultdict
from collections.abc import Iterable

from . import paths as P
from .scan import KIND_OF
from .store import Store

REST = "…"
ASIDE = (P.DUPES, P.REVIEW)


def _names(paths: list[str], most: int, deep: int) -> dict[str, str]:
    """{folder: the name of the row it belongs to}. As deep as needed to tell the rows apart."""
    folders = Counter(p.rpartition("/")[0] for p in paths)

    def at(folder: str, depth: int) -> str:
        parts = folder.split("/")
        return parts[0] if parts[0] in ASIDE else "/".join(parts[:depth])
    depth = next((d for d in range(deep, 4) if len({at(f, d) for f in folders}) > 1), deep)
    rows: Counter = Counter()
    for f, n in folders.items():
        rows[at(f, depth)] += n
    kept = {r for r, _ in sorted(rows.items(), key=lambda r: (r[0] not in ASIDE, -r[1]))[:most if len(rows) <= most else most - 1]}
    return {f: a if (a := at(f, depth)) in kept else REST for f in folders}


class Flow:
    def __init__(self, files: Iterable[tuple[str, str, int]], back: bool = False):
        """files: (from, to, size) in the order they will go."""
        files = list(files)
        left = _names([a for a, _, _ in files], 14 if back else 10, 2 if back else 1)
        right = _names([b for _, b, _ in files], 10 if back else 14, 1 if back else 2)
        self.lanes: list[dict] = []
        self.lane_of: dict[str, int] = {}
        seen: dict[tuple, int] = {}
        for src, dst, size in files:
            a, b = left[src.rpartition("/")[0]], right[dst.rpartition("/")[0]]
            kind = KIND_OF.get(os.path.splitext(src)[1].lower(), "other")
            i = seen.setdefault((a, b, kind), len(self.lanes))
            if i == len(self.lanes):
                self.lanes.append({"from": a, "to": b, "kind": kind, "n": 0, "bytes": 0, "files": []})
            lane = self.lanes[i]
            lane["n"] += 1
            lane["bytes"] += size
            if len(lane["files"]) < 6 or size > lane["files"][-1]["size"]:
                lane["files"] = sorted([*lane["files"], {"src": src, "dst": dst, "size": size}], key=lambda f: -f["size"])[:6]
            self.lane_of[src] = i
        self.done = [0] * len(self.lanes)
        self.stayed = [0] * len(self.lanes)

    def went(self, src: str, ok: bool) -> None:
        i = self.lane_of.get(src)
        if i is not None:
            (self.done if ok else self.stayed)[i] += 1


def facts(store: Store) -> dict:
    """What the plan changes, in numbers a person can feel. Read it before the move."""
    after = {r["src"]: r for r in store.rows("SELECT src,dst,job FROM moves")}
    now, then = Counter(), Counter()
    spread: dict[str, tuple[set, set]] = defaultdict(lambda: (set(), set()))
    for r in store.db.execute("SELECT path,kind FROM files"):
        m = after.get(r["path"])
        a, b = (p.split("/")[0] if "/" in p else "" for p in (r["path"], m["dst"] if m else r["path"]))
        now[a] += 1
        then[b] += 1
        if not m or m["job"] != "dupe":
            spread[r["kind"]][0].add(a)
            spread[r["kind"]][1].add(b)
    # Downloads or a Desktop that is clear again says more than an album folder that moved.
    fell = max((f for f in now if f not in ASIDE), key=lambda f: (now[f] - then[f] >= 10 and f.lower() in ("downloads", "desktop"), now[f] - then[f]),
               default=None)
    jobs = Counter(r["job"] for r in after.values())
    return {"dupes": jobs["dupe"], "review": jobs["review"], "filed": jobs["tidy"],
            "dupeBytes": store.rows("SELECT COALESCE(SUM(size),0) FROM moves WHERE job='dupe'")[0][0],
            "emptied": {"folder": fell, "before": now[fell], "after": then[fell]} if fell is not None else None,
            "spread": {k: [len(a), len(b)] for k, (a, b) in spread.items()}}
