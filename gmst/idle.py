"""What nobody came past, told in a way that somebody can act on: one row for each thing that can go, with what goes along with it.

walk.py finds what is reached. Here is the rest: what of it is a question at all, what hangs together, and what a search would show.
"""

from __future__ import annotations

import re
from collections import defaultdict
from typing import TYPE_CHECKING

from . import shape
from .walk import Place

if TYPE_CHECKING:
    from .unused import File, Piece, Repo


_TO_COPY = re.compile(
    r"[._-](?:example|sample|dist)\.\w+$", re.I
)  # settings.example.py: a person copies it, and that one is read


def _language(ext: str) -> str:
    return "js" if ext in shape.JS else ext


def _turned(some: dict[Place, set[Place]]) -> dict[Place, set[Place]]:
    """{a: {b}} as {b: {a}}"""
    out: dict[Place, set[Place]] = defaultdict(set)
    for x, them in some.items():
        for y in them:
            out[y].add(x)
    return out


class Idle:
    def __init__(self, repo: Repo, first: set[Place], both: set[Place], abroad: dict[str, set[str]]) -> None:
        """first: what the program comes past. both: what it or its tests come past. abroad: names in other repositories, by language."""
        self.repo, self.files, self.first, self.both = repo, repo.files, first, both
        self.dead: dict[Place, str] = {
            (i, k): "tests" if (i, k) in both else "nobody"
            for i, f in enumerate(self.files)
            if self._is_asked_about(f)
            for k, p in enumerate(f.pieces)
            if not (p.of < 0 and p.name in abroad.get(_language(f.ext), ())) and self._is_dead(i, k)
        }
        self.users = self._users()
        # What another file loads later on would fail without it.
        self.loaded = {j for i, k in both if k < 0 for where in self.files[i].later for j in repo.place(i, where)}
        self.of: dict[int, list[int]] = defaultdict(list)
        for i, k in self.dead:
            self.of[i].append(k)
        self.whole = {i for i in self.of if self._can_go_whole(i)}
        self._leave_helpers()

    # ---- what is a question at all ----

    def _is_asked_about(self, f: File) -> bool:
        if f.role != "product" and not (f.role == "tool" and f.exact and f.main and not self.repo._loaded(f)):
            return False
        if _TO_COPY.search(f.path):
            return False
        # What measures finds its parts by their names.
        return not (f.made or f.alone or {"benchmark", "benchmarks"} & set(f.path.lower().split("/")[:-1]))

    def _is_dead(self, i: int, k: int) -> bool:
        p = self.files[i].pieces[k]
        if (i, k) in self.first or p.marked:
            return False
        if p.kind == "extension" and not any(q.of == k for q in self.files[i].pieces):
            return False
        return p.of < 0 or (i, p.of) in self.first

    def _users(self) -> dict[Place, set[Place]]:
        """What only unused things use goes with them, and is told there."""
        users: dict[Place, set[Place]] = defaultdict(set)
        for i, k in self.dead:
            f = self.files[i]
            mine = (f.pieces[k], *(q for q in f.pieces if q.of == k))
            for name in set().union(*(q.names | q.parts for q in mine)):
                there = self.repo.top_of.get(f.swaps.get(name, (name,))[0], ())
                for x in (*there, *self.repo.method.get(name, ())):
                    if self._goes_with(x, (i, k)):
                        users[x].add((i, k))
        return users

    def _goes_with(self, x: Place, user: Place) -> bool:
        if x == user or x not in self.dead:
            return False
        if (self.dead[x], self.dead[user]) == ("tests", "nobody"):
            return False  # what a test uses too stays when the other one goes, or the test fails
        return x[0] in self.repo.sees[user[0]] or self.files[x[0]].pieces[x[1]].kind == "method"

    def _can_go_whole(self, i: int) -> bool:
        f = self.files[i]
        if f.side and ((i, -1) in self.both or f.ext == ".py") or i in self.loaded:
            return False
        if f.exact and f.main:  # somebody can start it, whatever is in it
            return False
        return all((i, k) in self.dead or p.of >= 0 for k, p in enumerate(f.pieces))

    def _leave_helpers(self) -> None:
        """What was made for the tests, and says so, is no question. Nor is a private thing that only it uses, and no test by itself."""
        tests = [f for f in self.files if f.role == "test"]
        named = set().union(*(p.names | p.parts | p.says for f in tests for p in (f.top, *f.pieces)))
        uses = _turned(self.users)

        def only_theirs(x: Place, p: Piece) -> bool:
            private = p.name.startswith("_") or p.of < 0 and not p.offered
            return private and p.name not in named and self.users[x] <= left

        asked = {x for x, by in self.dead.items() if by == "tests" and x[0] not in self.whole}
        left = {x for x in asked if self.files[x[0]].pieces[x[1]].helps}
        todo = list(left)
        while todo:
            for x in uses[todo.pop()] - left:
                if x in asked and only_theirs(x, self.files[x[0]].pieces[x[1]]):
                    left.add(x)
                    todo.append(x)
        self.dead = {x: by for x, by in self.dead.items() if x not in left}
        self.of = {i: [k for k in some if (i, k) not in left] for i, some in self.of.items()}
        self.users = defaultdict(set, {x: some - left for x, some in self.users.items() if x not in left})

    # ---- one row for each file that can go as a whole, and for each thing in the others ----

    def told(self) -> list[dict]:
        row = {x: (x[0], -1) if x[0] in self.whole else x for x in self.dead}
        rows = list(dict.fromkeys(row.values()))
        top = self._tops(row, rows)
        out = {x: self._row(x) for x in rows}
        brought = self._brought()
        for x in rows:
            if x[1] >= 0 and self.files[x[0]].pieces[x[1]].of < 0:
                out[x]["but"] = self._but(x, brought)
        for x in rows:
            if top[x] != x:
                out[top[x]]["with"].append([out[x][k] for k in ("path", "line", "name", "lines")])
        alone = self._empty_files({i: top[i, -1] for i in self.whole if (i, -1) in top}, out)
        return [
            x | {"all": x["lines"] + sum(w[3] for w in x["with"])}
            for x in [*(out[x] for x in rows if top[x] == x), *alone]
        ]

    def _tops(self, row: dict[Place, Place], rows: list[Place]) -> dict[Place, Place]:
        """{row: the row that it is told with}"""
        under: dict[Place, set[Place]] = defaultdict(set)
        for x, some in self.users.items():
            under[row[x]] |= {row[y] for y in some} - {row[x]}
        uses, top = _turned(under), {}
        # Those that nobody uses first. Then what is left goes round in a circle.
        for x in sorted(rows, key=lambda x: (len(under[x]), x)):
            if x in top:
                continue
            top[x], todo = x, [x]
            while todo:
                for z in uses[todo.pop()]:
                    if z not in top:
                        top[z] = x
                        todo.append(z)
        return top

    def _row(self, x: Place) -> dict:
        i, k = x
        f = self.files[i]
        if k < 0:
            by = "tests" if any(self.dead[i, k] == "tests" for k in self.of[i]) else "nobody"
            return _whole_file(f, by)
        p = f.pieces[k]
        return {
            "path": f.path,
            "line": p.line,
            "name": p.name if p.of < 0 else f"{f.pieces[p.of].name}.{p.name}",
            "kind": p.kind,
            "by": self.dead[x],
            "lines": p.end - p.line + 1,
            "with": [],
        }

    def _brought(self) -> dict[str, str]:
        """{name: the first Python file that brings it in}"""
        out: dict[str, str] = {}
        for f in self.files:
            if f.ext == ".py" and not f.path.endswith("__init__.py") and f.role != "test":
                for name in (name for _, names in f.gives for name in names or ()):
                    out.setdefault(name, f.path)
        return out

    def _but(self, x: Place, brought: dict[str, str]) -> list[str]:
        """What a search for the name would show, so that nobody takes it for a use."""
        repo, name, out = self.repo, self.files[x[0]].pieces[x[1]].name, []
        by = brought.get(name)
        if by and by != self.files[x[0]].path and x[0] in repo.sees[repo.at[by]]:
            out.append(f"{by} brings it in, and does not use it")
        for i, _ in repo.top_of.get(name, ()):
            if i != x[0] and self.files[i].role != "test":
                return [*out, f"{self.files[i].path} has its own {name}"]
        return out

    # ---- files with nothing in them ----

    def _is_empty(self, i: int, f: File) -> bool:
        if f.ext not in shape.JS or f.pieces or f.role != "product" or f.made or f.side:
            return False
        if i in self.loaded or (i, -1) in self.both:
            return False
        return any(where or names for where, names in f.gives) or not f.long and not self.repo._is_said(f)

    def _empty_files(self, goes: dict[int, Place], out: dict[Place, dict]) -> list[dict]:
        """An index.ts that only hands things on goes with the file that asked it. goes: {file: the row that it is told with}. The others are rows of their own."""
        empty = {i for i, f in enumerate(self.files) if self._is_empty(i, f)}
        if not empty:
            return []
        by_whom: dict[int, set[int]] = defaultdict(set)
        for j, f in enumerate(self.files):
            for i in {i for where in (*f.takes, *f.later) for i in self.repo.place(j, where)} - {j}:
                by_whom[i].add(j)
        for _ in range(9):
            for i in sorted(empty - goes.keys()):
                if (by := by_whom.get(i)) and by <= goes.keys():
                    goes[i] = goes[min(by)]
                    out[goes[i]]["with"].append([self.files[i].path, 0, "", self.files[i].long])
        return [_whole_file(self.files[i], "nobody") for i in sorted(empty - goes.keys()) if not by_whom.get(i)]


def _whole_file(f: File, by: str) -> dict:
    return {"path": f.path, "line": 0, "name": "", "kind": "file", "by": by, "lines": f.long, "with": []}
