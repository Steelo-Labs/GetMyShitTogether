"""Which names a piece of JavaScript or TypeScript makes itself, and which come from outside it.

fix.py moves a function only when it knows every name in it. So this errs to one side: where it is not clear that a name is made here, it comes from
outside, and what nobody knows is left to people. Python has symtable for this.
"""

from __future__ import annotations

import re
from functools import lru_cache

from . import shape

_ID = re.compile(r"[A-Za-z_$][\w$]*")
_WORDS = set(
    "break case catch class const continue debugger default delete do else enum export extends false finally for function if import in instanceof let new null return super switch this throw true try "
    "typeof var void while with yield await implements".split()
)
_WAITS = {
    "typeof",
    "await",
    "new",
    "in",
    "of",
    "as",
    "is",
    "satisfies",
    "extends",
    "implements",
    "return",
    "void",
    "delete",
    "instanceof",
    "keyof",
    "case",
    "else",
    "throw",
    "yield",
    "do",
}  # something has to come after these
_BETWEEN = {"in", "of", "as", "is", "satisfies", "instanceof", "extends", "implements"}
_BEGINS = {"const", "let", "var", "if", "for", "while", "return", "throw", "try", "switch", "import", "export"}
_BEFORE_NAME = {
    "async",
    "get",
    "set",
    "static",
    "readonly",
    "keyof",
    "infer",
    "asserts",
    "unique",
    "declare",
    "abstract",
    "type",
    "interface",
    "public",
    "private",
    "protected",
    "namespace",
    "override",
    "accessor",
}
_NO_NAME = {
    "if",
    "for",
    "while",
    "switch",
    "catch",
    "with",
    "return",
    "await",
    "typeof",
    "case",
    "new",
    "in",
    "of",
    "void",
    "delete",
    "throw",
    "else",
    "do",
    "yield",
    "super",
    "import",
}  # “if (” is no function
EVERYWHERE = set(
    """undefined NaN Infinity globalThis Object Array Map Set WeakMap WeakSet WeakRef Promise Date Math JSON Number String Boolean Symbol BigInt RegExp Function Proxy Reflect Intl Atomics
Error TypeError RangeError SyntaxError ReferenceError EvalError URIError AggregateError ArrayBuffer SharedArrayBuffer DataView Int8Array Uint8Array Uint8ClampedArray Int16Array Uint16Array Int32Array Uint32Array
Float32Array Float64Array BigInt64Array BigUint64Array FinalizationRegistry Iterator parseInt parseFloat isNaN isFinite encodeURIComponent decodeURIComponent encodeURI decodeURI structuredClone queueMicrotask
setTimeout clearTimeout setInterval clearInterval setImmediate clearImmediate requestAnimationFrame cancelAnimationFrame requestIdleCallback console process Buffer global window document navigator location
localStorage sessionStorage crypto performance fetch Request Response Headers FormData Blob File FileReader URL URLSearchParams AbortController AbortSignal Event EventTarget CustomEvent MessageEvent MouseEvent
KeyboardEvent PointerEvent ErrorEvent CloseEvent TextEncoder TextDecoder ReadableStream WritableStream TransformStream CompressionStream DecompressionStream WebSocket Worker MessageChannel MessagePort
BroadcastChannel XMLHttpRequest DOMException DOMParser Node Element HTMLElement HTMLInputElement HTMLButtonElement HTMLAnchorElement HTMLImageElement HTMLCanvasElement HTMLDivElement HTMLFormElement SVGElement Document
Window Image Audio IntersectionObserver ResizeObserver MutationObserver getComputedStyle matchMedia atob btoa CryptoKey
any unknown never string number boolean object symbol bigint Partial Required Readonly Record Pick Omit Exclude Extract NonNullable Parameters ConstructorParameters ReturnType InstanceType Awaited Uppercase
Lowercase Capitalize Uncapitalize ThisType PropertyKey ArrayLike PromiseLike Iterable IterableIterator AsyncIterable AsyncIterableIterator Generator AsyncGenerator AsyncIterator ReadonlyArray ReadonlyMap ReadonlySet
RequestInit ResponseInit HeadersInit BodyInit BufferSource NodeJS TemplateStringsArray PropertyDescriptor ErrorOptions
describe it test expect suite beforeAll beforeEach afterAll afterEach vi jest""".split()
)  # the language, the browser, Node, and what a test runner puts there for all files


@lru_cache(maxsize=100_000)
def _can_name(x: str) -> bool:
    return x not in _WORDS and bool(_ID.fullmatch(x))


class Names:
    def __init__(self, words: shape.Words, drawn: bool = False):
        self.w, self.words = words, words.words
        self.mate = {
            a: b for a, b in words.mate.items() if a < b
        }  # only from the one that opens, so every step goes on
        self.binds: list[
            tuple[str, int, int, bool]
        ] = []  # name, from which word to which it holds, and whether it is a var
        self.bound: set[int] = set()  # the words where a name is made, and not only said
        self.keys: set[int] = set()  # words that only name a part of something: { a: 1 }
        self.inside: list[int] = []  # for each word: the bracket that it is in, or -1
        open_: list[int] = []
        for i in range(len(self.words)):
            while open_ and i >= self.mate[open_[-1]]:
                open_.pop()
            self.inside.append(open_[-1] if open_ else -1)
            if self.words[i] in ("(", "[", "{") and i in self.mate:
                open_.append(i)
        for i, x in enumerate(self.words):
            self._at(i, x)
        if drawn:
            self._marks()

    def word(self, i: int) -> str:
        return self.words[i] if 0 <= i < len(self.words) else ""

    def is_name(self, i: int) -> bool:
        return 0 <= i < len(self.words) and _can_name(self.words[i])

    # ---- where something ends ----

    def ends(self, i: int) -> bool:
        """Does something new begin at this word, though nobody wrote a semicolon?"""
        if not 0 < i < len(self.words) or self.w.line(i) == self.w.line(i - 1):
            return False
        x, last = self.words[i], self.words[i - 1]
        if x in _BEGINS:
            return True
        begins = x in ('"', "{") or x[0].isdigit() or bool(_ID.fullmatch(x)) and x not in _BETWEEN
        return begins and (
            last in (")", "]", "}", '"', "!", ">")
            or last[0].isdigit()
            or bool(_ID.fullmatch(last))
            and last not in _WAITS
        )

    def angle(self, i: int) -> int:
        """The > of this <, or 0."""
        deep = 0
        for _ in range(400):
            x = self.word(i)
            if not x or x in (")", "]", "}", ";"):
                return 0
            deep += (x == "<") - (x == ">")
            if not deep:
                return i
            i = self.mate.get(i, i) + 1
        return 0

    def over(self, i: int, stops: tuple[str, ...] = ()) -> int:
        """Past one value or type: up to one of the stops, a bracket that closes, a semicolon, or a new line that begins something."""
        first = i
        while i < len(self.words):
            x = self.words[i]
            if x in stops or x in (")", "]", "}", ";") or i > first and self.ends(i):
                return i
            i = (x == "<" and self.angle(i) or self.mate.get(i, i)) + 1
        return i

    def body(self, i: int) -> int:
        """The last word of what begins here: a block, or one value."""
        return self.mate[i] if self.word(i) == "{" and i in self.mate else self.over(i)

    def around(self, i: int) -> tuple[int, int]:
        """From where to where something that is made here holds."""
        o = self.inside[i]
        if o < 0:
            return -1, len(self.words)
        return (o, self.body(self.mate[o] + 1)) if self.words[o] == "(" else (o, self.mate[o])

    # ---- what makes a name ----

    def bind(self, i: int, holds: tuple[int, int], var: bool = False) -> None:
        if self.is_name(i):
            self.binds.append((self.words[i], *holds, var))
            self.bound.add(i)

    def pattern(self, i: int, holds: tuple[int, int], var: bool = False) -> int:
        """a, [a, b] or { a, b: c, ...d }. Gives the place after it."""
        while self.word(i) == ".":
            i += 1
        x = self.word(i)
        if x not in ("{", "[") or i not in self.mate:
            self.bind(i, holds, var)
            return i + 1
        j, end = i + 1, self.mate[i]
        while j < end:
            y = self.words[j]
            if y == ",":
                j += 1
                continue
            if x == "{" and y == "[" and j in self.mate:  # { [key]: a }
                j = self.pattern(self.mate[j] + 2, holds, var)
            elif x == "{" and self.word(j + 1) == ":":
                self.keys.add(j)
                j = self.pattern(j + 2, holds, var)
            else:
                j = self.pattern(j, holds, var)
            while j < end and self.words[j] != ",":  # what it is when nobody says
                j = (self.words[j] == "<" and self.angle(j) or self.mate.get(j, j)) + 1
        return end + 1

    def _takes(self, i: int, holds: tuple[int, int]) -> None:
        """The names between the ( ) of a function."""
        j, end = i + 1, self.mate[i]
        while j < end:
            while self.word(j) in ("public", "private", "protected", "readonly") and self.is_name(j + 1):
                j += 1
            j = self.pattern(j, holds)
            while j < end and self.words[j] != ",":
                j = (self.words[j] == "<" and self.angle(j) or self.mate.get(j, j)) + 1
            j += 1

    def _begins(self, i: int, named: bool, made: bool, asks: bool) -> int:
        """Where the body of the function with this ( begins, or 0 when it is none."""
        end = self.mate[i]
        j = end + 1
        if self.word(j) == "{":
            return j if named and self.w.line(j) == self.w.line(end) else 0
        if self.word(j) == "=>":
            return 0 if named else j + 1
        if self.word(j) != ":" or asks:
            return 0
        while (x := self.word(j := j + 1)) and x not in (")", "]", "}", ";", ",", "=", "?"):
            if x == "=>":
                return 0 if named else j + 1
            if x == "{" and self.words[j - 1] not in (":", "|", "&", "is"):
                return j if made else 0
            j = x == "<" and self.angle(j) or self.mate.get(j, j)
        return 0

    def _at(self, i: int, x: str) -> None:
        last, after = self.word(i - 1), self.word(i + 1)
        if last == ".":
            return
        if x == "(" and i in self.mate:
            first, k = i, i - 1
            if last == ">":  # <T>(…)
                j = next(
                    (j for j in range(k - 1, max(-1, k - 200), -1) if self.words[j] == "<" and self.angle(j) == k), 0
                )
                if j or self.word(0) == "<":
                    first, k = j, j - 1
            name = self.word(k)
            if name == "catch":
                self._takes(i, (i, self.body(self.mate[i] + 1)))
                return
            named = (
                name == "function"
                or name in ("*", "]", '"')
                or k >= 0
                and self.is_name(k)
                and name != "async"
                or k >= 0
                and name in _WORDS - _NO_NAME - {"default", "export", "extends"}
            )
            made = (
                name in ("function", "*")
                or self.word(k - 1)
                in (
                    "function",
                    "*",
                    "{",
                    "}",
                    ",",
                    ";",
                    "async",
                    "get",
                    "set",
                    "static",
                    "public",
                    "private",
                    "protected",
                    "override",
                )
                or k > 0
                and self.ends(k)
            )
            if not (begins := self._begins(i, named, made, name == "?")):
                return
            holds = first, self.body(begins)
            self._takes(i, holds)
            if first != i:
                j = first
                while j < i:
                    if self.words[j] in ("<", ",") and self.inside[j] == self.inside[first]:
                        self.bind(j + 1 + (self.word(j + 1) == "const"), holds)
                    j += 1
            if self.is_name(k) and name != "async":
                star = k - 1 - (self.word(k - 1) == "*")
                if self.word(star) == "function":
                    star -= self.word(star - 1) == "async"
                    free = (
                        star == 0 or self.word(star - 1) in ("{", "}", ";", ")", "export", "default") or self.ends(star)
                    )
                    self.bind(k, self.around(k) if free else (star, holds[1]))
                else:
                    self.keys.add(k)  # a method
        elif (
            x == "=>"
            and self.is_name(i - 1)
            and (before := self.word(i - 2))
            in ("", "(", ",", "=", "=>", "return", "[", "{", "?", ":", "async", ";", "}", "default")
            and not (before == ":" and self.word(i - 3) == ")")
        ):
            self.bind(i - 1, (i - 1, self.body(i + 1)))
        elif (
            x in ("const", "let", "var")
            and last not in ("as", "<", ",")
            and (self.is_name(i + 1) or after in ("{", "["))
            or x == "using"
            and self.is_name(i + 1)
            and self.word(i + 2) in ("=", ":")
        ):
            j, holds = i + 1, self.around(i)
            while True:
                j = self.pattern(j, holds, x == "var")
                if self.word(j) in ("of", "in") or self.word(j := self.over(j, (",",))) != ",":
                    return
                j += 1
        elif (
            x in ("class", "enum", "namespace")
            and self.is_name(i + 1)
            and (x != "namespace" or self.word(i + 2) == "{")
        ):
            self.bind(i + 1, self.around(i))
        elif (
            x == "interface"
            and self.is_name(i + 1)
            and self.word(i + 2) in ("{", "<", "extends")
            or x == "type"
            and self.is_name(i + 1)
            and self.word(i + 2) in ("=", "<")
        ):
            self.bind(i + 1, self.around(i))
        elif x == "infer" and self.is_name(i + 1):
            self.bind(i + 1, self.around(i))
        elif (
            x == "["
            and self.is_name(i + 1)
            and self.word(i + 2) == "in"
            and last in ("{", ";", "readonly", "+", "-")
            and self.word(self.inside[i]) == "{"
        ):
            self.bind(i + 1, self.around(i))  # { [K in keyof T]: … }
        elif x == "[" and self.is_name(i + 1) and self.word(i + 2) == ":":
            self.keys.add(i + 1)  # { [key: string]: … }
        elif (
            (after == ":" or after == "?" and self.word(i + 2) == ":")
            and (last in ("{", ",", ";", "readonly") or self.ends(i))
            and _ID.fullmatch(x)
        ):
            self.keys.add(i)

    def _marks(self) -> None:
        """<Bed size={3}>: the names of what a mark says, and of the marks of a page itself."""
        for i, x in enumerate(self.words):
            j = i + 1 + (self.word(i + 1) == "/")
            if x != "<" or not self.is_name(j) or i and (self.is_name(i - 1) or self.words[i - 1] in (")", "]")):
                continue
            some = {j} if self.words[j][0].islower() and self.word(j + 1) != "." else set()
            j += 1
            while (y := self.word(j)) and y != ">":
                if _ID.fullmatch(y):
                    some |= {j} if self.word(j - 1) != "." else set()
                elif y not in (".", "=", "-", ":", "/", '"', "{") and not y[0].isdigit():
                    break
                j = self.mate.get(j, j) + 1
            if y == ">":
                self.keys |= some

    # ---- what comes of it ----

    def outside(self) -> set[str]:
        out = set()
        for i, x in enumerate(self.words):
            if not self.is_name(i) or i in self.keys or x in out:
                continue
            last, after = self.word(i - 1), self.word(i + 1)
            if last == "." and self.words[max(0, i - 3) : i] != [".", ".", "."] or last == "#":
                continue
            if (
                x in _BETWEEN
                and i
                and not self.ends(i)
                and (
                    last in (")", "]", "}", '"', ">")
                    or last[0].isdigit()
                    or self.is_name(i - 1)
                    or last in ("const", "true", "false", "null")
                )
            ):
                continue
            if x in _BEFORE_NAME and (
                self.is_name(i + 1)
                and after not in _BETWEEN
                or x in ("async", "keyof", "readonly")
                and after in ("function", "(", "[", "typeof")
            ):
                continue
            if not any(n == x and a <= i <= b for n, a, b, _ in self.binds):
                out.add(x)
        return out

    def around_line(self, line: int, end: int) -> set[str]:
        """The names that the rest of this file makes, and that hold on these lines. A var holds further than its block."""
        at = next((i for i in range(len(self.words)) if self.w.line(i) >= line), 0)
        last = next((i for i in range(at, len(self.words)) if self.w.line(i) > end), len(self.words))
        return {n for n, a, b, var in self.binds if var and not at <= a < last or a < at and b >= last - 1}


def lost(raw: str, words: shape.Words, drawn: bool) -> bool:
    """Something in it that may have been read as a text or a pattern, and is none. Then a name may be missing."""
    for i, x in enumerate(words.words):
        if x == '"' and raw[words.at[i]] == "/" and (drawn or i and words.words[i - 1] in ("+", "}")):
            return True
    return drawn and any(
        set(m[1]) & set("'\"`") or "//" in m[1] or "/*" in m[1]
        for m in re.finditer(r"(?:(?<!=)>|\})(?=([^<>{}]*)[<{])", raw)
    )
