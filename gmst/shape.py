"""The shape of one file of code: its words, which bracket belongs to which, its functions, and what it does when something goes wrong.

Nothing is run, and no compiler is needed. Python is read by Python itself. The languages that write their blocks with { } are taken apart
here, into words. A file that cannot be followed gives less, and never an error.

  tangle  functions that are hard to follow: how many turns they take, and how deep those lie in each other
  silent  places where an error is caught and nobody hears of it
  loose   places where the type of a thing is switched off: any, dynamic, Any
"""

from __future__ import annotations

import ast
import re
import warnings
from bisect import bisect_right
from functools import lru_cache

from . import work

JS = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts"}
TS = {".ts", ".tsx", ".mts", ".cts"}
CURLY = work.C_LIKE | {".ps1", ".psm1"}
# Where a count of these says something. In Scala most functions and most errors are written in a way that is not read here, and Go, Rust and C catch nothing.
TANGLE_IN = CURLY - {".scala"} | {".py"}
SILENT_IN = TANGLE_IN - {".go", ".rs", ".c", ".h"}
TANGLED = 25  # from so many points a function is hard to follow. See points()
FOLLOW = 15  # and from here when it is also very long
ENDLESS = 150  # lines

_ID = re.compile(r"[A-Za-z_$][\w$]*")
_NEXT = re.compile(
    r"(?P<gap>[ \t\r\f\v]+|\n)|(?P<note>//[^\n]*|/\*[\s\S]*?(?:\*/|\Z))|(?P<word>[A-Za-z_$][\w$]*)|(?P<number>\d[\w.]*)|(?P<quote>r?'''|r?\"\"\"|['\"`])|(?P<sign>=>|[^\w\s])"
)
_NEXT_PS = re.compile(
    r"(?P<gap>[ \t\r\f\v]+|\n)|(?P<note><#[\s\S]*?(?:#>|\Z)|(?<!\S)#[^\n]*)|(?P<word>\$?[A-Za-z_][\w]*(?:-[A-Za-z]\w*)*)|(?P<number>\d[\w.]*)|(?P<quote>@?['\"])|(?P<sign>[^\w\s])"
)
_RAW = re.compile(r"r(['\"])(?!\1\1)[^\n]*?\1")
_PATTERN = re.compile(
    r"/(?![*/])(?:\\[^\n]|\[(?:\\[^\n]|[^\]\\\n])*\]|[^/\\\[\n])+/[a-z]*"
)  # /a pattern/ of JavaScript
_BEFORE_PATTERN = set("(,=:[!&|?{};+") | {"return", "=>", "typeof", "case", "", "in", "of"}
_PAIR = {")": "(", "]": "[", "}": "{"}


class Words:
    """The words of a text in order. A text between quotes is one word: its quote. What it says is in `says`."""

    def __init__(self, text: str, ext: str):
        self.text, self.ext = text, ext
        self.words: list[str] = []
        self.at: list[int] = []
        self.says: dict[int, str] = {}  # place in the list of words: what the text between the quotes says
        self.notes: list[tuple[int, int]] = []
        self._starts = [0, *(m.end() for m in re.finditer("\n", text))]
        self._read()
        self.mate = self._mates()

    def line(self, i: int) -> int:
        return bisect_right(self._starts, self.at[i]) if i < len(self.at) else len(self._starts)

    def on(self, at: int) -> int:
        """The line of this place in the text."""
        return bisect_right(self._starts, at)

    def note(self, a: int, b: int) -> str:
        """What the comments say between two places in the text."""
        return " ".join(
            re.sub(r"^\W+|\W+$", "", self.text[x:y])
            for x, y in self.notes[bisect_right(self.notes, (a, 0)) : bisect_right(self.notes, (b, 0))]
        )

    def _read(self) -> None:
        text, words, at, i, end = self.text, self.words, self.at, 0, len(self.text)
        ps = self.ext in (".ps1", ".psm1")
        rule, holes = _NEXT_PS if ps else _NEXT, self.ext in (".dart", ".kt", ".kts") or self.ext in JS
        open_: list[
            tuple[str, int]
        ] = []  # texts with a ${ } in them that we are inside of: the quote, and how many { were open
        depth = 0
        while i < end:
            m = rule.match(text, i)
            if not m:
                i += 1
                continue
            kind, i0 = m.lastgroup, i
            i = m.end()
            if kind == "gap":
                continue
            if kind == "note":
                self.notes.append((i0, i))
                continue
            t = m[0]
            if kind == "word" and t == "r" and self.ext == ".dart" and (raw := _RAW.match(text, i0)):
                self.says[len(words)] = raw[0][2:-1]
                words.append('"')
                at.append(i0)
                i = raw.end()
                continue
            if kind == "quote":
                raw_ = t[0] in "r@"
                i = self._quoted(t.lstrip("r@") if raw_ else t, i, holes and not raw_, i0)
                if i < 0:  # a ${ begins inside it
                    i = -i
                    open_.append((t, depth))
                    depth += 1
                continue
            if (
                t == "/"
                and self.ext in JS
                and (words[-1] if words else "") in _BEFORE_PATTERN
                and not (text[i0 + 1 : i0 + 2] == ">" and words[-1:] == ["}"])
                and (p := _PATTERN.match(text, i0))
            ):
                i = p.end()
                self.says[len(words)] = ""
                words.append('"')
                at.append(i0)
                continue
            if t == "{":
                depth += 1
            elif t == "}":
                depth -= 1
                if open_ and open_[-1][1] == depth:
                    words.append(")")
                    at.append(i0)
                    quote, _ = open_.pop()
                    i = self._quoted(quote, i, True, i0)
                    if i < 0:
                        i = -i
                        open_.append((quote, depth))
                        depth += 1
                    continue
            words.append(t)
            at.append(i0)

    def _quoted(self, quote: str, i: int, holes: bool, i0: int) -> int:
        """Reads on to the end of this text. Below zero: a ${ begins there."""
        text, a = self.text, i
        many = len(quote) == 3 or quote == "`"
        rule = _ends(quote, holes, many)
        m = rule.match(text, i)
        says = m[1]
        self.says[len(self.words)] = says
        self.words.append('"')
        self.at.append(i0)
        if holes and "$" in says and self.ext not in JS:  # Dart and Kotlin: "$name"
            for x in re.finditer(r"(?<!\\)\$([A-Za-z_]\w*)", says):
                self.words.append(x[1])
                self.at.append(a + x.start(1))
        if m[2] == "${":
            self.words.append("(")
            self.at.append(m.start(2))
            return -m.end()
        return max(m.end(), i)

    def _mates(self) -> dict[int, int]:
        out, open_ = {}, []
        for i, w in enumerate(self.words):
            if w in ("(", "[", "{"):
                open_.append(i)
            elif w in _PAIR:
                # One that does not fit was lost before, as in a text on a page. Then the ones in between end here too.
                for k in range(len(open_) - 1, max(-1, len(open_) - 6), -1):
                    if self.words[open_[k]] == _PAIR[w]:
                        out[open_[k]] = i
                        out[i] = open_[k]
                        del open_[k:]
                        break
        return out


_RULES: dict[tuple, re.Pattern] = {}


def _ends(quote: str, holes: bool, many: bool) -> re.Pattern:
    key = quote, holes, many
    if key not in _RULES:
        q, line = re.escape(quote), "" if many else r"\n"
        first = re.escape(quote[0])
        plain = rf"[^{first}\\{'$' if holes else ''}{line}]+"
        some = [plain, r"\\[\s\S]"]
        if len(quote) == 3:
            some.append(rf"{first}(?!{first}{first})")
        if holes:
            some.append(r"\$(?!\{)")
        _RULES[key] = re.compile(rf"((?:{'|'.join(some)})*)({q}|{re.escape('${') if holes else q}|)")
    return _RULES[key]


# ---- functions, and how hard they are to follow ----

_TURNS = {"if", "for", "while", "switch", "catch", "foreach", "elseif", "guard", "when"}
_BLOCKS = _TURNS | {"else", "do", "try", "finally"}


def functions(w: Words) -> list[dict]:
    """Each function with a name: where it is, and its points. What is written inside another one as a small unnamed one belongs to that."""
    words, mate = w.words, w.mate
    few = [i for i, x in enumerate(words) if x not in (",", ";")]
    names, place = [words[i] for i in few], {i: k for k, i in enumerate(few)}
    before = {place[i]: place.get(mate[i]) for i, x in enumerate(words) if x == ")" and i in mate}
    found = []
    for i, x in enumerate(words):
        if (
            x != "{"
            or i not in mate
            or i
            and words[i - 1] in ("=", "(", ",", ":", "?", "[", "return")
            and not (words[i - 1] == ":" and w.ext not in JS)
        ):
            continue
        if (named := work._named(names, place[i], before)) and named[0] not in _BLOCKS | {"on", "super", "assert"}:
            found.append((i, mate[i], named[0], few[named[1]]))
    # Dart and JavaScript: name(…) => something, without { }.
    out, kinds = [], _blocks(w)
    bodies = {i for i, *_ in found}
    for i, end, name, start in found:
        head = start
        while head > 0 and w.line(head - 1) == w.line(start) and words[head - 1] not in (";", "}", "{"):
            head -= 1
        out.append({"name": name, "line": w.line(head), "end": w.line(end), "points": points(w, i, end, kinds, bodies)})
    return out


def _blocks(w: Words) -> dict[int, str]:
    """What each { is: the block of a turn, the body of a small function, or something else."""
    words, mate, out = w.words, w.mate, {}
    for i, x in enumerate(words):
        if x != "{" or not i:
            continue
        b = words[i - 1]
        if b == ")" and i - 1 in mate:
            a = mate[i - 1] - 1
            who = words[a] if a >= 0 else ""
            if who == "await":  # for await (…)
                who = words[a - 1] if a else ""
            out[i] = "turn" if who in _TURNS else "small"
        elif b == "=>" or b in ("async", "sync"):
            out[i] = "small"
        elif b in ("else", "do"):
            out[i] = "turn"
        elif b == "catch" or w.ext in (".go", ".swift", ".rs") and _opens(words, i):
            out[i] = "turn"
    return out


def _opens(words: list[str], i: int) -> bool:
    """Go, Swift and Rust write “if x {”, without ( )."""
    for k in range(i - 1, max(-1, i - 40), -1):
        if words[k] in ("{", "}", ";"):
            return False
        if words[k] in _TURNS | {"loop", "match"}:
            return True
    return False


def points(w: Words, a: int, b: int, kinds: dict[int, str], bodies: set[int]) -> int:
    """How many turns there are between these two places. One that lies in another one counts for one more, for each it lies in,
    as a reader has to keep all of them in mind. This is close to what others call cognitive complexity."""
    words, mate, text, total, deep, ends, i, last = w.words, w.mate, w.text, 0, 0, [], a + 1, ""
    while i < b:
        while ends and ends[-1] <= i:
            ends.pop()
            deep -= 1
        x = words[i]
        if x == "{":
            if i in bodies and i in mate:  # a function with a name of its own has its own points
                i = mate[i] + 1
                continue
            if i in kinds and i in mate:
                ends.append(mate[i])
                deep += 1
            last = ""
        elif (
            x in _TURNS
            and words[i - 1] != "."
            and (words[i + 1 : i + 2] in (["("], ["{"]) or w.ext in (".go", ".swift", ".rs"))
        ):
            total += 1 if x == "elseif" or x == "if" and words[i - 1] == "else" else 1 + deep
        elif x == "else" and words[i + 1 : i + 2] != ["if"]:
            total += 1
        elif (
            x == "?"
            and text[w.at[i] - 1 : w.at[i]] in (" ", "\n")
            and text[w.at[i] + 1 : w.at[i] + 2] in (" ", "\n")
            and words[i + 1 : i + 2] not in ([":"], [")"])
        ):
            total += 1 + deep
        elif x in ("&", "|") and words[i + 1 : i + 2] == [x] and w.at[i + 1] == w.at[i] + 1:
            total += x != last
            last = x
            i += 1
        elif x in ("-and", "-or") or x in ("and", "or") and w.ext in (".ps1", ".psm1") and words[i - 1] == "-":
            total += x != last
            last = x
        elif x in (";", "}", "="):
            last = ""
        i += 1
    return total


# ---- errors that nobody hears of ----

_LOGS = {
    "console",
    "logger",
    "log",
    "print",
    "debugPrint",
    "developer",
    "Logger",
    "logging",
    "warn",
    "printStackTrace",
    "println",
    "Write-Host",
    "Write-Verbose",
    "Write-Debug",
    "Write-Output",
    "Log",
}
_NOTHING = {
    "null",
    "undefined",
    "false",
    "true",
    "nil",
    "void",
    "0",
    "return",
    "continue",
    "break",
    ";",
    "{",
    "}",
    "[",
    "]",
    "(",
    ")",
    '"',
    ",",
    "const",
    "-",
    "1",
    "None",
    "$null",
    "$false",
    "$true",
    ".",
    "zero",
    "Future",
    "value",
}
KINDS = ("empty", "log", "default")


def silent(w: Words) -> list[list]:
    """[line, what] of each place where an error is caught and nobody hears of it.

    empty    nothing at all happens
    log      a line in a log says that something failed, but not what. In Dart also: only the console of a developer has it
    default  something plain is given back, as if all went well. Only where it waits for something, such as the network: whether
             a text is a number or a web address is often asked this way, and that hides nothing
    Left out: one with a comment, as somebody thought about it, one for a single kind of error, one while an error is handled already, and what only keeps work quiet that
    somebody waits for later."""
    words, mate, out, inside = w.words, w.mate, [], []
    for i, x in enumerate(words):
        name, a, tried = "", -1, range(0)
        if x == "catch" and words[i - 1 : i] != ["."]:
            k = i + 1
            if words[k : k + 1] == ["("] and k in mate:
                inner = [y for y in words[k + 1 : mate[k]] if _ID.fullmatch(y)]
                name = (inner[0] if w.ext in _NAME_FIRST else inner[-1]) if inner else ""
                k = mate[k] + 1
            elif w.ext in (".ps1", ".psm1"):
                name = "$_"
                while k < i + 12 and words[k : k + 1] and words[k] not in ("{", "}"):
                    k += 1
            elif w.ext == ".swift":
                name = "error"
            if words[k : k + 1] == ["{"] and k in mate:
                a = k
                inside.append((k, mate[k]))
            of = i - 1
            if w.ext == ".dart" and words[of:i] != ["}"]:  # } on SomeError catch (e) {
                while of > max(0, i - 8) and words[of] != "on":
                    of -= 1
                if words[of] == "on" and words[of + 1] not in _ALL:
                    continue
                of -= 1
            tried = _block(w, of)
        elif (
            x == "on"
            and w.ext == ".dart"
            and words[i - 1 : i] == ["}"]
            and words[i + 1 : i + 2]
            and words[i + 1] in _ALL
            and words[i + 2 : i + 3] == ["{"]
            and i + 2 in mate
        ):
            a, tried = i + 2, _block(w, i - 1)
            inside.append((a, mate[a]))
        elif (
            x in ("catch", "catchError") and words[i + 1 : i + 2] == ["("] and i + 1 in mate
        ):  # promise.catch(() => {})
            k, end, first = i + 2, mate[i + 1], i
            if words[k : k + 1] == ["("] and k in mate:
                inner = words[k + 1 : mate[k]]
                inner = [y for y in inner[: inner.index(",") if "," in inner else None] if _ID.fullmatch(y)]
                name = (inner[-1] if w.ext == ".dart" else inner[0]) if inner else ""
                k = mate[k] + 1
            elif words[k + 1 : k + 2] == ["=>"]:
                name, k = words[k], k + 1
            else:
                continue
            while first > i - 400 and first and words[first - 1] not in (";", "{", "}"):
                first = mate[first - 1] if words[first - 1] in (")", "]") and first - 1 in mate else first - 1
            above = w.line(first) - 1
            if any(
                w.on(y - 1) in (above, above + 1)
                for x_, y in w.notes[
                    max(0, bisect_right(w.notes, (w.at[first], 0)) - 1) : bisect_right(w.notes, (w.at[end], 0))
                ]
            ) or w.note(w.at[first], w.at[end]):
                continue
            tried = range(first, i)
            if (
                len([y for y in words[first:i] if y not in ("void", ".")]) == 1
            ):  # work.catch(() => {}): the work began above, and its error is heard where somebody waits for it
                continue
            if words[k : k + 1] == ["=>"] and words[k + 1 : k + 2] != ["{"]:
                a, body = k, words[k + 1 : end]
                if body in (["undefined"], ["null"], ["void", "0"]):
                    body = []
            else:
                k += words[k : k + 1] == ["=>"]
                if words[k : k + 1] == ["{"] and k in mate:
                    a = k
        if a < 0 or any(p < i < q for p, q in inside[-4:]):
            continue
        body = words[a + 1 : mate[a]] if words[a] == "{" else body
        if words[a] == "{":
            before = (
                w.at[tried.stop - 1] + 1 if len(tried) and tried.stop <= i else w.at[i]
            )  # a comment right before the end of the block counts too
            if (
                len(w.note(before, w.at[mate[a]] + 1).split()) >= 2
                or name == "$_"
                and any("$_" in w.says.get(j, "") for j in range(a, mate[a]))
            ):
                continue
        what = _hushed(body, name, w.ext == ".dart")
        if what and (
            what != "default"
            or x == "catchError"
            or "await" in words[tried.start : tried.stop]
            or words[i - 1 : i] == ["."]
            and words[i - 4 : i - 1] != ["json", "(", ")"]
        ):
            out.append([w.line(i), what])
    return out


_ALL = {"Object", "Exception", "Error"}
_NAME_FIRST = JS | {".dart", ".kt", ".kts", ".scala"}


def _block(w: Words, end: int) -> range:
    """The words of the block that ends here."""
    return range(w.mate[end], end) if end in w.mate and w.words[end] == "}" else range(0)


def _hushed(body: list[str], name: str, dart: bool) -> str:
    if not [x for x in body if x != ";"]:
        return "empty"
    if (
        name and name in body and not (dart and body[0] in ("debugPrint", "print", "developer") and body.count(";") < 2)
    ):  # those reach the screen of a developer, and never tell of what fails for a user
        return ""
    if body[0] in _LOGS:
        after = body[body.index(";") + 1 :] if ";" in body else []
        return (
            "log"
            if (set(after) <= _NOTHING or after[0] in _LOGS)
            and len([x for x in body if _ID.fullmatch(x)]) <= 12
            and not {"throw", "rethrow", "await", "if", "for", "this"} & set(body)
            else ""
        )
    return "default" if set(body) <= _NOTHING else ""


# ---- types that are switched off ----


def loose(w: Words) -> list[int]:
    """The lines where a type is switched off. In Dart that is a name with the type dynamic: Map<String, dynamic> and its like are the way to read JSON."""
    words, out = w.words, []
    if w.ext in TS:
        for i, x in enumerate(words):
            if (
                x == "any"
                and i
                and words[i - 1] in (":", "<", ",", "|", "&", "as", "=>", "=", "(")
                and words[i + 1 : i + 2]
                and words[i + 1] not in (":", "(", ".", "=>", "?")
                or x == "unknown"
                and words[i - 1 : i] == ["as"]
                and words[i + 1 : i + 2] == ["as"]
            ):
                if x == "any" and words[i - 1] in ("(", ",", "=") and words[i + 1] in (")", ",", ";"):
                    continue  # a variable of that name
                out.append(w.line(i))
    elif w.ext == ".dart":
        out = [
            w.line(i)
            for i, x in enumerate(words)
            if x == "dynamic" and _ID.fullmatch(after := (words[i + 1 : i + 2] or [""])[0]) and after != "noSuchMethod"
        ]
    said = {w.on(y - 1) for x, y in w.notes if len(re.findall(r"\w+", w.text[x:y])) >= 2} if out else set()
    return [n for n in out if n not in said]  # with a comment beside it: somebody thought about it


# ---- Python, which reads itself ----


@lru_cache(4)  # one file is asked for several times in a row. Nobody changes what comes back
def tree(text: str) -> ast.Module | None:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None


_BODY = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.Match)


def _points(node: ast.AST, deep: int = 0) -> int:
    """The same count for Python. Written without calling itself for each step down, as a text can be very deep."""
    total, todo = 0, [(c, deep, False) for c in ast.iter_child_nodes(node)]
    while todo:
        x, deep, chained = todo.pop()
        if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        below = deep
        if isinstance(x, _BODY):
            total += 1 if chained else 1 + deep
            below = deep + 1
        elif isinstance(x, ast.IfExp):
            total += 1 + deep
            below = deep + 1
        elif isinstance(x, ast.BoolOp):
            total += 1
        elif isinstance(x, ast.Lambda):
            below = deep + 1
        elif isinstance(x, ast.comprehension):
            total += len(x.ifs)
        if isinstance(x, ast.If):
            todo.append((x.test, below, False))
            todo += [(c, below, False) for c in x.body]
            if len(x.orelse) == 1 and isinstance(x.orelse[0], ast.If):
                todo.append((x.orelse[0], deep, True))
            elif x.orelse:
                total += 1
                todo += [(c, below, False) for c in x.orelse]
            continue
        todo += [(c, below, False) for c in ast.iter_child_nodes(x)]
    return total


def _python(top: ast.Module, text: str) -> tuple[list[dict], list[list], list[int]]:
    hard, quiet, free, lines = [], [], [], text.split("\n")
    for x in ast.walk(top):
        if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef)):
            hard.append({"name": x.name, "line": x.lineno, "end": x.end_lineno, "points": _points(x)})
            args = [*x.args.posonlyargs, *x.args.args, *x.args.kwonlyargs]
            free += [a.lineno for a in args if a.annotation is not None and _any(a.annotation)] + (
                [x.lineno] if x.returns is not None and _any(x.returns) else []
            )
        elif isinstance(x, ast.AnnAssign) and _any(x.annotation):
            free.append(x.lineno)
        elif isinstance(x, ast.ExceptHandler):
            here = lines[x.lineno - 1 : x.end_lineno + 1]
            if any(re.search(r"#\s*(?!noqa|type:|pragma|pylint|nosec)\w", line) for line in here):
                continue
            wide = x.type is None or getattr(x.type, "id", "") in ("Exception", "BaseException")
            if all(
                isinstance(s, (ast.Pass, ast.Continue, ast.Break))
                or isinstance(s, ast.Expr)
                and isinstance(s.value, ast.Constant)
                for s in x.body
            ):
                quiet += [[x.lineno, "empty"]] if wide else []
            elif (
                wide
                and len(x.body) == 1
                and isinstance(s := x.body[0], ast.Return)
                and (
                    s.value is None
                    or isinstance(s.value, ast.Constant)
                    or isinstance(s.value, (ast.List, ast.Dict, ast.Tuple))
                    and not ast.unparse(s.value).strip("[]{}()")
                )
            ):
                quiet.append([x.lineno, "default"])
    return hard, quiet, free


def _any(x: ast.AST) -> bool:
    """Is it Any itself, or a list of it? dict[str, Any] is the way to write JSON."""
    return (
        getattr(x, "id", "") == "Any"
        or getattr(x, "attr", "") == "Any"
        or isinstance(x, ast.Subscript)
        and getattr(x.value, "id", "") in ("list", "List", "Optional")
        and _any(x.slice)
    )


def facts(path: str, text: str, ext: str, words: Words | None = None, top: ast.Module | None = None) -> dict:
    """What there is to say about one file of code. Nothing about a test: those are long and flat for a reason, and what they hide hides nothing from a user."""
    out: dict = {}
    if ext == ".py":
        if not (top := top or tree(text)):
            return out
        hard, quiet, free = _python(top, text)
    elif ext in CURLY:
        w = words or Words(text, ext)
        hard, quiet, free = functions(w), silent(w), loose(w)
    else:
        return out
    if work.role(path) == "test":
        hard, quiet, free = [], [], []
    if hard := [f for f in hard if f["points"] >= TANGLED or f["points"] >= FOLLOW and f["end"] - f["line"] >= ENDLESS]:
        out["tangle"] = [
            [f["line"], f["name"], f["end"] - f["line"] + 1, f["points"]]
            for f in sorted(hard, key=lambda f: -f["points"])
        ]
    if quiet:
        out["silent"] = sorted(quiet, key=lambda q: (KINDS.index(q[1]), q[0]))
    if free:
        out["loose"] = sorted(set(free))
    return out
