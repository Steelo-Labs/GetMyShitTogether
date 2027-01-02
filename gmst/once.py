"""What stands in one Python file more than once, with a few names or values changed, becomes one function that all of them call.

It takes only what means the same in each place, and what can move without a change of what it does: no return in the middle, nothing that is read again
further on, no name that somebody else can see change. The tests of the project judge it, as with every other part of the patch.
"""

from __future__ import annotations

import ast
import builtins
import io
import keyword
import re
import textwrap
import tokenize
import warnings
from collections import Counter, defaultdict
from collections.abc import Callable, Iterator
from itertools import islice

from . import shape

LEAST = 4  # lines that it has to save, with the new function and the calls counted in
HOLES = 3  # what may differ between the copies. With more, one function for all of them is harder to read than they are
GIVEN = 5  # what such a function is given, at most
LONGEST = 15  # statements in one run
MOST = 20  # for one file
MANY = 20_000  # places looked at in one file, all rounds together: a long table of calls would take minutes
_NEVER = (ast.Await, ast.Yield, ast.YieldFrom, ast.Lambda, ast.NamedExpr, ast.Global, ast.Nonlocal, ast.Delete)
_NEVER += (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Import, ast.ImportFrom, ast.AsyncFor, ast.AsyncWith)
_NEVER += (ast.Match,)  # a name in a case is no value: it takes whatever comes
_WHO = {"super", "locals", "vars", "dir", "globals", "eval", "exec", "warn", "inspect", "_getframe", "__class__"}
_DEFS = (ast.FunctionDef, ast.AsyncFunctionDef)
_PERHAPS = (ast.If, ast.IfExp, ast.BoolOp, ast.For, ast.While, ast.Try, ast.ExceptHandler, ast.Compare)
_PERHAPS += (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp, ast.With, ast.Assert, ast.Dict)
_RUNS = (
    ast.Call,
    ast.Subscript,
    ast.Raise,
    ast.Assert,
    ast.For,
    ast.With,
    ast.comprehension,
)  # other code runs here, or it ends here
_EATS = {
    "all",
    "any",
    "dict",
    "frozenset",
    "join",
    "list",
    "max",
    "min",
    "set",
    "sorted",
    "sum",
    "tuple",
}  # use it up at once
_LIVES = re.compile(r"temp|tmp|open|lock|socket|connect|session|client|pool|executor|process|server|mock|patch", re.I)


def _chain(x: ast.AST) -> str:
    """self.request.user, or nothing when it is more than names with dots."""
    some = []
    while isinstance(x, ast.Attribute):
        some.append(x.attr)
        x = x.value
    return ".".join([x.id, *reversed(some)]) if isinstance(x, ast.Name) else ""


def _private(name: str) -> bool:
    """__rate is another name in each class."""
    return any(x.startswith("__") and not x.endswith("__") for x in name.split("."))


def _bound(some: list[ast.AST]) -> set[str]:
    """The names that get something here: by =, for, with, import, except … as, def, lambda and match."""
    out: set[str] = set()
    for y in some:
        if isinstance(y, ast.Name) and not isinstance(y.ctx, ast.Load):
            out.add(y.id)
        elif isinstance(y, ast.alias):
            out.add(y.asname or y.name.split(".")[0])
        elif isinstance(y, (*_DEFS, ast.ClassDef, ast.ExceptHandler, ast.MatchAs, ast.MatchStar)) and y.name:
            out.add(y.name)
        elif isinstance(y, ast.arg):
            out.add(y.arg)
        elif isinstance(y, (ast.TypeVar, ast.ParamSpec, ast.TypeVarTuple)):
            out.add(y.name)
        elif isinstance(y, ast.MatchMapping) and y.rest:
            out.add(y.rest)
    return out


class _Seen:
    """What lies in a statement, a function or an expression. It is asked for again with each part that the statement is in, so it stays with it."""

    def __init__(self, x: ast.AST):
        self.all = [*ast.walk(x)]
        self.made = _bound(self.all)
        self.says = Counter(
            y.id if isinstance(y, ast.Name) else y.arg for y in self.all if isinstance(y, (ast.Name, ast.arg))
        )
        self.wide = {n for y in self.all if isinstance(y, (ast.Global, ast.Nonlocal)) for n in y.names}


def _seen(x: ast.AST) -> _Seen:
    if not hasattr(x, "_seen"):
        x._seen = _Seen(x)
    return x._seen


class Part:
    """One place: some statements one after another, or one expression."""

    def __init__(self, nodes: list[ast.AST], of: ast.AST, top: ast.AST, firm: set[str], loose: set[str]):
        self.nodes, self.of, self.top, self.firm, self.loose = nodes, of, top, firm, loose
        last = nodes[-1]
        self.before = ""  # what stands before the call: "return ", or "image = "
        self.target: ast.AST | None = None
        self.value = isinstance(nodes[0], ast.expr)  # an expression by itself
        if isinstance(last, ast.Return) and last.value:
            self.before = "return "
        elif isinstance(last, ast.Assign) and len(last.targets) == 1 and _chain(last.targets[0]):
            self.target = last.targets[0]
            self.before = f"{_chain(self.target)} = "
        self.kind = "value" if self.value else self.before if self.before in ("", "return ") else "="
        self.a, self.b = (nodes[0].lineno, nodes[0].col_offset), (last.end_lineno, last.end_col_offset)
        self.lines = last.end_lineno - nodes[0].lineno + 1
        self.leaves: list[tuple[ast.AST, str, bool]] = []  # what can differ: (where, self.request.user, is it called?)
        self.maybe: set[int] = set()  # those that are not always asked for, or only after something was called
        self._called = False
        self._eaten: set[int] = set()
        self.made = set().union(*(_seen(n).made for n in nodes[:-1]))
        self.made |= _bound([y for y in _seen(last).all if y is not self.target]) if self.target else _seen(last).made
        raises = isinstance(nodes[0], ast.Raise) or not self.value and self.before == "" and isinstance(last, ast.Raise)
        self.form = "" if raises else self._form()  # who reads the code has to see that it ends there

    def _form(self) -> str:
        """What it looks like, with a hole for each name and value. Empty: it cannot be moved."""
        out: list[str] = [self.kind]
        return " ".join(out) if all(self._see(n, out, False, 0, False) for n in self.nodes) else ""

    def _see(self, x: ast.AST, out: list[str], called: bool, loops: int, maybe: bool) -> bool:
        if isinstance(x, _NEVER) or isinstance(x, ast.Return) and not (x.value and x is self.nodes[-1]):
            return False
        if isinstance(x, (ast.Break, ast.Continue)) and not loops:
            return False
        if isinstance(x, (ast.Attribute, ast.keyword)) and _private(getattr(x, "attr", None) or x.arg or ""):
            return False
        if isinstance(x, ast.comprehension) and x.is_async:
            return False
        if x is self.target:
            return True
        if isinstance(x, (ast.JoinedStr, ast.Constant)) and x.end_lineno > x.lineno:
            return False  # a text over several lines changes when its lines move
        if isinstance(x, (ast.Name, ast.Attribute)) and (name := _chain(x)):
            return self._name(x, name, out, called, maybe)
        if isinstance(x, ast.Constant) and type(x.value) in (str, int, float):
            out.append("_")
            self.leaves.append((x, repr(x.value), False))
            return True
        if isinstance(x, ast.JoinedStr):  # the words in it stay as they are
            out.append("f" + repr([y.value if isinstance(y, ast.Constant) else 0 for y in x.values]))
            holes = [y for y in x.values if isinstance(y, ast.FormattedValue)]
            return not any(y.format_spec or y.conversion != -1 for y in holes) and all(
                self._see(y.value, out, False, loops, maybe) for y in holes
            )
        out.append(f"({type(x).__name__}")
        if isinstance(x, ast.Call) and (_chain(x.func) or getattr(x.func, "attr", "")).split(".")[-1] in _EATS:
            self._eaten.update(id(y) for y in x.args)
        if isinstance(x, ast.GeneratorExp) and id(x) not in self._eaten:
            return False  # it runs later, when a name in it can be another thing
        for field, value in ast.iter_fields(x):
            if field in ("ctx", "type_comment", "kind"):
                continue
            out.append(field)
            if field == "annotation":  # no value: it can be there for a type checker only
                out.append(ast.dump(value))
                continue
            first = field in ("test", "iter", "items", "left") and not isinstance(
                x, ast.While
            )  # asked for at once, and once
            perhaps = maybe or isinstance(x, _PERHAPS) and not first
            within = loops + (field == "body" and isinstance(x, (ast.For, ast.While)))  # not its else
            for y in value if isinstance(value, list) else [value]:
                if not isinstance(y, ast.AST):
                    out.append(repr(y))
                elif not self._see(y, out, field == "func", within, perhaps):
                    return False
        self._called = self._called or isinstance(x, _RUNS)
        out.append(")")
        return True

    def _name(self, x: ast.AST, name: str, out: list[str], called: bool, maybe: bool) -> bool:
        first, *rest = name.split(".")
        if _WHO & {first, *rest} or _private(name):
            return False
        if isinstance(x.ctx, ast.Store):
            out.append(f"<{name}")
            return isinstance(x, ast.Name)  # self.size = 1 in the middle: others can see that
        if called and isinstance(x, ast.Attribute):  # beds.mow(…): beds can differ, mow cannot
            out.append(f".{x.attr}")
            return self._see(x.value, out, False, 0, maybe)
        if first in self.made:
            out.append(f"!{name}")
            return True
        out.append("_")
        self.leaves.append((x, name, called))
        if maybe or self._called:
            self.maybe.add(id(x))
        return True

    def can_move(self, lines: list[str]) -> bool:
        """Does nobody around it see a difference when it is in a function of its own?"""
        own = self.target.id if isinstance(self.target, ast.Name) else ""
        here, around = [_seen(n).says for n in self.nodes], _seen(self.of)
        if own and (own in self.made or sum(x[own] for x in here) > 1):
            return False  # size = size + 1
        if any(around.says[n] > sum(x[n] for x in here) for n in self.made):
            return False  # read again, or had something in it before
        if around.wide & (self.made | {own}):
            return False
        if self.value:
            return True
        if self._ends_with_it():
            return False
        head, tail = lines[self.a[0] - 1].encode()[: self.a[1]], lines[self.b[0] - 1].encode()[self.b[1] :]
        return not head.strip() and not tail.strip()  # nothing else on its lines, no comment either

    def _ends_with_it(self) -> bool:
        """Is something made here that would be gone when the function is done, such as a folder for a while?"""
        if self.kind == "return ":
            return False
        for y in self._all():
            if y is self.nodes[-1] or not (isinstance(y, ast.Assign) and isinstance(y.value, ast.Call)):
                continue
            what = (_chain(y.value.func) or getattr(y.value.func, "attr", "")).split(".")[-1]
            if _LIVES.search(what):
                return True
            names = _bound([*y.targets]) if what[:1].isupper() else set()
            if self.target is not None and any(
                isinstance(z, ast.Attribute) and isinstance(z.value, ast.Name) and z.value.id in names
                for z in ast.walk(self.nodes[-1].value)
            ):
                return True
        return False

    def _all(self) -> Iterator[ast.AST]:
        for n in self.nodes:
            yield from _seen(n).all

    def around(self) -> set[str]:
        """The names that the function around it makes itself."""
        if not hasattr(self.of, "_around"):
            some = [y for y in ast.walk(self.of) if y is not self.of]
            self.of._around = _bound([*some, *getattr(self.top, "type_params", ())])
        return self.of._around

    def has(self, name: str) -> bool:
        """Is this name there for certain before this place? A function is given all it needs at once, also what it would ask for later, or never."""
        if "." in name or name in self.loose:
            return False
        if name not in self.around():
            return name in self.firm
        if name in {x.arg for x in ast.walk(self.of.args) if isinstance(x, ast.arg)}:
            return True
        return any(
            isinstance(y, ast.Name) and y.id == name and isinstance(y.ctx, ast.Store)
            for x in self.of.body
            if x.end_lineno < self.a[0] and isinstance(x, (ast.Assign, ast.AnnAssign, ast.With, ast.Expr))
            for y in ast.walk(x)
        )

    def notes(self, all_: dict[int, str]) -> tuple[str, ...]:
        return tuple(all_[n] for n in range(self.a[0], self.b[0] + 1) if n in all_)


def _notes(text: str) -> dict[int, str]:
    """The comment in each line that has one."""
    some = tokenize.generate_tokens(io.StringIO(text).readline)
    return {x.start[0]: x.string.strip() for x in some if x.type == tokenize.COMMENT}


def _firm(tree: ast.Module) -> tuple[set[str], set[str]]:
    """The names that are there from the start and stay what they are, and those that a function can change."""
    some = [x for x in tree.body if isinstance(x, (*_DEFS, ast.ClassDef, ast.Import, ast.ImportFrom))]
    some += [y for x in tree.body if isinstance(x, (ast.Assign, ast.AnnAssign)) and x.value for y in ast.walk(x)]
    loose = {n for x in ast.walk(tree) if isinstance(x, (ast.Global, ast.Nonlocal)) for n in x.names}
    brought = [a for x in some if isinstance(x, (ast.Import, ast.ImportFrom)) for a in x.names]
    return (_bound([*some, *brought]) | set(dir(builtins))) - loose, loose


def _looks(tree: ast.Module) -> tuple[dict[int, int], dict[int, int]]:
    """A number for the look of each statement and call, rougher than Part.form, and how often there is one. It keeps the slow look to what can match."""
    known: dict[tuple, int] = {}
    of: dict[int, int] = {}
    many: dict[int, int] = defaultdict(int)

    def look(x: ast.AST) -> int:
        if isinstance(x, (ast.Name, ast.Attribute)) and _chain(x) or isinstance(x, ast.Constant):
            key: tuple = ("_",)
        else:
            some = [(type(x).__name__,)]
            for field, value in ast.iter_fields(x):
                for y in value if isinstance(value, list) else [value]:
                    if isinstance(y, ast.AST) and not isinstance(y, (ast.Load, ast.Store)):
                        some.append((field, look(y)))
            if isinstance(x, (ast.Return, ast.Assign)) and x.value:  # where it goes does not count for the last one
                some = [("gives",), ("value", look(x.value))]
            key = tuple(some)
        n = known.setdefault(key, len(known))
        if isinstance(x, (ast.stmt, ast.Call, ast.Subscript)):
            of[id(x)] = n
            many[n] += 1
        return n

    look(tree)
    return of, many


def _parts(tree: ast.Module) -> Iterator[Part]:
    """All that could be one of several, in the functions of this file. A part takes time to make, so it is made only when enough others have its rough look."""
    firm, loose = _firm(tree)
    groups: dict[tuple, list[int]] = defaultdict(list)
    places = [*_places(tree)]
    for look, nodes, *_ in places:
        groups[look].append(nodes[-1].end_lineno - nodes[0].lineno + 1)
    enough = {look for look, lines in groups.items() if _could_save(lines)}
    for look, nodes, of, top in places:
        if look in enough:
            yield Part(nodes, of, top, firm, loose)


def _could_save(lines: list[int]) -> bool:
    """One of them stays, and a call stands where each was."""
    return sum(lines) - min(lines) - len(lines) >= LEAST


def _places(tree: ast.Module) -> Iterator[tuple[tuple, list[ast.AST], ast.AST, ast.AST]]:
    """Each of them: its rough look, the statements or the expression, the function around it, and what that lies in on top."""
    of_, many = _looks(tree)
    runs: dict[tuple, int] = {}  # a number for each row of looks

    def one_of_several(x: ast.AST) -> bool:
        return many[of_[id(x)]] > 1

    for top in tree.body:
        todo: list[tuple[ast.AST, ast.AST | None]] = [(top, None)]
        while todo:
            x, of = todo.pop()
            if isinstance(x, (*_DEFS, ast.ClassDef)) and of is not None:
                continue  # a function or a class in a function: what it sees around it is not ours to follow
            if isinstance(x, _DEFS):
                of = x
            for field, value in ast.iter_fields(x):
                some = [y for y in (value if isinstance(value, list) else [value]) if isinstance(y, ast.AST)]
                if field in ("decorator_list", "returns", "annotation") or isinstance(x, _DEFS) and field == "args":
                    continue
                todo += [(y, of) for y in some]
                if of is None or not some:
                    continue
                if isinstance(some[0], ast.stmt):
                    said = isinstance(some[0], ast.Expr) and isinstance(some[0].value, ast.Constant)
                    for a in range(said, len(some)):
                        row = -1
                        for b in range(a + 1, min(len(some), a + LONGEST) + 1):
                            if not one_of_several(some[b - 1]):
                                break
                            row = runs.setdefault((row, of_[id(some[b - 1])]), len(runs))
                            if some[b - 1].end_lineno > some[a].lineno:
                                yield ("row", row), some[a:b], of, top
                else:
                    for y in some:
                        if (
                            isinstance(y, (ast.Call, ast.Subscript))
                            and y.end_lineno - y.lineno >= 2
                            and one_of_several(y)
                        ):
                            yield ("value", of_[id(y)]), [y], of, top


class Plan:
    """Some parts that look the same, and the one function for them."""

    def __init__(self, some: list[Part], lines: list[str], taken: set[str]):
        self.parts, self.saves = some, 0
        self.give: dict[tuple, str] = {}  # what each of them gives: its name in the function
        self.said: dict[tuple, list[str]] = {}  # the same, as each place writes it
        self.where: list[tuple[ast.AST, str]] = []
        if not self._holes(lines):
            return
        self.name = _title(some, taken)
        self.text = self._function(some[0], lines)
        if self.name:
            self.saves = len(lines) - len(self.put(lines, lines)[0])

    def _holes(self, lines: list[str]) -> bool:
        """What differs, and what the function cannot see by itself. No, when that is too much or not clear."""
        known, holes, rows = [p.around() for p in self.parts], set(), []
        stay = set(self.parts[0].made)  # the names that the function still says itself
        for some in zip(*(p.leaves for p in self.parts)):
            row = tuple(x[1] for x in some)
            value = isinstance(some[0][0], ast.Constant)
            if any(isinstance(x[0], ast.Constant) != value for x in some) and value:
                return False
            own = not value and any(x.split(".")[0] in k for x, k in zip(row, known))
            if len(set(row)) == 1 and not own:
                stay.add(row[0].split(".")[0])
                continue
            if some[0][2] or any(x in ("self", "cls") for x in row):
                return False  # another function is called, or it needs all of an object
            if not value and any(id(x[0]) in p.maybe and not p.has(x[1]) for x, p in zip(some, self.parts)):
                return False
            if len(set(row)) > 1:
                holes.add(row)
            rows.append((row, some, value))
        for row, some, value in rows:
            if row not in self.give:
                self.give[row] = _given(row, some[0][0], self.parts[0], stay | {*self.give.values()})
                self.said[row] = ["\n".join(x.decode() for x in _cut(lines, y[0])) if value else y[1] for y in some]
            self.where.append((some[0][0], self.give[row]))
        return len(holes) <= (HOLES if self.parts[0].lines > 2 else 1) and len(self.give) <= GIVEN

    def _function(self, p: Part, lines: list[str]) -> str:
        """The text of the function: that of the first place, with its own names for what differs."""
        rows = [x.encode() for x in lines[p.a[0] - 1 : p.b[0]]]
        inset = len(rows[0]) - len(rows[0].lstrip())
        rows[-1] = rows[-1][: p.b[1]]
        cuts = [(x.lineno, x.col_offset, x.end_lineno, x.end_col_offset, to) for x, to in self.where]
        if p.target is not None:
            last = p.nodes[-1]
            head = rows[last.lineno - p.a[0]][last.col_offset :]
            skip = len(head) - len(head.partition(b"=")[2].lstrip())  # a bracket can stand before the value
            cuts.append((last.lineno, last.col_offset, last.lineno, last.col_offset + skip, "return "))
        for a, c, b, d, to in sorted(cuts, key=lambda x: (-x[0], -x[1])):
            i, j = a - p.a[0], b - p.a[0]
            if to == "return ":
                rows[i + 1 :] = _shifted(rows[i], rows[i + 1 :], len(to) - (d - c))
            rows[i : j + 1] = [rows[i][:c] + to.encode() + rows[j][d:]]
        bare = rows
        if p.value:
            rows = [b" " * inset + b"return " + rows[0][p.a[1] :], *_shifted(rows[0], rows[1:], inset + 7 - p.a[1])]
        head = f"def {self.name}({', '.join(self.give.values())}):\n"
        text = f"{head}{textwrap.indent(textwrap.dedent(chr(10).join(x.decode() for x in rows)), '    ')}\n"
        if p.value and shape.tree(text) is None:  # it went on in the next line, as brackets stood around it
            rows = [b" " * p.a[1] + bare[0][p.a[1] :], *bare[1:]]
            inner = textwrap.dedent(chr(10).join(x.decode() for x in rows))
            text = f"{head}    return (\n{textwrap.indent(inner, '        ')}\n    )\n"
        return text

    def put(self, lines: list[str], was: list) -> tuple[list[str], list]:
        """The lines of the file with it, and for each the one of was that it came from."""
        was = [*was]
        rows = [x.encode() for x in lines]
        for n, p in reversed([*enumerate(self.parts)]):
            i, j = p.a[0] - 1, p.b[0] - 1
            call = f"{p.before}{self.name}({', '.join(x[n] for x in self.said.values())})"
            rows[i : j + 1] = [rows[i][: p.a[1]] + call.encode() + rows[j][p.b[1] :]]
            was[i : j + 1] = [was[i]]
        top = self.parts[0].top
        at = min([top.lineno, *(d.lineno for d in getattr(top, "decorator_list", ()))]) - 1
        while at and rows[at - 1].lstrip().startswith(b"#"):
            at -= 1
        new = [*self.text.split("\n"), ""]
        rows[at:at] = [x.encode() for x in new]
        was[at:at] = [was[self.parts[0].a[0] - 1]] * len(new)
        return [x.decode() for x in rows], was


def _shifted(first: bytes, rows: list[bytes], by: int) -> list[bytes]:
    """The lines below it, when they stand under something behind a bracket of the first one."""
    if first.rstrip()[-1:] in (b"(", b"[", b"{"):
        return rows
    return [x if not x.strip() else b" " * by + x if by > 0 else x[min(-by, len(x) - len(x.lstrip())) :] for x in rows]


def _cut(lines: list[str], x: ast.AST) -> list[bytes]:
    rows = [y.encode() for y in lines[x.lineno - 1 : x.end_lineno]]
    rows[-1] = rows[-1][: x.end_col_offset]
    return [rows[0][x.col_offset :], *rows[1:]]


def _given(row: tuple, node: ast.AST, p: Part, names: set[str]) -> str:
    """A name for what differs: the last word of it when all have the same one, or what it is handed over as."""
    last = {x.split(".")[-1] for x in row}
    if not isinstance(node, ast.Constant) and len(last) == 1:
        return _free(last.pop(), names)
    for y in p._all():
        if isinstance(y, ast.keyword) and y.value is node and y.arg:
            return _free(y.arg, names)
        if isinstance(y, ast.Attribute) and y.value is node:
            return _free("source", names)
    if isinstance(node, ast.Constant):
        return _free("number" if row[0][0] not in "'\"" else "name" if row[0][1:-1].isidentifier() else "text", names)
    return _free("value", names)


def _free(name: str, taken: set[str]) -> str:
    for n in range(1, 1000):
        one = name if n == 1 else f"{name}_{n}"
        if one not in taken and not keyword.iskeyword(one) and not hasattr(builtins, one):
            return one
    raise ValueError(name)


def _title(some: list[Part], taken: set[str]) -> str:
    """What it gives when all call it the same, else what it does: the last words that it calls."""
    gives = {p.before[:-3].split(".")[-1].strip("_") for p in some if p.target is not None}
    if len(gives) == 1:
        return _free(f"_make_{gives.pop() or 'it'}", taken)
    calls = sorted(
        (y.func for y in some[0]._all() if isinstance(y, ast.Call)), key=lambda y: (y.end_lineno, y.end_col_offset)
    )
    calls = [_chain(y) or getattr(y, "attr", "") for y in calls]
    words = [w for x in dict.fromkeys(calls) if (w := x.split(".")[-1].strip("_").lower())]
    return _free("_" + "_".join(words[:2]), taken) if words else ""


def merge(text: str, stays: Callable[[str], bool] = lambda name: False) -> tuple[str, list[dict]]:
    """The text with each of them once, and what was done: [{"name", "at": the lines where they stood, "saves"}]"""
    done: list[dict] = []
    was: list[int] = [*range(1, text.count("\n") + 2)]
    seen = 0
    while len(done) < MOST and seen < MANY and "\r" not in text and "\f" not in text:
        try:
            best, lines, n = _best(text, stays)
            seen += n
            if best is None:
                break
            after, came = best.put(lines, was)
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                compile("\n".join(after), "", "exec", dont_inherit=True)
        except (RecursionError, SyntaxError, ValueError, tokenize.TokenError):
            break
        done.append({"name": best.name, "at": [was[p.a[0] - 1] for p in best.parts], "saves": best.saves})
        text, was = "\n".join(after), came
    return text, done


def _best(text: str, stays: Callable[[str], bool]) -> tuple[Plan | None, list[str], int]:
    """The one that saves most, and how many places were looked at."""
    tree, lines, best, n = shape.tree(text), text.split("\n"), None, 0
    if tree is not None:
        notes = _notes(text)
        taken = {getattr(y, k) for y in ast.walk(tree) for k in ("id", "name", "asname", "arg") if getattr(y, k, None)}
        groups: dict[str, list[Part]] = defaultdict(list)
        places = [*islice(_parts(tree), MANY)]
        n = len(places)
        for p in places:
            if p.form and not stays(getattr(p.top, "name", "")):
                groups[p.form].append(p)
        for some in groups.values():
            if not _could_save([p.lines for p in some]):
                continue
            some = _apart([p for p in some if p.can_move(lines)])
            if len(some) < 2 or len({p.notes(notes) for p in some}) > 1:
                continue
            plan = Plan(some, lines, taken)
            if plan.saves >= LEAST and (best is None or plan.saves > best.saves):
                best = plan
    return best, lines, n


def _apart(some: list[Part]) -> list[Part]:
    """Those that do not lie in each other, from the top."""
    out: list[Part] = []
    for p in sorted(some, key=lambda p: p.a):
        if not out or p.a >= out[-1].b:
            out.append(p)
    return out
