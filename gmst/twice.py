"""The same job, done twice in other code: two people, or two agents, who did not know of each other.

No line has to be the same. What tells is what each one is called, what is said about it, and the names that it works with, taken together. The language model
says which names mean the same, so “sameIds” finds “sameMemberIds”, also from TypeScript to Python. It is a good guess and no proof: somebody has to read both.
"""

from __future__ import annotations

import math
import os
import posixpath
import re
import zlib
from collections import Counter, defaultdict
from collections.abc import Callable

from . import meaning
from .scan import Cancelled, Progress

NEAR = 0.78  # of what the names and comments mean. Below it nothing good was found
NAMES = 0.3  # of the names themselves, the rare words counting more. “stripThinkTags” and “withoutReasoning” may share none, but then nothing holds the guess
INSIDE = 0.5  # of the names in the code
SURE = 1.75  # all three together
SAME, CALLED = 0.9, 1.6  # or a name of its own that only these two have. Then the code may differ more
LINES = 5  # shorter ones are not worth a second look
MANY = 3  # so many files have a function of this name: then it is a part that each has to have, such as “register”, unless the code is much the same
HOUSE = 15  # so many files have a function that is built from the same words: then that is how this project writes a page, and says nothing about two of them
CROWD = 60  # so many others are near: worth asking at once if it is one of those
_WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")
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
_ENDS = {"api", "apis", "routers", "routes", "controllers", "handlers", "cli", "commands"}
_ASKS = {"fetch", "axios", "request", "http", "api", "dio", "client", "authfetch"}


def words(name: str) -> list[str]:
    return [w.lower() for w in _WORD.findall(name)]


_ONE = set(
    "register unregister validate assert is has can should on use test mock with after before check".split()
)  # and here it is enough when one of them has it


def _other(a: list[str], b: list[str]) -> bool:
    x, y = set(a) - set(b), set(b) - set(a)
    return bool(_ONE & (x | y)) or any(x & some and y & some for some in _OTHER)


def _turned(a: list[str], b: list[str]) -> bool:
    """Days to hours, and hours to days."""
    return a != b and sorted(a) == sorted(b) and bool({"to", "from"} & set(a))


def _one_name(a: dict, b: dict, name: list[str], homes: int) -> bool:
    """Two functions with one name that says something, and not the two ends of one thing: what a person or a page asks for, and what does it."""
    ends = [bool(_ENDS & set(posixpath.dirname(e["path"]).lower().split("/"))) for e in (a, b)]
    return len(name) > 1 and homes == 2 and a["kind"] == b["kind"] == "function" and ends[0] == ends[1]


def _kin(a: dict, b: dict) -> bool:
    """MailSender.send and SmsSender.send: classes of one family, and each has to have this method."""
    (x, _, one), (y, _, two) = a["name"].rpartition("."), b["name"].rpartition(".")
    return bool(x and y) and one == two and words(x)[-1:] == words(y)[-1:]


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
            seen[i] = len({paths[k] for k in np.where(known @ known[i] >= INSIDE)[0]})
        return seen[i]

    return many


def find(
    looks: list[dict],
    products: bool = True,
    progress: Progress = lambda **_: None,
    cancelled: Callable[[], bool] = lambda: False,
) -> list[dict]:
    """looks: one of before.look() for each repository. Pairs, the surest first: {"items": [[repo, thing], [repo, thing]], "sure"}."""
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
            ):
                some.append((at, e))
                rows.append(row)
    if len(some) < 2:
        return []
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
    files = defaultdict(set)
    for (at, e), n in zip(some, plain):
        files[n].add((at, e["path"]))
    house = _house(inside.rows, [(at, e["path"]) for at, e in some])
    homes = [words(posixpath.basename(posixpath.dirname(e["path"]))) for _, e in some]
    out = []
    for first in range(0, len(some), 256):
        if cancelled():
            raise Cancelled
        progress(stage="Looking for the same job in other code", done=first, total=len(some))
        near = known[first : first + 256] @ known.T
        for i in np.where(
            (near >= NEAR).sum(1) > CROWD
        )[
            0
        ]:  # much like very many: most often the way a project writes its pages, and then no pair of them has to be looked at
            if house(first + int(i)) >= HOUSE:
                near[i] = 0
        for i, j in zip(*np.where(near >= NEAR)):
            i, j = int(i) + first, int(j)
            if (
                j <= i
                or some[i][0] == some[j][0]
                and some[i][1]["path"] == some[j][1]["path"]
                or _other(names[i], names[j])
                or _turned(names[i], names[j])
                or _turned(homes[i], homes[j])
            ):
                continue
            a = named.share(i, j)
            if a < NAMES:
                continue
            b = inside.share(i, j)
            sure = float(near[i - first, j]) + 0.5 * a + 0.8 * b
            if (
                (sure < SURE or b < INSIDE)
                and not (
                    a >= SAME
                    and sure >= CALLED
                    and _one_name(some[i][1], some[j][1], names[i], len(files[plain[i]] | files[plain[j]]))
                )
                or _apart(some[i][1], some[j][1], plain[i], plain[j], parts[i], parts[j], ends[i], ends[j])
                or b < 0.85
                and _kin(some[i][1], some[j][1])
                or b < 0.75
                and max(len(files[plain[i]]), len(files[plain[j]])) > MANY
                or max(house(i), house(j)) >= HOUSE
            ):
                continue
            out.append({"items": [some[i], some[j]], "sure": round(sure, 3)})
    return sorted(out, key=lambda x: (-x["sure"], x["items"][0][1]["path"], x["items"][0][1]["line"]))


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
