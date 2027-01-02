"""What once_js.py does inside of one file, over several: lines that stand in more than one file of JavaScript or TypeScript.

Here each file gets its own function for them, with the same words in each. Then fix.py makes one of those, in a file that all of them bring in, as it
does for every function that was written again. It knows what a function needs, and where it can go. What it does not take is put back as it was.

  a run of statements       becomes a function, as in once_js.py, and every word has to be the same
  a function in a function  that takes nothing from the one around it goes to the top of its file, where it can be shared
"""

from __future__ import annotations

import copy
import re
import zlib
from collections import defaultdict
from collections.abc import Callable

from . import once_js

LEAST = 6  # lines that it has to save, with the new function and a line in each file that brings it in
SAME = 5  # so many lines in a row have to be there in another file, else nobody takes the file apart
ROUNDS = 6  # each file gets one new function in each
MANY = 400_000


class _Run(once_js._Plan):
    """Some statements that are the same in several files."""

    def __init__(self, some: list[once_js._Part], taken: set[str]):
        super().__init__(some, taken)
        files = len({id(p.f) for p in some})
        self.saves = sum(p.lines - 1 for p in some) - self.text.count("\n") - 2 - files if self.name else 0

    def into(self, f: once_js._File) -> tuple[str, list[int]]:
        """The text of this file with the function at its top, and for each line the one that it came from."""
        its = copy.copy(self)
        mine = sorted((n for n, p in enumerate(self.parts) if p.f is f), key=lambda n: self.parts[n].a)
        its.f, its.parts, its.used = f, [self.parts[n] for n in mine], [self.used[n] for n in mine]
        return its.put([*range(1, len(f.lines) + 1)])


class _Inner(once_js._Plan):
    """A function that stands in another one, in several files, and needs nothing of what is around it."""

    def __init__(self, some: list[once_js._Part], text: str):
        self.parts, self.f, self.text, self.name = some, some[0].f, text, _named(some[0])
        size = text.count("\n") + 1
        self.saves = size * (len(some) - 1) - 1 - len({id(p.f) for p in some})

    def into(self, f: once_js._File) -> tuple[str, list[int]]:
        rows, was = [*f.lines], [*range(1, len(f.lines) + 1)]
        mine = [p for p in self.parts if p.f is f]
        for p in reversed(mine):
            a, b = p.first - 1, p.last
            if (
                b < len(rows)
                and not rows[b].strip()
                and (not rows[a - 1].strip() or rows[a - 1].rstrip().endswith("{"))
            ):
                b += 1
            del rows[a:b], was[a:b]
        its = copy.copy(self)
        its.f, its.parts = f, mine
        at = its.above()
        new = [*self.text.split("\n"), ""]
        rows[at:at] = new
        was[at:at] = [mine[0].first] * len(new)
        return "\n".join(rows), was


def _named(p: once_js._Part) -> str:
    words = p.f.words[p.a : p.a + 4]
    return next((words[n + 1 + (words[n + 1] == "*")] for n, x in enumerate(words[:2]) if x == "function"), "")


def _flat(p: once_js._Part) -> str:
    """Its lines as they would stand at the top of a file."""
    rows = p.f.lines[p.first - 1 : p.last]
    inset = re.match(r"\s*", rows[0])[0]
    if any(x.strip() and not x.startswith(inset) for x in rows):
        return ""
    return "\n".join(x.removeprefix(inset) if x.strip() else "" for x in rows)


_AT_ONCE = {"map", "filter", "forEach", "some", "every", "find", "findIndex", "flatMap", "reduce", "sort"}


def _is_only_called(f: once_js._File, name: str) -> bool:
    """Is it called wherever it is named? Two functions that say the same are still two: off("press", go) takes away the one of somebody else, when both files have one and the same."""
    return all(
        f.names.word(i + 1) == "("
        and f.names.word(i - 1) != "new"
        or f.words[i - 1] == "("
        and f.words[i - 2] in _AT_ONCE
        and f.words[i - 3] == "."
        for i, x in enumerate(f.words)
        if x == name and _speaks(f, i) and i not in f.names.bound
    )


def _can_go_up(p: once_js._Part) -> bool:
    """Is this function inside of another one the same thing at the top of its file?"""
    f, n, name = p.f, p.f.names, _named(p)
    if not name or name in f.changed or not f.whole(p.a, p.b) or not f.clear(p.a):
        return False
    for i in range(p.a, p.b + 1):
        x, last, after = f.words[i], n.word(i - 1), n.word(i + 1)
        if f.odd(i):
            return False
        if x == '"':
            if "\n" in f.w.says[i] or f.text[f.w.at[i]] == "/" and last in ("+", "}", ")"):
                return False
        elif last == "." and n.word(i - 2) != "." or i in n.keys:
            if x in once_js._PLACE or once_js._HOOK.fullmatch(x) and after in ("(", "<"):
                return False
        elif x in once_js._NEVER - {
            "return",
            "break",
            "continue",
            "yield",
            "var",
        } or x in once_js._TESTS | once_js._PLACE | {"@", "#"}:
            return False
        elif once_js._HOOK.fullmatch(x) and after in ("(", "<") or x == "<" and not (i and n.is_name(i - 1)):
            return False
    notes = [x for k in range(p.first, p.last + 1) for x in f.notes.get(k, ())]
    above = f.alone.get(p.first - 1, (0, ""))[1]
    if above or any(once_js._TOOLS.search(x) for x in notes):
        return False  # what is said above it would stay behind
    p.made = [name]
    if p.needs() != [] or not _is_only_called(f, name):
        return False
    # Only the function around it may know the name, and no other thing may be called so
    return all(p.block[0] <= i <= p.block[1] for i, x in enumerate(f.words) if x == name and _speaks(f, i)) or _twice(
        f, p, name
    )


def _speaks(f: once_js._File, i: int) -> bool:
    n = f.names
    return i not in n.keys and not (n.word(i - 1) == "." and n.word(i - 2) != ".")


def _twice(f: once_js._File, p: once_js._Part, name: str) -> bool:
    """The same one in two functions of one file, and nothing else of that name."""
    made = 0
    for i, x in enumerate(f.words):
        if x == name and i in f.names.bound:
            a = i - 1 - (f.words[i - 1] == "*")
            if f.words[a] != "function":
                return False
            a -= f.words[a - 1] == "async"
            o = f.names.inside[a]
            b = (
                next((z for y, z in f.statements(o, f.names.mate[o]) if y == a), -1)
                if o >= 0 and f.words[o] == "{"
                else -1
            )
            if b < 0 or f.said[a : b + 1] != f.said[p.a : p.b + 1]:
                return False
            made += 1
    return made > 1 and name not in f.names.outside()


def _alike(texts: dict[str, str]) -> set[str]:
    """The files that share some lines in a row with another one. To look at the lines is quick, to take a file apart is not."""
    who: dict[int, set[str]] = defaultdict(set)
    for path, text in texts.items():
        rows = [
            zlib.crc32(x.strip().encode("utf-8", "replace"))
            for x in text.split("\n")
            if len(x.strip()) > 2 and not x.startswith("import ")
        ]
        for n in range(len(rows) - SAME + 1):
            who[hash(tuple(rows[n : n + SAME]))].add(path)
    return {p for some in who.values() if len(some) > 1 for p in some}


def merge(
    texts: dict[str, tuple[str, str]],
    stays: Callable[[str, str], bool] = lambda path, name: False,
    out: frozenset[tuple[int, ...]] | set[tuple[int, ...]] = frozenset(),
    taken: set[str] | frozenset[str] = frozenset(),
    known: dict[tuple[str, str], once_js._File] | None = None,
) -> tuple[dict[str, str], list[dict]]:
    """Files of one kind and one package: {path: (text, ext)}. The ones that changed, and [{"name", "key", "at": [[path, line]], "saves"}]. out: keys
    of what fix.py would not take. taken: names that are there already. known: for who asks more than once, the files that were taken apart
    already."""
    known = {} if known is None else known
    now = {p: x for p, (x, _) in texts.items() if "\r" not in x}
    was = {p: [*range(1, x.count("\n") + 2)] for p, x in now.items()}
    files: dict[str, once_js._File] = {}
    done: list[dict] = []
    fresh, made = _alike(now), set(taken)
    for _ in range(ROUNDS):
        for p in sorted(fresh):
            key = now[p], texts[p][1]
            files[p] = known[key] = known.get(key) or once_js._File(*key)
        found = _found({p: f for p, f in files.items() if f.sure}, stays, out, made)
        fresh = set()
        for plan, key in found:
            paths = {p for p, f in files.items() if any(x.f is f for x in plan.parts)}
            if paths & fresh or plan.name in made:
                continue
            at = [[p, was[p][x.first - 1]] for p in sorted(paths) for x in plan.parts if x.f is files[p]]
            for p in paths:
                now[p], came = plan.into(files[p])
                was[p] = [was[p][n - 1] for n in came]
            fresh |= paths
            made.add(plan.name)
            done.append({"name": plan.name, "key": key, "at": at, "saves": plan.saves})
        if not fresh:
            break
    return {p: t for p, t in now.items() if t != texts[p][0]}, done


def _found(files: dict[str, once_js._File], stays, out, made: set[str]) -> list[tuple[_Run | _Inner, tuple[int, ...]]]:
    """What can be one over several files, the one that saves most first."""
    who: dict[int, set[str]] = defaultdict(set)
    blocks = []
    for path, f in files.items():
        for block in f.blocks():
            some = f.statements(*block)
            says = [hash(tuple(f.said[a : b + 1])) for a, b in some]  # the same words, whatever a comment says
            for x in says:
                who[x].add(path)
            blocks.append((path, f, block, some, says))
    groups: dict[tuple[int, ...], list[tuple]] = defaultdict(list)
    n = 0
    for path, f, block, some, says in blocks:
        for a in range(len(some)):
            for b in range(a, min(len(some), a + once_js.LONGEST)):
                if len(who[says[b]]) < 2 or n > MANY:
                    break
                n += 1
                groups[tuple(says[a : b + 1])].append((path, f, some[a][0], some[b][1], block, some[a : b + 1]))
    plans = []
    for key, rows in groups.items():
        _, f, a, b, *_ = rows[0]
        size = f.last_line(b) - f.w.line(a) + 1
        if len({x[0] for x in rows}) < 2 or key in out or size * (len(rows) - 1) < LEAST:
            continue
        inner = len(key) == 1 and "function" in f.words[a : a + 2] and f.words[a] in ("async", "function")
        parts: list[once_js._Part] = []
        for path, f, a, b, block, some in rows:
            if parts and parts[-1].f is f and parts[-1].b >= a:
                continue
            top = once_js._over(f, a)
            if top in made or stays(path, top) or made & {*f.words[a:b]}:
                continue  # one that calls one that calls one
            if (a, b, inner) not in f.parts:
                p = once_js._Part(f, a, b, block, some)
                own = f.own - {_named(p)} if inner else f.own  # fix.py would leave it
                f.parts[a, b, inner] = (
                    p
                    if _flat(p) and not own & f.roots(a, b + 1) and (_can_go_up(p) if inner else p.can_move())
                    else None
                )
            if p := f.parts[a, b, inner]:
                parts.append(p)
        if len({id(p.f) for p in parts}) < 2:
            continue
        best = max(parts, key=lambda p: len("".join(p.said())))  # the one that is explained best
        if inner:
            plan = _Inner(parts, _flat(best))
        else:
            plan = _Run([best, *(p for p in parts if p is not best)], {x for p in parts for x in p.f.words} | made)
        if plan.name and plan.saves >= LEAST:
            plans.append((plan, key))
    return sorted(plans, key=lambda x: (-x[0].saves, x[0].name, x[0].text))
