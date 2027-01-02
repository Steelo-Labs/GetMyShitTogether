"""What once.py does for Python, for JavaScript and TypeScript: statements that stand in one file more than once become one function.

There is no compiler here, only the words of the file and the names that it makes. So it takes much less than it could: no this, no return, no page that
is drawn, nothing that somebody gives another value. In TypeScript the function gets nothing that would need a type that nobody wrote down, so there only
texts and numbers can differ. Most of what is left is how tests begin, and that is where most of such copies are.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Callable
from functools import cached_property

from . import names, shape

LEAST = 6  # lines that it has to save, with the new function counted in
WORDS = 25  # a line that a formatter broke in three is still a small one
HOLES = 3
GIVEN = 4
LONGEST = 15
MOST = 20
MANY = 20_000
_NEVER = {
    "this",
    "super",
    "arguments",
    "yield",
    "return",
    "break",
    "continue",
    "debugger",
    "var",
    "with",
    "enum",
    "using",
}
_NEVER |= {"interface", "namespace", "class", "export", "import", "eval"}
_TESTS = {"describe", "it", "test", "suite", "bench", "beforeEach", "beforeAll", "afterEach", "afterAll"}
_PLACE = {"toMatchInlineSnapshot", "toThrowErrorMatchingInlineSnapshot", "toMatchSnapshot", "mock", "unmock", "doMock"}
_PLACE |= {"doUnmock", "hoisted", "resetModules", "isolateModules", "captureStackTrace"}
_TURNS = {"if", "for", "while", "catch"}
_GOES_ON = {"else", "catch", "finally", "case", "default", "while"}
_TOOLS = re.compile(r"eslint|@ts-|prettier|biome|istanbul|v8 ignore|c8 ignore|@vite|webpack|oxlint|TODO|FIXME")
_MODULE = re.compile(
    r"^(?:import|export)\b|\brequire\s*\(|\bmodule\.exports\b", re.M
)  # in any other one, a new name is one for the whole page
_FILES = {"require", "URL", "resolve", "importActual", "requireActual", "glob"}
_HOOK = re.compile(r"use[A-Z]\w*")
# What is written in the ( ) of these runs somewhere else, in a page or before the file, and sees nothing of it
_ELSEWHERE = re.compile(
    r"evaluate\w*|\$+eval|addInitScript|waitForFunction|execute\w*|(?:do)?[mM]ock|hoisted|worklet|runOn\w+|toString|inject"
)
_FREE = re.compile(r"[\s\d/@]")  # a text like this one is seldom one of a few words that a type names
_KINDS = {"true": "boolean", "false": "boolean"}


class _File:
    """The words of one text, and what each name in it means."""

    def __init__(self, text: str, ext: str):
        self.text, self.ts, self.drawn = (
            text,
            ext in shape.TS,
            ext in (".tsx", ".jsx") or bool(re.search(r"</|/>", text)),
        )
        self.w = shape.Words(text, ext)
        self.words, self.lines = self.w.words, text.split("\n")
        self.names = names.Names(self.w, self.drawn)
        self.sure = bool(_MODULE.search(text))
        self.said = [self._said(i) for i in range(len(self.words))]
        self.notes = defaultdict(list)
        for a, b in self.w.notes:
            self.notes[self.w.on(a)].append(text[a:b].strip())
        self.changed = {
            x
            for i, x in enumerate(self.words)
            if self.names.is_name(i)
            and (
                self.names.word(i + 1) == "="
                and self.names.word(i - 1) not in ("const", "let", "type", "{", ",", "<")
                or self.names.word(i + 1) in ("+", "-", "*", "/", "|", "&", "?")
                and "=" in (self.names.word(i + 2), self.names.word(i + 3))
                or self.names.word(i + 1) in ("+", "-")
                and self.names.word(i + 2) == self.names.word(i + 1)
                or self.names.word(i - 1) in ("+", "-")
                and self.names.word(i - 2) == self.names.word(i - 1)
            )
        }

    @cached_property
    def strange(self) -> set[str]:
        """Names that come from nowhere, as far as can be seen here. Then it is not sure that a function at the top of the file sees them."""
        brought, i = set(), 0
        for i, x in enumerate(self.words):
            if x == "import" and self.names.inside[i] < 0:
                while i + 1 < len(self.words) and self.words[i := i + 1] not in ("from", ";", '"', "("):
                    brought |= {*self.words[i : self.names.mate.get(i, i) + 1]}
        return self.names.outside() - brought - names.EVERYWHERE

    def _said(self, i: int) -> tuple[str, str]:
        """(what it looks like, what it says when that can differ)"""
        x, at = self.words[i], self.w.at[i]
        if x == '"':
            quote = self.text[at]
            if quote in "'\"":
                return '"', quote + self.w.says[i] + quote
            return f"`{self.w.says[i]}" if quote != "/" else f"/{self.text[at : self._next(i)].strip()}", ""
        if x[0].isdigit():
            return "0", x
        return (x, "") if x not in _KINDS else ("?", x)

    def _next(self, i: int) -> int:
        return self.w.at[i + 1] if i + 1 < len(self.words) else len(self.text)

    def last_line(self, i: int) -> int:
        """The line on which this word ends."""
        return self.w.line(i) + (self.w.says[i].count("\n") if i in self.w.says else 0)

    def blocks(self):
        """(from, to) of each { } with statements in it that belong to a function."""
        for i, x in enumerate(self.words):
            if x != "{" or not i or i not in self.names.mate:
                continue
            last = self.words[i - 1]
            if last == ")" and self.w.mate.get(i - 1, 0) and self.words[self.w.mate[i - 1] - 1] == "switch":
                continue
            if last in (")", "=>", "else", "try", "finally", "catch"):
                yield i, self.names.mate[i]

    def statements(self, a: int, b: int) -> list[tuple[int, int]]:
        """The first and the last word of each, between two brackets."""
        out: list[tuple[int, int]] = []
        i = a + 1
        while i < b:
            j = self.names.over(i)
            if j < b and self.words[j] == ";":
                j += 1
            j = max(j, i + 1)
            if out and self.words[i] in _GOES_ON and self.words[out[-1][1]] == "}":
                out[-1] = (out[-1][0], j - 1)
            else:
                out.append((i, j - 1))
            i = j
        return out

    def whole(self, a: int, b: int) -> bool:
        """Do these statements have their lines for themselves, and is it clear where they begin and end?"""
        first, last = self.w.line(a), self.last_line(b)
        if a and self.last_line(a - 1) >= first or b + 1 < len(self.words) and self.w.line(b + 1) <= last:
            return False
        if self.words[a] in ("(", "[", "`", "/", "+", "-", "{", ".") or self.words[a] in _GOES_ON:
            return False
        if self.words[b] not in (";", "}", ")", "]") or self.names.word(b + 1) in (
            "(",
            "[",
            ".",
            "?",
            "+",
            "-",
            "/",
            ",",
        ):
            return False
        return self.lines[first - 1][: self.w.at[a] - self.text.rfind("\n", 0, self.w.at[a]) - 1].isspace()

    def clear(self, i: int) -> bool:
        """Do all brackets around this end where their lines say so? A word such as don't, on a page that is drawn, can hide one."""
        while (i := self.names.inside[i]) >= 0:
            a, b = (self.lines[self.w.line(x) - 1] for x in (i, self.names.mate[i]))
            if len(a) - len(a.lstrip()) != len(b) - len(b.lstrip()):
                return False
            k = i - 1
            if self.words[i] == "(" and self.names.word(k) == ">":  # evaluate<string>(…)
                k = next((j - 1 for j in range(k, max(0, k - 50), -1) if self.words[j] == "<"), k)
            if self.words[i] == "(" and _ELSEWHERE.fullmatch(self.names.word(k)):
                return False
            if self.words[i] == "{" and self.words[i + 1] == '"':
                return False  # "use server", "worklet"
        return True

    def inner(self, i: int, a: int) -> bool:
        """Does this word belong to a function that lies inside of what begins at a?"""
        while i >= a:
            o = self.names.inside[i]
            k = i - 1
            while k > max(o, a - 1) and self.words[k] not in (",", ";"):
                if self.words[k] == "=>":
                    return True
                k = self.w.mate[k] if self.words[k] in (")", "]", "}") and self.w.mate.get(k, k) < k else k
                k -= 1
            if o < a:
                return False
            if self.words[o] == "{" and self._function(o):
                return True
            i = o
        return False

    def _function(self, o: int) -> bool:
        last = self.words[o - 1]
        if last == ")" and o - 1 in self.w.mate:
            return self.words[self.w.mate[o - 1] - 1] not in _TURNS | {"switch", "with", "await"}
        return last == "=>"


class _Part:
    """Some statements one after another."""

    def __init__(self, f: _File, a: int, b: int, block: tuple[int, int], some: list[tuple[int, int]]):
        self.f, self.a, self.b, self.block, self.some = f, a, b, block, some
        self.first, self.last = f.w.line(a), f.last_line(b)
        self.lines = self.last - self.first + 1
        self.says = tuple(f.said[i][1] for i in range(a, b + 1))
        self.made: list[str] = []
        self.fixed: set[str] = set()  # const a = "one": TypeScript knows more of it than that it is a text
        self.waits = False
        self.throws = (
            f.words[some[-1][0]] == "throw"
        )  # who reads the code has to see that it ends there, and so has TypeScript

    def can_move(self) -> bool:
        f, n = self.f, self.f.names
        if (
            not f.whole(self.a, self.b)
            or not f.clear(self.a)
            or not self._declared()
            or self.throws
            and len(self.some) > 1
        ):
            return False
        for i in range(self.a, self.b + 1):
            x, last, after = f.words[i], n.word(i - 1), n.word(i + 1)
            if x == '"':
                if "\n" in f.w.says[i] or f.text[f.w.at[i]] == "/" and last in ("+", "}", ")"):
                    return False  # its lines would move, or it is no pattern
                continue
            if last == "." and n.word(i - 2) != ".":
                if x in _PLACE or _HOOK.fullmatch(x) and after in ("(", "<"):
                    return False
                continue
            if i in n.keys:
                continue
            if x in _NEVER and not (x == "return" and f.inner(i, self.a)):
                return False
            if x in _TESTS or x in _PLACE or _HOOK.fullmatch(x) and after in ("(", "<"):
                return False
            if x == "<" and not (i and n.is_name(i - 1)) or x in {"@", "#"}:
                return False  # a page that is drawn, or a mark
            if x == "await" and not f.inner(i, self.a):
                self.waits = True
            if x in ("type", "function") and not f.inner(i, self.a) and (n.is_name(i + 1) or after == "*"):
                return False
        rest = [x for n_ in range(self.first, self.last + 1) for x in f.notes.get(n_, ())]
        return not any(_TOOLS.search(x) for x in rest)

    def _declared(self) -> bool:
        """The names that these statements make for what comes after them."""
        n = self.f.names
        keep, n.binds = n.binds, []
        try:
            for a, b in self.some:
                x = self.f.words[a]
                if n.word(a + 1) == ":" or n.word(a + 1) == "?" and n.word(a + 2) in (":", "."):
                    return False  # a part of a type, or a mark to jump to
                if x not in ("const", "let"):
                    continue
                j, before = a + 1, len(n.binds)
                while True:
                    j = n.over(n.pattern(j, (0, 0)), (",",))
                    if j > b or self.f.words[j] != ",":
                        break
                    j += 1
                if x == "let":
                    self.fixed |= {"let " + y[0] for y in n.binds[before:]}
                elif b - a <= 4 and n.word(a + 2) == "=" and self.f.said[a + 3][1]:
                    self.fixed.add(n.word(a + 1))
            self.made = [y[0] for y in n.binds]
        finally:
            n.binds = keep
        return len(set(self.made)) == len(self.made)

    def needs(self) -> list[str] | None:
        """The names of the function around it that it uses, or None when those cannot be handed over."""
        f, n, out = self.f, self.f.names, []
        for i in range(self.a, self.b + 1):
            x = f.words[i]
            if not n.is_name(i) or i in n.keys or n.word(i - 1) == "." and n.word(i - 2) != "." or x in self.made:
                continue
            if x in f.strange:
                return None
            holds = [(a, b) for m, a, b, _ in n.binds if m == x and a <= i <= b]
            if not holds or (a := max(holds)[0]) < 0 or a >= self.a or x in out:
                continue
            if f.ts or x in f.changed:
                return None
            if not any(f.words[k] == x for k in range(max(a, 0), self.a)):
                return None  # it is made further on
            out.append(x)
        return out

    def used(self) -> set[str] | None:
        """The names made here that are read after it, or None when one of them is there before, or gets another value."""
        f, out = self.f, set()
        for i in range(self.block[0], self.block[1]):
            x = f.words[i]
            if x not in self.made or self.a <= i <= self.b or i in f.names.keys:
                continue
            if f.names.word(i - 1) == "." and f.names.word(i - 2) != ".":
                continue
            if i < self.a or "let " + x in self.fixed:
                return None
            out.add(x)
        rest = f.text[f.w.at[self.b] : f.w.at[self.block[1]]] if f.drawn else ""  # words on a page can hide one
        more = {x for x in self.made if x not in out and re.search(rf"(?<![\w$.]){re.escape(x)}(?![\w$]|\s*:)", rest)}
        return None if any("let " + x in self.fixed for x in more) else out | more

    def said(self) -> tuple[str, ...]:
        return tuple(x for n in range(self.first, self.last + 1) for x in self.f.notes.get(n, ()))


class _Plan:
    """Some parts that look the same, and the one function for them."""

    def __init__(self, some: list[_Part], taken: set[str]):
        self.parts, self.saves, p = some, 0, some[0]
        self.f, self.name = p.f, ""
        self.give: dict[tuple, str] = {}
        self.kinds: dict[tuple, str] = {}
        self.where: list[tuple[int, str]] = []
        needs, used = [x.needs() for x in some], [x.used() for x in some]
        if None in needs or None in used or len({tuple(x) for x in needs}) > 1:
            return
        self.needs, self.used = needs[0], used
        self.back = [x for x in p.made if any(x in u for u in used)]
        if self._asks() and len({x.says for x in some}) > 1:
            return  # what a test expects belongs in the test, where it can be read
        if not self._holes() or len(self.give) > HOLES or len(self.give) + len(self.needs) > GIVEN:
            return
        self.name = self._title(taken)
        self.text = self._function()
        places = sum(x.lines - 1 for x in some)
        self.saves = places - self.text.count("\n") - 2

    def _asks(self) -> bool:
        return bool({"expect", "assert"} & {*self.f.words[self.parts[0].a : self.parts[0].b]})

    def _holes(self) -> bool:
        p, words = self.parts[0], self.f.words
        taken = {
            x for i, x in enumerate(words[p.a : p.b + 1], p.a) if i not in self.f.names.keys and words[i - 1] != "."
        }
        for k, row in enumerate(zip(*(x.says for x in self.parts))):
            if len(set(row)) == 1:
                continue
            i = p.a + k
            last, after = self.f.names.word(i - 1), self.f.names.word(i + 1)
            if (
                after in (":", "=", "&")
                and not (after == "=" and words[i + 2] == "=")
                or last in ("as", "<", "case", "from")
            ):
                return False  # a name of something, or a type
            if last == "(" and words[i - 2] in _FILES:
                return False  # what puts the files together reads it there
            if "|" in (last, after) and not (words[i - 2] == last or words[i + 2] == after) or after in {">", "]"}:
                return False
            if row not in self.give:
                if not (kind := self._kind(row)):
                    return False
                key = words[i - 2] if last == ":" and self.f.names.is_name(i - 2) else ""
                key = key or ("number" if row[0][0].isdigit() else "on" if row[0] in _KINDS else "text")
                self.give[row] = _free(key, taken | {*self.give.values()})
                self.kinds[row] = kind
            self.where.append((i, self.give[row]))
        return True

    def _kind(self, row: tuple) -> str:
        """The type of what differs. 'GET' | 'POST', as what is called may take only some words, and "string" when one of them is written freely."""
        some = list(dict.fromkeys(row))
        if row[0] in _KINDS:
            return "boolean"
        if row[0][0].isdigit():
            return " | ".join(some) if len(some) < 4 else "number"
        if len(some) < 5 and not any(" " in x for x in some):
            return " | ".join(some)
        return "string" if any(_FREE.search(x[1:-1]) for x in some) else ""

    def _title(self, taken: set[str]) -> str:
        if self.parts[0].throws:
            return _free("makeError", taken)
        if len(self.back) == 1:
            return _free(f"make{self.back[0][0].upper()}{self.back[0][1:]}", taken)
        if self.back:
            last = self.back[-1]
            return "setUp" if "setUp" not in taken else _free(f"setUp{last[0].upper()}{last[1:]}", taken)
        f, p = self.f, self.parts[0]
        calls = [f.words[i] for i in range(p.a, p.b) if f.names.is_name(i) and f.words[i + 1] == "("]
        if not calls:
            return ""
        about = next((x for i, x in enumerate(f.words[p.a : p.b], p.a) if f.words[i - 2 : i] == ["expect", "("]), "")
        if calls[0] == "expect" and names._ID.fullmatch(about) and about not in names._WORDS:
            return _free(f"expect{about[0].upper()}{about[1:]}", taken)
        return _free("setMocks" if calls[0].startswith("mock") else f"{calls[0]}Steps", taken)

    def _function(self) -> str:
        p, f = self.parts[0], self.f
        rows = f.lines[p.first - 1 : p.last]
        for i, to in sorted(self.where, reverse=True):
            n = f.w.line(i) - p.first
            at = f.w.at[i] - f.text.rfind("\n", 0, f.w.at[i]) - 1
            end = at + len(p.says[i - p.a])
            if f.words[i - 2 : i] == [to, ":"] and i - 2 in f.names.keys and f.w.line(i - 2) == f.w.line(i):
                at -= f.w.at[i] - f.w.at[i - 2]  # { name }, not { name: name }
            rows[n] = rows[n][:at] + to + rows[n][end:]
        inset = re.match(r"\s*", rows[0])[0]
        step = self._step(inset)
        end = ";" if f.words[p.b] == ";" else ""
        if p.throws:
            rows[0] = re.sub(r"\bthrow\b", "return", rows[0], count=1)
        rows = [step + x.removeprefix(inset) if x.strip() else "" for x in rows]
        if self.back:
            exact = " as const" if f.ts and set(self.back) & p.fixed else ""
            rows += ["", f"{step}return {{ {', '.join(self.back)} }}{exact}{end}"]
        given = [*self.needs, *(f"{x}: {self.kinds[row]}" if f.ts else x for row, x in self.give.items())]
        return "\n".join([f"{'async ' if p.waits else ''}function {self.name}({', '.join(given)}) {{", *rows, "}"])

    def _step(self, inset: str) -> str:
        """How far one block stands in from the one around it."""
        line = self.f.lines[self.f.w.line(self.parts[0].block[1]) - 1]
        outer = re.match(r"\s*", line)[0]
        return inset[len(outer) :] if inset.startswith(outer) and len(inset) > len(outer) else "  "

    def put(self, was: list[int]) -> tuple[str, list[int]]:
        """The text with it, and for each line the one of was that it came from."""
        f, rows, was = self.f, [*self.f.lines], [*was]
        for n, p in reversed([*enumerate(self.parts)]):
            inset = re.match(r"\s*", rows[p.first - 1])[0]
            mine = [x for x in self.back if x in self.used[n]]
            given = ", ".join([*self.needs, *(row[n] for row in self.give)])
            call = f"{'throw ' if p.throws else ''}{'await ' if p.waits else ''}{self.name}({given}){';' if f.words[p.b] == ';' else ''}"
            rows[p.first - 1 : p.last] = [f"{inset}{f'const {{ {", ".join(mine)} }} = ' if mine else ''}{call}"]
            was[p.first - 1 : p.last] = [was[p.first - 1]]
        at = f.w.line(self._top(self.parts[0].a)) - 1
        while at and re.match(r"//|/?\*|@", rows[at - 1].lstrip()):
            at -= 1
        new = [*self.text.split("\n"), ""]
        rows[at:at] = new
        was[at:at] = [was[at]] * len(new)
        return "\n".join(rows), was

    def _top(self, i: int) -> int:
        """Where the statement of the file begins that this lies in."""
        n = self.f.names
        while n.inside[i] >= 0:
            i = n.inside[i]
        while i and self.f.words[i - 1] != ";" and not n.ends(i):
            k = i - 1
            i = self.f.w.mate[k] if self.f.words[k] in (")", "]", "}") and self.f.w.mate.get(k, k) < k else k
        return i


def _free(name: str, taken: set[str]) -> str:
    n, one = 1, name
    while one in taken or one in names.EVERYWHERE or one in names._WORDS:
        n += 1
        one = f"{name}{n}"
    return one


def merge(text: str, ext: str, stays: Callable[[str], bool] = lambda name: False) -> tuple[str, list[dict]]:
    """The text with each of them once, and what was done: [{"name", "at": the lines where they stood, "saves"}]"""
    done: list[dict] = []
    was = [*range(1, text.count("\n") + 2)]
    seen = 0
    made: set[str] = set()
    while len(done) < MOST and seen < MANY and "\r" not in text:
        f = _File(text, ext)
        if not f.sure:
            break
        best, n = _best(f, stays, made)
        seen += n
        if best is None:
            break
        at = [was[p.first - 1] for p in best.parts]
        after, came = best.put(was)
        if len(shape.Words(after, ext).mate) % 2:
            break
        text, was = after, came
        made.add(best.name)
        done.append({"name": best.name, "at": at, "saves": best.saves})
    return text, done


def _best(f: _File, stays: Callable[[str], bool], made: set[str]) -> tuple[_Plan | None, int]:
    """The one that saves most, and how many places were looked at."""
    known: dict[tuple, int] = {}
    many: dict[int, int] = defaultdict(int)
    blocks = []
    for block in f.blocks():
        some = f.statements(*block)
        looks = [known.setdefault(tuple(x[0] for x in f.said[a : b + 1]), len(known)) for a, b in some]
        for x in looks:
            many[x] += 1
        blocks.append((block, some, looks))
    groups: dict[tuple, list[tuple]] = defaultdict(list)
    n = 0
    for block, some, looks in blocks:
        for a in range(len(some)):
            for b in range(a, min(len(some), a + LONGEST)):
                if many[looks[b]] < 2 or n > MANY:
                    break
                n += 1
                groups[tuple(looks[a : b + 1])].append((some[a][0], some[b][1], block, some[a : b + 1]))
    best: _Plan | None = None
    taken = set(f.words)
    for rows in groups.values():
        if len(rows) < 2:
            continue
        if made & {*f.words[rows[0][0] : rows[0][1]]}:
            continue  # one that calls one that calls one: nobody wants to read that
        lines = f.last_line(rows[0][1]) - f.w.line(rows[0][0]) + 1
        if (lines - 1) * (len(rows) - 1) < LEAST or rows[0][1] - rows[0][0] < WORDS:
            continue
        some = []
        for x in sorted(rows, key=lambda x: x[0]):
            p = _Part(f, *x)
            if (not some or p.a > some[-1].b) and p.can_move() and not stays(_over(f, p.a)):
                some.append(p)
        same: dict[tuple, list[_Part]] = defaultdict(list)
        for p in some:
            same[p.said()].append(p)
        for group in same.values():
            exact: dict[tuple, list[_Part]] = defaultdict(list)
            for p in group:
                exact[p.says].append(p)
            for one in [group, *(exact.values() if len(exact) > 1 else ())]:
                if len(one) < 2 or best and sum(p.lines - 1 for p in one) - one[0].lines - 3 <= best.saves:
                    continue
                plan = _Plan(one, taken)
                if plan.name and plan.saves >= LEAST and (best is None or plan.saves > best.saves):
                    best = plan
    return best, n


def _over(f: _File, i: int) -> str:
    """The name of what stands at the top of the file around this, as somebody may want to keep it as it is."""
    n = f.names
    while n.inside[i] >= 0:
        i = n.inside[i]
    while i > 0 and f.words[i - 1] != ";" and not n.ends(i):
        i -= 1
    some = [f.words[k] for k in range(i, min(i + 6, len(f.words))) if n.is_name(k) and f.words[k] != "async"]
    return some[0] if some else ""
