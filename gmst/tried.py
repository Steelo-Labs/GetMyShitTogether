"""Two functions that look nothing alike can do one job. So try them: the same input into both, and see whether the same comes out.

Only when somebody asks for it (`gmst try`), as this runs code of the repository. And only code that cannot do anything but work out an answer:

  1. It is read first. A function is taken only when all that it names is its own, a helper beside it, or on a short list of things that work out
     something: no files, no network, no other program, no environment, nothing hidden behind a name with an underscore.
  2. It runs in a program of its own, without your environment, that is stopped when it takes too long or too much memory. In Python that program
     ends at once when anything in it opens a file, connects, starts a program or loads a module. JavaScript and TypeScript run in Node with its
     permissions off (no files, no programs) and in a world of their own that has nothing to connect with, so this needs Node 23.5 or later.

None of this is a wall that nobody can climb. So it is a command of its own, and says that it runs code: use it on code whose tests you would run too.

What comes out is no guess: “the same for 61 of 61 inputs” is said with the number.
"""

from __future__ import annotations

import ast
import contextlib
import itertools
import json
import math
import os
import re
import struct
import subprocess
import sys
import threading
import time
from collections import Counter, defaultdict
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

from . import before, git, tools
from . import paths as P
from .scan import Cancelled, Progress

LONGEST = 80  # lines of a function that is tried
WAIT = 1.0  # seconds without a word: this one hangs, on with the next
ATONCE = 4  # programs
AGAIN = 20  # so many that ran out of time get a second go
MEMORY = 512 << 20  # bytes for each
MOST = 4000  # functions of one language
ENOUGH = 12  # so many inputs that both could work with
DIFFERENT = 5  # so many different answers among them, else the same answer says little
NEARLY = 0.9  # of the inputs: one job, but the two have grown apart, and somebody gets the wrong one
FEW = 4  # of an answer that is only yes or no: so often each

# What a function may name. Each of these works something out and does nothing else.
_BUILT = set(
    "abs all any ascii bin bool bytes chr complex dict divmod enumerate filter float format frozenset hash hex int isinstance issubclass iter len list map max min "
    "next oct ord pow range repr reversed round set slice sorted str sum tuple type zip True False None NotImplemented Exception ValueError TypeError KeyError "
    "IndexError AttributeError ZeroDivisionError StopIteration ArithmeticError LookupError OverflowError RuntimeError AssertionError UnicodeError NotImplementedError".split()
)
_TYPES = set(
    "Any Optional Union List Dict Tuple Set FrozenSet Iterable Iterator Sequence Mapping MutableMapping MutableSequence Callable Generator Literal Hashable Sized Collection "
    "Container TypeVar Final Type Deque DefaultDict Reversible Number cast overload".split()
)
# Of each module the names, one by one: a module that is written in Python has others in it, and those lead to everything.
_TAKES = {
    "math": {x for x in dir(math) if x[0] != "_"},  # written in C, so there is nothing behind them
    "itertools": {x for x in dir(itertools) if x[0] != "_"},
    "re": set(
        "compile match search fullmatch split findall finditer sub subn escape I M S X A U IGNORECASE MULTILINE DOTALL VERBOSE ASCII UNICODE".split()
    ),
    "collections": set("Counter defaultdict OrderedDict deque ChainMap".split()),
    "functools": set("reduce partial cmp_to_key".split()),
    "string": set(
        "ascii_letters ascii_lowercase ascii_uppercase digits hexdigits octdigits punctuation whitespace printable capwords".split()
    ),
    "operator": set(
        "add sub mul truediv floordiv mod neg pos eq ne lt le gt ge and_ or_ xor not_ itemgetter concat contains getitem".split()
    ),
    "bisect": set("bisect bisect_left bisect_right insort insort_left insort_right".split()),
    "heapq": set("heappush heappop heapify heapreplace heappushpop merge nlargest nsmallest".split()),
    "statistics": set("mean median mode stdev variance pstdev pvariance fmean".split()),
    "unicodedata": set("normalize category combining".split()),
    "textwrap": set("dedent indent wrap fill shorten".split()),
    "json": set("dumps loads".split()),
    "html": set("escape unescape".split()),
    "fractions": {"Fraction"},
    "decimal": {"Decimal"},
    "copy": {"copy", "deepcopy"},
    "typing": _TYPES,
    "__future__": {"annotations"},
    "collections.abc": _TYPES,
}
# Only what is on this list. What Python learns later is not tried until somebody looked at it.
_NODES = tuple(
    getattr(ast, x)
    for x in (
        "FunctionDef arguments arg Return Assign AugAssign AnnAssign For While If Raise Try Assert Expr Pass Break Continue Nonlocal ExceptHandler Delete "
        "BoolOp NamedExpr BinOp UnaryOp Lambda IfExp Dict Set ListComp SetComp DictComp GeneratorExp comprehension Yield YieldFrom Compare Call keyword "
        "FormattedValue JoinedStr Constant Attribute Subscript Starred Name List Tuple Slice expr_context boolop operator unaryop cmpop"
    ).split()
)
_NEVER = set(
    "open eval exec compile getattr setattr delattr globals locals vars dir breakpoint input memoryview object super exit quit help print".split()
)
_HIDDEN = re.compile(
    r"_|(?:gi|cr|ag|f|tb|co|func)_|(?:obj|format_map|with_traceback)$"
)  # ways from a thing to what is behind it
_FIELD = re.compile(r"\{[^{}:!]*[.\[]")  # "{0.__class__}" goes there too


class _No(Exception):
    pass


def _own(node: ast.AST) -> set[str]:
    """The names that this function makes itself."""
    out = set()
    for n in ast.walk(node):
        if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
            out.add(n.id)
        elif isinstance(n, ast.arg):
            out.add(n.arg)
        elif isinstance(n, (ast.FunctionDef, ast.ExceptHandler)) and n.name:
            out.add(n.name)
    return out


def _taken(tree: ast.Module) -> dict[str, tuple[str, str]]:
    """What the file takes from elsewhere: the name here, and (module, name there)."""
    out = {}
    for n in tree.body:
        if isinstance(n, ast.Import):
            for a in n.names:
                out[a.asname or a.name.split(".")[0]] = (a.name if a.asname else a.name.split(".")[0], "")
        elif isinstance(n, ast.ImportFrom):
            for a in n.names:
                out[a.asname or a.name] = ("." if n.level else n.module or "", a.name)
    return out


def python(text: str) -> dict[tuple[str, int], tuple[str, str, int]]:
    """Of each function at the top of a file that can be tried: (name, line) to (code that stands by itself, its name, how many inputs it needs)."""
    if any(len(x) > WIDEST for x in text.split("\n")):
        return {}
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return {}
    taken, made = _taken(tree), {}
    for n in tree.body:
        if isinstance(n, ast.FunctionDef):
            made[n.name] = n
        elif isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            made[n.targets[0].id] = n
        elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and n.value:
            made[n.target.id] = ast.Assign([n.target], n.value, lineno=n.lineno)
    out = {}
    for name, n in made.items():
        if not isinstance(n, ast.FunctionDef) or (n.end_lineno or 0) - n.lineno >= LONGEST:
            continue
        try:
            needs: dict[str, ast.AST] = {}
            _check(n, made, taken, needs)
            some = [*n.args.posonlyargs, *n.args.args]
            count = len(some) - len(n.args.defaults)
            if any(d is None for d in n.args.kw_defaults) or not some and not n.args.vararg:
                continue
            code = "\n".join(ast.unparse(_plain(x)) for x in needs.values())
        except (_No, RecursionError, ValueError):
            continue
        out[name, n.lineno] = (_heads(needs, taken) + code, name, min(max(count, 2 if n.args.vararg else 1), 4))
    return out


def _heads(needs: dict[str, ast.AST], taken: dict[str, tuple[str, str]]) -> str:
    used = {x.id for n in needs.values() for x in ast.walk(n) if isinstance(x, ast.Name)}
    out = "from __future__ import annotations\n"
    for name, (module, there) in taken.items():
        if name in used and module != "__future__":
            out += f"from {module} import {there} as {name}\n" if there else f"import {module} as {name}\n"
    return out


def _plain(n: ast.AST) -> ast.AST:
    """Without its types, as these may name what is not here."""
    for x in ast.walk(n):
        if isinstance(x, ast.FunctionDef):
            x.returns = None
        elif isinstance(x, ast.arg):
            x.annotation = None
    return n


def _name(n: ast.AST) -> str:
    return n.name if isinstance(n, ast.FunctionDef) else n.targets[0].id if isinstance(n, ast.Assign) else ""


def _check(n: ast.AST, made: dict, taken: dict, needs: dict, depth: int = 0) -> None:
    """All that it names is known to do nothing but work something out. Otherwise _No. needs: what has to come along, in the order that it is made."""
    if depth > 5 or len(needs) > 12:
        raise _No
    _plain(n)
    own = _own(n) if isinstance(n, ast.FunctionDef) else set()
    if (own | {_name(n)}) & (_NEVER | {"type"} | set(taken)) or any(x.startswith("__") for x in own):
        raise _No  # a name that is one thing here and another one there: which one is meant hangs on where it stands
    direct = {id(x.value) for x in ast.walk(n) if isinstance(x, ast.Attribute)}
    asks = {  # type(x) is int: it asks, and goes no further. With more in it, or by another name, it makes something new
        id(x.func)
        for c in ast.walk(n)
        if isinstance(c, ast.Compare)
        for x in (c.left, *c.comparators)
        if isinstance(x, ast.Call) and len(x.args) == 1 and not x.keywords and not isinstance(x.args[0], ast.Starred)
    }
    name = _name(n)
    for x in ast.walk(n):
        if not isinstance(x, _NODES):
            raise _No
        if isinstance(x, ast.FunctionDef) and x.decorator_list:
            raise _No
        if isinstance(x, ast.Attribute):
            if _HIDDEN.match(x.attr) or not isinstance(x.ctx, ast.Load):
                raise _No
            if x.attr == "format" and not (
                isinstance(x.value, ast.Constant)
                and isinstance(x.value.value, str)
                and not _FIELD.search(x.value.value)
            ):
                raise _No
            if isinstance(x.value, ast.Name) and x.value.id not in own and (at := taken.get(x.value.id)) and not at[1]:
                _may(at[0], x.attr)
        if not isinstance(x, ast.Name) or x.id in own or x.id == name:
            continue
        if x.id.startswith("__"):
            raise _No
        if at := taken.get(x.id):
            if at[1]:
                _may(*at)
            elif at[0] not in _TAKES or id(x) not in direct:  # a module is only there to take one thing from
                raise _No
        elif x.id in made:
            if x.id not in needs:
                needs[x.id] = made[x.id]
                rest: dict[str, ast.AST] = {}
                _check(made[x.id], made, taken, rest, depth + 1)
                needs.pop(x.id)
                needs.update({k: v for k, v in rest.items() if k not in needs})
                needs[x.id] = made[x.id]
        elif x.id not in _BUILT or x.id == "type" and id(x) not in asks:
            raise _No
    if isinstance(n, ast.FunctionDef):
        needs[name] = n
    elif isinstance(n, ast.Assign) and name:
        needs[name] = n


def _may(module: str, name: str) -> None:
    if module not in _TAKES:
        raise _No
    some = _TAKES[module]
    if name not in some:
        raise _No


# ---- JavaScript and TypeScript ----

_JS_NO = re.compile(
    r"(?<![\w$])(?:constructor|__proto__|prototype|eval|Function|import|require|process|globalThis|window|document|self|Reflect|Proxy|WebAssembly|async|await|fetch|this|super|"
    r"setTimeout|setInterval|queueMicrotask|localStorage|sessionStorage|XMLHttpRequest|WebSocket|Worker|module|exports|Atomics|SharedArrayBuffer|Date|random|crypto|console|prepareStackTrace|captureStackTrace|stackTraceLimit)(?![\w$])"
)  # besides what is not there in the world that it runs in
_JS_TOP = re.compile(r"^(?:export\s+)?(?:default\s+)?(?:function\*?\s+|(?:const|let|var)\s+)([\w$]+)", re.M)
_JS_NAME = re.compile(r"(?<![\w$.])[A-Za-z_$][\w$]*")
_TEXT = re.compile(r"'(?:[^'\\\n]|\\.)*'|\"(?:[^\"\\\n]|\\.)*\"")
_NOTE = re.compile(r"/\*[\s\S]*?\*/|(?m:^[ \t]*//.*$)|(?<=[\s;{}(,])//.*")
_NOTE_LINE = re.compile(r"(?m:^[ \t]*//.*$)|(?<=[\s;{}(,])//.*")
WIDEST = 1000  # letters in a line: more of them is no code that somebody wrote


def _piece(text: str, start: int) -> str:
    """What begins here, up to where its brackets are closed and the next thing at the edge begins."""
    lines, out = text[start : start + 20_000].split("\n"), []
    for i, line in enumerate(lines):
        if i and line[:1].strip() and line[0] not in ")}]|&?:.+=>":
            break
        out.append(line)
        if i and re.match(r"[}\])]+(?:\s*as\s.*)?;?\s*$", line):
            break
    return "\n".join(out)


def script(text: str, typed: bool) -> dict[tuple[str, int], tuple[str, str, int, bool]]:
    """As python(), for JavaScript and TypeScript. There is no reader of it here, so what it may do is shut off by where it runs as well."""
    if any(len(x) > WIDEST for x in text.split("\n")):
        return {}
    blank = lambda m: re.sub(r"[^\n]", " ", m[0])  # noqa: E731
    last = text.rfind("*/") + 2  # after that no /* has an end, and looking for it each time takes for ever
    text = (
        _NOTE.sub(blank, text[:last]) + _NOTE_LINE.sub(blank, text[last:]) if last > 1 else _NOTE_LINE.sub(blank, text)
    )
    top: dict[str, list[tuple[int, str]]] = defaultdict(list)
    for m in _JS_TOP.finditer(text):
        top[m[1]].append((text.count("\n", 0, m.start()) + 1, _piece(text, m.start())))
    out = {}
    for name, some in top.items():
        line, code = some[-1]  # with types, the last one is the one that does it
        if code.count("\n") >= LONGEST or (count := _count(code)) is None:
            continue
        whole, seen, todo = [], {name}, [name]
        while todo and len(seen) <= 12:
            one = "\n".join(x for _, x in top[todo.pop()])
            whole.append(re.sub(r"(?m)^export\s+(?:default\s+)?", "", one))
            more = {n for n in _JS_NAME.findall(_TEXT.sub("''", one)) if n in top} - seen
            seen |= more
            todo += sorted(more)
        code = "\n;".join(reversed(whole))
        if todo or len(code) > 30_000 or _JS_NO.search(_spelled(code)):  # its texts too: where one ends is a guess here
            continue
        out[name, line] = (code, name, count, typed)
    return out


def _spelled(code: str) -> str:
    """With letters that are written as numbers as the letters that they are: \\u0065val is eval."""
    return re.sub(
        r"\\(?:u\{0*([0-9a-fA-F]{1,6})\}|u([0-9a-fA-F]{4})|x([0-9a-fA-F]{2}))",
        lambda m: chr(min(int(m[1] or m[2] or m[3], 16), 0x10FFFF)),
        code,
    )


def _count(code: str) -> int | None:
    """How many things it has to be given. None: it is no function, or takes nothing."""
    m = re.match(
        r"(?:export\s+)?(?:default\s+)?(?:function\*?\s*[\w$]+\s*|(?:const|let|var)\s+[\w$]+\s*(?::[^=\n]*(?:=>[^=\n]*)?)?=\s*(?:function\*?\s*)?)",
        code,
    )
    if not m:
        return None
    if re.match(r"([\w$]+)\s*=>", code[m.end() :]):
        return 1
    at = m.end()
    if code[at : at + 1] == "<":  # its types
        deep = 0
        while at < len(code):
            deep += (code[at] == "<") - (code[at] == ">" and code[at - 1] != "=")
            at += 1
            if not deep:
                break
        at += len(code[at:]) - len(code[at:].lstrip())
    if code[at : at + 1] != "(":
        return None
    deep, parts, last = 0, [], at + 1
    for i in range(at, len(code)):
        c = code[i]
        if c in "([{<":
            deep += 1
        elif c in ")]}" or c == ">" and code[i - 1] != "=":
            deep -= 1
        if deep == 1 and c == "," or not deep:
            parts.append(code[last:i].strip())
            last = i + 1
        if not deep:
            break
    parts = [p for p in parts if p]
    must = [p for p in parts if not re.match(r"\.\.\.|[\w$]+\s*\?", p) and not re.search(r"(?<![=!<>])=(?![=>])", p)]
    return min(max(len(must), 2 if parts[-1].startswith("...") else 1), 4) if parts else None


# ---- the inputs, the same for each language ----

_S = [
    "", "a", "abc", "Hello World", "hello world foo", "HELLO", "helloWorld", "some-kebab-case", "snake_case_name", "  spaced  out ", "racecar", "aaabbbcc",
    "12", "3.5", "-7", "0", "1,2,3", "a b c a", "(()) ()", "((()", "()()", "[{()}]", "The quick brown fox jumps", "2021-03-04", "a@b.com", "https://x.org/a?b=1&c=2",
    "one\ntwo\nthree", "Crème Brûlée", "<b>bold</b> & more", "101", "AbCdE", "three one five", "xyz.txt",
]  # fmt: skip
_N = [
    0,
    1,
    2,
    3,
    4,
    5,
    7,
    8,
    10,
    12,
    15,
    17,
    25,
    60,
    97,
    100,
    144,
    255,
    1000,
    1024,
    12345,
    1048576,
    86400,
    -1,
    -5,
    0.5,
    2.75,
    -3.2,
    99.99,
]
_L = [
    [], [1], [1, 2, 3], [3, 1, 2], [5, 5, 1, 2, 2], [-1, 0, 4, -7, 9], [1, 2, 3, 4, 5, 6, 7, 8], [10, 20, 30, 20, 10], [2.5, 1.5, 4.0], [0, 0, 0], [8, 3, 9, 3, 1, 4], [100, -50, 25],
    [1, 2, 4, 20], [6, 4, 2], ["a", "b", "c"], ["b", "a", "b", "c", "a"], ["apple", "fig", "banana", "kiwi"], ["x"], ["Hello", "world", ""], ["10", "9", "100"],
    [[1, 2], [3, 4]], [[1], [2, 3], []], [["a", 1], ["b", 2]], [[3, 1], [1, 2], [2, 0]], [[1, [2, [3]]], 4], [None, 0, 1, "", "a", False], [True, False, True],
    [{"id": 1, "name": "x"}, {"id": 2, "name": "y"}, {"id": 1, "name": "z"}],
]  # fmt: skip
_D = [
    {},
    {"a": 1},
    {"a": 1, "b": 2, "c": 3},
    {"b": {"c": 2, "d": [1, 2]}, "a": None},
    {"x": "1", "y": ""},
    {"id": 7, "name": "Ann"},
    {"a": {"b": {"c": 1}}, "d": 4},
    {"z": 1, "k": "Big", "B": 0},
]
_F = [
    {"$": "same"},
    {"$": "even"},
    {"$": "size"},
    {"$": "big"},
    {"$": "add"},
    {"$": "pair"},
]  # functions, by name: each language has its own


# More of the kinds that helpers are most often written for
_MORE = [
    *(6, 9, 11, 13, 16, 20, 21, 27, 30, 36, 49, 64, 81, 99, 121, 365, 1.5, 3.14159, -10),
    *("()", "(())", ")(", "(()())((()))", "<>", "<<><>>", "level", "Madam", "zero", "9", "11001", "a1b2c3", "ab12", "A", "z", "hello", "TODO: fix it.", "a.b.c", "x=1; y=2"),
    *([2, 4, 6, 8], [1, 3, 5, 7], [9, 7, 5, 3], [1, 1, 1, 1], [1, 2, 2, 1], [1, 2, 3, 2, 1], [5], [2, 7, 11, 15], [-3, -1, -2], [0, 1], [4, 4, 4, 2], [1, -1], [30, 2, 18, 5, 7, 11]),
    *(["aa", "a", "aaa"], ["cat", "dog", "cat", "bird"], ["one", "two", "three", "four"], ["Z", "a", "M"], [[1, 2, 3], [4, 5, 6], [7, 8, 9]], [[0, 1], [1, 0]], [1.0, 2.0, 3.5, 2.2]),
]  # fmt: skip

# More of these, for two that take nothing but a dictionary: without them there are too few to say anything. No other two are judged by them
_ONLY = [
    *({"one": 1, "two": 2}, {"b": 1, "a": 2, "c": 1}, {"red": "apple", "yellow": "lemon", "green": "apple"}, {"name": "Bo", "age": 41, "town": "Rye"}, {"x": 3, "y": -4}),
    *({"on": True, "off": False}, {"a": "", "b": None, "c": 0, "d": "x"}, {"first_name": "Ann", "last_name": "Lee"}, {"firstName": "Ann", "zipCode": "12"}, {"k": 5}),
    *({"10": "ten", "9": "nine"}, {"a": 0.5, "b": 2.75, "c": 0.5}, {"id": 3, "name": "z", "tags": ["p", "q"]}, {"p": {"q": 1}, "r": {"q": 2}}, {"m": [3, 1, 2], "n": []}),
]  # fmt: skip


def inputs(count: int) -> list[list]:
    """What goes in, for a function that takes so many things. Always the same, as what comes out is compared."""
    if count == 1:
        return [[x] for x in (*_S, *_N, *_L, *_D, True, None, *_MORE, *_ONLY)]
    ns, ss, ls = (
        [0, 1, 2, 3, 5, 7, 10, -1, 12, 100],
        _S[1:14] + ["a b c a", "1,2,3"],
        _L[1:9] + _L[14:18] + _L[20:23] + _L[27:28],
    )
    if count == 2:
        out = [[a, b] for a in ns for b in ns if (a + b) % 2 or a < 4]
        out += [[some, n] for some in ls for n in (0, 1, 2, 3, 5)] + [[s, n] for s in ss[:11] for n in (1, 2, 3, 6, 10)]
        out += [
            [s, t]
            for s, t in zip(
                ss, ["a", "abc", "o", " ", "L", "hello", "-", "_", " ", "car", "ab", "2", "a", ",", "World"]
            )
        ]
        lines = ["one\ntwo\nthree\nfour", "a {\n  b\n}\nc", "# x\ny\n\nz", "a,b\nc,d", "k: v\nw: 1"]
        out += [[t, n] for t in lines for n in (0, 1, 2, 4)] + [[t, u] for t in lines for u in ("\n", "b", "x", ",")]
        out += [
            [s, t]
            for s in ("abc", "hello world foo", "a b c a", "listen")
            for t in ("abc", "cba", "o", " ", "silent", "hello")
        ]
        out += [[a, b] for a, b in zip(_L[1:14], [*_L[2:14], [2, 3]])] + [
            [["a", "b", "c"], ["b", "d"]],
            [["a"], []],
            [[1, 2, 3], [2, 3, 4]],
            [[1, 2, 2], [2]],
        ]
        out += [[some, f] for some in ls[:12] for f in _F] + [[f, some] for some in ls[:12] for f in _F]
        out += [[some, s] for some in (["a", "b"], ["apple", "fig"], ["x"]) for s in ("a", ", ", "ap", "x")]
        out += (
            [[d, k] for d in _D[1:] for k in ("a", "b", ["a"], ["a", "b"], "a.b.c", "id")]
            + [[a, b] for a in _D for b in _D[1:4]]
            + [[some, k] for some in _L[27:] for k in ("id", "name")]
        )
        return out
    if count == 3:
        three = [0, 1, 2, 5, 10, -3]
        out = [[a, b, c] for a in three for b in three for c in three if (a * 7 + b * 3 + c) % 3 == 0]
        out += [[some, a, b] for some in ls[:10] for a, b in ((0, 1), (1, 3), (2, 9), (1, 1))] + [
            [s, a, b] for s in ss[:9] for a, b in ((0, 2), (1, 3), (5, "."), (3, "…"), ("l", "x"), ("a", "bb"))
        ]
        out += (
            [[some, f, x] for some in ls[:9] for f in _F for x in (0, 10)]
            + [[f, some, x] for some in ls[:9] for f in _F for x in (0,)]
            + [[d, k, x] for d in _D[1:] for k in ("a", "b.c", ["a", "b"]) for x in (0, "z")]
        )
        return out
    three = [0, 1, 2, 5, 10]
    return [
        [a, b, c, d] for a in three for b in three for c in three for d in three if (a + 2 * b + 3 * c + 5 * d) % 7 == 0
    ]


# ---- running them ----

_PY = r"""
import sys, json, math, copy, io, os, warnings, builtins
warnings.simplefilter("ignore"); sys.setrecursionlimit(400)
job = json.loads(sys.stdin.buffer.read()); start = int(sys.argv[1])
fun = {"same": lambda x, *a: x, "even": lambda x, *a: x % 2 == 0, "size": lambda x, *a: len(x), "big": lambda x, *a: x > 2, "add": lambda x, y=1, *a: x + y, "pair": lambda x, *a: [x, x]}
for name in job["takes"]:
    try: __import__(name)
    except ImportError: pass
def take(name, *a, **k):
    if name not in job["takes"]: raise ImportError(name)
    return __import__(name, *a, **k)
built = {k: getattr(builtins, k) for k in job["built"]} | {"__import__": take, "type": (lambda kind: lambda x: kind(x))(type)}
out = sys.stdout; sys.stdout = io.StringIO()
# From here on no more memory than this, no other program, and no new file or connection.
if os.name != "nt":  # there the one who started it did this
    import resource
    for what, most in (("RLIMIT_AS", job["memory"]), ("RLIMIT_FSIZE", 0), ("RLIMIT_NOFILE", 3), ("RLIMIT_CORE", 0)):
        try: resource.setrlimit(getattr(resource, what), (most, most))
        except (ValueError, OSError, AttributeError): pass
    del resource
# And whatever else it tries that Python tells of ends it. Nothing takes this away again, and nobody can catch it.
sys.addaudithook((lambda stop, fine: lambda event, args: None if event in fine else stop(3))(os._exit, frozenset(("compile", "exec", "builtins.id"))))
def real(v): return fun[v["$"]] if isinstance(v, dict) and "$" in v else copy.deepcopy(v)
def said(v, deep=0):
    if deep > 6: raise ValueError
    if v is None or isinstance(v, (bool, str)): return v
    if isinstance(v, (int, float)):
        if v != v or v in (math.inf, -math.inf): return {"n": "nan" if v != v else "inf" if v > 0 else "-inf"}
        if abs(v) > 1e15: raise ValueError
        return int(v) if v == int(v) else float("%.9g" % v)
    if isinstance(v, dict): return {"d": sorted(([json.dumps(said(k, deep + 1)), said(x, deep + 1)] for k, x in v.items()), key=lambda x: x[0])}
    if isinstance(v, (set, frozenset)): return {"s": sorted(json.dumps(said(x, deep + 1)) for x in v)}
    if isinstance(v, (list, tuple)) or type(v).__name__ == "deque": return [said(x, deep + 1) for x in v]
    if hasattr(v, "__next__"):
        some = []
        for x in v:
            some.append(said(x, deep + 1))
            if len(some) > 300: raise ValueError
        return some
    raise ValueError
for i in range(start, len(job["code"])):
    out.write("> %d\n" % i); out.flush()
    code, name, count = job["code"][i]; got = []
    try:
        space = {"__name__": "tried", "__builtins__": built}; exec(compile(code, "f", "exec"), space); f = space[name]
        for args in job["inputs"][str(count)]:
            try:
                given, kept = list(map(real, args)), list(map(real, args)); gave = said(f(*given))
                got.append(json.dumps(gave if given == kept else {"gave": gave, "left": [said(x) for x in given if not callable(x)]}))
            except Exception: got.append(None)
    except BaseException as e: got = []
    out.write(json.dumps([i, got]) + "\n"); out.flush()
"""

_JS = r"""
"use strict";  // so that a list of who called whom never hands out a function of this program
const vm = require("node:vm"), {stripTypeScriptTypes: strip} = require("node:module");
let raw = ""; process.stdin.setEncoding("utf8"); process.stdin.on("data", d => raw += d); process.stdin.on("end", () => {
const job = JSON.parse(raw), start = +process.argv[1];
const world = vm.createContext(Object.create(null), {codeGeneration: {strings: false, wasm: false}});
vm.runInContext(`for (const x of [Error, EvalError, RangeError, ReferenceError, SyntaxError, TypeError, URIError, AggregateError])
  Object.defineProperty(x, "prepareStackTrace", {value: undefined, writable: false, configurable: false});`, world);
for (const x of ["getBuiltinModule", "binding", "_linkedBinding", "dlopen", "mainModule"]) Object.defineProperty(process, x, {value: undefined, writable: false, configurable: false});
const inside = vm.runInContext(`(function(job){
const fun = {same: x => x, even: x => x % 2 === 0, size: x => x.length, big: x => x > 2, add: (x, y = 1) => x + y, pair: x => [x, x]};
const real = v => v === null || typeof v !== "object" ? v : Array.isArray(v) ? v.map(real) : "$" in v ? fun[v.$] : Object.fromEntries(Object.entries(v).map(([k, x]) => [k, real(x)]));
const said = (v, deep = 0) => {
  if (deep > 6) throw new Error("deep");
  if (v === null || v === undefined) return null;
  if (typeof v === "boolean" || typeof v === "string") return v;
  if (typeof v === "number") { if (!Number.isFinite(v)) return {n: String(v)}; if (Math.abs(v) > 1e15) throw new Error("big"); return Number(v.toPrecision(9)); }
  if (Array.isArray(v)) return v.map(x => said(x, deep + 1));
  if (v instanceof Set) return {s: [...v].map(x => JSON.stringify(said(x, deep + 1))).sort()};
  if (v instanceof Map) return {d: [...v].map(([k, x]) => [JSON.stringify(said(k, deep + 1)), said(x, deep + 1)]).sort((a, b) => a[0] < b[0] ? -1 : 1)};
  if (typeof v === "object" && typeof v.next === "function") { const some = []; for (const x of v) { some.push(said(x, deep + 1)); if (some.length > 300) throw new Error("long"); } return some; }
  if (typeof v === "object" && Object.getPrototypeOf(v) === Object.prototype || typeof v === "object" && Object.getPrototypeOf(v) === null) return {d: Object.entries(v).map(([k, x]) => [JSON.stringify(k), said(x, deep + 1)]).sort((a, b) => a[0] < b[0] ? -1 : 1)};
  throw new Error("what");
};
const plain = JSON.stringify;
return (f, some) => some.map(args => { try {
  const given = args.map(real), kept = plain(given), gave = said(f(...given));
  return plain(plain(given) === kept ? gave : {gave, left: given.filter(x => typeof x !== "function").map(x => said(x))});
} catch { return null; } });
})`, world)();
for (let i = start; i < job.code.length; i++) {
  process.stdout.write("> " + i + "\n");
  let [code, name, count, ts] = job.code[i], got = [];
  try {
    if (ts) code = strip(code, {mode: "transform"});
    const f = vm.runInContext("(function(){'use strict';" + code + "\nreturn " + name + "})()", world, {timeout: 500});
    const some = vm.runInContext("(" + JSON.stringify(job.inputs[count]) + ")", world);
    got = inside(f, some);
  } catch (e) { got = []; }
  process.stdout.write(JSON.stringify([i, got]) + "\n");
}
});
"""


_SHUT = (
    "--permission",
    "--disallow-code-generation-from-strings",
    "--max-old-space-size=256",
)  # no files, no programs, no code out of a text


def _run(command: list[str], job: dict) -> dict[int, list]:
    """What came out of each. One that hangs is left out, and the rest goes on in a new program. It writes no file: all goes in and out by hand."""
    out: dict[int, list] = {}
    start, put = 0, json.dumps(job).encode()
    while start < len(job["code"]):
        with subprocess.Popen(
            [*command, str(start)],
            cwd=os.path.dirname(command[0]),
            env=_env(),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=0x08000000 if P.WINDOWS else 0,
        ) as p:
            said = {"at": start - 1, "when": time.monotonic() + 8}
            threading.Thread(target=_watch, args=(p, said), daemon=True).start()
            if P.WINDOWS and _JS not in command and not _held(p):
                p.kill()
                break
            with contextlib.suppress(OSError):  # it ended before it had read all
                p.stdin.write(put)
                p.stdin.close()
            for raw in p.stdout:
                said["when"], line = time.monotonic(), raw.decode("utf-8", "replace")
                if re.fullmatch(r"> \d{1,9}\s*", line) and int(line[2:]) > said["at"]:
                    said["at"] = int(line[2:])
                elif line.endswith("\n"):
                    with contextlib.suppress(ValueError, TypeError):  # it wrote something of its own
                        i, got = json.loads(line)
                        if i == said["at"]:
                            out[i] = [None if x is None else json.dumps(json.loads(x)) for x in got]
        if said["at"] < start:  # it did not start at all
            break
        start = said["at"] + 1
    return out


def _held(p: subprocess.Popen) -> bool:
    """No more memory than that, and no other program. Before it has read what to run. Not from inside it: what does this could do anything else as well."""
    import ctypes

    k = ctypes.WinDLL("kernel32")
    k.CreateJobObjectW.restype = ctypes.c_void_p
    group = ctypes.c_void_p(k.CreateJobObjectW(None, None))
    many = 2 if getattr(sys, "frozen", False) else 1  # the download is a program that starts itself
    limit = struct.pack("<qqI4xQQI4xQII6QQQQQ", 0, 0, 0x100 | 0x8, 0, 0, many, *[0] * 9, MEMORY, 0, 0, 0)
    held = k.SetInformationJobObject(group, 9, limit, len(limit)) and k.AssignProcessToJobObject(
        group, ctypes.c_void_p(int(p._handle))
    )
    k.CloseHandle(group)  # it holds as long as something runs in it
    return bool(held)


def _watch(p: subprocess.Popen, said: dict) -> None:
    while p.poll() is None:
        if time.monotonic() - said["when"] > WAIT:
            p.kill()
        time.sleep(0.1)


def same(one: list, two: list, count: int) -> tuple[int, int] | None:
    """(inputs with the same answer, inputs that both can work with), when the two do one job, or nearly. count: how many things go in."""
    both = [(a, b, k) for k, (a, b) in enumerate(zip(one, two)) if a is not None and b is not None]
    if len(both) < ENOUGH or len(both) < 0.6 * min(sum(x is not None for x in one), sum(x is not None for x in two)):
        return None
    plain = _plain_ones(count)
    if not _says(Counter(a for a, _, k in both if a not in plain[k])) or not _says(
        Counter(b for _, b, k in both if b not in plain[k])
    ):
        return None
    right = sum(a == b for a, b, _ in both)
    if right < len(both):
        # Most answers are the same one, or what went in, in any two functions. Of the others it has to be nearly all.
        if {x for a, b, _ in both for x in (a, b)} <= {"true", "false"}:
            return None  # and of a yes or no, nearly the same says nothing
        often = Counter(x for a, b, _ in both for x in (a, b)).most_common(1)[0][0]
        said = _written(count)
        rest = [a == b for a, b, k in both if {a, b} - {often} - plain[k] - said[k]]
        if sum(rest) < max(FEW, NEARLY * len(rest)):
            return None
    return right, len(both)


@lru_cache
def _plain_ones(count: int) -> list[set[str]]:
    """Of each input, the answers that say little: one of the things that went in, or nothing."""
    out = []
    for args in inputs(count):
        lists = [_as_said(list(x)) for x in args if isinstance(x, (str, dict))]  # the letters of a text, and the keys
        lists += [
            _as_said({str(n): y for n, y in enumerate(x)}) for x in args if isinstance(x, (str, list))
        ]  # {...x}, a copy
        out.append(
            {"null", "[]", '""', '{"d": []}', '{"s": []}', *map(_as_said, args), *lists, *(_as_said([x]) for x in args)}
        )
    return out


@lru_cache
def _written(count: int) -> list[set[str]]:
    """Of each input, what it looks like as a text: every function that writes down what it is given says this of most things."""

    def ways(x: object) -> list[str]:
        script = (
            ""
            if x is None
            else str(x).lower()
            if isinstance(x, bool)
            else ",".join(map(str, x))
            if isinstance(x, list)
            else str(x)
        )
        if isinstance(x, dict):
            script = "[object Object]"
        short = json.dumps(x, separators=(",", ":"), ensure_ascii=False)
        out = [str(x), repr(x), script, short, json.dumps(x), json.dumps(x, ensure_ascii=False), str(x).strip()]
        return [*out, *(w.strip().lower() for w in out), *(w.lower() for w in out)]

    return [{json.dumps(w) for x in args for w in ways(x)} for args in inputs(count)]


def _as_said(v: object) -> str:
    def plain(v: object) -> object:
        if isinstance(v, dict):
            return {"d": sorted([json.dumps(k), plain(x)] for k, x in v.items())}
        return [plain(x) for x in v] if isinstance(v, list) else v

    try:
        return json.dumps(plain(v))
    except TypeError:
        return ""


def apart(put: list[list], one: list, two: list) -> list[dict]:
    """The inputs that give something else in the one than in the other: what goes in, and both answers."""
    return [
        {"in": args, "one": json.loads(a), "two": json.loads(b)}
        for args, a, b in zip(put, one, two)
        if a is not None and b is not None and a != b
    ]


def fails(put: list[list], one: list, two: list) -> list[dict]:
    """The inputs that only one of them can work with, of a kind that both most often can: an empty list, when both are for lists."""
    kind = [tuple(type(x).__name__ for x in args) for args in put]
    some = [(k, args, a, b) for k, args, a, b in zip(kind, put, one, two) if a is not None or b is not None]
    either, both = Counter(k for k, *_ in some), Counter(k for k, _, a, b in some if a is not None and b is not None)
    return [
        {"in": args, "one": a and json.loads(a), "two": b and json.loads(b), "fails": "one" if a is None else "two"}
        for k, args, a, b in some
        if (a is None or b is None) and both[k] > 0.5 * either[k]
    ]


def checks(put: list[list], one: list, two: list) -> bool:
    """Of the texts that both take, does one turn down most of what the other works with? Then it is there to check, and that is another job.

    Texts alone: that one of two can also do something with a list of numbers says how it was written, and not what it is for.
    """
    some = [
        (a is not None, b is not None) for args, a, b in zip(put, one, two) if all(isinstance(x, str) for x in args)
    ]
    either, both = sum(a or b for a, b in some), sum(a and b for a, b in some)
    return either >= ENOUGH and 0 < both < 0.3 * either


def own(codes: tuple[str, str], count: int) -> list[list]:
    """Inputs made from what the two speak of: a function that does something about “`” has to be given one."""
    texts, signs, numbers = [], [], []
    for code in codes:
        said = [m[0][1:-1] for m in _TEXT.finditer(code)]
        texts += [x for x in said if 0 < len(x) <= 24]
        signs += [c for c in "".join([*said, *_PATTERN.findall(code)]) if not c.isalnum() and c != " "]
        numbers += [
            float(x) if "." in x else int(x) for x in re.findall(r"(?<![\w.])\d{1,9}(?:\.\d{1,4})?(?![\w.])", code)
        ]
    texts, signs, numbers = (list(dict.fromkeys(x)) for x in (texts, signs, numbers))
    some: list = [*texts[:15], *(f"a{t}b" for t in texts[:15]), *(f"x{c}y {c}" for c in signs[:25])]
    some += [f"one{c}two{c}{c}three" for c in signs[:10]] + [n + d for n in numbers[:15] for d in (0, 1, -1)]
    some += (
        [[x, "a", x] for x in texts[:8]] + [[n, 1, n + 1] for n in numbers[:8]] + [{x: 1, "z": x} for x in texts[:8]]
    )
    if count == 1:
        one, two = ({*(m[0][1:-1] for m in _TEXT.finditer(c)), *_PART.findall(c)} for c in codes)
        differ = sorted(x for x in one ^ two if 0 < len(x) <= 24)  # a field that only one of the two asks for
        return [[x] for x in [*some, *({x: v, "z": x} for x in differ[:30] for v in (1, "y"))]]
    base = inputs(count)
    return [
        [x if k == at else y for k, y in enumerate(base[(n * 37 + at) % len(base)])]
        for n, x in enumerate(some * 2)
        for at in range(count)
    ][:240]


_PART = re.compile(r"(?<=[\w)\]]\.)[A-Za-z_$][\w$]*")  # the field in user.name
_PATTERN = re.compile(r"(?<=[=(,:\s])/(?![/*])((?:[^/\\\n\[]|\\.|\[(?:[^\]\\\n]|\\.)*\])+)/[a-z]*")


def _says(answers: Counter) -> bool:
    """Do these answers tell a function from another one?"""
    if set(answers) <= {"true", "false"}:
        return len(answers) == 2 and min(answers.values()) >= FEW
    return len(answers) >= DIFFERENT


def node(repo: str = "") -> str | None:
    """Node, when it is here and new enough to shut everything off. Never one that lies in the folder we are in, or in what is looked at."""
    name = "node.exe" if os.name == "nt" else "node"
    not_in = [os.path.normcase(os.path.realpath(x)) for x in (os.getcwd(), repo) if x]
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        at = os.path.join(folder, name)
        if not os.path.isabs(folder) or not os.path.isfile(at) or not os.access(at, os.X_OK):
            continue
        real = os.path.normcase(os.path.realpath(at))
        if any(real.startswith(x.rstrip(os.sep) + os.sep) for x in not_in):
            continue
        try:
            said = subprocess.run(
                [at, "--version"], capture_output=True, text=True, timeout=10, cwd=os.path.dirname(at), env=_env()
            ).stdout
        except (OSError, subprocess.TimeoutExpired):
            continue
        m = re.match(r"v(\d+)\.(\d+)", said)
        if m and (int(m[1]), int(m[2])) >= (23, 5):
            return at
    return None


def _env() -> dict[str, str]:
    """Nothing of yours: a key that stands in your environment is not theirs."""
    return {k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "TEMP", "TMP", "TMPDIR")}


def answers(some: list[tuple], own: dict[str, list[list]] | None = None, repo: str = "") -> list[list | None]:
    """What each of these gives for the inputs. some: what python() or script() said of it. own: inputs by a name of their own, given in place of how many things go in."""
    out: list[list | None] = [None] * len(some)
    for js in (False, True):
        of = [i for i, x in enumerate(some) if (len(x) == 4) == js][:MOST]
        if not of or js and not (at := node(repo)):
            continue
        job = {
            "built": sorted(_BUILT),
            "takes": sorted(_TAKES),
            "memory": MEMORY,
            "inputs": own or {str(n): inputs(n) for n in (1, 2, 3, 4)},
        }
        command = [at, *_SHUT, "-e", _JS] if js else _python()
        parts, late = [of[k::ATONCE] for k in range(ATONCE)], []
        with ThreadPoolExecutor(ATONCE) as pool:
            for part, got in zip(
                parts,
                pool.map(lambda p: _run(command, job | {"code": [some[i] for i in p]}), parts),
            ):
                late += [i for k, i in enumerate(part) if k not in got]
                for i, one in got.items():
                    out[part[i]] = one if any(x is not None for x in one) else None
        # On a busy computer one that is quick can run out of time too. Alone it gets a second go
        for i, one in _run(command, job | {"code": [some[i] for i in late[:AGAIN]]}).items():
            out[late[i]] = one if any(x is not None for x in one) else None
    return out


COMMAND = "gmst-tried"  # gmst.exe, started again by itself


def _python() -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, COMMAND]
    itself = getattr(sys, "_base_executable", "") or sys.executable  # in a venv the other one only starts this one
    return [itself, "-I", "-S", "-c", _PY]


def helper(argv: list[str]) -> int:
    """In the download there is no Python beside it, so it starts itself for this."""
    sys.argv = argv
    exec(compile(_PY, "tried", "exec"), {"__name__": "__main__"})  # noqa: S102 this very file
    return 0


_ENDS = {".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts"}


def find(
    repo: str,
    version: str = "HEAD",
    progress: Progress = lambda **_: None,
    cancelled: Callable[[], bool] = lambda: False,
) -> dict:
    """The functions of this repository that give the same for the same: what is what, in how many inputs, and where they differ."""
    look = before.look(repo, version, progress, cancelled)
    of = defaultdict(dict)
    for e in look["items"]:
        if e["kind"] == "function" and os.path.splitext(e["path"])[1].lower() in _ENDS and e["role"] != "test":
            of[e["path"]][e["name"], e["line"]] = e
    ids = {p: b for p, b, _ in git.files(repo, look["commit"])}
    some, who = [], []
    for path, raw in zip(of, git.read(repo, [ids[p] for p in of])):
        if cancelled():
            raise Cancelled
        text, ext = raw.decode("utf-8", "replace").replace("\r\n", "\n"), os.path.splitext(path)[1].lower()
        got = python(text) if ext == ".py" else script(text, ext in (".ts", ".tsx", ".mts", ".cts"))
        for key, one in got.items():
            if key in of[path]:
                some.append(one)
                who.append(of[path][key])
    progress(stage="Trying functions with the same input", done=0, total=len(some))
    gave = answers(some, repo=repo)
    counts = [x[2] for x in some]
    most = [x[: -len(_ONLY)] if x and n == 1 else x for x, n in zip(gave, counts)]
    maybe = [
        (i, j, got, of_it)
        for i, j in dict.fromkeys([*_alike(most, counts), *_alike(gave, counts)])
        if (who[i]["path"], who[i]["name"]) != (who[j]["path"], who[j]["name"])
        and not _calls(some[i], some[j])
        and (of_it := most if _shared(most[i], most[j]) >= ENOUGH else gave)
        and (got := same(of_it[i], of_it[j], counts[i]))
    ][:MOST]
    more = {str(n): own((some[i][0], some[j][0]), some[i][2]) for n, (i, j, *_) in enumerate(maybe)}
    progress(stage="Trying them with what they speak of themselves", done=0, total=len(maybe))
    twice = answers(
        [(*some[k][:2], str(n), *some[k][3:]) for n, (i, j, *_) in enumerate(maybe) for k in (i, j)], more, repo
    )
    pairs = []
    for n, (i, j, (_, both), of_it) in enumerate(maybe):
        one, two = twice[2 * n] or [], twice[2 * n + 1] or []
        put = inputs(some[i][2])[: len(of_it[i])]
        if checks(put, of_it[i], of_it[j]):
            continue
        other = apart(more[str(n)], one, two) + apart(put, of_it[i], of_it[j])
        lost = (
            fails(put + more[str(n)], of_it[i] + one, of_it[j] + two) if one and two else fails(put, of_it[i], of_it[j])
        )
        both += sum(a is not None and b is not None for a, b in zip(one, two))
        if len(other) <= (1 - NEARLY) * both and not (other and all(isinstance(x["one"], bool) for x in other)):
            other, right = (other[:2] + lost)[:3], both - len(other)
            pairs.append(
                {
                    "items": [who[i], who[j]],
                    "same": right,
                    "of": both + len(lost),
                    "other": _hushed(other, _keys(some[i][0], some[j][0])),
                }
            )
    keep = ("path", "line", "end", "name", "does", "by", "n")
    return {
        "repo": repo,
        "commit": look["commit"],
        "read": len(who),
        "tried": sum(x is not None for x in gave),
        "node": bool(node(repo)),
        "sets": _sets([p | {"items": [{k: e[k] for k in keep} for e in p["items"]]} for p in pairs]),
    }


def _shared(one: list, two: list) -> int:
    return sum(a is not None and b is not None for a, b in zip(one or (), two or ()))


def _keys(*codes: str) -> list[str]:
    """The texts of the code that look like a key or a password where they stand, though they may not by themselves."""
    out = set()
    for line in "\n".join(codes).split("\n"):
        said = tools.hush(line)
        for m in _TEXT.finditer(line) if said != line else ():
            x = m[0][1:-1]
            if len(x) > 3 and said.count(x) < line.count(
                x
            ):  # hidden here, though the same text may stand elsewhere too
                out.add(x)
                with contextlib.suppress(ValueError, SyntaxError):
                    out.add(ast.literal_eval(m[0]))  # what it is when it runs: "a\x62c" is abc
    return sorted(out, key=len, reverse=True)


def _hushed(v, keys: list[str]):
    """What went in can be a text of the code itself, and somebody may have written a key there."""
    if isinstance(v, str):
        for x in keys:
            v = v.replace(x, "…")
        return tools.hush(v[:2000])
    if isinstance(v, (list, tuple)):
        return [_hushed(x, keys) for x in v]
    return {_hushed(k, keys): _hushed(x, keys) for k, x in v.items()} if isinstance(v, dict) else v


def _calls(a: tuple, b: tuple) -> bool:
    """Does one of them hand the work to the other? Then there is no second one."""
    names = re.compile(rf"(?<![\w$]){re.escape(b[1])}(?![\w$])"), re.compile(rf"(?<![\w$]){re.escape(a[1])}(?![\w$])")
    return a[1] != b[1] and bool(names[0].search(a[0]) or names[1].search(b[0]))


def _alike(gave: list[list | None], counts: list[int]) -> Iterator[tuple[int, int]]:
    """Those that agree on enough to look at the two more closely."""
    try:
        import numpy as np
    except ImportError:  # it comes with the downloads. Without it the same, one by one
        np = None
    for count in sorted(set(counts)):
        of = [i for i, x in enumerate(gave) if x and counts[i] == count]
        if len(of) < 2:
            continue
        number: dict[str, int] = {}
        table = [[-1 if x is None else number.setdefault(x, len(number)) for x in gave[i]] for i in of]
        if np is not None:
            table = np.array(table)
        for k in range(len(of) - 1):
            if np is not None:
                both = (table[k] >= 0) & (table[k + 1 :] >= 0)
                right = ((table[k] == table[k + 1 :]) & both).sum(1)
                near = np.where((right >= ENOUGH * NEARLY) & (right >= 0.8 * both.sum(1)))[0].tolist()
            else:
                near = []
                for n, row in enumerate(table[k + 1 :]):
                    right = sum(a == b and a >= 0 for a, b in zip(table[k], row))
                    if right >= ENOUGH * NEARLY and right >= 0.8 * sum(
                        a >= 0 and b >= 0 for a, b in zip(table[k], row)
                    ):
                        near.append(n)
            for n in near:
                yield of[k], of[k + 1 + n]


def _sets(pairs: list[dict]) -> list[dict]:
    """What gives the same everywhere is one set, however many there are. What only nearly does stays a pair."""
    key = lambda e: (e["path"], e["line"])  # noqa: E731
    sets: list[dict] = []
    of: dict[tuple, dict] = {}
    near: set[frozenset] = set()
    for p in sorted(pairs, key=lambda p: (p["same"] < p["of"], -p["of"])):
        a, b = p["items"]
        if p["same"] == p["of"]:
            one = of.get(key(a)) or of.get(key(b))
            if one is None:
                one = {"items": [], "same": p["same"], "of": p["of"], "other": []}
                sets.append(one)
            for e in (a, b):
                if key(e) not in of:
                    of[key(e)] = one
                    one["items"].append(e)
        else:
            pair = frozenset(id(of[key(e)]) if key(e) in of else key(e) for e in (a, b))
            if len(pair) == 2 and pair not in near:  # one of each set speaks for the rest
                near.add(pair)
                sets.append(p)
    for x in sets:
        x["items"].sort(key=lambda e: (-e["n"], e["path"], e["line"]))
    return sorted(sets, key=lambda x: (x["same"] == x["of"], -sum(e["n"] for e in x["items"]), x["items"][0]["path"]))
