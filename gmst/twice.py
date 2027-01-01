"""The same job, done twice in other code: two people, or two agents, who did not know of each other.

No line has to be the same. The language model says which names and comments mean the same, so “sameIds” finds “sameMemberIds”, also from TypeScript to Python.
That gives many pairs that could be one. telling.py then weighs their code, and what is likely enough is shown. It is no proof: somebody has to read both.
"""

from __future__ import annotations

import math
import os
import posixpath
import re
import zlib
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator

from . import meaning, telling
from .scan import Cancelled, Progress
from .telling import words

# What is worth weighing. Wide, as telling.py decides
NEAR, NEARER = (
    0.66,
    0.72,
)  # of what the names and comments mean: with one name of more than one word, and with another name
NAMES, CLOSE = 0.15, 0.86  # of the names themselves, unless they mean nearly the same
INSIDE, HELD = 0.25, 0.15  # of the names in the code, and with one name
ENOUGH = 1.3  # all three together
LINES = 5  # shorter ones are not worth a second look
HOUSE = 15  # so many files have a function that is built from the same words: then that is how this project writes a page, and says nothing about two of them
ALIKE = 0.5  # of the names in the code: built from the same words
CROWD = 60  # so many others are near: worth asking at once if it is one of those
# Two names that differ in these do two jobs, however much else is the same. To let get and fetch, or delete and remove, be one job
# was tried on ten public projects: it gave four pairs more in 1,450, and all four were wrong.
_OTHER = [
    set(x.split())
    for x in (
        "get set fetch load read save write store put create add insert delete remove drop clear update edit patch reset send receive register unregister list count",
        "get open create close shut stop request",
        "start stop begin end finish pause resume open close enable disable show hide on off lock unlock",
        "encode decode encrypt decrypt pack unpack serialize deserialize parse format stringify compress decompress",
        "first last prev previous next min max before after up down left right top bottom",
        "push pull import export upload download subscribe unsubscribe",
        "request response input output source target in out inbound outbound",
        "html markdown md text json csv pdf xml yaml png jpg image video audio",
        "user admin group owner",
        "success error fail failure warn info",
        "day week month year hour minute second time date",
    )
]
_SHELL = {".sh", ".bash", ".zsh", ".ps1", ".psm1", ".bat", ".cmd"}  # the same script for another system has to be there
_PAGE = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts", ".vue", ".svelte", ".html", ".dart"}
_SYSTEM = re.compile(
    r"\.(?:ios|android|native|web|windows|macos|linux)(?=\.\w+$)"
)  # button.ios.tsx is there next to button.tsx on purpose
_PAST = {"migrations", "versions"}  # each of these changed a database once, and stays as it was
_MEANT = re.compile(
    r"\b(?:deliberate|intentional|on purpose)(?:ly)?\b(?:[^.]|\.(?=\w)){0,40}\b(?:cop(?:y|ies|ied)|duplicat\w+)\b"
    r"|\b(?:cop(?:y|ies|ied)|duplicat\w+)\b(?:[^.]|\.(?=\w)){0,40}\b(?:deliberate|intentional|on purpose)(?:ly)?\b",
    re.I,
)  # “Deliberately duplicated from main.cut: this file has to work alone”
_REMARK = re.compile(r"\s*(?:#|//|/?\*)")
_ASKS = {"fetch", "axios", "request", "http", "api", "dio", "client", "authfetch"}

Read = Callable[[int, list[str]], Iterable[str]]

_ONE = set(
    "register unregister validate assert is has can should on use test mock with after before check".split()
)  # and here it is enough when one of them has it


def _other(a: list[str], b: list[str]) -> bool:
    x, y = set(a) - set(b), set(b) - set(a)
    return bool(_ONE & (x | y)) or any(x & some and y & some for some in _OTHER)


def _turned(a: list[str], b: list[str]) -> bool:
    """Days to hours, and hours to days."""
    return a != b and sorted(a) == sorted(b) and bool({"to", "from"} & set(a))


class _Weights:
    """Rows of words, and how much two of them share. A rare word counts more."""

    def __init__(self, rows: list[list[str]]):
        seen = Counter(w for r in rows for w in set(r))
        n = len(rows) + 1
        self.rows = [{w: (1 + math.log(c)) * math.log(n / seen[w]) for w, c in Counter(r).items()} for r in rows]
        self.long = [math.sqrt(sum(v * v for v in r.values())) or 1 for r in self.rows]

    def share(self, i: int, j: int) -> float:
        a, b = self.rows[i], self.rows[j]
        if len(b) < len(a):
            a, b = b, a
        return sum(v * b[w] for w, v in a.items() if w in b) / self.long[i] / self.long[j]


def _house(rows: list[dict[str, float]], paths: list[tuple]) -> Callable[[int], int]:
    """In how many files is a function that is built from much the same words? Each word has its place in a short row, so that this takes no time."""
    import numpy as np

    known, seen = np.zeros((len(rows), 512), "f4"), {}
    for i, row in enumerate(rows):
        for w, v in row.items():
            at = zlib.crc32(w.encode())
            known[i, at % 512] += v if at >> 16 & 1 else -v
    known /= np.linalg.norm(known, axis=1, keepdims=True) + 1e-9

    def many(i: int) -> int:
        if i not in seen:
            seen[i] = len({paths[k] for k in np.where(known @ known[i] >= ALIKE)[0]})
        return seen[i]

    return many


def _pairs(
    looks: list[dict],
    products: bool,
    read: Read,
    progress: Progress,
    cancelled: Callable[[], bool],
    only: set[tuple[str, str]] | None = None,
) -> Iterator[tuple[tuple, tuple, dict[str, float]]]:
    """Every two that could be one job, with what speaks for it and against it. only: pairs with one of these in it, by path and name."""
    import numpy as np

    some, rows = [], []
    for at, look in enumerate(looks):
        if not look.get("rows"):
            continue
        for e, row in zip(look["items"], meaning.unpack(look["rows"])):
            if (
                e["kind"] in ("function", "method")
                and e["role"] in (("product", "tool") if products else ("tool",))
                and e["end"] - e["line"] + 1 >= LINES
                and not _PAST & set(e["path"].split("/")[:-1])
                and not re.search(
                    r"(?:^|\.)__\w+__$", e["name"]
                )  # Python asks each class and module for it by that name
            ):
                some.append((at, e))
                rows.append(row)
    if len(some) < 2:
        return
    known = np.array(rows, "f4")
    known /= np.linalg.norm(known, axis=1, keepdims=True) + 1e-9
    plain = [e["name"].rsplit(".", 1)[-1] for _, e in some]
    names = [words(n) for n in plain]
    parts = [set(e["words"].get("parts", "").split()) for _, e in some]
    named, inside = (
        _Weights(names),
        _Weights([[w for p in sorted(x) if p != n for w in words(p) if len(w) > 1] for x, n in zip(parts, plain)]),
    )
    ends = [os.path.splitext(e["path"])[1].lower() for _, e in some]
    beside = defaultdict(set)  # of a folder and a name: the files that have it
    for (at, e), n in zip(some, plain):
        beside[at, posixpath.dirname(e["path"]), n].add(e["path"])
    family = [len(beside[at, posixpath.dirname(e["path"]), n]) for (at, e), n in zip(some, plain)]
    house = _house(inside.rows, [(at, e["path"]) for at, e in some])
    homes = [words(posixpath.basename(posixpath.dirname(e["path"]))) for _, e in some]
    maybe = []
    mine = [k for k, (_, e) in enumerate(some) if only is None or (e["path"], e["name"]) in only]
    asked = set(mine)
    for first in range(0, len(mine), 256):
        if cancelled():
            raise Cancelled
        progress(stage="Looking for the same job in other code", done=first, total=len(mine))
        near = known[mine[first : first + 256]] @ known.T
        # Much like very many: most often the way a project writes its pages, and then no pair of them has to be looked at.
        for i in np.where((near >= 0.78).sum(1) > CROWD)[0]:
            if house(mine[first + int(i)]) >= HOUSE:
                near[i] = 0
        for i, j in zip(*np.where(near >= NEAR)):
            means, i, j = float(near[i, j]), mine[int(i) + first], int(j)
            if j == i or j < i and j in asked or some[i][0] == some[j][0] and some[i][1]["path"] == some[j][1]["path"]:
                continue
            one = plain[i] == plain[j] and len(names[i]) > 1
            if means < NEARER and not one:
                continue
            a = named.share(i, j)
            if a < NAMES and means < CLOSE:
                continue
            b = inside.share(i, j)
            if b < (HELD if one else INSIDE) or means + 0.5 * a + 0.8 * b < ENOUGH or max(house(i), house(j)) >= HOUSE:
                continue
            if _apart(some[i][1], some[j][1], plain[i], plain[j], parts[i], parts[j], ends[i], ends[j]):
                continue
            other = _other(names[i], names[j]) or _turned(names[i], names[j]) or _turned(homes[i], homes[j])
            maybe.append((i, j, a, other))
    code, says = _code(some, sorted({k for i, j, *_ in maybe for k in (i, j)}), read, cancelled)
    for i, j, a, other in maybe:
        if _meant(says[i], some[j][1]) or _meant(says[j], some[i][1]):
            continue
        yield some[i], some[j], telling.signs(code[i], code[j], a, other, max(family[i], family[j]))


def _code(
    some: list[tuple[int, dict]], want: list[int], read: Read, cancelled: Callable[[], bool]
) -> tuple[dict[int, telling.Read], dict[int, str]]:
    """What is in each of these, and what is said about it: the remarks above it and in it. Each file is read once."""
    of = defaultdict(lambda: defaultdict(list))
    for k in want:
        of[some[k][0]][some[k][1]["path"]].append(k)
    out, says = {}, {}
    for at, files in of.items():
        for text, here in zip(read(at, list(files)), files.values()):
            if cancelled():
                raise Cancelled
            lines = text.split("\n")
            for k in here:
                e = some[k][1]
                out[k] = telling.Read(e, "\n".join(lines[e["line"] - 1 : e["end"]]))
                top = e["line"] - 1
                while top > 0 and _REMARK.match(lines[top - 1]):
                    top -= 1
                says[k] = "\n".join(
                    [*lines[top : e["line"] - 1], *telling.remarks("\n".join(lines[e["line"] - 1 : e["end"]]))]
                )
    return out, says


def _meant(says: str, other: dict) -> bool:
    """Does it say that it is a copy of that one, and that this is no accident?"""
    names = []
    for n in {other["name"].rsplit(".", 1)[-1], posixpath.basename(other["path"]).split(".")[0]}:
        n, plain = (
            re.escape(n),
            len(words(n)) < 2,
        )  # “list” is a word like any other, and `list`, list() and list.py are not
        names.append(rf"`{n}`|(?<!\w){n}(?=\(|\.\w)|(?<=\w\.){n}(?!\w)" if plain else rf"(?<!\w){n}(?!\w)")
    named = re.compile("|".join(names))
    return any(named.search(says, max(0, m.start() - 80), m.end() + 80) for m in _MEANT.finditer(says))


def find(
    looks: list[dict],
    read: Read,
    products: bool = True,
    progress: Progress = lambda **_: None,
    cancelled: Callable[[], bool] = lambda: False,
    only: set[tuple[str, str]] | None = None,
) -> list[dict]:
    """looks: one of before.look() for each repository. read: what is in these files of one of them, in that order.
    Pairs, the surest first: {"items": [[repo, thing], [repo, thing]], "sure": how likely it is}."""
    out = []
    for one, two, signs in _pairs(looks, products, read, progress, cancelled, only):
        if (sure := telling.chance(signs)) >= telling.LIKELY:
            out.append({"items": [one, two], "sure": round(sure, 3)})
    return sorted(out, key=lambda x: (-x["sure"], x["items"][0][1]["path"], x["items"][0][1]["line"]))


_COPIES = re.compile(r"^[ \t]*(?:COPY|ADD)[ \t]+((?:--\S+[ \t]+)*)([^\n\[]+)$", re.I | re.M)


def built(files: list[str], text: Callable[[str], str]) -> set[str]:
    """The folders that become a program by themselves: a Dockerfile takes what is in its own folder, and nothing from above. Code in there cannot be shared with the rest."""
    there = {"/".join(f.split("/")[:n]) for f in files for n in range(1, f.count("/") + 2)}
    out = set()
    for f in files:
        folder, _, name = f.rpartition("/")
        if not folder or not name.startswith("Dockerfile"):
            continue
        takes = [
            x.strip("./")
            for m in _COPIES.finditer(re.sub(r"\\[ \t]*\n", " ", text(f)))
            if "--from" not in m[1]
            for x in m[2].split()[:-1]
            if "*" not in x and x.strip("./")
        ]
        own = [f"{folder}/{x}" in there for x in takes]
        only = [o and x not in there for o, x in zip(own, takes)]  # a package.json can be in both, and says nothing
        if any(only) and all(o or x not in there for o, x in zip(own, takes)):
            out.add(folder)
    return out


def program(path: str, alone: set[str]) -> str:
    """The program that this file is a part of: the folder nearest to it that is built by itself, or the rest."""
    folder = posixpath.dirname(path)
    while folder and folder not in alone:
        folder = posixpath.dirname(folder)
    return folder


def together(pairs: list[tuple]) -> list[tuple[list, float]]:
    """(how sure, one place, another place), the surest first. Three places are one finding when each of them goes with each other one."""
    key = lambda p: (p[0], p[2])  # noqa: E731
    near = {frozenset((key(a), key(b))) for _, a, b in pairs}
    out: list[tuple[list, float]] = []
    of: dict[tuple, int] = {}
    for sure, a, b in pairs:
        if key(a) in of and key(b) in of:
            continue
        if key(a) not in of and key(b) not in of:
            of[key(a)] = of[key(b)] = len(out)
            out.append(([a, b], sure))
            continue
        a, b = (a, b) if key(a) in of else (b, a)
        if all(frozenset((key(b), key(p))) in near for p in out[of[key(a)]][0]):
            out[of[key(a)]][0].append(b)
            of[key(b)] = of[key(a)]
    return out


def _apart(a: dict, b: dict, one: str, two: str, in_a: set[str], in_b: set[str], x: str, y: str) -> bool:
    """Do they look the same for a reason?"""
    if one in in_b or two in in_a:  # one hands the work to the other
        return True
    if x in _SHELL and y in _SHELL and x != y or _SYSTEM.sub("", a["path"]) == _SYSTEM.sub("", b["path"]):
        return True
    if (x in _PAGE) != (y in _PAGE):  # a page asks, and the server with the same name answers
        asks, page = (in_a, a) if x in _PAGE else (in_b, b)
        return bool(_ASKS & {w for p in asks for w in words(p)}) or bool(
            {"api", "apis", "services"} & set(posixpath.dirname(page["path"]).lower().split("/"))
        )
    return False
