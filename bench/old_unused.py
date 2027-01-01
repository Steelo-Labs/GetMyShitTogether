"""Code that nobody uses: functions, classes and whole files of a repository that no other code of it brings in.

It goes the way a reader would: it begins where a program begins (what a command starts, what a page loads, what a file offers to the
outside world), and follows every name from there. What it never comes past is not used. When only tests come past it, that is said.

It leans one way. A name that is written in a text, a file whose name stands in a setting, a class that something finds by its mark: all of
those count as used, also when they may not be. So it misses some, and what it does point out is worth a look.

It reads TypeScript, JavaScript, Dart and Python. Of other languages it says nothing.
"""

from __future__ import annotations

import ast
import bisect
import builtins
import configparser
import fnmatch
import json
import posixpath
import re
import sys
import tomllib
from collections import Counter, defaultdict, deque
from collections.abc import Callable
from functools import lru_cache

from . import shape, work

READS = shape.JS | {".dart", ".py"}
PAGES = {".vue", ".svelte", ".astro", ".html", ".htm", ".mdx"}  # code in a page: every word in it counts as used
SETTINGS = {".json", ".yml", ".yaml", ".toml", ".xml", ".cfg", ".ini", ".gradle", ".plist", ""}
_WORD = re.compile(r"[A-Za-z_$][\w$]*")
# Python inside of a shell script or a workflow.
_INSIDE = re.compile(r"\bfrom\s{1,9}[\w.]{1,200}\s{1,9}import\s{1,9}\(?([\w ,]{1,2000})")
_INSIDE_WHOLE = re.compile(
    r"(?:^|[;'\"])\s{0,20}import\s{1,9}(?:[\w.]{1,200}\s{1,9}as\s{1,9})?(\w{1,80})\s{0,9}(?=[;\n])", re.M
)
_ALONE = re.compile(r"[A-Za-z_$][\w$]{0,80}(?:(?<=\w\w\w)|(?=[.:]))(?:[.:#/][A-Za-z_$][\w$]{1,80}){0,14}")
_CODE_FILE = re.compile(r"[\w@./\\-]{2,300}\.(?:[cm]?[jt]sx?|py|dart)\b")
# Files that a program finds by their name or their folder.
_FIRST = re.compile(
    r"^(index|main|app|server|cli|worker|sw|service-worker|setup|manage|wsgi|asgi|conftest|settings|urls|admin|apps|models|signals|tasks|__init__|__main__|noxfile|fabfile|gulpfile|gruntfile)\.\w+$",
    re.I,
)
_SETS = re.compile(
    r"^(?!__init__)(?:index|main|app|server|cli|worker|setup|manage|[wa]sgi|conftest|urls|admin|apps|models|signals|tasks|\w*(?:settings|config|conf|build|hooks?|plugin|constants)\w*)\.py$",
    re.I,
)  # Python: a library asks these for names that no code here says
_OTHERS_READ = re.compile(
    r"(?:^|/)(?:setup|manage|conftest|\w*(?:settings|config|conf|build|hooks?|plugin|constants)\w*)\.py$|(?:^|/)settings/",
    re.I,
)  # and these are read by programs that we do not see
_STARTED = re.compile(r"^(?:main|__main__|app|server|cli|worker|index)\.py$")
_VALUE = re.compile(
    r"(?:[=:][ \t]{0,9}|--[\w-]{1,40}[ =]|['\"])([A-Za-z_]\w{1,80})(?![\w.])"
)  # in a setting: --entry-point=mow, handler: mow, "mow"
_NAME = re.compile(
    r"\b(?=\w{0,80}(?:[a-z0-9]_|_[a-z0-9]|[A-Z]))[A-Za-z_]\w{2,80}\b|(?<=@)[A-Za-z_]\w{0,80}"
)  # in a longer text: a word that looks like a name in code, and no word of a language
_TYPE = re.compile(r"[\w.]{1,80}(?:\[|[ ]?\|)[\w.\[\], |'\"]{1,200}")  # a type between quotes: "list[Row]"
_BY_NAME = re.compile(
    r"(?i:\.|^)(config|conf|setup|stories|story|worker|routes?|page|layout|loader|command|plugin|module|entity|migration|seed|d)\.\w+$|^(loading|error|not-found|template|default|middleware|instrumentation|_app|_document|entry\.(?:client|server)|\+\w+(\.\w+)?)\.\w+$"
)  # Loader.tsx is a part of a page, and loader.ts can be one that a program looks for
_BY_FOLDER = {
    "pages",
    "routes",
    "migrations",
    "commands",
    "plugins",
    "seeds",
    "templates",
    "examples",
    "example",
    "public",
    "static",
    "alembic",
    "versions",
    "templatetags",
    "management",
    "benchmark",
    "benchmarks",
}
# A name that is put together, and then loaded: import_module(f".beds{size}"), import(`./beds/${name}.js`), require("./beds/" + name).
_LOADS = re.compile(
    r"(?:(?<![\w.$])(?:import|require|__import__)|\b(?:import_module|run_module|run_path|spec_from_file_location))\(\s{0,99}(?!\s|[rbu]?(?:'[^'\n]*'|\"[^\"\n]*\"|`[^`$\n]*`)\s{0,99}[,)])"
)
_ALL_OF = re.compile(r"\b(?:iter_modules|walk_packages)\(|\bimport\.meta\.glob(?:Eager)?\(|\brequire\.context\(")
_BEFORE_HOLE = re.compile(
    r"f['\"]([\w@./-]{0,200})\{|`([\w@./-]{0,200})\$\{|['\"]([\w@./-]{1,200})(?:\{|%s|['\"]\s{0,9}\+)|(?:glob(?:Eager)?|context)\(\s{0,99}\[?\s{0,99}['\"`]([\w@./-]{1,200})"
)
# A name that is put together, and then asked of something: getattr(self, f"draw_{kind}"), handlers[`on${name}`].
_BY_ASKING = re.compile(
    r"\b(?:getattr|hasattr|methodcaller)\(|\b(?:globals|locals|vars)\(\)|[\w$)\]](?:\?\.)?\[\s{0,9}(?:`|['\"][\w$]{1,80}['\"]\s{0,9}\+)"
)
_PUT = re.compile(r"(?:f['\"]|`)([A-Za-z_$][\w$]{1,80}?)\$?\{|['\"]([A-Za-z_$][\w$]{1,80}?)(?:%s|\{\}|['\"]\s{0,9}\+)")
_AS_AGREED = re.compile(
    r"^_[a-z]\w*_$|^__\w+__$|^(?:un)?load_ipython_extension$|^pytest_\w+$|^async_setup$|^async_(?:setup|unload|migrate|remove)_(?:entry|platform|config_entry_device)$"
)  # Python: _repr_html_, _missing_, __getattr__. A notebook, pytest, Home Assistant or a library asks for these
_ONLY_MAKES = {
    "frozenset",
    "set",
    "dict",
    "list",
    "tuple",
    "str",
    "int",
    "float",
    "bytes",
    "len",
    "range",
    "sorted",
    "min",
    "max",
    "sum",
    "zip",
    "enumerate",
    "namedtuple",
    "TypeVar",
    "Path",
    "object",
}  # such a call does nothing but give a value
_GIVES = set(
    "re collections pathlib datetime decimal fractions enum typing typing_extensions string math itertools functools operator uuid json textwrap types dataclasses base64 hashlib secrets random time struct copy queue zoneinfo contextvars threading ipaddress".split()
)  # nor does one of these from Python itself
_GIVES_ALSO = set(
    "getLogger get_logger getChild getenv strip lstrip rstrip split rsplit splitlines lower upper title join format replace encode decode keys values items copy union resolve absolute expanduser joinpath with_suffix with_name relative_to as_posix startswith endswith read_text hexdigest digest isoformat dirname basename abspath realpath normpath exists isfile isdir cpu_count getcwd fromkeys".split()
)  # and one that is called so, whatever it belongs to
# Marks that say something to a reader or a compiler. With any other mark a program may find the thing by itself.
_QUIET_MARKS = {
    "immutable",
    "visibleForTesting",
    "protected",
    "Deprecated",
    "deprecated",
    "mustCallSuper",
    "override",
    "internal",
    "experimental",
    "optionalTypeArgs",
    "useResult",
    "nonVirtual",
    "sealed",
    "doNotStore",
    "literal",
    "staticmethod",
    "classmethod",
    "property",
    "dataclass",
    "lru_cache",
    "cache",
    "total_ordering",
    "unique",
    "abstractmethod",
    "contextmanager",
    "wraps",
    "cached_property",
    "final",
    "overload",
    "setter",
    "getter",
}
_ASKED = {
    "urlpatterns",
    "websocket_urlpatterns",
    "app_name",
    "default_app_config",
    "handler400",
    "handler403",
    "handler404",
    "handler500",
    "application",
    "pytest_plugins",
    "down_revision",
    "branch_labels",
    "depends_on",
    "getServerSideProps",
    "getStaticProps",
    "getStaticPaths",
    "getInitialProps",
    "generateMetadata",
    "generateStaticParams",
    "generateViewport",
    "metadata",
    "viewport",
    "revalidate",
    "dynamic",
    "dynamicParams",
    "fetchCache",
    "runtime",
    "preferredRegion",
    "maxDuration",
    "loader",
    "clientLoader",
    "action",
    "clientAction",
    "meta",
    "links",
    "headers",
    "handle",
    "shouldRevalidate",
    "ErrorBoundary",
    "HydrateFallback",
    "Layout",
    "config",
    "load",
    "actions",
    "prerender",
    "ssr",
    "csr",
    "entries",
    "handler",
    "middleware",
    "matcher",
    "register",
    "GET",
    "POST",
    "PUT",
    "PATCH",
    "DELETE",
    "HEAD",
    "OPTIONS",
    "default",
}  # a web framework asks a page for these
_FOR_TESTS = re.compile(
    r"(?:(?:^|_)for_?|For_?)[tT]est(?:s|ing)?$|(?:(?:^|_)t|T)ests?_?(?:[oO]nly|[hH]elpers?|[uU]tils?|[hH]ooks?|[sS]eams?)$|^__tests?(?![a-z])|(?:^|_)(?:FOR_TESTS?|TESTS?_ONLY)$"
)  # resetCacheForTest
# A call that puts what it gets on a list: register({ … }), registry.add(…). Whoever reads that list later never says the name.
_LISTS = re.compile(
    r"^(?:_?(?:re)?regist|subscrib|install$|mount$|attach|add(?:$|[A-Z_])|on[A-Z]|listen|connect$|enqueue|schedule)"
)
_SPOKEN = {
    "default",
    "import",
    "export",
    "from",
    "const",
    "let",
    "var",
    "function",
    "return",
    "class",
    "new",
    "this",
    "true",
    "false",
    "null",
    "type",
    "for",
    "of",
    "in",
    "if",
    "else",
}  # words of the language, and no name
# On a page: a script, a tag with what it holds, {{ a value }}, {% a line %} and @if (a line). The rest is there to be read by people.
_CODE_ON_PAGE = re.compile(
    r"<script\b[\s\S]*?(?:</script>|\Z)|<[A-Za-z@:](?:\"[^\"]*\"|'[^']*'|[^'\"<>])*>|\{\{[\s\S]{0,2000}?\}\}|\{%[\s\S]{0,2000}?%\}|<%[\s\S]{0,2000}?%>|\{[^{}\n]{1,300}\}|@\w+\s?\([^\n]{0,300}"
)
_MODULE = re.compile(
    r"(?<![\w./-])[A-Za-z_]\w{0,80}(?:\.[A-Za-z_]\w{0,80}){1,9}(?![\w/-])"
)  # garden.settings.dev, in a setting
_RUNS = re.compile(r"-m['\", ]{1,4}$")
_TEST_FILES = re.compile(
    r"\bpython_files\b[ \t]{0,9}=[ \t]{0,9}((?:\[[^\]]{0,500}\])|[^\n]{1,300}(?:\n[ \t]+[^\n=]{1,200}){0,20})"
)
# A file in one of these takes the place of a package, so what is in it is called by whoever calls the package
_STANDS_IN = {"shims", "shim", "stubs", "polyfills", "__mocks__"}
_CLOUD = re.compile(
    r"^(?:wrangler|serverless|firebase|vercel|netlify|template|samconfig|fly|app)\.(?:toml|jsonc?|ya?ml)$"
)
_SAYS_ELSE = re.compile(
    r"^(?:(?:wrangler|serverless|firebase|template|samconfig|deno|jsr|ng-package)\.(?:toml|jsonc?|ya?ml)|project\.json)$"
)  # these say in their own way what somebody asks a file for
_TOLD = re.compile(r"([A-Za-z_]\w{0,80})[.:]([A-Za-z_]\w{0,80})(?![\w.])")  # web:api and handler.mow, in a setting
_LATER_ON_PAGE = re.compile(r"\b(?:import|require)\(\s{0,9}['\"`]([^'\"`\n$]{1,300})['\"`]")
_STARTS = {
    "main",
    "app",
    "application",
    "lambda_handler",
    "run",
    "setup",
    "cli",
    "create_app",
    "make_app",
    "bl_info",
    "unregister",
    "teardown",
    "VERSION",
    "server",
    "handler",
    "api",
    "wsgi",
    "asgi",
    "wsgi_app",
    "asgi_app",
}  # Python: what somebody asks of a file that is started too
_CALLED = {
    "constructor",
    "toString",
    "toJSON",
    "toJson",
    "call",
    "noSuchMethod",
    "hashCode",
    "operator",
}  # by the language itself


def _is_public(name: str, text: str) -> bool:
    """Does a pyproject.toml or setup.cfg speak of a package that others can get? Then it has a class or a page on the web."""
    if "Private ::" in text:
        return False
    try:
        if name == "setup.cfg":
            cfg = configparser.ConfigParser(interpolation=None, strict=False)
            cfg.read_string(text)
            return cfg.has_section("metadata") and any(
                re.fullmatch(r"classifiers?|url|home[-_]?page|project_urls", k) for k in cfg["metadata"]
            )
        d = tomllib.loads(text)
        tool = d.get("tool", {})
        return any(
            isinstance(x, dict) and {"classifiers", "urls", "homepage", "home-page", "repository"} & x.keys()
            for x in (d.get("project"), tool.get("poetry"), tool.get("flit", {}).get("metadata"))
        )
    except (configparser.Error, ValueError, AttributeError, RecursionError):
        return False


# The same, when nothing is known of how the name begins: getattr(app, f"{kind}_{name}"), getattr(self, name). Then it can be any method that fits.
_ANY = re.compile(
    r"\bgetattr\(\s{0,99}[\w.]{1,80}\s{0,99},\s{0,99}(?:f(['\"])(\{[^'\"\n]{1,200})\1|[a-z_]\w{0,80}\s{0,99}[,)])"
)


def _fits(text: str) -> list[str]:
    """The names that such a line can mean, each as a pattern."""
    return sorted(
        {
            "".join(
                ".+" if part.startswith("{") else re.escape(part) for part in re.findall(r"\{[^{}]*\}|[^{}]+", m[2])
            )
            if m[2]
            else ""
            for m in _ANY.finditer(text)
        }
    )


class Piece:
    """One thing with a name at the top of a file, or a method in a class."""

    __slots__ = (
        "name",
        "kind",
        "line",
        "end",
        "offered",
        "marked",
        "names",
        "parts",
        "says",
        "of",
        "also",
        "helps",
        "chains",
        "found",
        "tells",
        "does",
    )

    def __init__(
        self, name: str, kind: str, line: int, end: int, offered: bool = False, marked: bool = False, of: int = -1
    ):
        self.name, self.kind, self.line, self.end, self.offered, self.marked, self.of = (
            name,
            kind,
            line,
            end,
            offered,
            marked,
            of,
        )
        self.names: set[str] = set()  # what it calls or names
        self.parts: set[str] = set()  # what it asks of something else: .name
        self.says: set[str] = set()  # what stands between quotes, when that is one word
        self.chains: set[str] = set()  # Python: garden.beds.mow, as it is written, when it begins with a name
        self.also: tuple[str, ...] = ()  # other names it can be brought in by
        self.helps = bool(_FOR_TESTS.search(name))  # somebody made it for the tests, and says so
        self.found = 2  # can somebody find this class by what it is made from? 2: yes, 1: when code here asks for all that is made from something
        self.tells: set[str] = set()  # Python: names inside of a longer text, such as "price > @LIMIT"
        self.does = 0  # Python: the call that makes this value can do more than that. 2: something is handed to it, as in CSRFProtect(app), or a function from here does the work


class File:
    __slots__ = (
        "path",
        "ext",
        "role",
        "made",
        "pieces",
        "top",
        "takes",
        "gives",
        "alone",
        "main",
        "side",
        "spaces",
        "swaps",
        "firsts",
        "later",
        "whole",
        "part_of",
        "long",
        "loads",
        "asks",
        "any",
        "picks",
        "wide",
        "exact",
        "mixed",
        "others",
        "starts",
        "bare",
        "named",
    )

    def __init__(self, path: str, ext: str, made: bool):
        self.path, self.ext, self.role, self.made = path, ext, work.role(path), made
        self.pieces: list[Piece] = []
        self.top = Piece("", "top", 0, 0)
        self.takes: list[str] = []  # what it brings in, as it is written
        self.gives: list[
            tuple[str, dict[str, str] | None]
        ] = []  # what it hands on from another file: all of it, or {its name there: the name it gets}
        self.alone = False  # a page puts it next to others, and they see each other's names
        self.main = False  # it is started itself
        self.side = False  # it does something when it is loaded
        self.spaces: dict[str, str] = {}  # import * as x: x → where from
        self.swaps: dict[str, tuple[str, str]] = {}  # import {a as b}: b → (a, where from)
        self.firsts: dict[str, str] = {}  # import X from: X → where from
        self.later: list[str] = []  # brought in while it runs
        self.whole: list[str] = []  # brought in as one thing, so every name of it may be used
        self.part_of: list[str] = []  # Dart: the other parts of this library
        self.long = 0  # lines
        self.loads: list[str] = []  # how the names begin that it puts together and then loads
        self.asks: list[str] = []  # the same for what it asks of something by such a name
        self.picks: dict[str, list[tuple[str, str]]] = {}  # import {a as b}, and {a} too: b → [(a, where from)]
        self.exact = (
            False  # Python that was read as Python: then each name in it means one thing, and not all that is called so
        )
        self.mixed: list[str] = []  # Python: what a class here is built on together with something else
        self.wide = False  # it adds to what every file knows: declare global { … }
        self.any: list[
            str
        ] = []  # patterns for the methods that it can ask for. "": any of its own classes. "*": it asks something for names that nobody can see here, and "@": it asks itself
        self.others: dict[
            str, list[str]
        ] = {}  # Python: what else a name in spaces can stand for, as in try: … except ImportError: …
        self.starts: list[str] = []  # JavaScript: what it asks of Python that it starts itself
        self.named: list[
            str
        ] = []  # Python: the files that it names to somebody else: app.config.from_object("garden.defaults")
        self.bare: list[
            tuple[str, str]
        ] = []  # Python: what it brought in and hands on as it is, and to what: getattr(steps, name). "": to nothing that is called


# ---- reading one file ----


def read(
    path: str, text: str, ext: str, made: bool = False, words: shape.Words | None = None, top: ast.Module | None = None
) -> File:
    f = File(path, ext, made)
    f.main, f.long = text.startswith("#!"), text.count("\n") + (text[-1:] not in ("", "\n"))
    if ext != ".dart" and (_LOADS.search(text) or _ALL_OF.search(text)):
        first = lambda m: next((x for x in m.groups() if x is not None), "") if m else ""  # noqa: E731
        some = {first(_BEFORE_HOLE.match(text, m.end())) for m in _LOADS.finditer(text)}
        if "" in some or _ALL_OF.search(text):  # it is put together somewhere else, so any of them can be it
            some |= {first(m) for m in _BEFORE_HOLE.finditer(text)}
            if ext == ".py" and not _ALL_OF.search(
                text
            ):  # import_module(name) can be any file, and those beside it no more than others
                some -= {"", "."}
        f.loads = sorted(some)
    if ext != ".dart" and _BY_ASKING.search(text):
        f.asks = sorted({m[1] or m[2] for m in _PUT.finditer(text)})
    if ext == ".py":
        f.any = _fits(text) if "getattr(" in text else []
        if top := top or shape.tree(text):
            _python(f, top)
        else:
            f.main, f.top.names = True, set(_WORD.findall(text))
        return f
    (_dart if ext == ".dart" else _script)(f, words or shape.Words(text, ext))
    if ext != ".dart":
        f.starts = sorted(_python_inside(text))
    f.wide = ext != ".dart" and bool(re.search(r"^\s{0,20}declare\s+(?:global\b|module\s+['\"])", text, re.M))
    return f


def pack(f: File) -> dict:
    """What was read of a file, as plain values that can be saved."""

    def flat(p: Piece) -> list:
        return [sorted(v) if isinstance(v := getattr(p, k), set) else v for k in Piece.__slots__]

    return {k: getattr(f, k) for k in File.__slots__ if k not in ("pieces", "top")} | {
        "pieces": [flat(p) for p in f.pieces],
        "top": flat(f.top),
    }


def unpack(d: dict) -> File:
    def full(some: list) -> Piece:
        p = Piece("", "", 0, 0)
        for k, v in zip(Piece.__slots__, some):
            setattr(
                p, k, set(v) if k in ("names", "parts", "says", "chains", "tells") else tuple(v) if k == "also" else v
            )
        return p

    f = File(d["path"], d["ext"], d["made"])
    for k in File.__slots__:
        if k not in ("path", "ext", "made", "role"):
            setattr(f, k, d[k])
    f.pieces, f.top = [full(p) for p in d["pieces"]], full(d["top"])
    f.gives, f.swaps = [tuple(x) for x in d["gives"]], {k: tuple(v) for k, v in d["swaps"].items()}
    f.picks = {k: [tuple(x) for x in v] for k, v in d["picks"].items()}
    return f


def _uses(w: shape.Words, a: int, b: int, into: Piece, skip: int = -1) -> None:
    """The names between these two places."""
    words, open_ = w.words, [""]
    for i in range(a, b):
        x = words[i]
        if x in ("(", "[", "{"):
            open_.append(x)
        elif x in (")", "]", "}"):
            if len(open_) > 1:
                open_.pop()
        elif x == '"':
            if (says := w.says.get(i, "")) and _ALONE.fullmatch(says):
                into.says.add(says)
        elif i != skip and (x[0].isalpha() or x[0] in "_$"):
            before = words[i - 1] if i else ""
            if (
                before == "."
                and words[i - 2 : i - 1] != ["."]
                or words[i + 1 : i + 2] == [":"]
                and before in ("{", ",", "(")
                and not (w.ext == ".dart" and open_[-1] == "{")
            ):  # {steps: 1} in Dart: steps is a value there
                into.parts.add(x)
            else:
                into.names.add(x)


_BEGINS = {
    "export",
    "import",
    "const",
    "let",
    "var",
    "function",
    "class",
    "interface",
    "type",
    "enum",
    "async",
    "abstract",
    "declare",
    "namespace",
    "if",
    "for",
    "while",
    "try",
    "switch",
    "public",
    "private",
    "protected",
    "static",
    "readonly",
    "get",
    "set",
    "@",
    "constructor",
    "describe",
    "module",
    "exports",
}
_GOES_ON = {
    "=",
    "(",
    ",",
    "|",
    "&",
    "=>",
    "+",
    "-",
    "?",
    ":",
    "export",
    "default",
    "async",
    "abstract",
    "declare",
    "public",
    "private",
    "protected",
    "static",
    "readonly",
    "override",
    ".",
    "<",
    "extends",
    "implements",
    "const",
    "@",
    "return",
    "await",
    "new",
    "get",
    "set",
    "import",
    "type",
    "from",
    "typeof",
    "keyof",
    "in",
    "of",
    "!",
    "as",
    "*",
}


_JOINS = {
    "in",
    "of",
    "instanceof",
    "as",
    "satisfies",
    "extends",
    "implements",
    "is",
    "else",
    "catch",
    "finally",
    "while",
    "from",
    "keyof",
}
_GOES_ON |= {
    "function",
    "class",
    "interface",
    "enum",
    "namespace",
    "extends",
    "instanceof",
    "satisfies",
    "else",
    "do",
    "case",
    "throw",
    "delete",
    "void",
    "yield",
    "let",
    "var",
    "is",
    "infer",
    "asserts",
}


def _statements(w: shape.Words, a: int, b: int, dart: bool) -> list[tuple[int, int]]:
    """Where each thing at this level begins and ends."""
    words, mate, out, i, start, marks = w.words, w.mate, [], a, a, a
    value = False  # is it name = …? Then it ends with a ;, and not with a }
    while i < b:
        x = words[i]
        if i == start:
            value = False
            marks = _marks(words, mate, i, b)[0] if x == "@" else i  # a @mark belongs to what comes after it
        elif (
            not dart
            and i > marks
            and words[i - 1] not in _GOES_ON
            and (
                x in _BEGINS
                or x not in _JOINS
                and _WORD.fullmatch(x)
                and (words[i - 1] in (")", "]", "}", '"') or words[i - 1][0].isalnum() or words[i - 1][0] in "_$")
            )
            and w.line(i) > w.line(i - 1)
        ):  # nobody wrote a ; here
            out.append((start, i))
            start, value = i, False
        value = value or x in ("=", "=>")
        if (
            x == "<" and not dart and not value and (past := _angle(words, i, b))
        ):  # class Bed extends Plot<{ deep: boolean }> { … }: those braces are not its body
            i = past
            continue
        if x in ("(", "[", "{") and i in mate:
            end = mate[i]
            if x == "{" and not value and _is_body(words, start, i, dart):
                out.append((start, end + 1))
                start = end + 1
            i = end + 1
            continue
        if x == ";":
            if i > start:
                out.append((start, i + 1))
            start = i + 1
        elif x == "}":  # one too many
            start = i + 1
        i += 1
    if start < b:
        out.append((start, b))
    return out


def _is_body(words: list[str], a: int, i: int, dart: bool) -> bool:
    """Is this { the last block of what began at a? In TypeScript it can be a type too: function f(): { a: number } {"""
    if words[a] in ("import", "export") and (dart or words[i - 1] in ("import", "export", "type", ",")):
        return False
    return (
        dart
        or words[i - 1] not in (":", "|", "&", "<", ",", "is", "keyof", "extends")
        or words[a] in ("class", "interface")
    )


def _marks(words: list[str], mate: dict[int, int], i: int, b: int) -> tuple[int, bool]:
    """Past the @marks before a thing. Is there one that lets a program find it?"""
    found = False
    while i < b and words[i] == "@":
        name = words[i + 1] if i + 1 < b else ""
        i += 2
        while i + 1 < b and words[i] == ".":
            name = words[i + 1]
            i += 2
        found = found or name not in _QUIET_MARKS
        if i < b and words[i] == "<":
            i = _angle(words, i, b) or i
        if i < b and words[i] == "(" and i in mate:
            i = mate[i] + 1
    return i, found


def _angle(words: list[str], i: int, b: int) -> int:
    """Past < … >. 0 when it does not end."""
    deep = inside = 0
    for k in range(i, min(b, i + 400)):
        inside += (words[k] == "{") - (words[k] == "}")
        if inside < 0:
            break
        if words[k] == "<":
            deep += 1
        elif words[k] == ">":
            deep -= 1
            if not deep:
                return k + 1
        elif words[k] == ";" and not inside:
            break
    return 0


def _level(w: shape.Words, i: int, b: int):
    """The places at this level: what is between brackets is passed over."""
    while i < b:
        if w.words[i] in ("(", "[", "{") and i in w.mate:
            i = w.mate[i]
        elif w.words[i] == "<" and (k := _angle(w.words, i, b)):
            i = k - 1
        yield i
        i += 1


def _members(f: File, w: shape.Words, p: Piece, at: int, b: int, dart: bool) -> None:
    """The methods of a class. One that a parent or a program may call by its name belongs to the class itself."""
    words, mate, body = w.words, w.mate, at
    while body < b and not (words[body] == "{" and body in mate):
        body = (
            mate[body] + 1
            if words[body] in ("(", "[") and body in mate
            else _angle(words, body, b) or body + 1
            if words[body] == "<"
            else body + 1
        )  # class Page<T = {}> { … }
    _uses(w, at + 1, min(body, b), p)
    if body >= b:
        return
    here = len(f.pieces) - 1
    keep = p.kind == "type" or p.marked or not dart and {"extends", "implements"} & set(words[at:body])
    for a, c in _statements(w, body + 1, mate[body], dart):
        i, marked = _marks(words, mate, a, c)
        name, k, kind = "", i, ""
        if dart:
            name, k, kind = _dart_name(words, mate, i, c)
        else:
            while (
                k < c
                and words[k]
                in (
                    "public",
                    "private",
                    "protected",
                    "static",
                    "readonly",
                    "async",
                    "get",
                    "set",
                    "override",
                    "abstract",
                    "declare",
                    "*",
                    "#",
                )
                and words[k + 1 : k + 2] not in (["("], ["="], [";"], [":"])
            ):
                k += 1
            if k < c and _WORD.fullmatch(words[k]):
                name = words[k]
                kind = (
                    "function"
                    if words[k + 1 : k + 2] in (["("], ["<"]) or _makes_function(words, mate, k + 1, c)
                    else ""
                )
        if keep or marked or "override" in words[a:k] or kind != "function" or name in _CALLED or name == p.name:
            _uses(w, a, c, p)
            continue
        m = Piece(name, "method", w.line(a), w.line(c - 1), of=here)
        m.helps |= "visibleForTesting" in words[a:i]
        _uses(w, a, c, m, k)
        f.pieces.append(m)


# ---- JavaScript and TypeScript ----


def _script(f: File, w: shape.Words) -> None:
    words, mate, modern = w.words, w.mate, False
    for a, b in _statements(w, 0, len(words), False):
        i, marked = _marks(words, mate, a, b)
        if i >= b:
            continue
        if words[i] == "import" and words[i + 1 : i + 2] not in (["("], ["."]):
            modern = True
            _import(f, w, i, b)
            continue
        offered = first = False
        if words[i] == "export":
            modern, offered, i = True, True, i + 1
            if words[i : i + 1] == ["default"]:
                first, i = True, i + 1
            if words[i : i + 1] == ["type"] and words[i + 1 : i + 2] in (["{"], ["*"]):
                i += 1
            if words[i : i + 1] in (["{"], ["*"]) and not first:  # “export default {” gives a value
                _hands_on(f, w, i, b)
                continue
            i, more = _marks(words, mate, i, b)
            marked = marked or more
        while i + 1 < b and words[i] in ("declare", "abstract", "async"):
            i += 1
        kind, at = _script_name(w, i, b)
        if at < 0:
            f.side = f.side or not first and words[a] not in ("const", "let", "var", "type", "interface", "export")
            p = f.top
            if first:
                p = Piece("default", "value", w.line(a), w.line(b - 1), True)
                f.pieces.append(p)
                if words[i + 1 : i + 2] == [";"]:  # export default name;
                    f.top.names.add(words[i])
            _uses(w, i, b, p)
            continue
        p = Piece(words[at], kind, w.line(a), w.line(b - 1), offered, marked)
        p.also = ("default",) if first else ()
        f.pieces.append(p)
        if (
            kind == "value" and not offered and any(words[k] in (")", "new", "await") for k in _level(w, at + 1, b))
        ):  # const server = start(): that runs when the file is loaded
            f.side = True
            f.top.names.add(p.name)
        p.marked = p.marked or kind == "value" and _on_a_list(w, at, b)
        if kind == "class":
            _uses(w, a, at, p)  # its marks name things too: @Module({ providers: [Users] })
            _members(f, w, p, at, b, False)
        else:
            _uses(w, a, b, p, at)
    f.alone = not modern and "require" not in words and "exports" not in words
    _brings(f, w)


def _on_a_list(w: shape.Words, i: int, b: int) -> bool:
    """const save = register({ … }): is it made by a call that also keeps it somewhere?"""
    words = w.words
    while i < b and words[i] != "=":
        i = w.mate[i] + 1 if words[i] in ("(", "[", "{") and i in w.mate else i + 1
    i += 1
    while i + 2 < b and words[i + 1] == ".":
        i += 2
    return i + 1 < b and words[i + 1] in ("(", "<") and bool(_LISTS.search(words[i]))


def _script_name(w: shape.Words, i: int, b: int) -> tuple[str, int]:
    """What kind of thing begins here, and where its name stands. Below zero: it has none."""
    words, mate, x, after = w.words, w.mate, w.words[i] if i < b else "", w.words[i + 1 : i + 2]
    if x in ("function", "class", "interface", "enum", "namespace", "type") or x == "const" and after == ["enum"]:
        at = i + 1 + (x == "const") + (after == ["*"])
        if (
            at < b
            and _WORD.fullmatch(words[at])
            and words[at] not in ("extends", "implements")
            and (x != "type" or words[at + 1 : at + 2] in (["="], ["<"]))
        ):
            return {"class": "class", "function": "function"}.get(x, "type"), at
    elif (
        x in ("const", "let", "var")
        and after
        and _WORD.fullmatch(after[0])
        and words[i + 2 : i + 3] not in (["of"], ["in"])
    ):
        if any(words[k] == "," for k in _level(w, i + 2, b)):
            return "", -1  # more than one in a row
        return "function" if _makes_function(words, mate, i + 2, b) else "value", i + 1
    return "", -1


def _makes_function(words: list[str], mate: dict[int, int], i: int, b: int) -> bool:
    while i < b and words[i] != "=":
        i = mate[i] + 1 if words[i] in ("(", "[", "{") and i in mate else i + 1
    i += 1
    i += words[i : i + 1] == ["async"]
    if words[i : i + 1] == ["function"]:
        return True
    if words[i : i + 1] == ["<"]:
        i = _angle(words, i, b) or i
    return (
        words[i : i + 1] == ["("]
        and i in mate
        and words[mate[i] + 1 : mate[i] + 2] in (["=>"], [":"])
        or words[i + 1 : i + 2] == ["=>"]
    )


def _where(w: shape.Words, i: int, b: int) -> str:
    return next((w.says[k] for k in range(b - 1, i, -1) if w.words[k] == '"'), "")


def _import(f: File, w: shape.Words, i: int, b: int) -> None:
    words, mate, where = w.words, w.mate, _where(w, i, b)
    if not where:
        return
    f.takes.append(where)
    i += 1
    i += words[i : i + 1] == ["type"] and words[i + 1 : i + 2] not in (["from"], [","])
    if i < b and _WORD.fullmatch(words[i]) and words[i] != "from":
        f.firsts[words[i]] = where
        i += 1
        i += words[i : i + 1] == [","]
    if words[i : i + 2] == ["*", "as"]:
        f.spaces[words[i + 2]] = where
    if words[i : i + 1] == ["{"] and i in mate:
        for there, here in _pairs(words, i + 1, mate[i]):
            if there == "default":
                f.firsts[here] = where
            else:
                f.picks.setdefault(here, []).append((there, where))
                if there != here:
                    f.swaps[here] = (there, where)


def _pairs(words: list[str], a: int, b: int):
    """The names between { }: (its name there, its name here)."""
    some: list[str] = []
    for x in [*words[a:b], ","]:
        if x != ",":
            some.append(x)
        elif some:
            some = some[1:] if some[0] == "type" and len(some) > 1 and some[1] != "as" else some
            yield some[0], some[-1]
            some = []


def _hands_on(f: File, w: shape.Words, i: int, b: int) -> None:
    where = _where(w, i, b)
    if where:
        f.takes.append(where)
    if w.words[i] == "*":
        if w.words[i + 1 : i + 2] == ["as"]:
            f.whole.append(where)
        f.gives.append((where, None))
    elif i in w.mate:
        f.gives.append((where, dict(_pairs(w.words, i + 1, w.mate[i]))))


_ONE_EACH = {
    "react",
    "preact",
    "next/dynamic",
    "@loadable/component",
    "vue",
    "vue-router",
    "solid-js",
}  # these take nothing but the default of a file that is loaded later


def _brings(f: File, w: shape.Words) -> None:
    """import("…"), require("…") and the like, and what is done with a whole that was brought in."""
    words, mate = w.words, w.mate
    for i, x in enumerate(words):
        if x not in ("import", "require", "importActual", "requireActual", "mock", "resolve", "URL"):
            continue
        k = i + 1
        if words[k : k + 1] == ["<"]:
            k = _angle(words, k, min(len(words), k + 60)) or k
        if words[k : k + 2] != ["(", '"'] or not (where := w.says.get(k + 1, "")):
            continue
        f.takes.append(where)
        f.later.append(where)
        j = i - 1 - (words[i - 1 : i] == ["await"])  # what stands before it
        if words[j : j + 1] == ["="] and j and _WORD.fullmatch(words[j - 1]):
            f.spaces[words[j - 1]] = where
        elif (
            words[j : j + 1] in ([","], ["("], ["["], [":"])
            and words[mate.get(k, k) + 1 : mate.get(k, k) + 2] in ([","], [")"], ["]"], ["}"])
            and words[j - 2 : j - 1] != ["."]
        ):
            f.whole.append(where)
        elif (
            words[j : j + 1] in (["=>"], ["return"])
            and words[mate.get(k, k) + 1 : mate.get(k, k) + 2] != ["."]
            and not _ONE_EACH & set(f.takes)
        ):  # lazy(() => import("./beds")): somebody else gets all of it
            f.whole.append(where)
    for i, x in enumerate(words):
        if (
            x in f.spaces
            and words[i - 1 : i] != ["."]
            and words[i + 1 : i + 2] not in (["."], ["from"], ["="])
            and words[i + 1 : i + 3] not in (["?", "."], ["!", "."])
        ):
            f.whole.append(f.spaces[x])


# ---- Dart ----

_DART_KINDS = {"class", "enum", "mixin", "extension", "typedef"}


def _dart(f: File, w: shape.Words) -> None:
    words, mate = w.words, w.mate
    for a, b in _statements(w, 0, len(words), True):
        i, marked = _marks(words, mate, a, b)
        if i >= b:
            continue
        if words[i] in ("import", "export", "part", "library"):
            says = [w.says[k] for k in range(i, b) if words[k] == '"']
            if words[i] == "part" and says:
                f.part_of.append(says[0])
            elif words[i] in ("import", "export") and says:
                f.takes += [
                    s for s in says if s.endswith(".dart") or s == says[0]
                ]  # with what it takes on another system
                for k in (k for k in range(i, b) if words[k] == "show"):
                    while k + 1 < b and _WORD.fullmatch(words[k + 1]) and words[k + 1] != "hide":
                        f.picks.setdefault(words[k + 1], []).extend((words[k + 1], s) for s in f.takes[-len(says) :])
                        k += 2
                        if words[k : k + 1] != [","]:
                            break
                f.gives += [(s, None) for s in f.takes[-len(says) :]] if words[i] == "export" else []
                if "as" in words[i:b]:
                    f.spaces[words[words.index("as", i) + 1]] = says[0]
            continue
        k = i
        while (
            k + 1 < b
            and words[k] in ("abstract", "sealed", "base", "final", "interface", "external")
            and words[k + 1] in _DART_KINDS | {"base", "sealed", "interface", "final", "abstract"}
        ):
            k += 1
        if words[k] in _DART_KINDS and k + 1 < b and _WORD.fullmatch(words[k + 1]):
            at = (
                k
                + 1
                + (
                    words[k] == "mixin"
                    and words[k + 1] == "class"
                    or words[k] == "extension"
                    and words[k + 1] == "type"
                    and words[k + 2 : k + 3] != ["on"]
                )
            )
            at += words[at] == "const"
            kind = (
                "extension"
                if words[k] == "extension" and at == k + 1
                else "type"
                if words[k] in ("typedef", "enum")
                else "class"
            )
            if kind == "extension" and words[at] == "on":  # it has no name
                _uses(w, a, b, f.top)
                f.side = True
                continue
            p = Piece(words[at], kind, w.line(a), w.line(b - 1), not words[at].startswith("_"), marked)
            p.helps |= "visibleForTesting" in words[a:i]
            f.pieces.append(p)
            _uses(w, a, i, p)
            if words[k] == "typedef":
                _uses(w, a, b, p, at)
            else:
                _members(f, w, p, at, b, True)
            continue
        name, at, kind = _dart_name(words, mate, i, b)
        if not name:
            _uses(w, a, b, f.top)
            continue
        f.main = f.main or name == "main" and kind == "function"
        p = Piece(name, kind or "value", w.line(a), w.line(b - 1), not name.startswith("_"), marked)
        p.helps |= "visibleForTesting" in words[a:i]
        _uses(w, a, b, p, at)
        f.pieces.append(p)


def _dart_name(words: list[str], mate: dict[int, int], i: int, b: int) -> tuple[str, int, str]:
    """The name of a function or a variable, where it stands, and what it is: a function, a maker of its class, or nothing of that."""
    k = i
    while k < b:
        x, after = words[k], words[k + 1 : k + 2]
        if x == "<" and (past := _angle(words, k, b)):
            k = past
            continue
        if x == "operator":
            return "operator", k, "function"
        if (
            x in ("get", "set")
            and after
            and _WORD.fullmatch(after[0])
            and words[k + 2 : k + 3] in (["=>"], ["{"], ["("], ["async"], ["sync"], [";"])
        ):
            return after[0], k + 1, "function"
        if x == "(":
            j = k - 1
            if words[j] == ">":  # f<T>(…)
                deep = 1
                while deep and j > i:
                    j -= 1
                    deep += (words[j] == ">") - (words[j] == "<")
                j -= 1
            if j < i or words[j] == "Function" or not _WORD.fullmatch(words[j]):  # a type with ( ) in it
                if k not in mate:
                    break
                k = mate[k] + 1
                continue
            if words[j - 1 : j] == ["."] or words[i] in ("factory", "const"):
                return words[j], j, "maker"
            return words[j], j, "function"
        if x in ("=", ";", ",", "{", "=>"):
            return (words[k - 1], k - 1, "") if k > i and _WORD.fullmatch(words[k - 1]) else ("", i, "")
        k += 1
    return "", i, ""


# ---- Python ----


_PLAIN = set(
    "object ABC Protocol Generic Enum IntEnum StrEnum Flag IntFlag str int float bytes dict list set tuple TypedDict NamedTuple BaseModel SimpleNamespace".split()
)  # nobody goes and looks for all classes that are made from one of these
_FAILS = re.compile(r"(?:Error|Exception|Warning)$")
_TABLES = {"Model", "Base", "DeclarativeBase", "SQLModel", "Document", "EmbeddedDocument"}
_LOOKS_IN = {"getattr", "vars", "dir", "getmembers"}
_LEAVES = set(
    "print reload isinstance issubclass type id repr str bool len callable patch object getLogger get_logger importorskip import_module get startswith endswith".split()
)


def _python(f: File, top: ast.Module) -> None:
    f.exact = True

    def asks(y: ast.Call, into: Piece) -> None:
        """Does it ask a file, perhaps this one, for things whose names nobody can see here?"""
        name, first = getattr(y.func, "attr", getattr(y.func, "id", "")), y.args[0] if y.args else None
        if (
            name == "Fire"
        ):  # fire.Fire() makes a command of all that is here, and fire.Fire(Bed) of all that a class has
            f.any.append("")
        if (
            not y.args
            and (name in ("Fire", "globals") or name in ("vars", "locals") and into is f.top)
            or name in ("import_module", "__import__")
            and getattr(first, "id", "") == "__name__"
        ):
            f.any.append("@")
        if not y.args or getattr(first, "id", "") in ("self", "cls"):
            return
        if name in ("getmembers", "vars", "dir"):
            f.any.append("*")
        elif name == "getattr" and len(y.args) > 1:
            what = y.args[1]
            while isinstance(what, ast.BinOp):
                what = what.left
            if isinstance(what, ast.JoinedStr) and what.values:
                what = what.values[0]
            if not (isinstance(what, ast.Constant) and len(str(what.value)) > 1):  # how it begins is known: see asks
                f.any.append("*")

    bare: set[tuple[str, str]] = set()
    modules: set[str] = set()  # names that got a file: beds = import_module("garden.beds")
    to: dict[int, str] = {}  # what is handed to a call, and what is called

    def uses(x: ast.AST, into: Piece) -> None:
        todo, held, page, mine, some = [x], set(), set(), set(), set()
        while todo:
            y = todo.pop()
            if isinstance(y, ast.Expr) and isinstance(y.value, ast.Constant):
                page.add(id(y.value))  # what it says about itself
            if isinstance(y, ast.Name):
                into.names.add(y.id)
                if isinstance(y.ctx, ast.Load):
                    if id(y) not in held:
                        some.add((y.id, to.get(id(y), "")))
                elif into is not f.top:
                    mine.add(y.id)
            elif isinstance(y, ast.arg):
                mine.add(y.arg)
            elif isinstance(y, ast.Attribute):
                into.parts.add(y.attr)
                if y.attr != "__dict__":
                    held.add(id(y.value))
                base, chain = y.value, y.attr
                if y.attr == "__dict__" and getattr(base, "id", "") not in ("self", "cls"):
                    f.any.append("*")
                while isinstance(base, ast.Attribute):
                    base, chain = base.value, f"{base.attr}.{chain}"
                into.chains.add(whole := f"{base.id if isinstance(base, ast.Name) else ''}.{chain}")
                if id(y) not in held:
                    some.add((whole.removesuffix(".__dict__"), to.get(id(y), "vars" if y.attr == "__dict__" else "")))
            elif (
                isinstance(y, ast.Constant)
                and isinstance(y.value, str)
                and len(y.value) < 300
                and _ALONE.fullmatch(one := y.value.rpartition("=")[2].strip())
            ):  # “garden = garden.run:main” offers a command
                into.says.add(one)
                if one == y.value and ":" not in one and to.get(id(y), "print").rpartition(".")[2] not in _LEAVES:
                    f.named.append(one)
            elif isinstance(y, ast.Constant) and isinstance(y.value, str) and id(y) not in page:
                into.tells.update(_NAME.findall(y.value))
                if _TYPE.fullmatch(y.value):
                    try:
                        todo.append(ast.parse(y.value, mode="eval").body)
                    except (SyntaxError, ValueError, RecursionError):
                        pass
            elif isinstance(y, (ast.Import, ast.ImportFrom)):
                brings(y)
            elif isinstance(y, ast.Assign):
                holds(y)
            elif isinstance(y, ast.Call):
                many = len(f.any)
                asks(y, into)
                name = ast.unparse(y.func)
                if name in ("getattr", "hasattr", "setattr") and len(f.any) == many:
                    name = "print"  # the name that it asks for is written there
                for z in (*y.args, *(k.value for k in y.keywords)):
                    to[id(z)] = name[:200]
            elif isinstance(y, ast.Subscript) and getattr(y.slice, "id", "") == "__name__":  # sys.modules[__name__]
                f.any.append("@")
            todo += ast.iter_child_nodes(y)
        bare.update(x for x in some if x[0].split(".")[0] not in mine or x[0] in modules)

    def stands(name: str, where: str) -> None:
        """This name stands for that file. With if and else, or try and except, it can stand for more than one."""
        if f.spaces.setdefault(name, where) != where:
            f.others.setdefault(name, []).append(where)

    def holds(y: ast.Assign) -> None:
        """beds = pytest.importorskip("garden.beds"): that name stands for the file."""
        call = y.value
        if (
            isinstance(call, ast.Call)
            and getattr(call.func, "attr", getattr(call.func, "id", "")) in ("importorskip", "import_module")
            and call.args
            and isinstance(call.args[0], ast.Constant)
            and _ALONE.fullmatch(where := str(call.args[0].value))
        ):
            f.takes.append(where)
            for t in y.targets:
                if isinstance(t, ast.Name):
                    stands(t.id, where)
                    modules.add(t.id)

    def brings(y: ast.Import | ast.ImportFrom) -> None:
        if isinstance(y, ast.Import):
            f.takes += [a.name for a in y.names]
            for a in y.names:  # import garden.beds gives the name “garden”, and import garden.beds as b the file itself
                stands(a.asname or a.name, a.name)
            return
        base = "." * y.level + (y.module or "")
        f.takes.append(base)
        for a in y.names:
            f.takes.append(f"{base}{'' if base.endswith('.') else '.'}{a.name}")
            f.picks.setdefault(a.asname or a.name, []).append((a.name, base))
            if a.asname and a.asname != a.name:
                f.swaps[a.asname] = (a.name, base)
            f.gives.append((base, None if a.name == "*" else {a.name: a.asname or a.name}))

    own = {x.name for x in top.body if isinstance(x, ast.ClassDef)}
    made = {x.name for x in top.body if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef))}

    def origin(y: ast.AST) -> str:
        """Where the first name in it was brought in from. Nothing: it is from here, or from Python itself."""
        while isinstance(y, ast.Attribute):
            y = y.value
        root = getattr(y, "id", "")
        return f.spaces.get(root) or next((w for _, w in f.picks.get(root, ())), "")

    def found(y: ast.AST) -> int:
        """Can somebody find a class by this that it is made from? Nobody goes and looks for all that is made from a class of Python itself, or for all errors, unless it says so."""
        y = y.value if isinstance(y, ast.Subscript) else y
        name = getattr(y, "attr", getattr(y, "id", ""))
        if where := origin(y).split(".")[0]:
            if where in sys.stdlib_module_names or name in _PLAIN and where in ("pydantic", "typing_extensions"):
                return 0
        elif name not in own and hasattr(builtins, name):
            return 0
        return 1 if _FAILS.search(name) else 2

    def does(x: ast.AST) -> int:
        """Can what makes this value do more than give it? 2: something with a name is handed to it."""
        todo, out = [x], 0
        while todo:
            y = todo.pop()
            if isinstance(y, ast.Lambda):
                continue
            todo += ast.iter_child_nodes(y)
            if isinstance(y, ast.Await):
                out = max(out, 1)
            if not isinstance(y, ast.Call):
                continue
            name = getattr(y.func, "attr", getattr(y.func, "id", ""))
            if (
                name in _GIVES_ALSO
                or isinstance(y.func, ast.Name)
                and name in _ONLY_MAKES
                or origin(y.func).split(".")[0] in _GIVES
                or ast.unparse(y.func) == "os.environ.get"
            ):
                continue
            some = [*y.args, *(k.value for k in y.keywords)]
            own_work = isinstance(y.func, ast.Name) and y.func.id in made
            handed = any(isinstance(z, ast.Name) and not z.id.isupper() for z in some)
            out = max(out, 2 if own_work or handed else 1)
        return out

    def marks(x) -> bool:
        """Is there a mark by which a program can find it, such as @app.route?"""
        for d in x.decorator_list:
            d = d.func if isinstance(d, ast.Call) else d
            if getattr(d, "attr", getattr(d, "id", "")) not in _QUIET_MARKS:
                return True
        return False

    def lines(x) -> tuple[int, int]:
        return min([x.lineno, *(d.lineno for d in x.decorator_list)]), x.end_lineno

    functions, made_of = (ast.FunctionDef, ast.AsyncFunctionDef), []
    for x in top.body:
        if isinstance(x, functions):
            p = Piece(
                x.name, "function", *lines(x), not x.name.startswith("_"), marks(x) or bool(_AS_AGREED.search(x.name))
            )
            f.pieces.append(p)
            uses(x, p)
        elif isinstance(x, ast.ClassDef):
            p, here = Piece(x.name, "class", *lines(x), not x.name.startswith("_"), marks(x)), len(f.pieces)
            f.pieces.append(p)
            for y in [*x.bases, *x.keywords, *x.decorator_list]:
                uses(y, p)
            made_of.append((p, x))
            if any(getattr(y, "attr", getattr(y, "id", "")).endswith("TestCase") for y in x.bases):
                p.marked = True  # unittest finds these by itself
            if len(x.bases) > 1:
                f.mixed += [getattr(y, "attr", getattr(y, "id", "")) for y in x.bases]
            for y in x.body:
                into = p
                if getattr(y, "name", "") == "__init_subclass__":
                    p.parts.add("__subclasses__")  # it hears of each class that is made from it
                if isinstance(y, functions) and not (
                    x.bases
                    or x.keywords
                    or p.marked
                    or marks(y)
                    or y.name.startswith("__")
                    or _AS_AGREED.search(y.name)
                ):
                    into = Piece(y.name, "method", *lines(y), of=here)
                    f.pieces.append(into)
                uses(y, into)
        elif (
            isinstance(x, (ast.Assign, ast.AnnAssign))
            and isinstance(t := x.target if isinstance(x, ast.AnnAssign) else x.targets[0], ast.Name)
            and len(getattr(x, "targets", "1")) == 1
            and not t.id.startswith("__")
        ):
            p = Piece(t.id, "value", x.lineno, x.end_lineno, not t.id.startswith("_"))
            f.pieces.append(p)
            if isinstance(x.value, ast.Call):
                p.marked = bool(_LISTS.search(getattr(x.value.func, "attr", getattr(x.value.func, "id", ""))))
            p.does = does(x.value) if x.value else 0
            if p.does and t.id.startswith("_"):
                f.top.names.add(t.id)
            for y in (y for y in ast.walk(x) if isinstance(y, ast.Call)):  # that runs when the file is loaded
                uses(y.func, f.top)
            for y in filter(None, (x.value, getattr(x, "annotation", None))):
                uses(y, p)
            if isinstance(x, ast.Assign):
                holds(x)
        elif isinstance(x, (ast.Import, ast.ImportFrom)):
            brings(x)
        else:
            if isinstance(x, ast.Assign) and any(getattr(t, "id", "") == "__all__" for t in x.targets):
                f.top.names |= {
                    y.value for y in ast.walk(x) if isinstance(y, ast.Constant) and isinstance(y.value, str)
                }
            elif isinstance(x, ast.If) and "__name__" in ast.unparse(x.test):
                f.main = True
            elif not (isinstance(x, ast.Expr) and isinstance(x.value, ast.Constant)):
                f.side = True
            uses(x, f.top)
    for p, x in made_of:
        p.found = 2 if x.keywords else max((found(y) for y in x.bases), default=0)
    f.bare = sorted(x for x in bare if x[0] in f.spaces or x[0] in f.picks)
    tables = {
        x.name
        for x in top.body
        if isinstance(x, ast.ClassDef) and any(getattr(y, "attr", getattr(y, "id", "")) in _TABLES for y in x.bases)
    }
    for p, x in made_of:  # a row of the database can be read through another table, and no code says its name
        if p.name in tables or any(getattr(y, "id", "") in tables for y in x.bases):
            tables.add(p.name)
            p.marked = True


# ---- all files of one repository ----

_BUILT = re.compile(r"(^|/)(lib|dist|build|out)/")
_ENDINGS = (
    ".ts",
    ".tsx",
    ".mts",
    ".cts",
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    "/index.ts",
    "/index.tsx",
    "/index.js",
    "/index.jsx",
    "/index.mjs",
)


def _patterns(text: str) -> list[str]:
    """The files that a package.json opens to everybody with one *: "./*": "./dist/*.js"."""
    try:
        todo, out = [json.loads(text).get("exports")], []
    except (ValueError, RecursionError, AttributeError):
        return []
    while todo:
        x = todo.pop()
        if isinstance(x, (dict, list)):
            todo += x.values() if isinstance(x, dict) else x
        elif isinstance(x, str) and x.startswith("./") and x.count("*") == 1:
            out.append(x)
    return out


def _python_inside(text: str) -> set[str]:
    """What it asks of Python that it starts itself: python -c "from garden import mow"."""
    if "import" not in text or "python" not in text.lower():
        return set()
    out = {n for m in _INSIDE.finditer(text) for n in _WORD.findall(m[1])}
    for name in {m[1] for m in _INSIDE_WHOLE.finditer(text)}:
        out.update(re.findall(rf"(?<![\w.]){name}\.(\w+)", text))
    if "runpy" in text:
        out.update(re.findall(r"\[['\"](\w{3,80})['\"]\]\(", text))
    return out


class Repo:
    """What is known of one repository while its files come by."""

    def __init__(self):
        self.files: list[File] = []
        self.tells: dict[str, list[str]] = {}  # for each file: the other files that it names
        self.said: set[str] = set()  # words in pages
        self.named: dict[str, set[tuple[str, str]]] = defaultdict(
            set
        )  # names of files, in settings, pages, and texts in code
        self.roots: dict[str, list[tuple[str, str]]] = {}  # folder with a tsconfig: what a short name stands for
        self.packs: dict[str, str] = {}  # name of a package: its folder
        self.begins: set[str] = set()  # files that a package says it begins with
        self.needs: set[str] = set()  # packages that it takes from elsewhere
        self.commands: set[str] = set()  # functions of Python that a project offers as a command
        self.library: set[str] = set()  # folders of Dart packages that others can bring in
        self.shared: set[str] = set()  # folders of packages that are made for others to install
        self.asked: set[str] = (
            set()
        )  # files that a package or a cloud gives to somebody else: "main" of package.json, the worker of wrangler.toml
        self.modules: set[str] = set()  # Python: garden.settings.dev, as a setting says it
        self.texts: set[str] = set()  # the same, when it is not only started: garden.run:app, python -m garden.run
        self.spoken: set[str] = set()  # what a setting says that can be a name in code
        self.tests: set[str] = set()  # Python: how the names of files with tests look here
        self.told: set[tuple[str, str]] = set()  # (a file without its ending, a name in it), as a setting says it
        self.apps: dict[str, bool] = {}  # each folder with a package.json: is it private, and offers nothing by name?
        self.open: list[
            tuple[str, str]
        ] = []  # "./*": "./dist/*.js" in a package.json: everybody can ask for all of these files
        self.packed: set[str] = set()  # Python: single files that a package is made of, without the ending
        self.strange = False  # a setting that is not package.json can say what is asked of a file
        self.by: dict[str, set[str]] = defaultdict(set)  # the name of a file → what names it

    def add(
        self,
        path: str,
        text: str,
        ext: str,
        made: bool = False,
        words: shape.Words | None = None,
        top: ast.Module | None = None,
    ) -> list[str]:
        """A file with code. Gives back the other files that it names."""
        f = read(path, text, ext, made, words, top)
        return self.put(
            f,
            sorted(
                {
                    y
                    for m in re.finditer(r"['\"`]([^'\"`\n]{2,200})['\"`]", text)
                    for y in _CODE_FILE.findall(m[1])
                    if not _imported(text, m.start())
                }
            )
            if not made and f.role != "test"
            else [],
        )

    def big(self, path: str, text: str, ext: str) -> None:
        """A file that is too long to be read word for word. What it names is in use."""
        f = File(path, ext, True)
        f.top.names, f.top.parts = (set(_WORD.findall(text)) for _ in range(2))
        f.takes = (
            [m[1] for m in re.finditer(r"(?:\bfrom|\bimport|\brequire\()\s{0,9}['\"]([^'\"\n]{1,300})['\"]", text)]
            if ext != ".py"
            else [m[1] for m in re.finditer(r"^\s{0,40}(?:from|import)\s+([\w.]+)", text, re.M)]
        )
        self.files.append(f)

    def put(self, f: File, names: list[str]) -> list[str]:
        """The same for a file that was read before."""
        self.files.append(f)
        self.tells[f.path] = names
        self._name(f.path, set(names))
        return names

    def _notes(self, path: str, text: str) -> None:
        """A notebook. What it asks of the code is in use, and what it makes is its own."""
        try:
            cells = json.loads(text)["cells"]
            code = ["".join(c["source"]) for c in cells if c["cell_type"] == "code"]
        except (ValueError, KeyError, TypeError, RecursionError):
            return
        f = File(path, ".py", True)
        f.main = True
        for one in code:  # one that Python cannot read does not spoil the rest
            one = re.sub(r"^[ \t]*[%!?].*$", "", one, flags=re.M)
            g = read(path, one, ".py")
            for p in (g.top, *g.pieces):
                for k in ("names", "parts", "says", "chains", "tells"):
                    setattr(f.top, k, getattr(f.top, k) | getattr(p, k))
            f.exact = True
            f.takes += g.takes
            f.gives += g.gives
            f.any += g.any
            f.bare += g.bare
            f.named += g.named
            f.spaces |= g.spaces
            f.swaps |= g.swaps
            for name, some in g.picks.items():
                f.picks.setdefault(name, []).extend(some)
        self.files.append(f)

    def _name(self, path: str, some: set[str]) -> None:
        """This file names these other files."""
        if len(some) > work.MANY:  # a list of all files, and no use of one
            return
        for x in some:
            *above, name = x.replace("\\", "/").split("/")
            self.named[name].add((posixpath.dirname(path), "/".join(y for y in above if y not in (".", "..", ""))))
            self.by[name.rsplit(".", 1)[0]].add(posixpath.basename(path))

    def _is_named(self, path: str) -> bool:
        """Does a setting or a text name this file? One with a common name needs its folder too."""
        folder, name = posixpath.split(path)
        stem = name.rsplit(".", 1)[0]
        for one in (name, f"{stem}.js", f"{stem}.mjs", f"{stem}.cjs"):
            for by, above in self.named.get(one, ()):
                if (
                    above
                    and (f"/{folder}".endswith(f"/{above}") or _BUILT.search(f"{above}/"))
                    or not above
                    and (by == folder or stem.lower() not in work.EVERYWHERE and len(self.by_name[name]) == 1)
                ):
                    return True
        return False

    def other(self, path: str, text: str, ext: str) -> None:
        """A setting, a page, or anything else that is no document."""
        folder, name = posixpath.split(path)
        if ext == ".ipynb":
            self._notes(path, text)
            return
        if ext in PAGES:
            self.said.update(
                {
                    *_WORD.findall(
                        text
                        if ext not in (".html", ".htm", ".vue")
                        else " ".join(m[0] for m in _CODE_ON_PAGE.finditer(text))
                    )
                }
                - _SPOKEN
            )
            some, later = (
                re.findall(r"^[ \t]*import\b[^;'\"<>]{0,2000}['\"][^'\"\n]+['\"]", text, re.M),
                _LATER_ON_PAGE.findall(text),
            )
            if some or later:  # what the code in it brings in, perhaps under another name
                f = read(path + ".ts", ";\n".join(some) + ";", ".ts", True)
                f.top.names |= {*f.firsts, *f.swaps}
                f.whole += [*f.spaces.values(), *later]
                f.takes += later
                self.files.append(f)
        self._name(path, set(_CODE_FILE.findall(text)))
        if ext not in PAGES and name not in ("package.json", "package-lock.json"):
            self.told.update(_TOLD.findall(text))
        self.strange = self.strange or bool(_SAYS_ELSE.search(name))
        if _CLOUD.search(name):
            self.asked.update(posixpath.normpath(posixpath.join(folder, x)) for x in _CODE_FILE.findall(text))
        if ext not in PAGES:
            self.commands |= _python_inside(text)
            self.spoken.update(_VALUE.findall(text))
            self.spoken.update(_NAME.findall(text))
        if ext not in PAGES and ext != ".json":
            self.modules.update(_MODULE.findall(text))
            self.texts.update(
                m[0]
                for m in _MODULE.finditer(text)
                if text[m.end() : m.end() + 1] != ":" and not _RUNS.search(text, max(0, m.start() - 6), m.start())
            )
            self.packed.update(
                n for m in re.finditer(r"\bpy[-_]modules\s*=\s*\[?([^\]\n]{0,500})", text) for n in _WORD.findall(m[1])
            )
            for m in _TEST_FILES.finditer(text):
                self.tests.update(
                    x for x in re.findall(r"[\w*?.\[\]-]+\.py\b|[\w-]*\*[\w*-]*", m[1]) if len(x.strip("*?.")) > 3
                )
        if name.startswith("tsconfig") and ext == ".json" or name == "jsconfig.json":
            base = re.search(r'"baseUrl"\s*:\s*"([^"]*)"', text)
            at = posixpath.normpath(posixpath.join(folder, base[1])) if base else folder
            some = (
                [
                    (m[1], posixpath.normpath(posixpath.join(at, x)))
                    for m in re.finditer(r'"([^"\n]+)"\s*:\s*\[([^\]]*)\]', text[text.find('"paths"') :])
                    for x in re.findall(r'"([^"\n]+)"', m[2])
                ]
                if '"paths"' in text
                else []
            )
            self.roots.setdefault(folder, []).extend(
                some + ([("*", posixpath.normpath(posixpath.join(at, "*")))] if base else [])
            )
        elif name == "package.json":
            if m := re.search(r'"name"\s*:\s*"([^"]+)"', text):
                self.packs[m[1]] = folder
            if re.search(r'"(?:main|module|exports)"\s*:', text) and not re.search(r'"private"\s*:\s*true', text):
                self.shared.add(folder)
            self.apps[folder] = bool(re.search(r'"private"\s*:\s*true', text)) and not re.search(
                r'"(?:main|module|browser|exports|types|typings|bin|files|source|publishConfig)"\s*:', text
            )
            for x in _patterns(text) if '"exports"' in text and not re.search(r'"private"\s*:\s*true', text) else ():
                start, _, end = self._plain(posixpath.normpath(posixpath.join(folder, x))).partition("*")
                self.open.append((start, end))
            says = re.sub(r'"scripts"\s*:\s*\{[^{}]*\}', "", text)
            self.asked.update(
                posixpath.normpath(posixpath.join(folder, x)) for x in re.findall(r'"([^"\s]*\.[cm]?[jt]sx?)"', says)
            )
            self.begins.update(
                posixpath.normpath(posixpath.join(folder, x)) for x in re.findall(r'"([^"\n]*\.[cm]?[jt]sx?)"', text)
            )
            self.needs.update(re.findall(r'"([@\w./-]+)"\s*:\s*"', text))
        elif name == "build.yaml":  # Dart: which functions make code
            self.commands.update(
                n for m in re.finditer(r"builder_factories:\s*\[([^\]]*)\]", text) for n in _WORD.findall(m[1])
            )
        elif name == "pubspec.yaml":
            if m := re.search(r"^name:\s*(\w+)", text, re.M):
                self.packs["package:" + m[1]] = posixpath.join(folder, "lib")
            if not re.search(r"^publish_to:\s*['\"]?none", text, re.M):
                self.library.add(posixpath.join(folder, "lib"))
        elif name in ("pyproject.toml", "setup.cfg"):
            if _is_public(name, text):
                self.shared.add(folder)
            for m in re.finditer(r"=\s*['\"]?([\w.]+):(\w+)", text):
                self.commands.add(m[2])
                self._name(path, {m[1].replace(".", "/", m[1].count(".")) + ".py"})

    # ---- which file is meant ----

    def _place(self, f: File, where: str) -> list[int]:
        """The files of this repository that this can mean."""
        if f.ext == ".py":
            return self._module(f, where)
        where, here = where.split("?")[0], posixpath.dirname(f.path)
        if where.startswith("package:"):
            pack, _, rest = where.partition("/")
            return self._at(posixpath.join(self.packs[pack], rest)) if pack in self.packs else []
        if where.startswith(".") or f.ext == ".dart":
            return self._at(posixpath.normpath(posixpath.join(here, where)))
        folder = here
        while True:  # the settings nearest to the file count first
            for short, long in self.roots.get(folder, ()):
                a, star, z = short.partition("*")
                if star and where.startswith(a) and where.endswith(z) and len(where) >= len(a) + len(z):
                    if got := self._at(long.replace("*", where[len(a) : len(where) - len(z)], 1)):
                        return got
                elif where == short and (got := self._at(long)):
                    return got
            if not folder:
                break
            folder = posixpath.dirname(folder)
        for name, at in self.packs.items():
            if where == name or where.startswith(name + "/"):
                rest = where[len(name) + 1 :]
                for x in (rest, f"src/{rest}") if rest else ("src/index", "index", "src/main", "lib/index"):
                    if got := self._at(posixpath.normpath(posixpath.join(at, x))):
                        return got
        if where.startswith(("@/", "~/", "#", "src/")) and (
            got := self._at(posixpath.join("src", re.sub(r"^(@/|~/|#/?|src/)", "", where)))
        ):
            return got
        # A short name that only a build knows, such as $lib/beds. Then every file with such an end may be meant.
        first, _, rest = where.partition("/")
        if not rest or first.startswith("node:") or first in self.needs or "/".join(where.split("/")[:2]) in self.needs:
            return []
        name = re.sub(r"\.[cm]?[jt]sx?$", "", rest)
        return sorted(
            {
                i
                for e in _ENDINGS
                for i in self.by_name.get(posixpath.basename(name + e), ())
                if f"/{self.files[i].path}".endswith(f"/{name}{e}")
            }
        )

    def _at(self, path: str) -> list[int]:
        if path in self.at:
            return [self.at[path]]
        base = re.sub(r"\.[cm]?jsx?$", "", path)
        # What a build makes in lib or dist comes from src.
        for b in dict.fromkeys((base, path, *(_BUILT.sub(rf"\1{to}", base, count=1) for to in ("src/", "")))):
            got = [self.at[b + e] for e in _ENDINGS if b + e in self.at][:1] + [
                self.at[b + x] for x in self.variants.get(b, ())
            ]
            if got:
                return got
        return []

    def _module(self, f: File, where: str) -> list[int]:
        dots, parts = len(where) - len(where.lstrip(".")), [x for x in where.split(".") if x]
        if dots:
            here = f.path.split("/")[:-1]
            base = "/".join([*here[: len(here) - dots + 1], *parts])
            return [self.at[x] for x in (base + ".py", f"{base}/__init__.py") if x in self.at]
        end = "/".join(parts)
        return (
            [
                i
                for last, tail in ((parts[-1] + ".py", ".py"), ("__init__.py", "/__init__.py"))
                for i in self.by_name.get(last, ())
                if f"/{self.files[i].path}".endswith(f"/{end}{tail}")
            ]
            if parts
            else []
        )

    def means(self, f: File, where: str) -> list[int]:
        """The same as _place, for a file that may have another text now."""
        key = f.ext == ".py", posixpath.dirname(f.path), where
        if key not in self.meant:
            self.meant[key] = self._place(f, where)
        return self.meant[key]

    def find(self, j: int, name: str, seen: set | None = None) -> set[tuple[int, int]]:
        """What somebody gets who asks this file for a name: its own thing, or what it hands on."""
        seen = set() if seen is None else seen
        if (j, name) in seen:
            return set()
        seen.add((j, name))
        f = self.files[j]
        out = {(j, k) for k, p in enumerate(f.pieces) if p.of < 0 and name in (p.name, *p.also)}
        if out:
            return out
        for where, names in f.gives:
            for was in (
                [name]
                if names is None and name != "default"
                else [was for was, now in (names or {}).items() if now == name]
            ):
                if where:
                    out |= {x for t in self.means(f, where) for x in self.find(t, was, seen)}
                    continue
                out |= {
                    x for x in ((j, k) for k, p in enumerate(f.pieces) if p.of < 0 and p.name == was)
                }  # export { a as b }
                out |= {
                    x
                    for there, w in [*f.picks.get(was, ()), *([("default", f.firsts[was])] if was in f.firsts else [])]
                    for t in self.means(f, w)
                    for x in self.find(t, there, seen)
                }
        return out

    def holders(self) -> dict[tuple[int, int], set[int]]:
        """For each thing, and for each file as (file, -1): the files that bring it in or hand it on, without the tests."""
        if not self.held:
            for i, f in enumerate(self.files):
                if f.role == "test":
                    continue
                some = {(j, -1) for where in {*f.takes, *f.later, *f.whole} for j in self.means(f, where)}
                asks = [
                    *(x for y in f.picks.values() for x in y),
                    *(("default", w) for w in f.firsts.values()),
                    *((was, w) for w, names in f.gives if w and f.ext != ".py" for was in names or ()),
                ]
                for there, where in asks:
                    some |= {x for j in self.means(f, where) for x in self.find(j, there)}
                for x in some:
                    if x[0] != i:
                        self.held[x].add(i)
        return self.held

    def loads(self, i: int) -> set[int]:
        """The files that this one loads itself."""
        if i not in self.loaded:
            self.loaded[i] = {j for where in self.files[i].takes for j in self.means(self.files[i], where)} - {i}
        return self.loaded[i]

    def acts(self, i: int) -> bool:
        """Does this file do something when it is loaded, and not only make things?"""
        f = self.files[i]
        return f.ext != ".dart" and (f.side or any(p.marked and p.kind == "value" for p in f.pieces))

    def above(self, i: int) -> list[int]:
        """The files that a program can begin with and that load this one, itself too when nothing loads it."""
        if not self.over:
            for j, f in enumerate(self.files):
                for k in self.loads(j) if f.role != "test" else ():
                    self.over[k].add(j)
        seen, todo = {i}, [i]
        while todo:
            for j in self.over.get(todo.pop(), set()) - seen:
                seen.add(j)
                todo.append(j)
        return sorted(j for j in seen if not self.over.get(j) or self._begins(self.files[j])) or sorted(seen)

    def _picked(self, i: int, name: str) -> list[tuple[int, int]]:
        """What a name means that this file brings in by that name. Another file can have the same name for something else. Nothing when that is not certain."""
        if (i, name) not in self.picked:
            out: list[tuple[int, int]] = []
            for there, where in self.files[i].picks.get(name, ()):
                to = self.place(i, where)
                own = sorted({x for j in to for x in self.find(j, there)})
                if not own:  # handed on, perhaps under another name on the way
                    names, sees = [there], {k for j in to for k in self.sees[j]}
                    for n in names:
                        names += self.renamed.get(n, set()) - set(names)
                    own = [x for n in names for x in self.top_of.get(n, ()) if x[0] in sees]
                if not own:
                    out = []
                    break
                out += own
            self.picked[i, name] = out
        return self.picked[i, name]

    def users(self) -> dict[tuple[str, int], list[str]]:
        """For each thing, by its file and its place in it: the other files that name it, those that are no test first."""
        self.know()
        out: dict[tuple[str, int], list[str]] = defaultdict(list)
        for i, f in sorted(enumerate(self.files), key=lambda x: (x[1].role == "test", x[1].path)):
            names = set().union(*(p.names for p in (f.top, *f.pieces)))
            parts = set().union(*(p.parts for p in (f.top, *f.pieces)))
            first = {
                x
                for n, where in f.firsts.items()
                if n in names
                for j in self.place(i, where)
                for x in self.top_of.get("default", ())
                if x[0] in self.sees[j]
            }
            for x in (
                first
                | {
                    x
                    for n in names | (parts if f.spaces or f.ext == ".py" else set())
                    for x in self.top_of.get(f.swaps.get(n, (n,))[0], ())
                    if x[0] in self.sees[i]
                }
                | {x for n in parts for some in [self.method.get(n, ())] if len(some) == 1 for x in some}
            ):  # a method is known by its name alone, so only when no other one has it
                if x[0] != i:
                    out[self.files[x[0]].path, x[1]].append(f.path)
        return out

    # ---- the answer ----

    def look(self, others: list[Repo] = []) -> list[dict]:  # noqa: B006
        """What nobody uses. A name that the code of another repository has too, in the same language, is left out: it may come from here."""
        self.know()
        files = self.files
        taken = {
            j
            for i, f in enumerate(files)
            if f.role != "test"
            for where in f.takes
            for j in self.place(i, where)
            if j != i
        }
        self.taken = taken
        self.outside = {  # the packages that code outside of them brings in. Any other one may be there for a framework
            j
            for i, f in enumerate(files)
            if f.ext == ".py"
            and f.role != "test"
            and not {"example", "examples", "samples", "demo", "docs"} & set(f.path.lower().split("/")[:-1])
            for where in f.takes
            for j in self.place(i, where)
            if files[j].path.endswith("/__init__.py") and not f.path.startswith(files[j].path[: -len("__init__.py")])
        }
        first = self._walk(
            [
                i
                for i, f in enumerate(files)
                if f.role != "test"
                and (self._begins(f) or i not in taken and self._found(f) or f.ext == ".py" and self._loaded(f))
            ],
            set(),
        )
        alone, outside = first, self.shared and self._for_others()
        if outside:
            sees, _ = outside
            while some := {
                (i, k)
                for i, f in enumerate(files)
                if f.role != "test"
                for k, p in enumerate(f.pieces)
                if (i, k) not in first and (p.of < 0 or (i, p.of) in first) and sees(f, p)
            }:
                first = self._walk([], first | some)
        both = self._walk([i for i, f in enumerate(files) if f.role == "test"], first)
        abroad = (
            {of: set().union(*(o.words(of) for o in others)) for of in {_language(f.ext) for f in files}}
            if others
            else {}
        )
        self.first, out = first, self._tell(first, both, abroad)
        self.offered: list[
            dict
        ] = []  # in a package for others: what nobody in here uses, and what the package does not name as its own offer either
        if outside:
            has = {(x["path"], n) for x in out for n in (x["name"], *(w[2] for w in x["with"] if w[0] == x["path"]))}
            told, asked = (
                outside[1],
                set().union(
                    *(p.says for f in files if f.ext == ".py" for p in (f.top, *f.pieces) if p.name not in p.says)
                ),
            )  # a whole text that is a name: somebody may load it by that
            mine = self._walk(
                [],
                alone
                | {
                    (i, k)
                    for i, f in enumerate(files)
                    for k, p in enumerate(f.pieces)
                    if (i, k) in first - alone and told(f, p)
                },
            )
            self.offered = [
                x | {"by": "others"}
                for x in self._tell(
                    mine, self._walk([i for i, f in enumerate(files) if f.role == "test"], mine), abroad
                )
                if x["by"] == "nobody" and (x["path"], x["name"]) not in has and x["name"].split(".")[-1] not in asked
            ]
        return out

    def spared(self) -> list[dict]:
        """After look(): private things that a search would call unused, and why they are not. Whoever checks the list does not have to find that out again."""
        named = Counter(n for f in self.files for p in (f.top, *f.pieces) for n in p.names | p.parts)
        texts: dict[str, str] = {}
        for f in self.files:
            for p in (f.top, *f.pieces):
                for n in (n for says in p.says for n in _WORD.findall(says) if n.startswith("_") and n != p.name):
                    texts.setdefault(n, f.path)
        asks = sorted(
            ((start, f.path) for f in self.files if f.role != "test" for start in f.asks), key=lambda x: (-len(x[0]), x)
        )
        out = []
        for i, k in sorted(self.first):
            f = self.files[i]
            if f.role != "product" or f.made or f.alone:
                continue
            if k < 0:
                if (
                    posixpath.basename(f.path).startswith("_")
                    and not posixpath.basename(f.path).startswith("__")
                    and (by := self._loaded(f))
                    and not any(
                        i in self.place(j, where) for j, g in enumerate(self.files) if j != i for where in g.takes
                    )
                ):
                    out.append(
                        {
                            "path": f.path,
                            "line": 0,
                            "name": "",
                            "why": "loaded by a name that is put together",
                            "by": by,
                        }
                    )
                continue
            p = f.pieces[k]
            if not p.name.startswith("_") or p.name.startswith("__") or named[p.name] - (p.name in p.names | p.parts):
                continue
            put = next(
                (x for x in sorted(asks, key=lambda x: x[1] != f.path) if len(x[0]) > 2 and p.name.startswith(x[0])),
                None,
            )
            why, by = (
                ("found by the mark above it", f.path)
                if p.marked
                else (f"called by a name that begins with “{put[0]}”", put[1])
                if put
                else ("named in a text", texts[p.name])
                if p.name in texts
                else ("", "")
            )
            if why:
                out.append(
                    {
                        "path": f.path,
                        "line": p.line,
                        "name": p.name if p.of < 0 else f"{f.pieces[p.of].name}.{p.name}",
                        "why": why,
                        "by": by,
                    }
                )
        return out

    def know(self) -> None:
        """Which file is where, and what each one sees. Once, when all files are in."""
        if getattr(self, "known", -1) == len(self.files):
            return
        files, self.known = self.files, len(self.files)
        self.at = {f.path: i for i, f in enumerate(files)}
        self.commands.update(n for f in files if f.role != "test" for n in f.starts)
        self.packed.update(
            n for f in files if posixpath.basename(f.path) == "setup.py" for p in (f.top, *f.pieces) for n in p.says
        )
        for f in files:  # a folder “tasks” in a package is a part of it, and no heap of scripts. Nor is a package in a folder “tools”
            top = folder = posixpath.dirname(f.path)
            while folder and folder + "/__init__.py" in self.at:
                top, folder = folder, posixpath.dirname(folder)
            if (
                f.ext == ".py"
                and f.role == "tool"
                and not f.main
                and folder != posixpath.dirname(f.path)
                and work.role(posixpath.basename(top) + "/a.py") != "tool"
            ):
                f.role = "product"
            if (
                f.ext in shape.JS
                and f.role == "tool"
                and re.search(r"(?:^|/)hooks/index\.\w+$", f.path)
                and any(re.search(r"^(?:\./|@?[\w./]+/)use[A-Z-]", x) for x in f.takes)
            ):  # the index of the hooks of a page
                f.role = work.role(posixpath.dirname(posixpath.dirname(f.path)) + "/a.ts")
            if (
                f.ext == ".py"
                and f.role == "product"
                and any(
                    fnmatch.fnmatchcase(posixpath.basename(f.path), x if x.endswith(".py") else x + ".py")
                    for x in self.tests
                )
            ):
                f.role = "test"
        self.by_name: dict[str, list[int]] = defaultdict(list)
        for i, f in enumerate(files):
            self.by_name[posixpath.basename(f.path)].append(i)
        self.variants: dict[str, list[str]] = defaultdict(
            list
        )  # Button.ios.tsx and Button.android.tsx are both ./Button
        for f in files:
            if f.ext in shape.JS and (
                m := re.search(
                    r"\.(ios|android|native|web|macos|windows|desktop|mobile|server|client|electron)\.[cm]?[jt]sx?$",
                    f.path,
                )
            ):
                self.variants[f.path[: m.start()]].append(m[0])
        self._link()

    def _link(self) -> None:
        """For each file: which files it sees, straight or through others that hand them on. And where each name is made."""
        files = self.files
        known: dict[tuple[int, str], list[int]] = {}

        def place(i: int, where: str) -> list[int]:
            if (i, where) not in known:
                known[i, where] = self._place(files[i], where) if where else []
            return known[i, where]

        self.place = place
        # “export { a }” can hand on what was brought in from anywhere.
        gives = [
            {j for w, _ in f.gives for where in ([w] if w else f.takes) for j in place(i, where)}
            for i, f in enumerate(files)
        ]
        parts: dict[int, set[int]] = defaultdict(set)  # Dart: one library in several files
        for i, f in enumerate(files):
            for j in (j for where in f.part_of for j in place(i, where)):
                parts[i].add(j)
                parts[j].add(i)
        self.parts = parts
        self.sees: list[set[int]] = []
        for i in range(len(files)):
            own = {i} | parts[i] | {k for j in parts[i] for k in parts[j]}
            seen = own | {j for k in own for where in files[k].takes for j in place(k, where)}
            todo = list(seen)
            while todo:
                at = todo.pop()
                fresh = (gives[at] | parts[at]) - seen
                seen |= fresh
                todo += fresh
            self.sees.append(seen)
        self.meant: dict[tuple[bool, str, str], list[int]] = {}
        self.modules_of: dict[int, dict[str, set[int]]] = {}
        self.as_value: set[int] | None = None
        self.by_path: set[int] = set()
        self.mentions: dict[str, set[tuple[int, int]]] = defaultdict(set)
        self.plainly: dict[str, set[tuple[int, int]]] = defaultdict(set)
        self.brought: set[int] = set()
        self.away: set[int] = set()
        self.scans = any(
            "__subclasses__" in p.parts for f in files if f.role != "test" for p in (f.top, *f.pieces)
        )  # Python: does code here ask for all classes that are made from something?
        self.owns: dict[int, dict[str, list[tuple[int, int]]]] = {}
        self.held: dict[tuple[int, int], set[int]] = defaultdict(set)
        self.loaded: dict[int, set[int]] = {}
        self.over: dict[int, set[int]] = defaultdict(set)
        self.picked: dict[tuple[int, str], list[tuple[int, int]]] = {}
        self.loose = {i for i, f in enumerate(files) if f.alone}
        self.top_of: dict[str, list[tuple[int, int]]] = defaultdict(list)
        self.method: dict[str, list[tuple[int, int]]] = defaultdict(list)
        self.renamed: dict[str, set[str]] = defaultdict(set)  # the names that something had before it was handed on
        for i, f in enumerate(files):
            for k, p in enumerate(f.pieces):
                if p.kind == "method":
                    self.method[p.name].append((i, k))
                else:
                    for n in (p.name, *p.also):
                        self.top_of[n].append((i, k))
            for _, some in f.gives:
                for was, now in (some or {}).items():
                    if was != now:
                        self.renamed[now].add(was)

    def beginning(self, start: str) -> list[str]:
        """The names that begin like this."""
        if not hasattr(self, "sorted") or self.sorted[0] != self.known:
            self.sorted = self.known, sorted({*self.top_of, *self.method})
        some = self.sorted[1]
        return some[bisect.bisect_left(some, start) : bisect.bisect_left(some, start + "\uffff")]

    def _begins(self, f: File) -> bool:
        """Does a program begin with this file?"""
        *above, name = f.path.split("/")
        low = {x.lower() for x in above}
        if f.made or f.role == "tool" or f.main or not above or f.wide:
            return True
        if f.ext == ".dart":  # nothing but another file can load one of these
            return "lib" not in low or any(
                f.path.startswith(x + "/") and "/src/" not in f.path[len(x) :] for x in self.library
            )
        if f.ext == ".py":
            parts = f.path[:-3].removesuffix("/__init__").split("/")
            return bool(_FIRST.search(name)) or any(
                ".".join(parts[k:]) in self.modules for k in range(len(parts) - 1)
            )  # a setting names it: garden.settings.dev
        return (
            self._is_one_of(f, self.begins)
            or any(
                len(x) > len(a) + len(b) and x.startswith(a) and x.endswith(b)
                for x in [self._plain(f.path)]
                for a, b in self.open
            )
            or bool(_FIRST.search(name))
            and (
                len(above) == 1
                and above[0] in ("src", "lib", "app")
                or above[-1] == "src"
                and "/".join(above[:-1]) in self.packs.values()
                or "/".join(above) in self.apps  # beside its package.json: Expo starts App.tsx, and no file says so
            )
        )

    @staticmethod
    @lru_cache(1 << 16)
    def _plain(path: str) -> str:
        """src/beds.ts and dist/beds.js are both beds."""
        return re.sub(r"(?:\.d)?\.\w+$", "", _BUILT.sub(r"\1", re.sub(r"(^|/)src/", r"\1", path)))

    def _is_one_of(self, f: File, some: set[str]) -> bool:
        """Is it one of these files, or what one of them is built from?"""
        base = self._plain(f.path)
        return f.path in some or base in {self._plain(b) for b in some}

    def _hands_out(self, f: File) -> bool:
        """A program begins with this file. Can somebody we cannot see ask it for what it hands on from other files? Not when it is only started."""
        if f.ext not in shape.JS or f.role == "test" or f.made or self.strange:
            return True
        near = posixpath.dirname(f.path)
        while near and near not in self.apps:
            near = posixpath.dirname(near)
        if not self.apps.get(near) or self.by.get(posixpath.basename(f.path).rsplit(".", 1)[0], set()) - {
            "package.json"
        }:
            return True
        return (
            self._is_one_of(f, self.asked)
            or bool(_BY_NAME.search(posixpath.basename(f.path)))
            or bool(_BY_FOLDER & set(f.path.lower().split("/")[:-1]))
        )

    def _found(self, f: File) -> bool:
        """No other file brings it in. Could a program find it by its name or its folder?"""
        *above, name = f.path.split("/")
        return f.ext != ".dart" and (
            bool(self._loaded(f))
            or f.side
            and not (
                f.ext != ".py"
                and (any(p.offered for p in f.pieces) or any(names and not where for where, names in f.gives))
            )
            or self._is_named(f.path)
            or "[" in name
            or bool(_BY_NAME.search(name))
            or bool(_BY_FOLDER & {x.lower() for x in above})
            or self._answers(above)
            or name.startswith("root.")
            and above[-1:] == ["app"]
            or "app" in above
            and "expo-router" in self.needs
        )

    def _answers(self, above: list[str]) -> bool:
        """Is it in a folder “api” whose files each answer a request? In src/api a page keeps what it asks, and that is brought in like all else."""
        if "api" not in above:
            return False
        at = above.index("api")
        return (
            at == 0
            or "/".join(above[:at]) in self.apps
            or bool({"pages", "app", "server"} & set(above))
            or any(n.startswith("@strapi/") for n in self.needs)
        )

    def _loaded(self, f: File) -> str:
        """The other file that puts a name together that fits this one, and loads that."""
        folder, name = posixpath.split(f.path)
        if not hasattr(self, "loaders"):  # only a few do that
            self.loaders = [(by, posixpath.dirname(by.path)) for by in self.files if by.loads and by.role != "test"]
        for by, here in self.loaders:
            for says in by.loads if by is not f and (by.ext == ".py") == (f.ext == ".py") else ():
                own = not says or says[0] == "."
                *above, start = (
                    says.replace(".", "/").strip("/").split("/")
                    if by.ext == ".py"
                    else re.sub(r"^(?:\.*/)+", "", says).split("/")
                )
                if by.ext == ".py" and says[-1:] == "." and start:  # “garden.plugs.” + name
                    above, start = [*above, start], ""
                where = "/".join(above)
                if name.startswith(start) and (
                    f"/{folder}".endswith(f"/{where}")
                    or by.ext == ".py"  # f"garden.beds.{one}.plan": the plan.py in each folder there
                    and not start
                    and f"/{posixpath.dirname(folder)}".endswith(f"/{where}")
                    if where
                    else folder == here
                    and (own or len(start) > 2)
                    or by.ext == ".py"  # it goes through the packages beside it, and asks each for a file
                    and not says
                    and posixpath.dirname(folder) == here
                ):
                    return by.path
        return ""

    def _walk(self, begin: list[int], known: set[tuple[int, int]]) -> set[tuple[int, int]]:
        """Everything that can be reached from there: (file, piece), and (file, -1) for a file that is loaded."""
        files, live, todo = self.files, set(known), deque(known)
        asked: set[str] = set()  # methods that are named somewhere
        waits: dict[tuple[int, int], list[tuple[int, int]]] = defaultdict(
            list
        )  # methods that are named, of a class that nobody came past yet
        offered: dict[int, int] = {}  # the file: how, as offer() has it
        mixed = {n for f in files for n in f.mixed}  # the other one it is mixed with can call all that it has
        script = {i for i, f in enumerate(files) if f.ext not in (".dart", ".py")}

        def reach(x: tuple[int, int]) -> None:
            if x not in live:
                live.add(x)
                todo.append(x)

        def method(name: str) -> None:
            if name in asked:
                return
            asked.add(name)
            for i, k in self.method.get(name, ()):
                p = files[i].pieces[files[i].pieces[k].of]
                owner = (i, files[i].pieces[k].of)
                if owner in live or p.kind == "extension":  # nobody has to name an extension to use what is in it
                    reach(owner)
                    reach((i, k))
                else:
                    waits[owner].append((i, k))

        def by_name(name: str, sees: set[int] | None) -> None:
            some = [name]
            for n in some:  # and what it was called before it was handed on
                some += self.renamed.get(n, set()) - set(some)
                for x in self.top_of.get(n, ()):
                    if sees is None or x[0] in sees:
                        reach(x)

        def by_path(i: int, says: str, with_: set[str]) -> None:
            """Python: “garden.plugs.one” or “garden.web:api”. Programs are often told in a text what to load."""
            parts = re.split(r"[.:]", says)
            for n in range(len(parts), 0, -1) if len(parts) > 1 else ():
                if (
                    to := self._module(files[i], ".".join(parts[:n]))
                    if n > 1 or parts[0] + ".py" in self.by_name
                    else []
                ):
                    for j in to:
                        reach((j, -1))
                        if (
                            n == len(parts)
                        ):  # LATER = {"mow": "garden.beds"}: a text beside it says what is asked of that file. Without one it can be all of it
                            if some := [k for k, q in enumerate(files[j].pieces) if q.of < 0 and q.name in with_]:
                                for k in some:
                                    reach((j, k))
                            elif files[i].role != "test":  # a test names it to put something else in its place
                                offer(j, 2 if any("importlib" in x for x in files[i].takes) else 1)
                                for name in (n for _, names in files[j].gives for n in names or ()):
                                    by_name(name, self.sees[j])
                        for k, q in enumerate(files[j].pieces):
                            if (
                                n < len(parts) and (q.name if q.of < 0 else files[j].pieces[q.of].name) == parts[n]
                            ):  # what it loads it can call by any name
                                reach((j, k))
                    return

        def offer(first: int, how: int = 2) -> None:
            """Everything that this file offers may be used by somebody we cannot see. how: 0 when it is only started, 1 when what it hands on from other files counts too, 2 when another file asks for all of it."""
            some = [(first, how)]
            while some:
                i, how = some.pop()
                if offered.get(i, -1) >= how:
                    continue
                offered[i] = how
                f = files[i]
                reach((i, -1))
                stem = posixpath.basename(f.path).rsplit(".", 1)[0]
                started = (
                    how < 2
                    and f.ext == ".py"
                    and (f.main or i in self.outside and not self.shared)
                    and f.role != "test"
                    and not self._loaded(f)
                    and stem not in self.packed
                )
                quiet = self._is_plain(i) or how < 2 and self._is_quiet(i, i in begun)
                for k, p in enumerate(f.pieces):
                    if (
                        (p.offered or f.alone)
                        and (not started or p.name in _ASKED or p.name in _STARTS or self._is_told(f, p))
                        and (not quiet or self._is_mentioned(i, k))
                        or f.role == "test"
                    ):  # whatever runs the tests finds their methods too
                        reach((i, k))
                for where, names in (
                    f.gives
                    if f.ext != ".py"
                    else [x for x in f.gives if x[1] is None and not f.path.endswith("__init__.py")]
                ):  # settings.py: from .local import *
                    to = self.place(i, where) if where else [i]
                    if names is None:
                        some += [(j, 2) for j in to] if how else ()
                    else:
                        for name in (
                            names if how or not where else [was for was, now in names.items() if _ASKED & {was, now}]
                        ):
                            by_name(name, {x for j in to for x in self.sees[j]} if name != "default" else set(to))

        begun = set(begin)
        for i in begin:
            offer(i, int(self._hands_out(files[i])))
        for name in self.said:  # pages load JavaScript, and nothing else
            by_name(name, script)
            method(name)
        for name in self.commands:
            by_name(name, None)
        while todo:
            i, k = todo.popleft()
            f = files[i]
            p = f.top if k < 0 else f.pieces[k]
            if k < 0:
                for j, q in enumerate(f.pieces) if "@" in f.any else ():
                    if q.of < 0:
                        reach((i, j))
                for start in f.asks:
                    for name in self.beginning(start):
                        method(name)
                        by_name(name, self.sees[i])
                near = {j for where in f.takes for j in self.place(i, where)}
                for j in near | self.parts.get(i, set()):
                    reach((j, -1))
                for fits in (x for x in f.any if x not in ("*", "@")):
                    for j in {i} | near if fits else {i}:
                        for name in {
                            q.name for q in files[j].pieces if q.of >= 0 and (not fits or re.fullmatch(fits, q.name))
                        }:
                            method(name)
                for where in f.whole:
                    for j in self.place(i, where):
                        offer(j)
                for j in self._opens(i):
                    offer(j)
                for where in f.later:
                    by_name("default", set(self.place(i, where)))
                    for x in {x for j in self.place(i, where) for x in self.find(j, "default")}:
                        reach(x)
                page = f.ext in shape.JS and (
                    {"pages", "routes", "app", "api"} & set(f.path.split("/")[:-1])
                    or _BY_NAME.search(posixpath.basename(f.path))
                )
                for j, q in enumerate(f.pieces):
                    if (
                        q.marked
                        or q.does > (0 if i in begun else 1)
                        or self.scans
                        and q.kind == "class"
                        and f.exact
                        and q.found
                        or page
                        and q.offered
                        and (q.name in _ASKED or "default" in q.also)
                    ):
                        reach((i, j))
            else:
                reach((i, -1))
                for m in waits.pop((i, k), ()):
                    reach(m)
                for j in range(k + 1, len(f.pieces)) if p.kind in ("class", "extension") else ():
                    if f.pieces[j].of == k and (
                        f.pieces[j].name in asked
                        or f.exact
                        and p.name in mixed
                        or p.offered
                        and _STANDS_IN & set(f.path.split("/")[:-1])
                    ):
                        reach((i, j))
            sees = self.sees[i] | self.loose if f.ext in shape.JS else self.sees[i]
            for j in {
                j for where in f.later for j in self.place(i, where)
            }:  # import("./beds").then((m) => m.mow()), const { mow: m } = await import("./beds")
                for name in p.names | p.parts:
                    for x in self.find(j, name):
                        reach(x)
            if f.exact:
                self._exactly(i, p, reach, by_name)
                for name in p.parts:
                    method(name)
            for name in p.names if not f.exact else ():
                method(name)
                if some := self._picked(i, name):
                    for x in some:
                        reach(x)
                    continue
                by_name(name, sees)
                if name in f.firsts:
                    by_name("default", {x for j in self.place(i, f.firsts[name]) for x in self.sees[j]})
                if name in f.swaps:
                    by_name(f.swaps[name][0], sees)
            for name in p.parts if not f.exact else ():
                method(name)
                if f.spaces or f.ext == ".py" or any(files[j].spaces for j in self.parts.get(i, ())):
                    by_name(name, sees)
            for says in p.says if f.ext == ".py" else ():
                by_path(
                    i, says, p.says if k < 0 or p.kind == "value" else set()
                )  # a list, and no function: that one can be given another name
            for name in (n for says in p.says for n in _WORD.findall(says) if n != p.name):
                method(name)
                by_name(name, sees)
                if f.exact and name in p.says and len(name) > 9 and "_" in name:  # hardly by chance the same
                    by_name(name, {j for j, _ in self.top_of.get(name, ()) if files[j].exact})
        return live

    def _is_told(self, f: File, p: Piece) -> bool:
        """Does a setting ask this file for it: garden:create_app, handler.mow?"""
        parts = f.path.rsplit(".", 1)[0].removesuffix("/__init__").split("/")
        return (parts[-1], p.name) in self.told

    def _is_quiet(self, i: int, begins: bool) -> bool:
        """Python: something finds this file, but whatever is asked of it is written out somewhere. Not when a setting names the file, or when who loads it asks for names that nobody can see here: getattr(module, step)."""
        f = self.files[i]
        if not f.exact or f.role != "product" or _SETS.search(posixpath.basename(f.path)):
            return False
        if not begins:
            return True
        parts = f.path[:-3].removesuffix("/__init__").split("/")
        if any(".".join(parts[k:]) in self.modules for k in range(len(parts))):
            return False
        if not (by := self._loaded(f)):  # in the folder on top a file is a program, or beside one that brings it in
            stem = posixpath.basename(f.path)[:-3]  # garden-beds.py is loaded by its path
            if stem == "__init__":
                return i in self.outside
            return not f.main and (
                "/" not in f.path and i in self.taken or "-" in stem and not _BY_FOLDER & set(f.path.lower().split("/"))
            )
        by = self.at[by]
        return not any(
            {"", "*"} & set(g.any) and (j == by or by in self.sees[j]) for j, g in enumerate(self.files) if g.any
        )

    def _is_plain(self, i: int) -> bool:
        """Python that this project itself starts or brings in: what is asked of it is written out somewhere. What only a text names, such as garden.urls, or nobody, such as a step for the database, is read by a program that we do not see."""
        f = self.files[i]
        if not f.exact or f.role != "product" or _OTHERS_READ.search(f.path) or f.path.endswith("__init__.py"):
            return False
        if posixpath.basename(f.path)[:-3] in self.packed:  # others install it, and take from it what they like
            return False
        if not self.away:
            self.away.add(-1)
            texts = set(self.texts)
            for j, g in enumerate(self.files):
                if g.ext == ".py" and g.role != "test":
                    texts.update(g.named)
                    all_of = {where for where, names in g.gives if names is None}
                    self.brought.update(t for where in set(g.takes) - all_of for t in self.place(j, where) if t != j)
                    self.away.update(t for where in all_of for t in self.place(j, where))
                    self.away.update(self._opens(j))
            self.texts = texts
        parts = f.path[:-3].split("/")
        if (
            i in self.away  # settings.py: from .base import *
            or self._loaded(f)
            or any(".".join(parts[k:]) in self.texts for k in range(len(parts) - 1))
            or len(parts) == 1
            and parts[0] in self.texts
            and not _STARTED.search(f.path)
        ):  # app.config.from_object("garden.defaults")
            return False
        return i in self.brought or f.main or bool(_STARTED.search(posixpath.basename(f.path))) and f.side

    def _opens(self, i: int) -> set[int]:
        """Python: the files that this one hands to somebody who can ask them for any name: getattr(steps, name), app.config.from_object(steps)."""
        f = self.files[i]
        if not f.bare or f.role == "test":
            return set()
        whole, out = self._as_module(i), set()
        own = {p.name for p in f.pieces if p.of < 0}
        for name, to in f.bare:
            some = whole.get(name, set()) - {i}
            if some and name in f.picks and any(self.find(j, x) for x, at in f.picks[name] for j in self.place(i, at)):
                continue  # from garden.beds.mow import mow: that is the function, and no file
            first, last = to.split(".")[0], to.rpartition(".")[2]
            if not some or last in _LEAVES:
                continue
            theirs = (
                {j for j, _ in self._picked(i, first)}
                | whole.get(first, set())
                | whole.get(to.rpartition(".")[0], set())
            )
            if (
                last in _LOOKS_IN or to and not theirs and first not in own | {"self", "cls"}
            ):  # of what is not from here we know nothing
                out |= some
            elif any("*" in self.files[j].any for j in theirs or {i}):
                out |= some
        return out

    def _is_mentioned(self, i: int, k: int) -> bool:
        """Python: does the name of this stand anywhere but in itself? A class can be found by what it is made from, and a value belongs to a file that is loaded for what it holds."""
        if not self.mentions:
            for j, f in enumerate(self.files):
                for m, p in enumerate((*f.pieces, f.top)) if f.role != "test" else ():
                    for n in {*p.parts, *p.tells, *(n for says in p.says for n in _WORD.findall(says))}:
                        self.mentions[n].add((j, m))
                    for n in p.names:
                        self.plainly[n].add((j, m))
        f = self.files[i]
        p = f.pieces[k]
        return (
            p.marked
            or p.kind == "class"
            and p.found > (0 if self.scans else 1)
            or p.does
            or p.kind == "function"
            and bool(_STARTED.search(posixpath.basename(f.path)))
            and not (
                i in self.brought or f.main or any(q.name in f.top.names for q in f.pieces if q.kind == "function")
            )
            # it is not said that this file does its work when it is loaded, so a cloud can ask for a function by its name
            or p.kind == "value"
            and not self.files[i].path.endswith("/__init__.py")
            and not self._is_plain(i)
            or p.name in _ASKED
            or p.name in _STARTS
            or p.name in self.said
            or p.name in self.commands
            or p.name in self.spoken
            or self._is_told(self.files[i], p)
            or any(p.name.startswith(start) for f in self.files if f.role != "test" for start in f.asks)
            or bool(self.mentions[p.name] - {(i, k)})
            or any(j == i or not self._is_another(j, p.name, i) for j, _ in self.plainly[p.name] - {(i, k)})
        )

    def _is_another(self, j: int, name: str, i: int) -> bool:
        """Python: does this name stand for something else in that file, which it made itself or brought in from a file that we know?"""
        f = self.files[j]
        came = [(there, self.means(f, where)) for there, where in f.picks.get(name, ())]
        if not f.exact or not came and not any(p.of < 0 and p.name == name for p in f.pieces):
            return False
        return all(
            to and all(t != i and i not in {x for x, _ in self.find(t, there)} for t in to) for there, to in came
        )

    def _as_module(self, i: int) -> dict[str, set[int]]:
        """Python: the names in this file that stand for a whole file, and for which. “import garden.beds” is kept as garden.beds."""
        if i not in self.modules_of:
            f, out = self.files[i], defaultdict(set)
            for name, where in f.spaces.items():
                for one in (where, *f.others.get(name, ())):
                    out[name].update(self.means(f, one))
            for name, some in f.picks.items():
                for there, where in some:
                    out[name].update(self.means(f, f"{where}{'' if where.endswith('.') else '.'}{there}"))
            self.modules_of[i] = {name: some for name, some in out.items() if some}
        return self.modules_of[i]

    def _exactly(
        self,
        i: int,
        p: Piece,
        reach: Callable[[tuple[int, int]], None],
        by_name: Callable[[str, set[int] | None], None],
    ) -> None:
        """Python: what the names in this piece mean. A plain name is made in this file or brought in, and one behind a dot belongs to what stands before it."""
        f, sees = self.files[i], self.sees[i]
        stars = [j for where, names in f.gives if names is None for j in self.means(f, where)]
        own = self.own_names(i)
        for name in p.names:
            for x in own.get(name, ()):
                if p.kind in ("class", "method") or f.pieces[x[1]].of < 0:
                    reach(x)
            for j in stars:
                for x in self.find(j, name):
                    reach(x)
            if name in f.picks:
                if some := self._picked(i, name):
                    for x in some:
                        reach(x)
                elif any(self.means(f, where) for _, where in f.picks[name]):
                    by_name(name, sees)
        whole = self._as_module(i)
        if self.as_value is None:  # a file that somebody holds as a whole can be given to somebody else, under any name
            self.as_value = {
                x for j, g in enumerate(self.files) if g.exact for some in self._as_module(j).values() for x in some
            }
            self.by_path = (
                {  # garden-beds.py: no import can say that, so it is loaded by its path
                    j
                    for j, g in enumerate(self.files)
                    if g.exact and not posixpath.basename(g.path)[:-3].isidentifier()
                }
                | {
                    j
                    for g in self.files
                    if g.exact and any(x.startswith(("importlib", "runpy")) for x in g.takes)
                    for p in (g.top, *g.pieces)
                    for says in p.says
                    if says.endswith(".py")
                    for j in self.by_name.get(posixpath.basename(says), ())
                }
            )
        for chain in p.chains:
            before, _, name = chain.rpartition(".")
            first, _, rest = before.partition(".")
            if first in ("self", "cls") and not rest:
                continue
            known = first in f.picks or any(x == first or x.startswith(first + ".") for x in f.spaces)
            if not known:
                if not any(f.pieces[k].kind in ("class", "function") for _, k in own.get(first, ())) or rest:
                    by_name(name, sees & self.as_value | self.by_path)
                continue
            for held, files in whole.items():
                if before == held:
                    for x in (x for j in files for x in self.find(j, name)):
                        reach(x)
                elif before.startswith(held + "."):  # garden.beds.mow after “import garden”
                    where = f.spaces.get(held) or ".".join(
                        x for x in (f.picks[held][0][1].rstrip("."), f.picks[held][0][0]) if x
                    )
                    for x in (
                        x
                        for one in (where, *f.others.get(held, ()))
                        for j in self._module(f, f"{one.lstrip('.')}.{before[len(held) + 1 :]}")
                        for x in self.find(j, name)
                    ):
                        reach(x)
                elif held.startswith(before + ".") and held in f.spaces:  # the package that it is in
                    for x in (x for j in self.means(f, before) for x in self.find(j, name)):
                        reach(x)
            if any(self.means(f, where) and not self._picked(i, first) for _, where in f.picks.get(first, ())) and (
                first not in whole
            ):
                by_name(name, sees)

    def own_names(self, i: int) -> dict[str, list[tuple[int, int]]]:
        """What this file makes itself, by its name."""
        if i not in self.owns:
            self.owns[i] = defaultdict(list)
            for k, q in enumerate(self.files[i].pieces):
                self.owns[i][q.name].append((i, k))
        return self.owns[i]

    def _offers(self, i: int) -> set[int]:
        """The files that this __init__.py offers as a whole: it brings them in, or names them in a text."""
        f, folder = self.files[i], posixpath.dirname(self.files[i].path)
        out = {j for some in self._as_module(i).values() for j in some}
        for says in {x for p in (f.top, *f.pieces) for x in p.says}:
            own = f"{folder}/{says.strip('.').replace('.', '/')}"
            out |= {self.at[x] for x in (own + ".py", own + "/__init__.py") if x in self.at}
            if "." in says.strip("."):
                out.update(self._module(f, re.sub(r":.*", "", says)))
        return out

    def _for_others(self) -> tuple[Callable[[File, Piece], bool], Callable[[File, Piece], bool]]:
        """In a package that others install: can they see this? Then nobody here has to use it. And: does the package itself name it as what it offers?"""
        handed = {
            name
            for i, f in enumerate(self.files)
            if f.path.endswith("__init__.py")
            for where, names in f.gives
            for name in (
                names.values()
                if names is not None
                else (p.name for j in self.place(i, where) for p in self.files[j].pieces)
            )
        }
        named = (
            {
                n
                for f in self.files
                if f.path.endswith("__init__.py")
                for p in (f.top, *f.pieces)
                for says in p.says
                for n in _WORD.findall(says)
            }
            | {
                n
                for f in self.files
                if f.path.endswith("__init__.py")
                for x in {x for x in f.takes if x[0] != "."}
                - {y for where, names in f.gives for y in (where, *(f"{where}.{n}" for n in names or ()))}
                for n in x.split(".")[1:]
            }
            | {
                n
                for f in self.files
                if f.path.endswith("__init__.py")
                for where, names in f.gives
                if not where.strip(".")
                for n in names or ()
            }
        )
        whole = {j for i, f in enumerate(self.files) if f.path.endswith("__init__.py") for j in self._offers(i)}
        inside: dict[str, bool] = {}

        def shared(folder: str) -> bool:
            if folder not in inside:
                inside[folder] = folder in self.shared or bool(folder) and shared(posixpath.dirname(folder))
            return inside[folder]

        def sees(f: File, p: Piece) -> bool:
            top = p if p.of < 0 else f.pieces[p.of]
            if p.name.startswith(("_", "#")) or not top.offered or not shared(posixpath.dirname(f.path)):
                return False
            if f.ext == ".py":
                return (
                    top.name in handed
                    or self.at[f.path] in whole
                    or not any(x.startswith("_") and x != "__init__.py" for x in f.path.split("/"))
                )
            return f.ext in shape.JS and p.of >= 0

        def told(f: File, p: Piece) -> bool:
            return sees(f, p) and (
                f.ext != ".py"
                or p.of >= 0
                or p.name in handed
                or p.name in named
                or self.at[f.path] in whole
                or p.name in f.top.names
            )

        return sees, told

    def _tell(self, first: set[tuple[int, int]], both: set[tuple[int, int]], abroad: dict[str, set[str]]) -> list[dict]:
        files, dead = self.files, {}
        for i, f in enumerate(files):
            if (
                f.role != "product"
                and not (f.role == "tool" and f.exact and f.main and not self._loaded(f))
                or f.made
                or f.alone
                or {"benchmark", "benchmarks"} & set(f.path.lower().split("/")[:-1])
            ):  # what measures finds its parts by their names
                continue
            for k, p in enumerate(f.pieces):
                if p.of < 0 and p.name in abroad.get(_language(f.ext), ()):
                    continue
                if (
                    (i, k) in first
                    or p.marked
                    or p.kind == "extension"
                    and not any(q.of == k for q in f.pieces)
                    or p.of >= 0
                    and (i, p.of) not in first
                ):
                    continue
                dead[i, k] = "tests" if (i, k) in both else "nobody"
        # What only unused things use goes with them, and is told there.
        users: dict[tuple[int, int], set[tuple[int, int]]] = defaultdict(set)
        for i, k in dead:
            f = files[i]
            for name in set().union(*(q.names | q.parts for q in (f.pieces[k], *(q for q in f.pieces if q.of == k)))):
                for x in (*self.top_of.get(f.swaps.get(name, (name,))[0], ()), *self.method.get(name, ())):
                    if (
                        x != (i, k)
                        and x in dead
                        and (dead[x], dead[i, k]) != ("tests", "nobody")
                        and (  # what a test uses too stays when the other one goes, or the test fails
                            x[0] in self.sees[i] or files[x[0]].pieces[x[1]].kind == "method"
                        )
                    ):
                        users[x].add((i, k))
        of: dict[int, list[int]] = defaultdict(list)
        for i, k in dead:
            of[i].append(k)
        loaded = {
            j for i, k in both if k < 0 for where in files[i].later for j in self.place(i, where)
        }  # that would fail without the file
        whole = {
            i
            for i, some in of.items()
            if (not files[i].side or (i, -1) not in both and files[i].ext != ".py")
            and not (files[i].exact and files[i].main)  # somebody can start it, whatever is in it
            and i not in loaded
            and all((i, k) in dead or p.of >= 0 for k, p in enumerate(files[i].pieces))
        }
        # What was made for the tests, and says so, is no question. Nor is a private thing that only it uses, and no test by itself.
        named = set().union(
            *(p.names | p.parts | p.says for f in files if f.role == "test" for p in (f.top, *f.pieces))
        )
        uses: dict[tuple[int, int], set[tuple[int, int]]] = defaultdict(set)
        for x, some in users.items():
            for y in some:
                uses[y].add(x)
        left = {x for x, by in dead.items() if by == "tests" and x[0] not in whole and files[x[0]].pieces[x[1]].helps}
        todo = list(left)
        while todo:
            for x in uses[todo.pop()] - left:
                p = files[x[0]].pieces[x[1]]
                if (
                    dead[x] == "tests"
                    and x[0] not in whole
                    and p.name not in named
                    and (p.name.startswith("_") or p.of < 0 and not p.offered)
                    and users[x] <= left
                ):
                    left.add(x)
                    todo.append(x)
        dead = {x: by for x, by in dead.items() if x not in left}
        of = {i: [k for k in some if (i, k) not in left] for i, some in of.items()}
        users = defaultdict(set, {x: some - left for x, some in users.items() if x not in left})
        # One row for each file that can go as a whole, and for each thing in the others.
        row = {x: (x[0], -1) if x[0] in whole else x for x in dead}
        under: dict[tuple[int, int], set[tuple[int, int]]] = defaultdict(set)
        for x, some in users.items():
            under[row[x]] |= {row[y] for y in some} - {row[x]}
        uses = defaultdict(set)
        for x, some in under.items():
            for y in some:
                uses[y].add(x)
        rows = list(dict.fromkeys(row.values()))
        first_of: dict[tuple[int, int], tuple[int, int]] = {}
        for x in sorted(
            rows, key=lambda x: (len(under[x]), x)
        ):  # those that nobody uses first. Then what is left goes round in a circle
            if x in first_of:
                continue
            first_of[x], todo = x, [x]
            while todo:
                for z in uses[todo.pop()]:
                    if z not in first_of:
                        first_of[z] = x
                        todo.append(z)
        out: dict[tuple[int, int], dict] = {}
        for x in rows:
            f, some = files[x[0]], of[x[0]] if x[1] < 0 else [x[1]]
            pieces = [f.pieces[k] for k in some]
            p = pieces[0]
            out[x] = {
                "path": f.path,
                "line": 0 if x[1] < 0 else p.line,
                "name": "" if x[1] < 0 else p.name if p.of < 0 else f"{f.pieces[p.of].name}.{p.name}",
                "kind": "file" if x[1] < 0 else p.kind,
                "by": "tests" if any(dead[x[0], k] == "tests" for k in some) else "nobody",
                "lines": f.long if x[1] < 0 else p.end - p.line + 1,
                "with": [],
            }
        brought: dict[str, str] = {}
        for f in files:
            for _, names in (
                f.gives if f.ext == ".py" and not f.path.endswith("__init__.py") and f.role != "test" else ()
            ):
                for name in names or ():
                    brought.setdefault(name, f.path)
        for x in rows:  # what a search for the name would show, so that nobody takes it for a use
            f, p = files[x[0]], files[x[0]].pieces[x[1]]
            if x[1] >= 0 and p.of < 0:
                own = next(
                    (files[i].path for i, _ in self.top_of.get(p.name, ()) if i != x[0] and files[i].role != "test"),
                    None,
                )
                out[x]["but"] = [
                    *(
                        [f"{brought[p.name]} brings it in, and does not use it"]
                        if brought.get(p.name, f.path) != f.path and x[0] in self.sees[self.at[brought[p.name]]]
                        else []
                    ),
                    *([f"{own} has its own {p.name}"] if own else []),
                ]
        for x in rows:
            if (top := first_of[x]) != x:
                out[top]["with"].append([out[x]["path"], out[x]["line"], out[x]["name"], out[x]["lines"]])
        goes = {i: first_of[i, -1] for i in whole if (i, -1) in first_of}
        empty = {
            i
            for i, f in enumerate(files)
            if f.ext in shape.JS
            and not f.pieces
            and (any(where or names for where, names in f.gives) or not f.long and not self._is_said(f))
            and f.role == "product"
            and not (f.made or f.side or i in loaded or (i, -1) in both)
        }
        by_whom: dict[int, set[int]] = defaultdict(set)
        for j, f in enumerate(files) if empty else ():
            for i in {i for where in (*f.takes, *f.later) for i in self.place(j, where)} - {j}:
                by_whom[i].add(j)
        for _ in range(9 if empty else 0):  # an index.ts that only hands things on goes with the file that asked it
            for i in sorted(empty - goes.keys()):
                if (by := by_whom.get(i)) and by <= goes.keys():
                    goes[i] = goes[min(by)]
                    out[goes[i]]["with"].append([files[i].path, 0, "", files[i].long])
        alone = [
            {
                "path": files[i].path,
                "line": 0,
                "name": "",
                "kind": "file",
                "by": "nobody",
                "lines": files[i].long,
                "with": [],
            }
            for i in sorted(empty - goes.keys())
            if not by_whom.get(i)
        ]
        return [
            x | {"all": x["lines"] + sum(w[3] for w in x["with"])}
            for x in [*(out[x] for x in rows if first_of[x] == x), *alone]
        ]

    def _is_said(self, f: File) -> bool:
        """An empty file can stand in for another one: path.resolve(here, "src/empty")."""
        stem = posixpath.basename(f.path).rsplit(".", 1)[0]
        return any(
            says.rsplit("/", 1)[-1].split(".")[0] == stem
            for g in self.files
            for p in (g.top, *g.pieces)
            for says in p.says
        )

    def words(self, language: str) -> set[str]:
        """Every name in its code of this language, for the other repositories."""
        return set().union(
            *(p.names | p.parts for f in self.files if _language(f.ext) == language for p in (f.top, *f.pieces))
        )


def _language(ext: str) -> str:
    return "js" if ext in shape.JS else ext


def _imported(text: str, at: int) -> bool:
    """Does this text stand behind “from”, “import” or the like? Then it is no name of a file that a program looks for."""
    return bool(
        re.search(
            r"(?:\bfrom|\bimport|\bexport|\bpart|\bimport\(|\brequire\(|\bmock\(|\bof)\s*$", text[max(0, at - 24) : at]
        )
    )
