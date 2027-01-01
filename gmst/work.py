"""Work mode: what was written more than once in the scripts, tools and tests of a few repositories.

It answers three questions and keeps them apart, as they mean different things:
  same    how much of this file is also in that one? (the smaller, the cropped and the edited copy of a photo)
  helpers which function was written again and again, so that one of them could serve all?
  alike   which tests or tools seem to be about the same thing, though their code differs?

It reads what was committed, through git, and changes nothing. Deciding is up to the person, so with every file comes
what helps to decide: who uses it, when it last changed, and how often.
"""

from __future__ import annotations

import ast
import json
import math
import os
import re
import time
from array import array
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from collections.abc import Callable, Iterator
from functools import lru_cache

from . import git
from . import paths as P
from .scan import Cancelled, Progress

C_LIKE = {
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".mjs",
    ".cjs",
    ".mts",
    ".cts",
    ".dart",
    ".go",
    ".java",
    ".kt",
    ".kts",
    ".swift",
    ".rs",
    ".c",
    ".h",
    ".cc",
    ".cpp",
    ".hpp",
    ".cs",
    ".php",
    ".scala",
}
HASH_LIKE = {".py", ".sh", ".bash", ".zsh", ".rb", ".ps1", ".psm1"}
CODE = C_LIKE | HASH_LIKE
TEXT = CODE | {
    ".json",
    ".yml",
    ".yaml",
    ".toml",
    ".md",
    ".mdx",
    ".txt",
    ".rst",
    ".html",
    ".xml",
    ".gradle",
    ".cfg",
    ".ini",
    ".bat",
    ".cmd",
    ".arb",
    "",
}
MOST = 600_000  # bytes. A bigger one was made by a program
# Made by a program, brought in from elsewhere, or put away: a copy there is no news.
ASIDE = {
    "node_modules",
    "vendor",
    "third_party",
    "third-party",
    "dist",
    "build",
    "out",
    "coverage",
    "generated",
    "gen",
    "__generated__",
    "archive",
    "archives",
    "_archive",
    "_archives",
    "deprecated",
    "fixtures",
    "__fixtures__",
    "__snapshots__",
    "snapshots",
    "goldens",
    "testdata",
    "pods",
    "migrations_archive",
}
MADE = re.compile(
    r"(\.min|\.bundle|\.g|\.freezed|\.gen|\.generated|\.mocks|\.pb(\.\w+)?|\.d|_pb2|_pb2_grpc)\.\w+$|^generated[-_.]"
)
SAYS_MADE = re.compile(r"@generated|do not edit|auto-?generated|generated (by|from|file|code)", re.I)
TESTS = {
    "test",
    "tests",
    "__tests__",
    "spec",
    "specs",
    "e2e",
    "integration_test",
    "integration-tests",
    "test_driver",
    "testing",
    "__mocks__",
}
TEST = re.compile(r"[._-](test|spec|tests|e2e)\.\w+$|^test_.*\.py$|^conftest\.py$")
NAMED = re.compile(
    r"[a-z\d.](?:UI)?Tests$|^androidTest$"
)  # Xcode and Visual Studio name the folder after what it tests: RunnerTests, Shop.Tests
TOOLS = {
    "script",
    "scripts",
    "tool",
    "tools",
    "ci",
    "bin",
    "hack",
    "tasks",
    "ops",
    "hooks",
    "githooks",
    ".github",
    "utilities",
    "automation",
    "maintenance",
}

K = 12  # code words in a row that have to agree
BLOCK = 30  # and how many in one piece. A copy has long ones, the way tests are usually written has short ones
LEAST = 60  # code words. A shorter file says too little
SAME = 0.6  # how much of a file has to be in another one
RENAMED = 0.8  # and how much when only the names of its variables differ: short tests are often built the same way
MANY = 40  # what more files than this share is the way of the house, not a copy
MANY_JOBS = 400  # that may be the same, and are shown
MANY_HELPERS = 600  # and so many functions
FUNCTION = 45  # code words in a function that is worth naming
SMALL = 18  # a shorter one counts too when it has the same name and is the same in at least four files

_STRINGS = r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\''
_WORDS = r"[A-Za-z_$][\w$]*|\d[\w.]*|\n|[^\s\w]"
_TOKENS = {
    "c": re.compile(
        r"//[^\n]*|/\*[\s\S]*?\*/|'''[\s\S]*?'''|\"\"\"[\s\S]*?\"\"\"|`(?:\\.|[^`\\])*`|" + _STRINGS + "|" + _WORDS
    ),
    "hash": re.compile(r"<#[\s\S]*?#>|#[^\n]*|'''[\s\S]*?'''|\"\"\"[\s\S]*?\"\"\"|" + _STRINGS + "|" + _WORDS),
}
_TOKENS["ps"] = re.compile(
    _TOKENS["hash"].pattern.replace(_WORDS, r"[A-Za-z]+-[A-Za-z]\w*|" + _WORDS)
)  # Get-Item is one word
# What a file takes in from others says nothing about copying.
_IMPORTS = {
    "c": re.compile(
        r"^[ \t]*(?:import\b[^;'\"]*(?:'[^'\n]*'|\"[^\"\n]*\")[^;\n]*;?|import [\w.*]+;?|export\b[^;'\"=(]*\bfrom\s*['\"][^'\"\n]*['\"];?|package [\w.]+;?|"
        r"(?:const|let|var)\s+[\w{},:\s$]+=\s*require\([^)\n]*\)[^\n;]*;?|part (?:of )?['\"][^\n]*|using [\w.]+;|#include[^\n]*|['\"]use strict['\"];?)",
        re.M,
    ),
    "hash": re.compile(
        r"^[ \t]*(?:from\s+[\w.]+\s+import\s+(?:\([^)]*\)|[^\n]*)|import\s+[\w., \t]+(?: as \w+)?[^\n]*|source\s[^\n]*|require(?:_relative)?\s[^\n]*)",
        re.M,
    ),
}
_IMPORTS["ps"] = _IMPORTS["hash"]
_KEEP = set(
    "if else for while do switch case return break continue function class new try catch finally throw await async yield in of is as not and or def lambda with raise except elif pass "
    "true false null undefined None True False this self super typeof instanceof void final const let var static fi then done esac param begin process end foreach local".split()
)


def family(ext: str) -> str:
    return "c" if ext in C_LIKE else "ps" if ext in (".ps1", ".psm1") else "hash"


def _blank(m: re.Match) -> str:
    return "\n" * m.group().count("\n")


def tokens(text: str, ext: str) -> tuple[list[str], array]:
    """The words of the code and the line of each. Comments, layout, commas and what is taken in from other files are left out.
    What a string or a number says does not count: a copy is often the same code with another name in it."""
    kind = family(ext)
    words, lines, line = [], array("I"), 1
    for t in _TOKENS[kind].findall(_IMPORTS[kind].sub(_blank, text)):
        first = t[0]
        if first == "\n":
            line += 1
            continue
        if first in ",;":
            continue
        if len(t) > 1:
            if t.startswith(("//", "/*", "<#")) or first == "#" and kind != "c":
                line += t.count("\n")
                continue
            if first in "\"'`":
                words.append('"')
                lines.append(line)
                line += t.count("\n")
                continue
        elif first == "#" and kind != "c":
            continue
        words.append("0" if first.isdigit() else t)
        lines.append(line)
    return words, lines


# ---- which ones share code ----


class Pool:
    """Things made of words, and which of them share many in a row. Give the biggest first."""

    def __init__(
        self, k: int = K, block: int = 0, sure: Callable[[int, int, float], bool] = lambda part, whole, share: True
    ):
        self.k, self.block, self.sure, self.known, self.items = k, block, sure, {}, []
        self.samples = array("I")
        self.shelves = [array("Q") for _ in range(8)]  # one at a time in memory as a list

    def add(self, words: list[str], find: bool = True) -> int:
        known, me = self.known, len(self.items)
        ids = array("I", [known.setdefault(w, len(known)) for w in words])
        self.items.append(ids)
        if not find:
            return me
        some = {h for h in self._runs(ids) if not h & 3}  # a quarter is enough to find candidates
        self.samples.append(len(some))
        for h in some:
            self.shelves[h >> 2 & 7].append((h >> 5 & 0xFFFFFFFFFFF) << 20 | me)
        return me

    def _runs(self, ids: array) -> list[int]:
        return list(map(hash, zip(*(ids[i:] for i in range(self.k)))))

    @lru_cache(maxsize=400)  # noqa: B019 - a pool lives for one search
    def runs(self, at: int) -> frozenset[int]:
        return frozenset(self._runs(self.items[at]))

    def inside(self, part: int, whole: int) -> list[bool]:
        """Which words of this one are in a run that the other one has too."""
        there, ids = self.runs(whole), self.items[part]
        hit, until = [False] * len(ids), 0
        for i, h in enumerate(self._runs(ids)):
            if h in there:
                for j in range(max(i, until), i + self.k):
                    hit[j] = True
                until = i + self.k
        if self.block:
            at = 0
            while at < len(hit):
                end = at
                while end < len(hit) and hit[end]:
                    end += 1
                if 0 < end - at < self.block:
                    hit[at:end] = [False] * (end - at)
                at = end + 1
        return hit

    def share(self, part: int, whole: int) -> float:
        hit = self.inside(part, whole)
        return sum(hit) / len(hit) if hit else 0

    def pairs(
        self, least: float, cancelled: Callable[[], bool], progress: Progress = lambda **_: None
    ) -> dict[int, list[tuple[float, int]]]:
        """For each one, the smaller ones that are for a good part in it."""
        seen: Counter = Counter()
        for n, shelf in enumerate(self.shelves):
            if cancelled():
                raise Cancelled
            last, run = -1, []
            for x in (*sorted(shelf), 1 << 64):
                h, me = x >> 20, x & 0xFFFFF
                if h == last:
                    run.append(me)
                    continue
                if 1 < len(run) <= MANY:
                    # Every one against the biggest and against its neighbours. In a family that finds everybody, and it stays quick.
                    for i, b in enumerate(run[1:]):
                        seen[run[0], b] += 1
                        if i:
                            seen[run[i], b] += 1
                last, run = h, [me]
            self.shelves[n] = array("Q")
        near = defaultdict(list)
        for (a, b), shared in seen.items():
            if shared >= 3 and shared >= 0.4 * least * self.samples[b]:
                near[b].append((-shared, a))
        # Counting every shared run is slow, so only the likeliest ones are counted.
        ask = sorted((a, b) for b, some in near.items() for _, a in sorted(some)[:5])
        out = defaultdict(list)
        for n, (a, b) in enumerate(ask):
            if n % 50 == 0:
                if cancelled():
                    raise Cancelled
                progress(done=n, total=len(ask))
            if (s := self.share(b, a)) >= least and self.sure(b, a, s):
                out[a].append((s, b))
        return out

    def sets(
        self, least: float, cancelled: Callable[[], bool], both: bool = False, progress: Progress = lambda **_: None
    ) -> list[list[tuple[float, int]]]:
        """Each set: the biggest one, and those that are for a good part in it."""
        taken, out = set(), []
        for a, mates in sorted(self.pairs(least, cancelled, progress).items()):
            if a in taken:
                continue
            mine = [(s, b) for s, b in mates if b not in taken and (not both or self.share(a, b) >= least)]
            if mine:
                taken |= {b for _, b in mine}
                out.append([(1.0, a), *sorted(mine, key=lambda m: (-m[0], m[1]))])
        return out


# ---- functions ----


def nameless(words: list[str], a: int = 0, b: int | None = None) -> list[str]:
    """Without the names that a person makes up for variables. What is called stays, as that is what the code does."""
    return [
        w
        if w in _KEEP
        or not (w[0].isalpha() or w[0] in "_$")
        or words[i + 1 : i + 2] == ["("]
        or i
        and words[i - 1] == "."
        or "-" in w
        else "x"
        for i, w in enumerate(words[a:b], a)
    ]


def functions(text: str, ext: str, words: list[str], lines: array) -> list[tuple[str, int, int, list[str]]]:
    """(name, first line, last line, its words with the names of variables taken out)."""
    found = []
    if ext == ".py":
        try:
            import warnings

            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                tree = ast.parse(text)
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            return []
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                a, b = bisect_left(lines, node.lineno), bisect_right(lines, node.end_lineno)
                while a < b and words[a] != "(":
                    a += 1
                found.append((node.name, node.lineno, node.end_lineno, a, b))
    elif ext == ".go":
        found = _go(words, lines)
    else:
        rounds, curls, before = [], [], {}
        for i, w in enumerate(words):
            if w == "(":
                rounds.append(i)
            elif w == ")":
                before[i] = rounds.pop() if rounds else None
            elif w == "{":
                curls.append((i, _named(words, i, before)))
            elif w == "}" and curls:
                at, named = curls.pop()
                if named:
                    found.append((named[0], lines[named[1]], lines[i], named[1], i + 1))
    out = []
    for name, first, last, a, b in found:
        if b - a >= SMALL and name not in ("main", "constructor", "__init__", "noSuchMethod"):
            out.append((name, first, last, nameless(words, a, b)))
    return out


_OPEN = {"export", "default", "public", "private"}  # who may use it is not what it does


def _shape(text: list[str], words: list[str], lines: array, fn: tuple[str, int, int, list[str]]) -> int | None:
    """Two functions with the same one do the same, but for names and values. text: the lines, where how deep they stand says something."""
    name, first, last, some = fn
    a, b = bisect_left(lines, first), bisect_right(lines, last)
    if b - a > 2 * len(some) + 20:  # much more is on these lines
        return None
    out, seen, at = [], {}, 0
    for i in range(a, b):
        w = words[i]
        if text and lines[i] != at:
            at = lines[i]
            out.append(
                len(text[at - 1]) - len(text[at - 1].lstrip()) - len(text[first - 1]) + len(text[first - 1].lstrip())
            )
        if w == name:
            out.append("its name")
        elif w != "x" and nameless(words, i, i + 1) == [w]:
            out += [w] if w not in _OPEN else []
        else:
            out.append(seen.setdefault(w, len(seen)))
    return hash(tuple(out))


def _go(words: list[str], lines: array) -> list[tuple[str, int, int, int, int]]:
    """Go says func, so what a function gives back does not matter: func (s *Shop) Rows(text string) ([][]string, error) {"""
    ends, open_ = {}, []
    for i, w in enumerate(words):
        if w in ("(", "{"):
            open_.append(i)
        elif w in (")", "}") and open_:
            ends[open_.pop()] = i
    out = []
    for i, w in enumerate(words):
        if w != "func":
            continue
        name = ends.get(i + 1, len(words)) + 1 if words[i + 1 : i + 2] == ["("] else i + 1
        start = name + 1
        if words[start : start + 1] == ["["]:  # func Map[T any](…)
            start = next(
                (j + 1 for j in range(start, min(len(words), start + 60)) if words[j : j + 2] == ["]", "("]), start
            )
        if start not in ends or words[start] != "(" or not words[name].isidentifier():
            continue
        body = ends[start] + 1
        while body < len(words) and (words[body] != "{" or words[body - 1] in ("interface", "struct")):
            if words[body] == "func" and words[body + 1 : body + 2] != ["("]:
                body = len(words)  # the next one began, so this one has no body
                break
            body = ends.get(body, body) + 1
        if body in ends:
            out.append((words[name], lines[i], lines[ends[body]], start, ends[body] + 1))
    return out


_AFTER = {
    "{",
    ":",
    "=",
    "=>",
    "-",
    "async",
    "sync",
    "throws",
    "where",
    "override",
    "noexcept",
    "error",
    "(",
    "string",
    "bool",
    "int",
}


def _named(words: list[str], at: int, before: dict[int, int | None]) -> tuple[str, int] | None:
    """The name of the function whose body starts here, and where its list of parameters starts."""
    i = at - 1
    if i >= 0 and words[i] == "=>" or i >= 1 and words[i] == ">" and words[i - 1] == "=":
        i -= 1 if words[i] == "=>" else 2
    if i >= 1 and words[i - 1] == "function":  # PowerShell and the shell: function name {
        return words[i], i
    for _ in range(14):  # past the type of what it gives back
        if i < 0 or words[i] in ("{", "}"):
            return None
        if words[i] == ")":
            if i < at - 1 and words[i + 1] not in _AFTER or words[i + 1 : i + 3] == [":", "{"]:
                return None  # a call, and then something else
            break
        i -= 1
    else:
        return None
    start = before.get(i)
    if start is None or start < 1:
        return None
    name, j = words[start - 1], start - 1
    if name in ("async", "=", "function", ":", "*") or name == ">":
        while j >= 0 and words[j] in ("async", "function", "*", "="):
            j -= 1
        # const name = (…) => {    name: (…) => {    const name: Type = (…) => {
        for back in range(j, max(-1, j - 8), -1):
            if words[back] in ("const", "let", "var", "final"):
                return (words[back + 1], start) if back < j + 1 and words[back + 1] not in "{[" else None
        return (words[j - 1], start) if j >= 1 and words[j] == ":" and words[j - 1].isidentifier() else None
    return (
        (name, start)
        if (name.replace("-", "_").isidentifier() or name[0] == "$")
        and name not in _KEEP | {"import", "require", "it", "test", "describe", "group"}
        else None
    )


# ---- what it is about ----

_TITLES = re.compile(
    r"\b(?:it|test|describe|group|testWidgets|context|scenario|Describe|It)(?:\.\w+)*[ \t]{0,9}\(?\s{0,99}(['\"`])((?:\\.|(?!\1)[^\\\n])*)\1"
)
_PY_TITLES = re.compile(r"^[ \t]*(?:async )?def (test_\w+)|^class (Test\w+)", re.M)
_FROM = re.compile(r"(?:\bfrom|\bimport|\brequire\(|\bmock\(|\bimport\()\s*['\"]([^'\"\n]+)['\"]")
_PY_FROM = re.compile(r"^\s*(?:from\s+([\w.]+)\s+import\s+(\([^)]{0,6000}\)|[\w, ]+)|import\s+([\w.]+))", re.M)


def _taken(names: str) -> list[str]:
    """The names behind “import”, also when they stand in brackets on lines of their own."""
    return [w.split()[0] for w in re.sub(r"#[^\n]*", "", names).strip("()").split(",") if w.strip()]


_SAID = re.compile(r"['\"`]([\w@$][\w./:@-]{5,60})['\"`]")
_COMMENT = re.compile(r"^\s*(?://+|/?\*+|#+)\s?(.*)$", re.M)
_SPLIT = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")
_DULL = set(
    "the a an and or of to in on is are be it its this that with for from by as at when if not no does do should will can must has have was were than then into only all any each one two "
    "test tests spec unit use uses used using returns return given returned script scripts tool tools file files run runs index main helper helpers utils util src lib test_ e2e integration "
    "node npx pnpm npm usage options default true false none null error errors value values name names new get set add make true com http https www const type string number".split()
)


def about(path: str, text: str, ext: str, role: str) -> dict[str, float]:
    """What a test or a tool is for, and how much each thing says. → a file it takes in, = the name of one test, “ a name it uses."""
    out: dict[str, float] = {}

    def title(words: str) -> None:
        say(words, 1)
        whole = " ".join(w.lower() for w in _SPLIT.findall(words))
        if whole.count(" ") >= 2:
            out["=" + whole] = 1.5

    def say(words: str, much: float, mark: str = "") -> None:
        for w in _SPLIT.findall(words):
            w = w.lower()
            w = w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w
            if len(w) > 2 and w not in _DULL and not w.isdigit():
                out[mark + w] = max(out.get(mark + w, 0), much)

    stem = os.path.basename(path).split(".")[0]
    say(stem, 1.5)
    if role == "test":
        for m in _TITLES.finditer(text):
            title(m[2])
        for m in _PY_TITLES.finditer(text) if ext == ".py" else ():
            title((m[1] or m[2]).removeprefix("test_"))
        for s in subjects(path, text, ext):
            out["→" + s] = 2
    else:
        head = " ".join(m[1] for m in _COMMENT.finditer(text[:3000]))
        doc = re.match(r"(?:#![^\n]*\n)?\s*(?:\"\"\"|''')([\s\S]*?)(?:\"\"\"|''')", text)
        say((doc[1] if doc else head)[:900], 1)
        for s in set(_SAID.findall(text)):
            out["“" + s.lower()] = 1
    return out


def subjects(path: str, text: str, ext: str) -> set[str]:
    """The files that a test takes in, as far as they are its own project's: that is what it tests."""
    out = set()
    if ext == ".py":
        for m in _PY_FROM.finditer(text):
            out |= {f"{m[1]}.{w}" for w in _taken(m[2])} if m[1] else {m[3]}
        return {
            s
            for s in out
            if s.split(".")[0]
            not in (
                "os",
                "sys",
                "re",
                "json",
                "pathlib",
                "pytest",
                "typing",
                "__future__",
                "unittest",
                "collections",
                "datetime",
                "subprocess",
                "time",
            )
        }
    for s in _FROM.findall(text):
        if s.startswith("."):
            s = os.path.normpath(os.path.join(os.path.dirname(path), s)).replace(os.sep, "/")
        elif s.startswith(("@/", "~/")):
            s = "src/" + s[2:]
        elif not s.startswith(("src/", "package:")):
            continue
        if s.startswith(("package:flutter", "package:test", "package:mock")) or re.search(
            r"(^|/)(test|tests|mocks?|fixtures?|helpers?|setup|support)(/|$)", s
        ):
            continue
        out.add(re.sub(r"\.(js|ts|tsx|jsx|mjs|dart)$", "", s))
    return out


def _alike(
    files: list[dict], cancelled: Callable[[], bool], least: float
) -> list[tuple[float, int, int, list[str], list[int]]]:
    """Pairs that are about the same thing. Rare words say the most. Last: how many tests have the same name, of how many in the one with fewer."""
    seen = Counter(w for f in files for w in f["about"])
    total = len(files)
    rare = {w: math.log(total / n) for w, n in seen.items() if 1 < n <= max(8, total // 40)}
    of, long = defaultdict(list), []
    for i, f in enumerate(files):
        # Its length counts every word it has, also those that nobody else has: that is what makes it different.
        long.append(math.sqrt(sum((v * math.log(total / seen[w])) ** 2 for w, v in f["about"].items())) or 1)
        for w, v in f["about"].items():
            if w in rare:
                of[w].append((i, v * rare[w]))
    sums: dict[tuple[int, int], float] = defaultdict(float)
    for some in of.values():
        for x, (i, a) in enumerate(some):
            for j, b in some[x + 1 :]:
                sums[i, j] += a * b
    if cancelled():
        raise Cancelled
    out = []
    for (i, j), s in sums.items():
        close = s / long[i] / long[j]
        if close >= least:
            both = sorted(
                (w for w in files[i]["about"].keys() & files[j]["about"].keys() if w in rare),
                key=lambda w: (-rare[w] * files[i]["about"][w], w),
            )
            takes, names, words = (
                [w for w in both if w[0] == "→"],
                [w for w in both if w[0] == "="],
                [w for w in both if w[0] not in "→="],
            )
            # Two tests of one file are normal. They have to say something of the same kind about it too.
            if (
                (takes and (len(names) >= 2 or len(names) + len(words) >= 4))
                if files[i]["role"] == "test"
                else len(words) >= 3
            ):
                named = [{w for w in files[x]["about"] if w[0] == "="} for x in (i, j)]
                out.append(
                    (close, i, j, takes[:3] + names[:5] + words[:6], [len(named[0] & named[1]), min(map(len, named))])
                )
    # No file in more than a few of them, or one family fills the page.
    out.sort(key=lambda p: (-p[0], p[1], p[2]))
    often: Counter = Counter()
    kept = []
    for p in out:
        if often[p[1]] < 2 and often[p[2]] < 2:
            often.update(p[1:3])
            kept.append(p)
    return kept


# ---- who uses it ----

_MENTION = re.compile(r"(?:(?<![\w./])(?:\.{1,2}/){1,20})?[\w@~$][\w./@~$-]*")
_CI = re.compile(
    r"^\.github/|(^|/)(\.gitlab-ci\.yml|azure-pipelines\.yml|Jenkinsfile|bitbucket-pipelines\.yml|codemagic\.yaml)$|^\.circleci/"
)
_RUNS = {
    "package.json",
    "makefile",
    "justfile",
    "taskfile.yml",
    "pubspec.yaml",
    "pyproject.toml",
    "firebase.json",
    "tox.ini",
    "lefthook.yml",
    ".pre-commit-config.yaml",
    "procfile",
    "dockerfile",
    "melos.yaml",
    "turbo.json",
}


def _user(path: str, ext: str) -> str:
    name = path.rsplit("/", 1)[-1].lower()
    return (
        "ci"
        if _CI.search(path)
        else "run"
        if name in _RUNS or "/.husky/" in f"/{path}"
        else "docs"
        if ext in (".md", ".mdx", ".txt", ".rst", ".html")
        else "code"
        if ext in CODE
        else "data"
    )


def _wanted(targets: list[str]) -> dict[str, list[str]]:
    """The last part of a mention, with and without its ending, and the files it may mean."""
    out = defaultdict(list)
    for p in targets:
        name = p.rsplit("/", 1)[-1]
        out[name].append(p)
        out[name.rsplit(".", 1)[0]].append(p)
    return out


def _mentions(path: str, text: str, ext: str, wanted: dict[str, list[str]]) -> set[str]:
    """Which of the wanted files does this one name? A plain word is not enough: it needs its ending, or a path."""
    out = set()
    for m in set(_MENTION.findall(text)) | (
        set(_MENTION.findall(re.sub(r"\\+", "/", text))) if "\\" in text else set()
    ):
        m = m.rstrip(".")
        last = m.rsplit("/", 1)[-1]
        if last not in wanted and ext in C_LIKE and last.endswith(".js"):
            last = last[:-3]  # TypeScript names the file it will become
        if last not in wanted:
            continue
        above = m.split("/")[-2] if "/" in m else ""
        for p in wanted[last]:
            whole = p.endswith("/" + last) or p == last
            if not whole and "/" not in m:
                continue
            if not whole and m.startswith("."):  # “./report” is the one beside this file, and no other one
                if os.path.normpath(os.path.join(os.path.dirname(path), m)).replace(os.sep, "/") == p.rsplit(".", 1)[0]:
                    out.add(p)
                continue
            some = [q for q in wanted[last] if whole == (q.endswith("/" + last) or q == last)]
            if (
                len(some) == 1
                or p.split("/")[-2:-1] == [above]
                or os.path.normpath(os.path.join(os.path.dirname(path), m)).replace(os.sep, "/")
                in (p, p.rsplit(".", 1)[0])
            ):
                out.add(p)
    if ext == ".py":
        for m in _PY_FROM.finditer(text):
            for name in [m[1].split(".")[-1], *_taken(m[2])] if m[1] else [m[3].split(".")[-1]]:
                out |= {p for p in wanted.get(name, ()) if p.endswith(f"/{name}.py") or p == f"{name}.py"}
    out.discard(path)
    return out


# So many projects have a file of this name that it says nothing about which one is meant.
EVERYWHERE = {
    "index",
    "main",
    "utils",
    "util",
    "helpers",
    "helper",
    "common",
    "constants",
    "types",
    "config",
    "setup",
    "cli",
    "run",
    "shared",
    "lib",
    "mod",
    "app",
    "test",
    "conftest",
    "__init__",
    "__main__",
}


class Others:
    """Which file of another repository does a text name? A bare name is only enough when no two files at other places have it, and none in the repository of the text."""

    def __init__(self, folders: list[str], targets: list[list[str]], names: list[set[str]]):
        """Of each repository: its folder, the files that count, and the last part of the name of every file."""
        self.folders, self.names, self.of = (
            [f.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1].lower() for f in folders],
            names,
            defaultdict(list),
        )
        for at, some in enumerate(targets):
            for p in some:
                if "." in (last := p.rsplit("/", 1)[-1]):
                    self.of[last].append((at, p))

    def named(self, at: int, text: str) -> set[tuple[int, str]]:
        out = set()
        for m in set(_MENTION.findall(re.sub(r"\\+", "/", text) if "\\" in text else text)):
            *above, last = m.rstrip(".").split("/")
            if not (some := self.of.get(last)):
                continue
            low = [x.lower() for x in above]
            sure = [
                (r, p)
                for r, p in some
                if r != at
                and self.folders[r] != self.folders[at]
                and self.folders[r] in low
                and (p.split("/")[-2:-1] or low[-1:]) == above[-1:]
            ]
            if sure:
                out |= set(sure)
            elif (
                len({p for _, p in some}) == 1
                and last not in self.names[at]
                and last.split(".")[0].lower() not in EVERYWHERE
            ):  # one, or the same one in two folders of one project
                out |= set(some)
        return out


# A name that is put together while the program runs: "check-$name.ps1", `steps/${step}.ts`, f"{kind}_report.py", scripts/checks/*.sh
_HOLES = r"\$\{[^{}\n]{1,60}\}|\$\([^()\n]{1,60}\)|\$\w+|\{[^{}\n]{0,60}\}|%[sd]|\*+"
_PIECES = re.compile(r"(?:[\w@~/.\\-]+|" + _HOLES + ")+")
_HOLE = re.compile(_HOLES)


def _put_together(path: str, text: str, wanted: dict[str, list[str]], known: dict) -> set[str]:
    """Which of the wanted files could a name mean that this file puts together from parts? Only a guess, as nothing is run.

    It needs enough of the name to go by, or the folder. What fits very many files is a rule about all of them, not a use of one."""
    out, here, asked = set(), os.path.dirname(path), set()
    for m in set(_PIECES.findall(text)):
        if len(m) > 300 or not _HOLE.search(m):
            continue
        *above, last = _HOLE.sub("\0", m).replace("\\", "/").split("/")
        stem, ext = os.path.splitext(last)
        if "\0" not in stem or ext.lower() not in CODE:
            continue
        near = above[-1] if above else ""
        enough = sum(map(str.isalnum, re.sub(r"test|spec|e2e|\0", "", stem, flags=re.I))) >= 4
        whole = False  # is it the whole path of the folder, or only its name?
        if near in ("", ".", "..") or "\0" in near:
            if enough:
                near = ""
            elif near in (".", "..") and "\0" not in "".join(above):
                near, whole = os.path.normpath(os.path.join(here, *above)).replace(os.sep, "/"), True
            else:
                continue
        asked.add((last, near, whole))
    for key in sorted(asked)[:300]:  # a file with more of them than that was not written by a person
        if key not in known:
            last, near, whole = key
            pieces = last.split("\0")
            fits = {
                p
                for w, some in wanted.items()
                if _fits(pieces, w)
                for p in some
                if not near or (os.path.dirname(p) == near if whole else p.split("/")[-2:-1] == [near])
            }
            known[key] = fits if len(fits) <= MANY else set()
        out |= known[key]
    out.discard(path)
    return out


def _fits(pieces: list[str], name: str) -> bool:
    """Whether the name is these pieces in this order, with at least one letter between any two. In one pass, whatever the pieces are."""
    first, last = pieces[0], pieces[-1]
    if not name.startswith(first) or not name.endswith(last):
        return False
    at, end = len(first), len(name) - len(last)
    for piece in pieces[1:-1]:
        at = name.find(piece, at + 1, end)
        if at < 0:
            return False
        at += len(piece)
    return at + 1 <= end


# ---- the other folders of a repository ----

STATES = {
    "here": "Its last commit is only on this computer",
    "shared": "Its last commit was on the server at the last fetch, but not in the main version. Some teams merge in a way that looks like this",
    "main": "Its last commit is in the main version",
    "gone": "There is no folder at its place. If it was on another drive, connect that first",
    "unknown": "Nothing can be said about it from here",
}
CARE = "Look in a folder before you remove it. Changes that were not committed, and files that the repository ignores, such as a .env with keys, are not looked at here."


def worktrees(repo: str) -> list[dict] | None:
    """The other folders that a repository is checked out in, and whether the last commit of each is anywhere else. None when git does not answer.

    This is about that one commit. What was changed and not committed, stashed or left behind by a rebase is not looked for,
    so nothing here says that a folder can go."""
    trees = git.worktrees(repo)
    if trees is None:
        return None
    ids, line = sorted({t["commit"] for t in trees if t["commit"]}), git.main_line(repo)
    when, on_server = git.dates(repo, ids), git.within(repo, ids, "--remotes")
    in_main = git.within(repo, ids, line) if line else set()
    for t in trees:
        c, there = t.pop("commit"), t.pop("there")
        t["last"] = max(when.get(c, 0), t.pop("touched"))
        t["state"] = (
            "gone"
            if there is False
            else "unknown"
            if there is None or c not in when
            else "main"
            if c in in_main
            else "shared"
            if c in on_server
            else "here"
        )
    order = list(STATES)
    return sorted(trees, key=lambda t: (order.index(t["state"]), t["last"], t["path"]))


# ---- the search ----


def role(path: str) -> str:
    parts = path.lower().split("/")
    if TEST.search(parts[-1]) or TESTS & set(parts[:-1]) or any(map(NAMED.search, path.split("/")[:-1])):
        return "test"
    some = TOOLS & set(parts[:-1])
    if some == {"hooks"} and re.search(
        r"(?:^|/)use[A-Z-][^/]*$|\.[jt]sx$", path
    ):  # hooks/useBeds.ts belongs to a page, and not to git
        return "product"
    return "tool" if some else "product"


def pressed(text: str) -> bool:
    """Was this put together by a build, in a few very long lines? Nobody writes or mends that by hand."""
    return len(text) > 5_000 and len(text) > 500 * (text.count("\n") + 1)


def aside(path: str) -> bool:
    parts = path.lower().split("/")
    return (
        bool(ASIDE & set(parts[:-1]))
        or bool(MADE.search(parts[-1]))
        or any(p.startswith(("generated", "vendor")) or p[0] == "." and p != ".github" for p in parts[:-1] if p)
    )


def _file() -> str:
    return str(P.home() / "work.sqlite")


def _db():
    import sqlite3

    db = sqlite3.connect(_file(), timeout=30)
    db.execute("CREATE TABLE IF NOT EXISTS kept(name TEXT PRIMARY KEY, value TEXT)")
    return db


def load(name: str, default=None):
    from contextlib import closing

    with closing(_db()) as db:
        row = db.execute("SELECT value FROM kept WHERE name=?", (name,)).fetchone()
    return json.loads(row[0]) if row else default


def save(name: str, value) -> None:
    from contextlib import closing

    with closing(_db()) as db, db:
        db.execute(
            "INSERT OR REPLACE INTO kept VALUES(?,?)",
            (name, json.dumps(value, ensure_ascii=False).encode("utf-8", "replace").decode("utf-8")),
        )  # half a letter cannot be saved


def repositories(folder: str) -> list[str]:
    """This repository, or those right inside this folder."""
    if (own := git.top(folder)) and os.path.normcase(own) == os.path.normcase(os.path.realpath(folder)):
        inner = []
    else:
        own, inner = None, []
    try:
        with os.scandir(folder) as it:
            inner = sorted(
                e.path
                for e in it
                if e.is_dir(follow_symlinks=False)
                and not P.is_door(e)
                and os.path.lexists(g := os.path.join(e.path, ".git"))
                and not git.refused(e.path)
                and os.path.isdir(g)
            )
    except OSError:
        pass
    # A folder can be a repository and hold others. Then each of them is one.
    return [str(p) for p in ([own] if own else []) + inner] or ([git.top(folder)] if git.top(folder) else [])


def find(
    repos: list[dict],
    products: bool = False,
    progress: Progress = lambda **_: None,
    cancelled: Callable[[], bool] = lambda: False,
    remember: bool = True,
) -> dict:
    """repos: [{"path": …, "version": "HEAD"}]. products: the code of the product too, not only scripts, tools and tests. remember: it is kept as the last look, and the answer is short."""
    if not repos:
        raise ValueError("Choose at least one repository first.")
    began, files, left, trees, silent = time.time(), [], Counter(), [], []
    names = _short([r["path"] for r in repos])
    all_of = []
    for at, repo in enumerate(repos):
        progress(stage=f"Asking git what is in {names[at]}")
        all_of.append(git.files(repo["path"], repo["version"]))
    abroad, away = None, Counter()  # how many files of other repositories name it
    if len(repos) > 1:
        abroad = Others(
            [r["path"] for r in repos],
            [
                [
                    p
                    for p, _, _ in every
                    if os.path.splitext(p)[1].lower() in CODE and (products or role(p) != "product") and not aside(p)
                ]
                for every in all_of
            ],
            [{p.rsplit("/", 1)[-1] for p, _, _ in every} for every in all_of],
        )
    for at, repo in enumerate(repos):
        progress(stage=f"Asking git about {names[at]}")
        every = all_of[at]
        past = git.history(repo["path"], repo["version"])
        others = worktrees(repo["path"])
        trees += [{"repo": at} | t for t in others or []]
        if others is None:
            silent.append(names[at])
        mine, others = [], []
        for path, blob, size in every:
            ext = os.path.splitext(path)[1].lower()
            if ext not in TEXT or size > MOST:
                continue
            what = role(path)
            if ext in CODE and (what != "product" or products):
                if aside(path):
                    left["made by a program or put away"] += 1
                elif size > 100:
                    mine.append((path, blob, ext, what))
                    continue
            others.append((path, blob, ext))
        wanted, used = _wanted([m[0] for m in mine]), defaultdict(Counter)
        whole_names, known = {}, {}  # each file once, by its name with the ending
        for m in mine:
            whole_names.setdefault(m[0].rsplit("/", 1)[-1], []).append(m[0])
        want = [*((p, b, e, w) for p, b, e, w in mine), *((p, b, e, "") for p, b, e in others)]
        for i, ((path, _, ext, what), raw) in enumerate(zip(want, git.read(repo["path"], [w[1] for w in want]))):
            if i % 200 == 0:
                if cancelled():
                    raise Cancelled
                progress(stage=f"Reading {names[at]}", done=i, total=len(want), at=path)
            text = raw.decode("utf-8", "replace").replace("\r\n", "\n")
            if abroad and not aside(path) and _user(path, ext) != "docs":  # a document that names it does not start it
                away.update(abroad.named(at, text))
            for p in _mentions(path, text, ext, wanted):
                used[p][("test" if role(path) == "test" else _user(path, ext)) if not aside(path) else "data"] += 1
            if not aside(path) and _user(path, ext) in ("ci", "run", "code"):
                for p in _put_together(path, text, whole_names, known):
                    used[p]["maybe"] += 1
            if not what:
                continue
            if SAYS_MADE.search(text[:600]):
                left["made by a program or put away"] += 1
                continue
            words, lines = tokens(text, ext)
            rows = text.split("\n") if ext == ".py" else []
            if len(words) < LEAST:
                left["too short to compare"] += 1
                continue
            last, times = past.get(path, (0, 0))
            files.append(
                {
                    "repo": at,
                    "path": path,
                    "blob": want[i][1],
                    "ext": ext,
                    "role": what,
                    "lines": text.count("\n") + 1,
                    "code": len(set(lines)),
                    "last": last,
                    "times": times,
                    "words": words,
                    "at": lines,
                    "about": about(path, text, ext, what),
                    "functions": [(*fn, _shape(rows, words, lines, fn)) for fn in functions(text, ext, words, lines)],
                }
            )
        for f in files:
            if f["repo"] == at:
                f["used"] = dict(used.get(f["path"], {}))
    for f in files:
        if n := away[f["repo"], f["path"]]:
            f["used"]["away"] = n
    files.sort(key=lambda f: (-len(f["words"]), f["repo"], f["path"]))

    progress(stage="Comparing the files")
    exact = Pool(block=BLOCK)
    pool = Pool(block=BLOCK, sure=lambda part, whole, share: share >= RENAMED or exact.share(part, whole) >= SAME)
    for f in files:
        exact.add(f["words"], find=False)
        pool.add(nameless(f.pop("words")))
        f.pop("at")
    sets = pool.sets(SAME, cancelled, progress=lambda **kw: progress(stage="Comparing the files", **kw))
    family_of = {b: n for n, s in enumerate(sets) for _, b in s}
    same = [
        {"items": [{"file": b, "in": round(s, 3), "of": round(pool.share(a, b), 3) if b != a else 1} for s, b in found]}
        for found in sets
        for a in [found[0][1]]
    ]
    for s in same:
        s["again"] = sum(round(files[i["file"]]["code"] * i["in"]) for i in s["items"][1:])
    same.sort(key=lambda s: -s["again"])

    progress(stage="Looking for functions written twice")
    unread: list[str] = []  # what people decided to keep, but the file that says so is broken
    helpers, every = _helpers(
        files, family_of, lambda **kw: progress(stage="Looking for functions written twice", **kw), cancelled
    )
    jobs = _jobs(repos, names, files, family_of, every, products, unread, progress, cancelled)
    apart = [x for x in jobs or () if x["apart"]]
    jobs = jobs and [x for x in jobs if not x["apart"]]
    progress(stage="Looking for tests and tools about the same thing")
    pairs = []
    for what, least in (("test", 0.5), ("tool", 0.42)):
        some = [i for i, f in enumerate(files) if f["role"] == what]
        for close, i, j, both, named in _alike([files[i] for i in some], cancelled, least):
            a, b = some[i], some[j]
            if family_of.get(a, -a - 1) != family_of.get(b, -b - 1):
                pairs.append({"items": [a, b], "close": round(close, 3), "both": both, "named": named})
    pairs.sort(key=lambda p: -p["close"])

    used_files = sorted(
        {i["file"] for s in same for i in s["items"]}
        | {p for h in (*helpers, *(jobs or ()), *apart) for p, *_ in h["places"]}
        | {i for p in pairs for i in p["items"]}
    )
    new = {old: k for k, old in enumerate(used_files)}
    for s in same:
        for i in s["items"]:
            i["file"] = new[i["file"]]
    for h_ in (*helpers, *(jobs or ()), *apart):
        h_["places"] = [[new[p], *rest] for p, *rest in h_["places"]]
    for p in pairs:
        p["items"] = [new[i] for i in p["items"]]
    counts = Counter(f["role"] for f in files)
    out = {
        "at": time.time(),
        "took": round(time.time() - began, 1),
        "repos": [r | {"name": names[i], "commit": git.commit(r["path"], r["version"])} for i, r in enumerate(repos)],
        "products": products,
        "counts": dict(counts),
        "code": sum(f["code"] for f in files),
        "left": dict(left),
        "files": [{k: v for k, v in files[i].items() if k not in ("about", "functions")} for i in used_files],
        "same": same,
        "helpers": helpers,
        "twice": (jobs or [])[:MANY_JOBS],
        "apart": apart[:MANY_JOBS],
        "alike": pairs[:400],
        "trees": trees,
        "silent": silent,
        "unread": unread,
        "states": STATES,
        "care": CARE,
        "all": {
            "helpers": len(every),
            "twice": None if jobs is None else len(jobs),
            "apart": len(apart),
            "alike": len(pairs),
        },
        "again": sum(h["again"] for h in every),
    }
    from . import sets as what

    progress(stage="Working out what to do")
    what.judge(out, cancelled)
    out["same"].sort(key=lambda s: s["do"]["after"] - s["do"]["before"])  # what saves the most comes first
    if not remember:
        return out
    save("found", out)
    return {k: out[k] for k in ("took", "counts", "left")} | {
        "same": len(same),
        "helpers": len(every),
        "twice": len(jobs or ()),
        "alike": len(pairs),
        "trees": len(trees),
    }


def _helpers(
    files: list[dict], family_of: dict[int, int], progress: Progress, cancelled: Callable[[], bool]
) -> tuple[list[dict], list[dict]]:
    """Functions that are in more than one file: the ones that matter most, and all of them.
    Copies of one whole file count as one, as that was said already."""
    all_ = [(i, *fn) for i, f in enumerate(files) for fn in f.pop("functions")]
    all_.sort(key=lambda x: (-len(x[4]), x[0], x[2]))
    pool, big = Pool(8), []
    small = defaultdict(list)
    for x in all_:
        if len(x[4]) >= FUNCTION:
            pool.add(x[4])
            big.append(x)
        else:
            small[x[1], tuple(x[4])].append(x)
    groups = [[(big[b], s) for s, b in found] for found in pool.sets(0.8, cancelled, both=True, progress=progress)]
    groups += [[(x, 1.0) for x in some] for some in small.values() if len(some) >= 4]
    out = []
    for g in groups:
        homes = {family_of.get(x[0], -x[0] - 1) for x, _ in g}
        if len(homes) < 2 or len({x[0] for x, _ in g}) < (2 if len(g[0][0][4]) >= FUNCTION else 4):
            continue
        # The one to keep: in a file that others already take from, and that is not a test.
        places = sorted(
            ([x[0], x[1], x[2], x[3], round(s, 3)] for x, s in g),
            key=lambda p: (
                files[p[0]]["role"] == "test",
                -sum(files[p[0]]["used"].get(k, 0) for k in ("code", "test", "away")),
                -p[4],
                files[p[0]]["path"],
            ),
        )
        # Of the copies of one whole file only one counts here: the others are under “Same code”.
        long = list({family_of.get(p[0], -p[0] - 1): p[3] - p[2] + 1 for p in places}.values())
        called = Counter(p[1] for p in places)
        out.append(
            {
                "name": called.most_common(1)[0][0],
                "names": sorted(called, key=lambda n: (-called[n], n)),
                "places": places,
                "files": len({p[0] for p in places}),
                "again": sum(p[3] - p[2] + 1 for p in places) - max(long),
                "even": len({x[5] for x, _ in g}) == 1
                and g[0][0][5] is not None,  # the same everywhere, but for names and values
            }
        )
    # Three lines in forty places are worth less than one long function in two.
    out.sort(key=lambda h: (-h["again"] * min(1, h["again"] / max(1, h["files"] - 1) / 12), h["name"]))
    return [h | {"places": [[*p] for p in h["places"]]} for h in out[:MANY_HELPERS]], out


NOT_ASKED = "Jobs that may be done twice were not looked for. That needs the language model, which is a part of the downloads. With it here, look again: gmst first PATH"


def asked(found: dict) -> bool:
    """Did that look search for the same job in other code? Not without the language model, and not in an older version."""
    return found.get("all", {}).get("twice") is not None


def _job(places: list, sure: float, apart: bool) -> dict:
    """One finding: the same job in these places."""
    called, long = Counter(p[1].rsplit(".", 1)[-1] for p in places), [p[3] - p[2] + 1 for p in places]
    return {
        "name": called.most_common(1)[0][0],
        "names": sorted(called, key=lambda n: (-called[n], n)),
        "places": places,
        "files": len({p[0] for p in places}),
        "again": sum(long) - max(long),
        "sure": sure,
        "apart": apart,
    }


def _split(places: list, sure: float, files: list[dict], alone: list[set[str]]) -> list[dict]:
    """One finding, or more when some of these places are in programs that are built apart: one of each program that has to keep in step, and those that can share it."""
    from . import twice

    parts: dict[tuple, list] = defaultdict(list)
    for p in places:
        f = files[p[0]]
        parts[f["repo"], twice.program(f["path"], alone[f["repo"]])].append(p)
    if len(parts) <= len({repo for repo, _ in parts}):
        return [_job(places, sure, False)]
    return [
        _job([some[0] for some in parts.values()], sure, True),
        *(_job(some, sure, False) for some in parts.values() if len(some) > 1),
    ]


def _jobs(
    repos: list[dict],
    names: list[str],
    files: list[dict],
    family_of: dict[int, int],
    helpers: list[dict],
    products: bool,
    unread: list[str],
    progress: Progress,
    cancelled: Callable[[], bool],
) -> list[dict] | None:
    """The same job in other code, or None when that cannot be asked. What is on the list of copies already is left out."""
    from . import before, keep, meaning, twice

    if not meaning.ready():
        return None
    looks = [before.look(r["path"], r["version"], progress, cancelled) for r in repos]
    at, copies = {(f["repo"], f["path"]): i for i, f in enumerate(files)}, defaultdict(list)
    for k, h in enumerate(helpers):
        for i, _, a, b, _ in h["places"]:
            copies[i].append((a, b, k))

    def told(x: list, y: list) -> bool:
        here, there = ({k for a, b, k in copies[p[0]] if a <= p[3] and p[2] <= b} for p in (x, y))
        return bool(here & there) or family_of.get(x[0], -x[0] - 1) == family_of.get(y[0], -y[0] - 1)

    stays = []
    for r, called in zip(repos, names):
        try:
            stays.append(keep.read(r["path"], r["version"]))
        except ValueError as e:
            stays.append([])
            unread.append(f"{called}: {e}")
    pairs, there = (
        [],
        [{path: blob for path, blob, _ in git.files(r["path"], x["commit"])} for r, x in zip(repos, looks)],
    )

    def read(i: int, paths: list[str]) -> Iterator[str]:
        blobs = there[i]
        ids = [blobs[path] for path in paths]
        return (x.decode("utf-8", "replace").replace("\r\n", "\n") for x in git.read(repos[i]["path"], ids))

    for p in twice.find(looks, read, products, progress, cancelled):
        some = [
            [at[r, e["path"]], e["name"], e["line"], e["end"], p["sure"]]
            for r, e in p["items"]
            if (r, e["path"]) in at and keep.why(stays[r], e["path"], e["name"]) is None
        ]
        if len(some) == 2 and not told(*some):
            pairs.append((p["sure"], *some))
    alone = [twice.built(list(there[i]), lambda path, i=i: next(iter(read(i, [path])))) for i in range(len(repos))]
    out = []
    for places, sure in twice.together(pairs):
        places.sort(
            key=lambda p: (
                -sum(files[p[0]]["used"].get(k, 0) for k in ("code", "test", "away")),
                files[p[0]]["path"],
                p[2],
            )
        )
        out += _split(places, sure, files, alone)
    return sorted(out, key=lambda x: (-x["sure"] * min(x["again"], 60) ** 0.25, x["name"]))


def _short(paths: list[str]) -> list[str]:
    """The name of each repository, and as much of what is above it as tells two apart."""
    parts = [p.replace("\\", "/").rstrip("/").split("/") for p in paths]
    out = []
    for p in parts:
        n = next((n for n in range(1, len(p)) if sum(q[-n:] == p[-n:] for q in parts) == 1), 1)
        out.append("/".join(p[-n:]))
    return out


# ---- side by side ----


def sides(a: int, b: int, parts: tuple | None = None) -> dict:
    """Two files next to each other, line by line. parts: the first and last line of each, to show only one function."""
    from . import sets

    found = load("found")
    if not found or not (0 <= a < len(found["files"]) and 0 <= b < len(found["files"])):
        raise ValueError("That is not on the list any more. Look again first.")
    texts, ends = sets.read(found, [a, b]), (found["files"][a]["ext"], found["files"][b]["ext"])
    got, pool = sets.beside(texts[a], texts[b], ends, parts), Pool(block=BLOCK)
    for i, ext in zip((a, b), ends):
        pool.add(nameless(tokens(texts[i], ext)[0]))
    return {
        "rows": got["rows"],
        "sides": [
            {"file": i, "text": got["text"][me], "more": got["more"][me], "share": round(pool.share(me, 1 - me), 3)}
            for me, i in enumerate((a, b))
        ],
    }
