"""What stands in one Python file more than once, with a few names or values changed, becomes one function that all of them call.

It takes only what means the same in each place, and what can move without a change of what it does: no return in the middle, nothing that is read again
further on, no name that somebody else can see change. The tests of the project judge it, as with every other part of the patch.
"""

from __future__ import annotations

import ast
import builtins
import keyword
import re
import textwrap
from collections import defaultdict
from collections.abc import Callable, Iterator

from . import shape

LEAST = 4  # lines that it has to save, with the new function and the calls counted in
HOLES = 3  # what may differ between the copies. With more, one function for all of them is harder to read than they are
GIVEN = 5  # what such a function is given, at most
LONGEST = 15  # statements in one run
MOST = 20  # for one file
_NEVER = (ast.Await, ast.Yield, ast.YieldFrom, ast.Lambda, ast.NamedExpr, ast.Global, ast.Nonlocal, ast.Delete)
_NEVER += (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Import, ast.ImportFrom, ast.AsyncFor, ast.AsyncWith)
_WHO = {"super", "locals", "vars", "dir", "globals", "eval", "exec", "warn", "inspect", "_getframe", "__class__"}
_DEFS = (ast.FunctionDef, ast.AsyncFunctionDef)
_PERHAPS = (ast.If, ast.IfExp, ast.BoolOp, ast.For, ast.While, ast.Try, ast.ExceptHandler, ast.Match, ast.Compare)
_PERHAPS += (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp, ast.With, ast.Assert)


def _chain(x: ast.AST) -> str:
    """self.request.user, or nothing when it is more than names with dots."""
    some = []
    while isinstance(x, ast.Attribute):
        some.append(x.attr)
        x = x.value
    return ".".join([x.id, *reversed(some)]) if isinstance(x, ast.Name) else ""


def _bound(some: list[ast.AST]) -> set[str]:
    """The names that get something here: by =, for, with, import, except … as, def and match."""
    out: set[str] = set()
    for y in some:
        if isinstance(y, ast.Name) and not isinstance(y.ctx, ast.Load):
            out.add(y.id)
        elif isinstance(y, ast.alias):
            out.add(y.asname or y.name.split(".")[0])
        elif isinstance(y, (*_DEFS, ast.ClassDef, ast.ExceptHandler, ast.MatchAs, ast.MatchStar)) and y.name:
            out.add(y.name)
        elif isinstance(y, ast.MatchMapping) and y.rest:
            out.add(y.rest)
    return out


class Part:
    """One place: some statements one after another, or one expression."""

    def __init__(self, nodes: list[ast.AST], of: ast.AST, top: ast.AST):
        self.nodes, self.of, self.top = nodes, of, top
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
        inner = [y for n in nodes for y in ast.walk(n)]
        self.inside = {id(y) for y in inner}
        self.made = _bound([y for y in inner if y is not self.target])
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
        loops += isinstance(x, (ast.For, ast.While))
        for field, value in ast.iter_fields(x):
            if field in ("ctx", "type_comment", "kind"):
                continue
            out.append(field)
            perhaps = maybe or isinstance(x, _PERHAPS) and field not in ("test", "iter", "items", "left")
            for y in value if isinstance(value, list) else [value]:
                if not isinstance(y, ast.AST):
                    out.append(repr(y))
                elif not self._see(y, out, field == "func", loops, perhaps):
                    return False
        self._called = self._called or isinstance(x, (ast.Call, ast.Subscript))
        out.append(")")
        return True

    def _name(self, x: ast.AST, name: str, out: list[str], called: bool, maybe: bool) -> bool:
        first, *rest = name.split(".")
        if _WHO & {first, *rest}:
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
        if maybe or rest and self._called:
            self.maybe.add(id(x))
        return True

    def can_move(self, lines: list[str]) -> bool:
        """Does nobody around it see a difference when it is in a function of its own?"""
        own = self.target.id if isinstance(self.target, ast.Name) else ""
        if own and any(isinstance(y, ast.Name) and y.id == own and y is not self.target for y in self._all()):
            return False  # size = size + 1
        if own in self.made:
            return False
        for y in ast.walk(self.of):
            if id(y) in self.inside:
                continue
            if getattr(y, "id", getattr(y, "arg", "")) in self.made and isinstance(y, (ast.Name, ast.arg)):
                return False  # read again, or had something in it before
            if isinstance(y, (ast.Global, ast.Nonlocal)) and (self.made | {own}) & set(y.names):
                return False
        if self.value:
            return True
        head, tail = lines[self.a[0] - 1].encode()[: self.a[1]], lines[self.b[0] - 1].encode()[self.b[1] :]
        return not head.strip() and not tail.strip()  # nothing else on its lines, no comment either

    def _all(self) -> Iterator[ast.AST]:
        for n in self.nodes:
            yield from ast.walk(n)

    def around(self) -> set[str]:
        """The names that the function around it makes itself."""
        if not hasattr(self.of, "_around"):
            a = self.of.args
            some = [*a.posonlyargs, *a.args, *a.kwonlyargs, *filter(None, (a.vararg, a.kwarg))]
            self.of._around = {x.arg for x in some} | _bound([y for y in ast.walk(self.of) if y is not self.of])
        return self.of._around

    def has(self, name: str) -> bool:
        """Is this name there for certain before this place? A function is given all it needs at once, also what it would ask for later, or never."""
        if "." in name:
            return False
        if name in {x.arg for x in ast.walk(self.of.args) if isinstance(x, ast.arg)} or name not in self.around():
            return True
        return any(
            isinstance(y, ast.Name) and y.id == name and isinstance(y.ctx, ast.Store)
            for x in self.of.body
            if x.end_lineno < self.a[0] and isinstance(x, (ast.Assign, ast.AnnAssign, ast.With, ast.Expr))
            for y in ast.walk(x)
        )

    def notes(self, lines: list[str]) -> tuple[str, ...]:
        return tuple(m[1].strip() for x in lines[self.a[0] - 1 : self.b[0]] if (m := re.search(r"(#[^'\"]*)$", x)))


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
    """All that could be one of several, in the functions of this file."""
    of_, many = _looks(tree)

    def one_of_several(x: ast.AST) -> bool:
        return many[of_[id(x)]] > 1

    for top in tree.body:
        todo: list[tuple[ast.AST, ast.AST | None]] = [(top, None)]
        while todo:
            x, of = todo.pop()
            if isinstance(x, _DEFS):
                if of is not None:
                    continue  # a function in a function: what it sees around it is not ours to follow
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
                        for b in range(a + 1, min(len(some), a + LONGEST) + 1):
                            if not one_of_several(some[b - 1]):
                                break
                            if some[b - 1].end_lineno > some[a].lineno:
                                yield Part(some[a:b], of, top)
                else:
                    for y in some:
                        if (
                            isinstance(y, (ast.Call, ast.Subscript))
                            and y.end_lineno - y.lineno >= 2
                            and one_of_several(y)
                        ):
                            yield Part([y], of, top)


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
            self.saves = len(lines) - self.put(lines).count("\n") - 1

    def _holes(self, lines: list[str]) -> bool:
        """What differs, and what the function cannot see by itself. No, when that is too much or not clear."""
        known, holes = [p.around() for p in self.parts], set()
        for some in zip(*(p.leaves for p in self.parts)):
            row = tuple(x[1] for x in some)
            value = isinstance(some[0][0], ast.Constant)
            if any(isinstance(x[0], ast.Constant) != value for x in some) and value:
                return False
            own = not value and any(x.split(".")[0] in k for x, k in zip(row, known))
            if len(set(row)) == 1 and not own:
                continue
            if some[0][2] or any(x in ("self", "cls") for x in row):
                return False  # another function is called, or it needs all of an object
            if not value and any(id(x[0]) in p.maybe and not p.has(x[1]) for x, p in zip(some, self.parts)):
                return False
            if len(set(row)) > 1:
                holes.add(row)
            if row not in self.give:
                self.give[row] = _given(row, some[0][0], self.parts[0], {*self.give.values()})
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

    def put(self, lines: list[str]) -> str:
        """The text of the file with it."""
        rows = [x.encode() for x in lines]
        for n, p in reversed([*enumerate(self.parts)]):
            i, j = p.a[0] - 1, p.b[0] - 1
            call = f"{p.before}{self.name}({', '.join(x[n] for x in self.said.values())})"
            rows[i : j + 1] = [rows[i][: p.a[1]] + call.encode() + rows[j][p.b[1] :]]
        top = self.parts[0].top
        at = min([top.lineno, *(d.lineno for d in getattr(top, "decorator_list", ()))]) - 1
        while at and rows[at - 1].lstrip().startswith(b"#"):
            at -= 1
        rows[at:at] = [*(x.encode() for x in self.text.split("\n")), b""]
        return "\n".join(x.decode() for x in rows)


def _shifted(first: bytes, rows: list[bytes], by: int) -> list[bytes]:
    """The lines below it, when they stand under something behind a bracket of the first one."""
    if first.rstrip()[-1:] in (b"(", b"[", b"{"):
        return rows
    return [x if not x.strip() else b" " * by + x if by > 0 else x[min(-by, len(x) - len(x.lstrip())) :] for x in rows]


def _cut(lines: list[str], x: ast.AST) -> list[bytes]:
    rows = [y.encode() for y in lines[x.lineno - 1 : x.end_lineno]]
    rows[-1] = rows[-1][: x.end_col_offset]
    return [rows[0][x.col_offset :], *rows[1:]]


def _given(row: tuple, node: ast.AST, p: Part, taken: set[str]) -> str:
    """A name for what differs: the last word of it when all have the same one, or what it is handed over as."""
    last = {x.split(".")[-1] for x in row}
    names = {y.id for y in p._all() if isinstance(y, ast.Name)} | taken
    if not isinstance(node, ast.Constant) and len(last) == 1:
        return _free(last.pop(), names - {x for x in row if "." not in x} | taken)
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
        return _free(f"_make_{gives.pop()}", taken)
    calls = sorted(
        (y.func for y in some[0]._all() if isinstance(y, ast.Call)), key=lambda y: (y.end_lineno, y.end_col_offset)
    )
    calls = [_chain(y) or getattr(y, "attr", "") for y in calls]
    words = [x.split(".")[-1].strip("_").lower() for x in dict.fromkeys(calls) if x]
    return _free("_" + "_".join(words[:2]), taken) if words else ""


def merge(text: str, stays: Callable[[str], bool] = lambda name: False) -> tuple[str, list[dict]]:
    """The text with each of them once, and what was done: [{"name", "at": the lines where they stood, "saves"}]"""
    done: list[dict] = []
    while len(done) < MOST and "\r" not in text and "\f" not in text:
        tree = shape.tree(text)
        if tree is None:
            break
        lines = text.split("\n")
        taken = {getattr(y, k) for y in ast.walk(tree) for k in ("id", "name", "asname", "arg") if getattr(y, k, None)}
        groups: dict[str, list[Part]] = defaultdict(list)
        for p in _parts(tree):
            if p.form and not stays(getattr(p.top, "name", "")):
                groups[p.form].append(p)
        best: Plan | None = None
        for some in groups.values():
            if sum(p.lines for p in some) - min(p.lines for p in some) - len(some) < LEAST:
                continue
            some = _apart([p for p in some if p.can_move(lines)])
            if len(some) < 2 or len({p.notes(lines) for p in some}) > 1:
                continue
            plan = Plan(some, lines, taken)
            if plan.saves >= LEAST and (best is None or plan.saves > best.saves):
                best = plan
        if best is None or shape.tree(after := best.put(lines)) is None:
            break
        text = after
        done.append({"name": best.name, "at": [p.a[0] for p in best.parts], "saves": best.saves})
    return text, done


def _apart(some: list[Part]) -> list[Part]:
    """Those that do not lie in each other, from the top."""
    out: list[Part] = []
    for p in sorted(some, key=lambda p: p.a):
        if not out or p.a >= out[-1].b:
            out.append(p)
    return out
