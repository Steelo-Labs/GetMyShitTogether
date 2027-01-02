"""Fixes that a program can make and your own tests can judge: a function that was written again, word for word, becomes one that all of them bring in.

This file only makes the plan, and reads what was committed for it. branch.py puts the plan on a new branch, one small commit for each fix, runs the
tests of the project and leaves out what does not pass. Git keeps the old version of every line, and no file is ever taken away.

It takes only what is certain: the same text, numbers and words between quotes included, where every name that comes from outside means the same thing in
each file. All else is an edge case, with the reason, for a person or an agent. Works for JavaScript, TypeScript and Python.
"""

from __future__ import annotations

import ast
import builtins
import hashlib
import keyword
import os
import posixpath
import re
import symtable
import sys
import time
from collections import defaultdict
from collections.abc import Callable

from . import git, keep, names, shape, tools, unused, work
from .scan import Cancelled, Progress

LEAST = 3  # lines. A shorter one costs more to bring in than it saves
MOST = 20  # fixes in one go: what a person can still look through
HELPS = {"helpers", "helper", "support", "utils", "test-utils", "test_utils", "_helpers", "shared", "common"}
_IMPORT = re.compile(
    r"import\b[ \t]*+([^'\";()=]*)(?<![\w$])from\s*+(['\"])([^'\"\n]+)\2[ \t]*+(;?)[ \t]*+(?=//|$)", re.M
)
_LOADS = re.compile(r"import[ \t]*+(['\"])[^'\"\n]+\1[ \t]*+;?[ \t]*+(?=//|$)", re.M)
_ONLY_LOADS = re.compile(r"^\s*import\s*['\"]", re.M)
# element.addEventListener("press", go), bus.off(go), signal.connect(go), handlers.add(go)
_HANDED = re.compile(
    r"\b(?:\w*[lL]istener|on|off|once|\w*[sS]ubscribe|connect|disconnect|\w*_listener|\w*_handler|add|delete|discard)\s*\(([^()]*)\)"
)
_MOCKED = re.compile(r"\b(?:vi|jest)\s*\.\s*(?:mock|doMock|hoisted|unstable_mockModule|setMock)\s*(?:<[^()\n]*>)?\s*\(")
_OWN_PLACE = re.compile(
    r"__dirname|__filename|__file__|__name__|__doc__|__package__|__spec__|__loader__|__path__|__builtins__|\bimport\.meta\b|\brequire\s*\(|\bimport\s*\(|\bglobals\(\)|\blocals\(\)|\b(?:sys\._getframe|inspect)\b|['\"`]\.\.?/|\barguments\b|\bthis\b"
)
_DRAWN = re.compile(r"</|/>")
_ALL_COUNT = unused._BY_FOLDER | {
    "__tests__"
}  # folders where a framework or a test runner takes every file for something of its own
_TITLED = re.compile(
    r"\b(?:it|test|describe|suite)\s*(?:\.\w+)*\(\s*['\"`]|^[ \t]*(?:async )?def test_|^class Test", re.M
)
_PY_NOTE = re.compile(r"^\s*#(?!!)")
_JS_NOTE = re.compile(r"^\s*(?://|/\*|\*)")
_FOR_A_TOOL = re.compile(r"eslint|@ts-|prettier|@vitest|@jest|noqa|type:\s*ignore|biome|oxlint|istanbul|c8 ", re.I)


class Leave(Exception):
    """Not one for a program. Says why."""


class Code:
    """One file, taken apart as far as it takes to move a function out of it."""

    def __init__(self, path: str, text: str):
        self.path, self.text, self.ext = path, text, posixpath.splitext(path)[1].lower()
        self.lines = text.split("\n")
        self.py = self.ext == ".py"
        w = None if self.py else shape.Words(text, self.ext)
        self.file = unused.read(path, text, self.ext, words=w)
        self.brings, _, self.odd = (
            ([], 0, _star(text)) if self.py else _imports(text, w)
        )  # odd: why nobody can be sure of the names in it
        self.takes = _py_takes(text) if self.py else _js_takes(self.brings)
        self.titled = bool(_TITLED.search(text))
        self.own: dict[str, int] = defaultdict(int)
        for p in self.file.pieces:
            if p.of < 0:
                self.own[p.name] += 1
        self._names: names.Names | set[str] | None = None

    def makes(self, p: unused.Piece) -> set[str]:
        """The names that this file makes itself, as far as this function sees them."""
        if self._names is None:
            if self.py:
                try:
                    self._names = {
                        s.get_name()
                        for s in symtable.symtable(self.text, "x", "exec").get_symbols()
                        if s.is_assigned() or s.is_imported() and s.get_name() not in self.takes
                    }
                except (SyntaxError, ValueError):
                    self._names = set()
            else:
                self._names = names.Names(shape.Words(self.text, self.ext))
        return self.own.keys() | (self._names if self.py else self._names.around_line(p.line, p.end))

    def gives(self, name: str) -> bool:
        """Can others bring it in already?"""
        return any(p.offered for p in self.file.pieces if p.name == name and p.of < 0) or any(
            name in some.values() for where, some in self.file.gives if not where and some
        )

    def functions(self):
        """(name, piece, its text without “export”) of each that begins and ends with its own lines."""
        for p in self.file.pieces:
            if p.kind != "function" or p.of >= 0 or p.end - p.line + 1 < LEAST or self.own.get(p.name) != 1:
                continue
            some = self.lines[p.line - 1 : p.end]
            head = r"@|(?:async )?def " if self.py else r"(?:export )?(?:(?:async )?function\b|const )"
            if re.match(head, some[0]) and (self.py or re.fullmatch(r"\}\)?;?", some[-1])):
                yield p.name, p, re.sub(r"^export ", "", "\n".join(some))


def _imports(text: str, w: shape.Words | None = None) -> tuple[list[re.Match], int, str]:
    """The imports with names, where the last import ends, and whether there is one that this cannot read. What stands in a text or a comment is none."""
    w = w or shape.Words(text, ".ts")
    out, end, odd = [], -1, "begins with a mark that nobody sees" if text.startswith("\ufeff") else ""
    for i, x in enumerate(w.words):
        if (
            x != "import"
            or w.words[i - 1 : i] == ["."]
            or w.words[i + 1 : i + 2] in (["("], ["."], [":"], [","], ["="], ["}"], [")"])
        ):
            continue
        at = w.at[i]
        m = _IMPORT.match(text, at)
        if (m or (loads := _LOADS.match(text, at))) and text[at - 1 : at] in ("", "\n"):
            out += [m] if m else []
            end = text.find("\n", (m or loads).end())
            end = len(text) if end < 0 else end
        else:
            odd = odd or f"has an import that this cannot read, on line {w.line(i)}"
    return out, end, odd


def _js_takes(some: list[re.Match]) -> dict[str, tuple[str, str, bool]]:
    """name here: (from where, its name there, whether it is only a type). “default” and “*” are names too."""
    out = {}
    for m in some:
        said, where = m[1].strip(), m[3]
        only = bool(re.match(r"type\s+(?!,|from\b)", said))
        said = re.sub(r"^type\s+", "", said) if only else said
        said = re.sub(r"/\*[\s\S]*?\*/|//[^\n]*", "", said)
        braces = re.search(r"\{([^{}]*)\}", said)
        for x in braces[1].split(",") if braces else ():
            if got := re.fullmatch(r"\s*(type\s+)?([\w$]+)(?:\s+as\s+([\w$]+))?\s*", x):
                out[got[3] or got[2]] = (where, got[2], only or bool(got[1]))
        rest = said[: braces.start()] if braces else said
        if got := re.search(r"\*\s*as\s+([\w$]+)", rest):
            out[got[1]] = (where, "*", only)
        if got := re.match(r"([A-Za-z_$][\w$]*)", rest):
            out[got[1]] = (where, "default", only)
    return out


def _py_takes(text: str) -> dict[str, tuple[str, str, bool]]:
    out = {}
    for x in (shape.tree(text) or ast.Module([], [])).body:
        if isinstance(x, ast.Import):
            for a in x.names:
                out[a.asname or a.name.split(".")[0]] = (a.name, "*" if a.asname or "." not in a.name else ".", False)
        elif isinstance(x, ast.ImportFrom):
            for a in x.names:
                out[a.asname or a.name] = ("." * x.level + (x.module or ""), a.name, False)
    return out


def _star(text: str) -> str:
    return (
        "brings in all the names of another file, with a *"
        if any(
            isinstance(x, ast.ImportFrom) and x.names[0].name == "*"
            for x in ast.walk(shape.tree(text) or ast.Module([], []))
        )
        else ""
    )


def _plain(x: ast.AST | None) -> bool:
    """A value that nobody can change, or one that has a name of its own."""
    return (
        x is None
        or isinstance(x, (ast.Constant, ast.Name))
        or isinstance(x, ast.Attribute)
        and _plain(x.value)
        or isinstance(x, ast.UnaryOp)
        and _plain(x.operand)
        or isinstance(x, ast.Tuple)
        and all(map(_plain, x.elts))
    )


def _outside(c: Code, name: str, raw: str) -> set[str]:
    """The names that a function does not make itself."""
    if not c.py:
        w, drawn = shape.Words(raw, ".ts"), bool(_DRAWN.search(raw))
        if names.lost(raw, w, drawn):
            raise Leave("has a text in it that this cannot read for certain")
        return names.Names(w, drawn).outside() | ({"React"} if drawn and "React" in c.takes else set()) - {name}
    for x in ast.walk(shape.tree(raw) or ast.Module([], [])):
        if isinstance(x, ast.ImportFrom) and x.level:
            raise Leave("brings in something by its place next to it")
    try:
        table = symtable.symtable(raw, "x", "exec")
    except (SyntaxError, ValueError):
        raise Leave("cannot be read by itself") from None
    out, todo = (
        {s.get_name() for s in table.get_symbols()},
        table.get_children(),
    )  # at the top: the types of its parameters, and what they are when nobody says
    while todo:
        t = todo.pop()
        todo += t.get_children()
        out |= {s.get_name() for s in t.get_symbols() if s.is_global()}
        if any(s.is_declared_global() for s in t.get_symbols()):
            raise Leave("changes something that its file keeps")
    return out - {name}


_DOTTED = re.compile(r"['\"]([\w.]{1,200}\.\w{1,100})['\"]")
_SWAPPED = re.compile(r"(?:\bpatch\.object|\bsetattr)\(\s{0,99}[\w.]{1,200}\s{0,99},\s{0,99}['\"](\w{1,100})['\"]")


class Repo:
    """The code of one version, and what it would be after some fixes."""

    def __init__(
        self,
        repo: str,
        at: str,
        product: bool,
        progress: Progress,
        cancelled: Callable[[], bool],
        texts: dict[str, str | None] | None = None,
        seen: dict[tuple[str, str], Code] | None = None,
    ):
        texts, self.seen = texts or {}, {} if seen is None else seen
        self.said: set[str] | None = None
        every = [
            (p, b, os.path.splitext(p)[1].lower(), size)
            for p, b, size in git.files(repo, at)
            if texts.get(p, "") is not None
        ]
        want = [
            (p, b, e)
            for p, b, e, size in every
            if size < work.MOST
            and e in unused.READS - {".dart"} | {".json", ".toml"}
            and not work.aside(p)
            and not tools._aside(p)
            and p != keep.FILE
        ]
        self.product, self.there = product, {p for p, *_ in every}
        self.known, self.at = unused.Repo(), {}
        self.code: dict[str, Code] = {}
        self.ends: dict[str, bool] = {}  # does it end its lines the way of Windows?
        self.modern: dict[str, bool] = {}  # folders with a package.json: does it say that all in it are modules?
        for i, ((path, _, ext), raw) in enumerate(zip(want, git.read(repo, [w[1] for w in want]))):
            if i % 200 == 0:
                if cancelled():
                    raise Cancelled
                progress(stage="Reading the code", done=i, total=len(want), at=path)
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                continue
            windows = text.count("\r\n")
            if windows and windows != text.count("\n"):
                continue  # two kinds of line ends in one file: a change of a few lines would become one of all
            text = text.replace("\r\n", "\n")
            if ext in (".json", ".toml"):
                self.known.other(path, text, ext)
                if posixpath.basename(path) == "package.json":
                    self.modern[posixpath.dirname(path)] = bool(re.search(r'"type"\s*:\s*"module"', text))
            elif not path.endswith(".d.ts") and not work.SAYS_MADE.search(text[:600]):
                self.ends[path] = bool(windows)
                self.put(path, texts.get(path, text))

    def put(self, path: str, text: str) -> None:
        if (path, text) not in self.seen:
            self.seen[path, text] = Code(path, text)
        self.code[path] = c = self.seen[path, text]
        if path in self.at:
            self.known.files[self.at[path]] = c.file
        else:
            self.at[path] = len(self.known.files)
            self.known.files.append(c.file)
        self.known.known = -1  # who sees what has to be worked out again

    def places(self, path: str, where: str) -> list[str]:
        self.known.know()
        return [self.known.files[j].path for j in self.known.place(self.at[path], where)]

    def replaced(self, path: str, name: str) -> bool:
        """Does a test say "garden.beds.fetch" for this name in this file, or patch.object(beds, "fetch")? It would not reach the one that stays."""
        if self.said is None:
            some = [c.text for c in self.code.values() if c.py and work.role(c.path) == "test"]
            self.said = {m[1] for t in some for m in _DOTTED.finditer(t)}
            self.said |= {f".{m[1]}" for t in some for m in _SWAPPED.finditer(t)}
        parts = posixpath.splitext(path)[0].removesuffix("/__init__").split("/")
        return f".{name}" in self.said or any(x.endswith(f"{parts[-1]}.{name}") for x in self.said)

    def reach(self, some: list[str]) -> set[str]:
        """All that is loaded with these files."""
        seen, todo = set(some), list(some)
        while todo:
            p = todo.pop()
            for where in self.known.files[self.at[p]].takes:
                fresh = set(self.places(p, where)) - seen
                seen |= fresh
                todo += fresh
        return seen

    def does_more(self, path: str, others: set[str]) -> bool:
        """Does this file, or what it loads, load a file only for what it does, as import "server-only" says? One of the others that brings it in would do that too, and then."""
        here = [c for p in self.reach([path]) if (c := self.code.get(p)) and not c.py and _ONLY_LOADS.search(c.text)]
        return bool(here) and any({c.path for c in here} - self.reach([p]) for p in others - {path})

    def is_mocked(self, path: str, others: set[str]) -> bool:
        """Does a test that loads one of the others put something else in place of this file?"""
        return any(
            _MOCKED.search(c.text) and _mocks(self, c, path)
            for c in self.code.values()
            if not c.py and c.path not in others and work.role(c.path) == "test"
        )

    def pack(self, path: str) -> str:
        return pack(path, self.there)


def pack(path: str, there) -> str:
    """The nearest folder above it that is a project of its own."""
    d = posixpath.dirname(path)
    while d and not any(
        posixpath.join(d, n) in there for n in ("package.json", "tsconfig.json", "pyproject.toml", "setup.py")
    ):
        d = posixpath.dirname(d)
    return d


# ---- the plan ----


def plan(
    repo: str,
    at: str,
    drop: set[str] | frozenset = frozenset(),
    most: int = MOST,
    product: bool = False,
    progress: Progress = lambda **_: None,
    cancelled: Callable[[], bool] = lambda: False,
    only: set[str] | None = None,
    texts: dict[str, str | None] | None = None,
    seen: dict[tuple[str, str], Code] | None = None,
    apart: set[str] | frozenset[str] = frozenset(),
) -> dict:
    """The fixes in order, each with the texts that it leaves behind, and what is left to people. The same version gives the same plan. texts: what some files have become already, None for one that is gone.
    seen: for who asks more than once, the files that were taken apart already. apart: functions that always get a file of their own"""
    here, stays = Repo(repo, at, product, progress, cancelled, texts, seen), keep.read(repo, at)
    fixes: list[dict] = []
    while True:
        if cancelled():
            raise Cancelled
        progress(stage="Looking for functions that were written again", done=len(fixes), total=most)
        some, edges = _round(here, stays, drop, only, apart)
        if not some or len(fixes) >= most:
            return {"fixes": fixes, "edges": edges, "more": len(some)}
        touched: set[str] = (
            set()
        )  # one that needs a file of this round waits for the next, as that file is another one then
        for f in some:
            its = {
                f["keep"],
                *f["copies"],
                *([posixpath.basename(f["keep"])] if f["new"] else []),
            }  # and two new files of one round never have the same name
            if len(fixes) < most and not touched & its:
                touched |= its
                fixes.append(_apply(here, f))


ORDER = {"test": 0, "tool": 1, "product": 2}


def _round(
    here: Repo,
    stays: list[dict],
    drop: set[str] | frozenset,
    only: set[str] | None,
    apart: set[str] | frozenset[str] = frozenset(),
) -> tuple[list[dict], list[dict]]:
    """What can be merged now, the test helpers first, and what cannot."""
    groups: dict[tuple, list[tuple[Code, unused.Piece]]] = defaultdict(list)
    for path, c in here.code.items():
        role = work.role(path)
        if role == "product" and not here.product:
            continue
        for name, p, raw in c.functions():
            if keep.why(stays, path, name) is None:
                groups[c.py, role, name, raw].append((c, p))
    fixes, edges = [], []
    for (_, role, name, raw), copies in groups.items():
        if len(copies) < 2:
            continue
        by: dict[str, list[tuple[Code, unused.Piece]]] = defaultdict(list)
        for x in copies:
            by[here.pack(x[0].path)].append(x)
        about = {"name": name, "role": role, "lines": raw.count("\n") + 1}
        for some in (
            x for x in by.values() if len(x) > 1 and about["lines"] * (len(x) - 1) >= len(x) + 2
        ):  # each file gets a line that brings it in, so a very short one saves nothing
            of = about | {
                "id": hashlib.sha1(
                    "\0".join([name, raw, *sorted(c.path for c, _ in some)]).encode("utf-8", "replace")
                ).hexdigest()[:10],
                "at": sorted([c.path, p.line] for c, p in some),
            }
            try:
                if of["id"] in drop:
                    raise Leave("was tried, and the tests did not pass with it")
                one = _merge(here, of | {"raw": raw}, some, name in apart)
                if only is None or of["id"] in only:
                    fixes.append(one)
            except Leave as e:
                edges.append(of | {"why": str(e)})
        if len(by) > 1:
            edges.append(
                about
                | {
                    "id": "",
                    "at": sorted([c.path, p.line] for c, p in copies),
                    "why": "is in more than one package of this repository, so it needs a package that they share",
                }
            )
    fixes.sort(key=lambda f: (ORDER[f["role"]], -f["lines"] * len(f["copies"]), f["name"], f["keep"], f["id"]))
    edges.sort(key=lambda e: (ORDER[e["role"]], -e["lines"] * (len(e["at"]) - 1), e["name"], e["at"]))
    return fixes, edges


def _merge(here: Repo, f: dict, copies: list[tuple[Code, unused.Piece]], apart: bool = False) -> dict:
    """Where the one to keep goes, or Leave."""
    raw, name, py = f["raw"], f["name"], copies[0][0].py
    if m := _OWN_PLACE.search(raw):
        raise Leave(f"goes by its own place, or by who calls it: {m[0].strip()}")
    if not py and _MOCKED.search(raw):
        raise Leave("sets up a mock, which works for the file that it is in")
    if (
        py
        and (top := shape.tree(raw))
        and not all(map(_plain, [*top.body[0].args.defaults, *top.body[0].args.kw_defaults]))
    ):
        raise Leave("makes something once, when its file is loaded, and keeps it")
    keeps = re.compile(rf"(?<![\w$.]){re.escape(name)}\s*(?:\[|\.\s*(?!(?:call|apply|bind|name|length)\b)\w)")
    needs = None
    for c, p in copies:
        if p.marked or raw.startswith("@"):
            raise Leave("has a mark above it that does something")
        if "default" in p.also:
            raise Leave(f"is what a file gives by default: {c.path}")
        if c.odd:
            raise Leave(f"is in a file that {c.odd}: {c.path}")
        if _HANDED.search(c.text) and any(
            re.search(rf"(?<![\w$.]){re.escape(name)}(?![\w$]|\s*[(:=])", x) for x in _given(c)
        ):
            raise Leave(f"is handed to something that tells two functions apart, such as a listener: {c.path}")
        if keeps.search(c.text):
            raise Leave(f"has something of its own that it keeps: {c.path}")
        if not py and not c.takes and not c.file.gives and not any(q.offered for q in c.file.pieces):
            raise Leave(f"is in a file that brings in nothing and gives nothing, so it is no module: {c.path}")
        if not py and re.search(r"\brequire\s*\(|\bmodule\.exports\b", c.text):
            raise Leave(f"is in a file that uses require: {c.path}")
        if not py and _in_a_mock(c, name):
            raise Leave(f"is used while a mock is set up, before anything can be brought in: {c.path}")
        mine, makes = {}, c.makes(p)
        for n in sorted(_outside(c, name, raw)):
            if n in makes:
                raise Leave(f"uses {n}, which its own file makes")
            if n in c.takes:
                where, there, _ = c.takes[n]
                if not py and any(n in _js_takes([m]) and _noted(c.text, m) for m in c.brings):
                    raise Leave(f"uses {n}, and a comment for a tool stands where that is brought in")
                mine[n] = (
                    tuple(here.places(c.path, where)) or (_spot(c, where) if where.startswith(".") else where),
                    there,
                )
            elif not (hasattr(builtins, n) if py else n in names.EVERYWHERE):
                raise Leave(f"uses {n}, and it cannot tell where that comes from")
            if py and here.replaced(c.path, n):
                raise Leave(f"uses {n}, and a test puts something else in its place: {c.path}")
        if needs is not None and mine != needs:
            odd = next(n for n in sorted(mine.keys() | needs.keys()) if mine.get(n) != needs.get(n))
            raise Leave(f"has the same text everywhere, but {odd} is not the same thing in each file")
        needs = mine
    paths = {c.path for c, _ in copies}

    def able(c: Code) -> bool:
        return (
            not apart
            and not (c.titled or c.file.main or c.file.side or c.path.endswith("__init__.py"))
            and not here.reach([c.path]) & (paths - {c.path})
            and (not py or all(_module(here, x, c.path) for x in paths - {c.path}))
            and (py or not here.does_more(c.path, paths) and not here.is_mocked(c.path, paths))
        )

    good = sorted(
        ((c, p) for c, p in copies if (c.gives(name) or HELPS & set(c.path.split("/")[:-1])) and able(c)),
        key=lambda x: (not x[0].gives(name), not HELPS & set(x[0].path.split("/")[:-1]), len(x[0].path), x[0].path),
    )
    f = f | {"needs": needs}
    if good:
        to = good[0][0].path
        if any(_mocks(here, c, to) for c, _ in copies):
            raise Leave(f"would be brought in from a file that one of these tests puts a mock in place of: {to}")
        return f | {"keep": to, "new": False, "copies": sorted(paths - {to})}
    to = _new_place(here, f, copies)
    if here.reach([p for where, _ in needs.values() if isinstance(where, tuple) for p in where]) & paths:
        raise Leave("needs something that itself needs one of these files, so they would go round in a circle")
    if py and not all(_module(here, x, to) for x in paths):
        raise Leave("is in different folders, and only you know how one finds the other")
    if (
        py
        and any(where.startswith(".") for where, _, _ in (copies[0][0].takes[n] for n in needs))
        and len({posixpath.dirname(p) for p in [*paths, to]}) > 1
    ):
        raise Leave("brings in something by its place next to it")
    return f | {"keep": to, "new": True, "copies": sorted(paths)}


def _given(c: Code) -> list[str]:
    """What stands in the brackets of the calls that keep a function, or look for the same one again."""
    return [m[1] for m in _HANDED.finditer(c.text)]


def _spot(c: Code, where: str) -> str:
    return posixpath.normpath(posixpath.join(posixpath.dirname(c.path), where))


def _spans(text: str) -> list[str]:
    """What stands inside each call that sets up a mock."""
    if not (starts := [m.end() - 1 for m in _MOCKED.finditer(text)]):
        return []
    w = shape.Words(text, ".ts")
    where = {at: i for i, at in enumerate(w.at)}
    return [text[s : w.at[w.mate[where[s]]]] if s in where and where[s] in w.mate else text[s:] for s in starts]


def _in_a_mock(c: Code, name: str) -> bool:
    if not (inside := _spans(c.text)):
        return False
    used, todo = set(), {x for s in inside for x in re.findall(r"[A-Za-z_$][\w$]*", s)}
    pieces = {p.name: p.names for p in c.file.pieces}
    while todo:
        used |= todo
        todo = {n for t in todo for n in pieces.get(t, ())} - used
    return name in used


def _mocks(here: Repo, c: Code, path: str) -> bool:
    return not c.py and any(
        (m := re.match(r"\(\s*(?:import\(\s*)?['\"`]([^'\"`]+)", s)) and path in here.places(c.path, m[1])
        for s in _spans(c.text)
    )


def _new_place(here: Repo, f: dict, copies: list[tuple[Code, unused.Piece]]) -> str:
    """A file that is not there yet, near all of them."""
    paths, py = [c.path for c, _ in copies], copies[0][0].py
    folder = posixpath.commonpath([posixpath.dirname(p) for p in paths]) if all("/" in p for p in paths) else ""
    if not folder or f["role"] == "product" and "/" not in folder:
        raise Leave("is in files that lie far apart, so choose a place for it yourself")
    ends, drawn = {c.ext for c, _ in copies}, bool(re.search(r"</|/>", f["raw"]))
    if ends <= {".ts", ".tsx"} and not drawn:
        ext = ".ts"
    elif len(ends) == 1:
        [ext] = ends
    else:
        raise Leave("is in files of more than one kind: " + ", ".join(sorted(ends)))
    if py:
        name = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", f["name"]).lower().strip("_")
        name = (
            f"{name}_helper".strip("_")
            if name in sys.stdlib_module_names or name.startswith("test") or not _can_be(name)
            else name
        )
        taken = (
            {
                posixpath.splitext(posixpath.basename(p))[0].lower()
                for p in here.there | here.code.keys()
                if p.endswith(".py")
            }
            | {x.lower() for p in here.there for x in p.split("/")[:-1]}
            | {w.strip(".").split(".")[0].lower() for c in here.code.values() if c.py for w in c.file.takes}
        )  # one name for two things, and Python takes the first that it finds
    else:
        name = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|_", "-", f["name"]).lower().strip("-$") or "helper"
        taken = set()
    above = folder.lower().split("/")
    last = max((i for i, x in enumerate(above) if x in ("test", "tests", "spec", "e2e")), default=-1)
    if some := {"__tests__", "routes", "pages"} & set(above) or _ALL_COUNT & set(above[last + 1 :]):
        raise Leave(
            f"has no helper file to go to, and in {min(some)} every file counts as {'a test' if '__tests__' in some else 'a page' if some & {'routes', 'pages'} else 'something of its own'}"
        )
    if not py:
        inner = sorted(
            {
                p[len(folder) + 1 :].split("/")[0]
                for p in here.code
                if p.startswith(folder + "/") and "/" in p[len(folder) + 1 :]
            }
            & HELPS
        )
        folder = (
            folder if posixpath.basename(folder) in HELPS else posixpath.join(folder, inner[0] if inner else "helpers")
        )
    stems = {posixpath.splitext(p)[0].lower() for p in here.there | here.code.keys()}
    for n in range(1, 50):
        stem = posixpath.join(folder, name + ("" if n == 1 else f"_{n}" if py else f"-{n}"))
        if (
            stem.lower() not in stems
            and posixpath.basename(stem) not in taken
            and not any(p.startswith(stem + "/") for p in here.there)
        ):
            return stem + ext
    raise Leave("has no free name to go to")


# ---- how one file brings in another ----


def _can_be(name: str) -> bool:
    return name.isidentifier() and not keyword.iskeyword(name)


def _module(here: Repo, path: str, to: str) -> str:
    """Python: what stands behind “from”. Empty when it cannot be told."""
    folder, name = posixpath.dirname(path), posixpath.splitext(posixpath.basename(to))[0]
    if not _can_be(name):
        return ""
    main = here.code[path].file.main  # started by hand, or with -m? What works for the one need not work for the other
    near = {p: c for p, c in here.code.items() if c.py and posixpath.dirname(p) == folder and (c.file.main or not main)}
    if folder == posixpath.dirname(to):
        dot = "." * (posixpath.join(folder, "__init__.py") in here.there)
        if main and not any(
            where.startswith(".") == bool(dot) and any(posixpath.dirname(x) == folder for x in here.places(p, where))
            for p, c in near.items()
            for where, _, _ in c.takes.values()
            if dot or "." not in where
        ):
            return ""
        if dot or not any(p != to and posixpath.basename(p) == posixpath.basename(to) for p in here.there):
            return dot + name
    for p, c in near.items():  # the way a neighbour does it
        if c.py:
            for where in {w for w, _, _ in c.takes.values()}:
                if where.rpartition(".")[2] == name and to in here.places(p, where):
                    return where
    return ""


def _spec(here: Repo, c: Code, to: str) -> str:
    """JavaScript: the path between the quotes, written the way its neighbours are."""
    way = posixpath.relpath(to, posixpath.dirname(c.path) or ".")
    stem, ext = posixpath.splitext(way if way.startswith(".") else "./" + way)

    def style(some: list[Code]) -> str | None:
        for x in some:
            for where, _, _ in x.takes.values():
                if where.startswith("."):
                    end = posixpath.splitext(where)[1]
                    if (
                        end in unused.READS or _spot(x, where) not in here.there
                    ):  # ./beds.json says nothing about ./beds
                        return "ts" if end in shape.TS else "js" if end in shape.JS else ""
        return None

    how = style([c])
    if how is None:
        how = style(
            [x for p, x in sorted(here.code.items()) if posixpath.dirname(p) == posixpath.dirname(c.path) and not x.py]
        )
    if how is None:
        d = posixpath.dirname(c.path)
        while d and d not in here.modern:
            d = posixpath.dirname(d)
        how = "js" if here.modern.get(d) else ""
    how = how or "js" * (c.ext in (".mts", ".mjs"))  # Node asks for it there
    return stem + (
        ""
        if not how
        else ext
        if how == "ts"
        else {".ts": ".js", ".tsx": ".js", ".mts": ".mjs", ".cts": ".cjs"}.get(ext, ext)
    )


# ---- the change itself ----


def _apply(here: Repo, f: dict) -> dict:
    """Makes the fix in here.code, and says what it changed."""
    name, to = f["name"], f["keep"]
    first = here.code[f["at"][0][0]]
    texts: dict[str, str] = {}
    whole = _whole(f, first, to, max((_above(here.code[p], line) for p, line in f["at"]), key=len)) if f["new"] else ""
    if not f["new"]:
        c = here.code[to]
        p = next(p for p in c.file.pieces if p.name == name and p.of < 0)
        if not c.py and not c.gives(name):
            texts[to] = "\n".join([*c.lines[: p.line - 1], "export " + c.lines[p.line - 1], *c.lines[p.line :]])
    for path in f["copies"]:
        texts[path] = _brought(here, here.code[path], f, to)
    if f["new"]:
        here.ends[to] = here.ends[first.path]
        here.put(to, whole)
    for path, text in texts.items():
        here.put(path, text)

    def out(path: str) -> str:
        return here.code[path].text.replace("\n", "\r\n") if here.ends[path] else here.code[path].text

    return {k: f[k] for k in ("id", "name", "role", "lines", "keep", "new", "at")} | {
        "saves": f["lines"] * (len(f["at"]) - 1),
        "texts": {p: out(p) for p in texts},
        "added": {to: out(to)} if f["new"] else {},
    }


def _above(c: Code, line: int) -> list[str]:
    """The comment right above it: all of it or nothing, as half a comment is no code. A licence goes where the function goes."""
    note, at = _PY_NOTE if c.py else _JS_NOTE, line - 1
    while at > 0 and note.match(c.lines[at - 1]):
        at -= 1
    some = c.lines[at : line - 1]
    half = (
        not c.py
        and "\n".join(some).count("/*") != "\n".join(some).count("*/")
        or some[:1]
        and some[0].lstrip().startswith("*")
    )
    return (
        [] if at == 0 or half or any(map(_FOR_A_TOOL.search, some)) else some
    )  # at the very top of a file it speaks of the file


def _style(c: Code) -> tuple[str, str]:
    m = next(iter(c.brings), None)
    return (m[2], m[4]) if m else ("'", ";" if re.search(r";\s*$", c.text, re.M) else "")


def _whole(f: dict, first: Code, to: str, note: list[str]) -> str:
    """The text of the new file."""
    heads: dict[tuple[str, bool], list[str]] = defaultdict(list)
    quote, end = _style(first)
    out = []
    for n in sorted(f["needs"]):
        where, there, only = first.takes[n]
        if first.py:
            if there in ("*", "."):
                out.append(f"import {where}" + (f" as {n}" if there == "*" and n != where else ""))
            else:
                heads[where, False].append(there if there == n else f"{there} as {n}")
            continue
        if where.startswith("."):
            where = posixpath.relpath(_spot(first, where), posixpath.dirname(to))
            where = where if where.startswith(".") else "./" + where
        if there in ("*", "default"):
            out.append(
                f"import {'type ' if only else ''}{'* as ' if there == '*' else ''}{n} from {quote}{where}{quote}{end}"
            )
        else:
            heads[where, only].append(there if there == n else f"{there} as {n}")
    for (where, only), some in sorted(heads.items()):
        out.append(
            f"from {where} import {', '.join(some)}"
            if first.py
            else f"import {'type ' if only else ''}{{ {', '.join(some)} }} from {quote}{where}{quote}{end}"
        )
    gap = [""] * (1 + first.py) if out else []
    return "\n".join([*out, *gap, *note, ("" if first.py else "export ") + f["raw"], ""])


def _brought(here: Repo, c: Code, f: dict, to: str) -> str:
    """The text of a file whose own copy is gone, and that brings in the one that was kept."""
    name = f["name"]
    p = next(p for p in c.file.pieces if p.name == name and p.of < 0)
    a, b = p.line - 1 - len(_above(c, p.line)), p.end
    while b < len(c.lines) and not c.lines[b].strip() and (a == 0 or not c.lines[a - 1].strip()):
        b += 1  # the empty lines below it go along when there are some above it
    lines = [*c.lines[:a], *c.lines[b:]]
    if b == len(c.lines):
        while lines and not lines[-1].strip():
            lines = lines[:-1]
        lines.append("")
    if c.py:
        line, at, body = f"from {_module(here, c.path, to)} import {name}", 0, shape.tree(c.text).body
        for x in body:
            if x.end_lineno < p.line and (
                isinstance(x, (ast.Import, ast.ImportFrom))
                or x is body[0]
                and isinstance(x, ast.Expr)
                and isinstance(x.value, ast.Constant)
            ):
                at = x.end_lineno
        text = "\n".join([*lines[:at], line, *lines[at:]])
        return (
            text if work.role(c.path) == "product" else _py_tidy(text, f["needs"])
        )  # in a product somebody may bring in a name from here
    text = _js_tidy("\n".join(lines), f["needs"])
    quote, end = _style(c)
    spec = _spec(here, c, to)
    if m := next(
        (m for m in _imports(text)[0] if m[3] == spec and re.fullmatch(r"\{[^{}\n]*\}", m[1].strip())), None
    ):  # it brings in something from there already
        inside = m[1].strip()[1:-1].strip().rstrip(",")
        text = f"{text[: m.start()]}import {{ {inside}, {name} }} from {m[2]}{spec}{m[2]}{m[4]}{text[m.end() :]}"
    else:
        at = _imports(text)[1]
        line = f"import {{ {name} }} from {quote}{spec}{quote}{end}"
        if at >= 0:
            text = f"{text[:at]}\n{line}{text[at:]}"
        else:
            head = re.match(
                r"(?:#![^\n]*\n)?(?:[ \t]*(?://[^\n]*|/\*(?:[^*]|\*(?!/))*\*/|['\"]use \w+['\"];?)[ \t]*\n)*\n?", text
            )
            text = f"{text[: head.end()]}{line}\n\n{text[head.end() :]}"
    if p.offered:  # somebody may bring it in from here
        at = _imports(text)[1]
        text = f"{text[:at]}\n\nexport {{ {name} }}{end}{text[at:]}"
    return text


def _noted(text: str, m: re.Match) -> bool:
    """Is there a comment for a tool, above this import or behind it?"""
    above = text[: m.start()].rstrip("\n").rpartition("\n")[2]
    return bool(
        _JS_NOTE.match(above) and _FOR_A_TOOL.search(above) or _FOR_A_TOOL.search(text[m.end() :].partition("\n")[0])
    )


def _js_tidy(text: str, some_names) -> str:
    """Without the names that only the function used."""
    for n in some_names:
        for m in _imports(text)[0]:
            if n not in _js_takes([m]):
                continue
            if _noted(text, m) or text.startswith("//", m.end()) or n == "React" and _DRAWN.search(text):
                break
            braces = re.search(r"\{([^{}]*)\}", m[1])
            some = [x for x in braces[1].split(",") if x.strip()] if braces else []
            left = [x for x in some if x.split()[-1] != n]
            if (
                re.search(rf"(?<![\w$]){re.escape(n)}(?![\w$])", text[: m.start()] + text[m.end() :])
                or "//" in m[1]
                or "/*" in m[1]
            ):
                break
            before = m[1][: braces.start()].strip().rstrip(",").strip() if braces else ""
            if left and len(left) < len(some):
                inside = "{" + ",".join(left).rstrip() + (",\n}" if "\n" in braces[1] else " }")
                new = f"import {m[1][: braces.start()]}{inside} from {m[2]}{m[3]}{m[2]}{m[4]}"
            elif some and len(left) == len(some) and before == n:
                new = f"import {braces[0]} from {m[2]}{m[3]}{m[2]}{m[4]}"
            elif len(left) < len(some) and before not in ("", "type"):
                new = f"import {before} from {m[2]}{m[3]}{m[2]}{m[4]}"
            elif len(left) < len(some) or not some and "," not in m[1]:
                new = ""
            else:
                break
            text = text[: m.start()] + new + text[m.end() + (not new and text[m.end() : m.end() + 1] == "\n") :]
            break
    return text


def _py_tidy(text: str, some_names) -> str:
    for n in some_names:
        tree = shape.tree(text)
        for x in tree.body if tree else ():
            if not isinstance(x, (ast.Import, ast.ImportFrom)) or not any(
                (a.asname or a.name.split(".")[0]) == n for a in x.names
            ):
                continue
            lines = text.split("\n")
            line, rest = lines[x.lineno - 1], "\n".join([*lines[: x.lineno - 1], *lines[x.end_lineno :]])
            if x.end_lineno > x.lineno or re.search(rf"\b{re.escape(n)}\b", rest) or "#" in line or ";" in line:
                break
            left = [
                a.name + (f" as {a.asname}" if a.asname else "")
                for a in x.names
                if (a.asname or a.name.split(".")[0]) != n
            ]
            head = "import " if isinstance(x, ast.Import) else f"from {'.' * x.level}{x.module or ''} import "
            text = "\n".join(
                [*lines[: x.lineno - 1], *([head + ", ".join(left)] if left else []), *lines[x.end_lineno :]]
            )
            break
    return text


# ---- what is kept of it ----


def look(
    repo: str,
    version: str = "HEAD",
    most: int = MOST,
    product: bool = False,
    progress: Progress = lambda **_: None,
    cancelled: Callable[[], bool] = lambda: False,
) -> dict:
    """Makes the plan and keeps it. Its id is what a person or an agent says yes to."""
    at = (git.ask(repo, "rev-parse", "--verify", "-q", git._named(version) + "^{commit}") or "").strip()
    if not at:
        raise ValueError(f"{repo} cannot be read with git at {version}.")
    began = time.time()
    got = plan(repo, at, most=most, product=product, progress=progress, cancelled=cancelled)
    out = {
        "at": time.time(),
        "took": round(time.time() - began, 1),
        "repo": repo,
        "name": os.path.basename(repo.rstrip("/\\")),
        "version": version,
        "commit": at,
        "most": most,
        "product": product,
        "id": hashlib.sha1("\0".join([at, *(f["id"] for f in got["fixes"])]).encode()).hexdigest()[:8],
        "fixes": [
            {k: v for k, v in f.items() if k not in ("texts", "added")} | {"files": sorted({*f["texts"], *f["added"]})}
            for f in got["fixes"]
        ],
        "edges": got["edges"],
        "more": got["more"],
    }
    work.save("fix", out)
    return out
