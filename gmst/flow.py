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
from .plan import destinations
from .scan import KIND_OF
from .store import Store

REST = "…"
ASIDE = P.ASIDE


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
    kept = {
        r
        for r, _ in sorted(rows.items(), key=lambda r: (r[0] not in ASIDE, -r[1]))[
            : most if len(rows) <= most else most - 1
        ]
    }
    return {f: a if (a := at(f, depth)) in kept else REST for f in folders}


class Flow:
    def __init__(self, files: Iterable[tuple], back: bool = False):
        """files: (from, to, size, how many files it stands for) in the order they will go."""
        files = list(files)
        left = _names([f[0] for f in files], 14 if back else 10, 2 if back else 1)
        right = _names([f[1] for f in files], 10 if back else 14, 1 if back else 2)
        self.lanes: list[dict] = []
        self.lane_of: dict[str, tuple[int, int]] = {}
        seen: dict[tuple, int] = {}
        for src, dst, size, n in files:
            a, b = left[src.rpartition("/")[0]], right[dst.rpartition("/")[0]]
            kind = KIND_OF.get(os.path.splitext(src)[1].lower(), "other")
            i = seen.setdefault((a, b, kind), len(self.lanes))
            if i == len(self.lanes):
                self.lanes.append({"from": a, "to": b, "kind": kind, "n": 0, "bytes": 0, "files": []})
            lane = self.lanes[i]
            lane["n"] += n
            lane["bytes"] += size
            if len(lane["files"]) < 6 or size > lane["files"][-1]["size"]:
                lane["files"] = sorted(
                    [*lane["files"], {"src": src, "dst": dst, "size": size}], key=lambda f: -f["size"]
                )[:6]
            self.lane_of[src] = i, n
        self.done = [0] * len(self.lanes)
        self.stayed = [0] * len(self.lanes)

    def went(self, src: str, ok: bool) -> None:
        if src in self.lane_of:
            i, n = self.lane_of[src]
            (self.done if ok else self.stayed)[i] += n


def facts(store: Store, parts: tuple[str, ...]) -> dict:
    """What the plan changes, in numbers a person can feel. Read it before the move."""
    after = {src: to for src, to in destinations(store).items() if to[1] in parts}
    now, then = Counter(), Counter()
    spread: dict[str, tuple[set, set]] = defaultdict(lambda: (set(), set()))
    for r in store.db.execute("SELECT path,kind FROM files"):
        m = after.get(r["path"])
        a, b = (p.split("/")[0] if "/" in p else "" for p in (r["path"], m[0] if m else r["path"]))
        now[a] += 1
        then[b] += 1
        if not m or m[1] not in ("dupe", "clear"):
            spread[r["kind"]][0].add(a)
            spread[r["kind"]][1].add(b)
    # Downloads or a Desktop that is clear again says more than an album folder that moved.
    fell = max(
        (f for f in now if f not in ASIDE),
        key=lambda f: (now[f] - then[f] >= 10 and f.lower() in ("downloads", "desktop"), now[f] - then[f]),
        default=None,
    )
    jobs = {
        r["job"]: r
        for r in store.rows("SELECT job, SUM(n) n, SUM(size) bytes FROM moves GROUP BY job")
        if r["job"] in parts
    }
    n = {j: jobs[j]["n"] if j in jobs else 0 for j in ("dupe", "review", "tidy", "clear")}
    size = {j: jobs[j]["bytes"] if j in jobs else 0 for j in ("dupe", "clear")}
    return {
        "dupes": n["dupe"],
        "review": n["review"],
        "filed": n["tidy"],
        "clear": n["clear"],
        "dupeBytes": size["dupe"],
        "clearBytes": size["clear"],
        "emptied": {"folder": fell, "before": now[fell], "after": then[fell]} if fell is not None else None,
        "spread": {k: [len(a), len(b)] for k, (a, b) in spread.items()},
    }
