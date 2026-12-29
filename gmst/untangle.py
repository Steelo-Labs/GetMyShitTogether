"""Folders that go round in a circle: this one needs that one, which needs this one. Then neither can be read, tested or moved alone.

For each folder it looks at the folders in it, and which of them bring in something from which. In a repository without circles they can stand
in an order where each needs only the ones before it. So it looks for the order that the fewest imports go against, and those are the ones to
end. For that it tries single moves of one file, counts again after each, and keeps only a move that makes it better. It says what the count
was and what it would be, so nobody has to believe it. It reads what was committed, through git, and changes nothing.
"""

from __future__ import annotations

import os
import posixpath
import re
import time
from collections import Counter, defaultdict
from collections.abc import Callable

from . import git, keep, tidy, tools, unused, work
from .scan import Cancelled, Progress

MOVES = 8  # that it proposes. After those, look again
TRIED = 60  # files that it tries to move in each step
SHARED = (
    "shared",
    "common",
    "core",
    "utils",
    "helpers",
    "support",
)  # where people put what several folders need, the best place first
WIDE = 400  # a folder with more folders in it than this is a list of things, and no design


class Map:
    """Which file brings in which, by their paths. Files can move in it."""

    def __init__(self, ties: dict[tuple[str, str], int]):
        self.at: dict[str, str] = {}  # a file that moved: its new place
        self.ties = ties
        self.near: dict[str, set[tuple[str, str]]] = defaultdict(set)
        for a, b in ties:
            self.near[a].add((a, b))
            self.near[b].add((a, b))

    def place(self, path: str) -> str:
        return self.at.get(path, path)

    def levels(self) -> dict[str, dict[tuple[str, str], int]]:
        """For each folder: how many imports go from one folder in it to another one."""
        out: dict[str, dict[tuple[str, str], int]] = defaultdict(Counter)
        for (a, b), n in self.ties.items():
            if found := _split(self.place(a), self.place(b)):
                top, x, y = found
                out[top][x, y] += n
        return out


def _split(a: str, b: str) -> tuple[str, str, str] | None:
    """The folder that both are in, and the folder in it that each one is in. None when one of them lies right in it: a folder and its own parts belong together."""
    x, y = a.split("/")[:-1], b.split("/")[:-1]
    n = 0
    while n < min(len(x), len(y)) and x[n] == y[n]:
        n += 1
    return ("/".join(x[:n]), x[n], y[n]) if n < len(x) and n < len(y) else None


def circles(ties: dict[tuple[str, str], int]) -> list[set[str]]:
    """The groups in which each one can be reached from each other one. Tarjan, without calling itself."""
    out_of: dict[str, list[str]] = defaultdict(list)
    for a, b in ties:
        out_of[a].append(b)
    number: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on: set[str] = set()
    out = []
    for begin in sorted({x for t in ties for x in t}):
        if begin in number:
            continue
        todo = [(begin, iter(sorted(out_of[begin])))]
        number[begin] = low[begin] = len(number)
        stack.append(begin)
        on.add(begin)
        while todo:
            at, rest = todo[-1]
            for x in rest:
                if x not in number:
                    number[x] = low[x] = len(number)
                    stack.append(x)
                    on.add(x)
                    todo.append((x, iter(sorted(out_of[x]))))
                    break
                if x in on:
                    low[at] = min(low[at], number[x])
            else:
                todo.pop()
                if todo:
                    low[todo[-1][0]] = min(low[todo[-1][0]], low[at])
                if low[at] == number[at]:
                    some = set()
                    while not some or x != at:
                        x = stack.pop()
                        on.discard(x)
                        some.add(x)
                    if len(some) > 1:
                        out.append(some)
    return out


def against(ties: dict[tuple[str, str], int], some: set[str]) -> dict[tuple[str, str], int]:
    """The ties that go against the best order it finds for these folders, after Eades, Lin and Smyth: who needs nothing goes first, who is needed by nobody last."""
    out_, in_ = {x: Counter() for x in some}, {x: Counter() for x in some}
    for (a, b), n in ties.items():
        if a in some and b in some:
            out_[a][b] += n
            in_[b][a] += n
    left, first, last = set(some), [], []
    while left:
        if done := sorted(x for x in left if not out_[x]):
            first += done
        elif done := sorted(x for x in left if not in_[x]):
            last += done
        else:
            done = [min(left, key=lambda x: (sum(out_[x].values()) - sum(in_[x].values()), x))]
            first += done
        for x in done:
            left.discard(x)
            for y in out_[x]:
                in_[y].pop(x, None)
            for y in in_[x]:
                out_[y].pop(x, None)
    place = {x: i for i, x in enumerate([*first, *reversed(last)])}
    # Two neighbours change places as long as that helps.
    order, better = sorted(some, key=place.get), True
    while better:
        better = False
        for i in range(len(order) - 1):
            a, b = order[i], order[i + 1]
            if ties.get((a, b), 0) > ties.get((b, a), 0):
                order[i], order[i + 1], better = b, a, True
    place = {x: i for i, x in enumerate(order)}
    return {(a, b): n for (a, b), n in ties.items() if a in some and b in some and place[a] < place[b]}


def _level(ties: dict[tuple[str, str], int]) -> tuple[list[tuple[set[str], dict[tuple[str, str], int]]], int]:
    """The circles among the folders of one folder, each with what goes the wrong way, and how many imports that are."""
    some = [(c, against(ties, c)) for c in circles(ties)]
    return some, sum(sum(back.values()) for _, back in some)


def read(
    repo: str, at: str, progress: Progress, cancelled: Callable[[], bool]
) -> tuple[unused.Repo, dict[tuple[str, str], int]]:
    """The code of this version, and which file brings in which. Tests are left out: they may need everything."""
    known = unused.Repo()
    every = [
        (p, b, os.path.splitext(p)[1].lower())
        for p, b, size in git.files(repo, at)
        if size < work.MOST and not tools._FOREIGN & set(p.lower().split("/")[:-1])
    ]
    want = [
        (p, b, e)
        for p, b, e in every
        if p != keep.FILE
        and (
            e in unused.READS
            and work.role(p) != "test"
            and not work.aside(p)
            or p.rsplit("/", 1)[-1].lower() in ("package.json", "pubspec.yaml", "pyproject.toml")
            or re.search(r"(?:^|/)[jt]sconfig[\w.-]*\.json$", p)
        )
    ]
    for i, ((path, _, ext), raw) in enumerate(zip(want, git.read(repo, [w[1] for w in want]))):
        if i % 200 == 0:
            if cancelled():
                raise Cancelled
            progress(stage="Reading what brings in what", done=i, total=len(want), at=path)
        text = raw.decode("utf-8", "replace").replace("\r\n", "\n")
        if ext not in unused.READS:
            known.other(path, text, ext)
        elif not path.endswith(".d.ts") and not work.SAYS_MADE.search(text[:600]):
            known.put(unused.read(path, text, ext), [])
    known.know()
    ties: dict[tuple[str, str], int] = {}
    for i, f in enumerate(known.files):
        for where in dict.fromkeys(f.takes):
            some = known.place(i, where)
            if len(some) == 1 and some[0] != i:  # one that may be several files is no proof
                ties[f.path, known.files[some[0]].path] = 1
    return known, ties


def _names(known: unused.Repo, a: str, b: str) -> list[str]:
    """What the first file uses of the second."""
    x, y = known.files[known.at[a]], known.files[known.at[b]]
    used = set().union(*(p.names | p.parts for p in (x.top, *x.pieces))) | {was for was, _ in x.swaps.values()}
    return sorted(p.name for p in y.pieces if p.of < 0 and p.name in used)


def look(
    repo: str,
    version: str = "HEAD",
    most: int = MOVES,
    progress: Progress = lambda **_: None,
    cancelled: Callable[[], bool] = lambda: False,
) -> dict:
    at = (git.ask(repo, "rev-parse", "--verify", "-q", git._named(version) + "^{commit}") or "").strip()
    if not at:
        raise ValueError(f"{repo} cannot be read with git at {version}.")
    began = time.time()
    known, ties = read(repo, at, progress, cancelled)
    stays = keep.read(repo, at)
    m = Map(ties)
    there = {f.path.lower() for f in known.files}
    levels = m.levels()
    wide = {top: n for top, t in levels.items() if (n := len({x for k in t for x in k})) > WIDE}
    levels = {top: t for top, t in levels.items() if top not in wide}
    found = []
    counts: dict[str, int] = {}
    for top, t in levels.items():
        some, counts[top] = _level(t)
        for c, back in some:
            found.append(
                {
                    "in": top,
                    "folders": sorted(c),
                    "imports": sum(n for (a, b), n in t.items() if a in c and b in c),
                    "wrong": sum(back.values()),
                    "ends": [
                        _shows(known, m, top, a, b, n)
                        for (a, b), n in sorted(back.items(), key=lambda x: (x[1], x[0]))[:12]
                    ],
                    "more": max(0, len(back) - 12),
                }
            )
    found.sort(key=lambda c: (-c["wrong"], c["in"]))
    before = sum(counts.values())

    # Move one file at a time, and count again.
    moves, now = [], before
    while len(moves) < most and now:
        if cancelled():
            raise Cancelled
        progress(stage="Trying which move helps most", done=len(moves), total=most)
        best = None
        for path, to in _tries(m, levels, counts, known, stays, there):
            new = f"{to}/{posixpath.basename(path)}"
            m.at[path] = new
            changed = _changed(m, levels, wide, path, before=m_before(m, path, ties))
            gain = sum(counts.get(top, 0) - n for top, (_, n) in changed.items())
            rank = (gain, -len(m.near[path]), path)
            if gain > 0 and (best is None or rank > best[0]):
                best = rank, path, to, changed
            del m.at[path]
        if not best:
            break
        (gain, _, _), path, to, changed = best
        its = m.near[path]
        moves.append(
            {
                "path": path,
                "to": to,
                "ends": gain,
                "left": now - gain,
                "used_by": sum(b == path for _, b in its),
                "needs": sum(a == path for a, _ in its),
                "part": _part(known, m, path, to),
            }
        )
        m.at[path] = f"{to}/{posixpath.basename(path)}"
        there.add(m.at[path].lower())
        for top, (t, n) in changed.items():
            levels[top], counts[top] = t, n
        now -= gain
    if moves:  # which of them can “gmst tidy” make, and what does a person have to do by hand?
        progress(stage="Looking which it can make for you")
        got = tidy.plan(
            repo, at, {x["path"]: f"{x['to']}/{posixpath.basename(x['path'])}" for x in moves}, cancelled=cancelled
        )
        why = {
            s["path"]: s["why"]
            + (f" ({s['by']}{':' + str(s['line']) if s['line'] else ''})" if s["by"] and s["by"] != s["path"] else "")
            for s in got["stays"]
        }
        for x in moves:
            x["by_hand"] = why.get(x["path"], "")
    out = {
        "at": time.time(),
        "took": round(time.time() - began, 1),
        "repo": repo,
        "name": os.path.basename(repo.rstrip("/\\")),
        "version": version,
        "commit": at,
        "files": len(known.files),
        "imports": len(ties),
        "circles": found,
        "wrong": before,
        "moves": moves,
        "left": now,
        "skipped": [{"in": top, "folders": n} for top, n in sorted(wide.items())],
    }
    work.save("untangle", out)
    return out


def m_before(m: Map, path: str, ties: dict) -> dict[str, Counter]:
    """What the ties of this file were at each level, before it moved."""
    new = m.at.pop(path)
    out: dict[str, Counter] = defaultdict(Counter)
    for a, b in m.near[path]:
        if s := _split(m.place(a), m.place(b)):
            out[s[0]][s[1], s[2]] += ties[a, b]
    m.at[path] = new
    return out


def _changed(
    m: Map, levels: dict, wide: dict[str, int], path: str, before: dict[str, Counter]
) -> dict[str, tuple[dict, int]]:
    """The levels that are not the same after this move, and what goes the wrong way in each."""
    after: dict[str, Counter] = defaultdict(Counter)
    for a, b in m.near[path]:
        if s := _split(m.place(a), m.place(b)):
            after[s[0]][s[1], s[2]] += m.ties[a, b]
    out = {}
    for top in before.keys() | after.keys():
        if before.get(top) != after.get(top) and top not in wide:
            t = Counter(levels.get(top, {}))
            t.subtract(before.get(top, {}))
            t.update(after.get(top, {}))
            t = {k: n for k, n in t.items() if n > 0}
            out[top] = t, _level(t)[1]
    return out


def _tries(
    m: Map, levels: dict, counts: dict[str, int], known: unused.Repo, stays: list[dict], there: set[str]
) -> list[tuple[str, str]]:
    """Single moves that may end a circle: a file at one end of an import that goes the wrong way, to where most of its ties are, or to what is shared already when several folders need it."""
    back = {(top, *k) for top, n in counts.items() if n for _, some in _level(levels[top])[0] for k in some}
    dirs = {"/".join(p[:i]) for f in known.files for p in [f.path.split("/")] for i in range(1, len(p))}
    some: Counter = Counter()
    for a, b in m.ties:
        if (s := _split(m.place(a), m.place(b))) and (s[0], s[1], s[2]) in back:
            for x, y in ((a, b), (b, a)):
                top, own = s[0], s[1] if x == a else s[2]
                beside, users = Counter(), set()  # its ties to each folder at this level
                for p, q in m.near[x]:
                    other = m.place(q if p == x else p)
                    if (other + "/").startswith(top + "/" if top else ""):
                        child = other[len(top) + 1 if top else 0 :].split("/")[0]
                        beside[child] += 1
                        users |= {child} if q == x else set()
                its = s[2] if x == a else s[1]
                if beside[its] >= max(beside.values()) and beside[its] > beside[own]:
                    some[x, posixpath.dirname(m.place(y))] += 1
                if len(users) > 1 and sum(q == x for _, q in m.near[x]) >= sum(
                    p == x for p, _ in m.near[x]
                ):  # what needs more than it gives is no helper
                    up = top
                    while True:
                        if to := next((d for n in SHARED if (d := posixpath.join(up, n)) in dirs), ""):
                            if not f"{m.place(x)}".startswith(to + "/"):
                                some[x, to] += 1
                            break
                        if not up:
                            break
                        up = posixpath.dirname(up)
    out = []
    for (path, to), _ in sorted(some.items(), key=lambda x: (-x[1], len(m.near[x[0][0]]), x[0])):
        f = known.files[known.at[path]]
        if (
            path in m.at
            or not to
            or unused._FIRST.search(posixpath.basename(path))
            or posixpath.basename(path).startswith("index.")
            or unused._BY_NAME.search(posixpath.basename(path))
            or unused._BY_FOLDER & set(path.lower().split("/")[:-1])
            or unused._BY_FOLDER & set(to.lower().split("/"))
            or f"{to}/{posixpath.basename(path)}".lower() in there
            or f.part_of
            or keep.why(stays, path) is not None
        ):
            continue  # its place or its name means something, or it cannot go there
        out.append((path, to))
        if len(out) >= TRIED:
            break
    return out


def _shows(known: unused.Repo, m: Map, top: str, a: str, b: str, n: int) -> dict:
    """One way that has to end: from which folder to which, and the imports that make it."""
    some = [(x, y) for x, y in sorted(m.ties) if (s := _split(x, y)) and s == (top, a, b)]
    return {
        "from": a,
        "to": b,
        "n": n,
        "imports": [{"path": x, "takes": y, "names": _names(known, x, y)[:8]} for x, y in some[:6]],
    }


def _part(known: unused.Repo, m: Map, path: str, to: str) -> list[str]:
    """When the other folder only uses a small part of a file, that part may be all that has to go."""
    f = known.files[known.at[path]]
    offers = [p.name for p in f.pieces if p.of < 0 and p.offered]
    used = {
        n
        for a, b in m.near[path]
        if b == path and posixpath.dirname(m.place(a)).startswith(to)
        for n in _names(known, a, path)
    }
    return sorted(used) if used and len(offers) >= 3 * len(used) else []
