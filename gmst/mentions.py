"""Who names a file: every place in a repository that has the name of one, and whether that place is understood.

This only reads. Its answers are for “Tidy code”, which may move a file only when nothing here says “stop”. So it leans one way:
a place that has the name and cannot be followed for certain is a stop. It never says “that is probably nothing”.

Texts come from anybody. Nothing here may take longer than in proportion to the text: every look back or ahead has a limit, and a
line that is too long for a person to have written it is not taken apart: a name in it is a stop.
"""

from __future__ import annotations

import ast
import os
import posixpath
import re
import warnings
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Callable
from functools import lru_cache

from . import git, tools, work
from .scan import Cancelled, Progress

JS = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts"}
SHELL = {".sh", ".bash", ".zsh"}
BATCH = {".bat", ".cmd"}
IMPORTS = JS | {".dart", ".vue", ".svelte", ".astro"}
DOCS = {".md", ".mdx", ".txt", ".rst", ".adoc"}
PAST = re.compile(
    r"(^|/)(change-?log|history|news|releases?)[^/]*$|(^|/)(archives?|_archives?|handoffs?|changelogs?)/|[-_.]archived?\.\w+$",
    re.I,
)  # they say how it was then
MOST = 5_000_000  # bytes. What is bigger is not read
LONG = 5_000  # letters in a line. No person writes a longer one
ROOTED = {
    "CODEOWNERS",
    ".gitignore",
    ".gitattributes",
    ".dockerignore",
    ".prettierignore",
    ".eslintignore",
}  # in these a path that begins with / begins at the top

PUT_TOGETHER = "may be called by a name that is put together while the code runs"
GOES_THROUGH = "is in a folder that a program goes through"
BARE = "is named without its folder"
BARE_MODULE = "is brought in by its bare name, which only works in one folder"
UNCLEAR = "has the same name as another module, and it is not clear which one is meant"
TOGETHER = "is brought in together with its folder"


class Tree:
    """All files of one version of a repository, and the text of those that are text."""

    def __init__(
        self,
        files: dict[str, tuple[str, str]],
        texts: dict[str, str],
        odd: dict[str, bytes],
        links: dict[str, str],
        unread: list[str] = (),
    ):
        self.files, self.texts, self.odd, self.links = (
            files,
            texts,
            odd,
            links,
        )  # path: (mode, id of its content); odd: not UTF-8; links: where they lead
        self.unread = list(unread)
        self.folders = {""} | {d for p in files for d in above(p)}
        self.named: dict[str, list[str]] = defaultdict(list)
        for p in files:
            self.named[p.rsplit("/", 1)[-1]].append(p)

    def after(self, moves: dict[str, str], texts: dict[str, str]) -> Tree:
        return Tree(
            {moves.get(p, p): v for p, v in self.files.items()},
            {moves.get(p, p): texts.get(p, t) for p, t in self.texts.items()},
            self.odd,
            self.links,
        )

    def ending(self, path: str) -> list[str]:
        """The files whose path ends in this one."""
        return [p for p in self.named.get(path.rsplit("/", 1)[-1], ()) if p == path or p.endswith("/" + path)]


def above(path: str) -> list[str]:
    """The folders that it is in, from the inside out, without the top."""
    out = []
    while path := posixpath.dirname(path):
        out.append(path)
    return out


def read(
    repo: str, at: str, progress: Progress = lambda **_: None, cancelled: Callable[[], bool] = lambda: False
) -> Tree:
    got = git.ask(repo, "ls-tree", "-r", "-l", "-z", "--full-tree", at)
    if got is None:
        raise ValueError(f"{repo} cannot be read with git.")
    files, want, texts, odd, links, unread = {}, [], {}, {}, {}, []
    pictures = tools._NOT_READ - {".ipynb", ".snap", ".csv", ".tsv", ".log", ".lock", ".map", ".svg"}
    for line in filter(None, got.split("\0")):
        head, _, path = line.partition("\t")
        mode, kind, blob, size = head.split()
        files[path] = (mode, blob)
        ext = os.path.splitext(path)[1].lower()
        if kind == "blob" and int(size) <= MOST and ext not in tools._NOT_READ - {".ipynb"} | {".jsonl"}:
            want.append((path, blob, mode))
        elif ext not in pictures:
            unread.append(path)
    for i, ((path, _, mode), raw) in enumerate(zip(want, git.read(repo, [w[1] for w in want]))):
        if i % 200 == 0:
            if cancelled():
                raise Cancelled
            progress(stage="Reading the code", done=i, total=len(want), at=path)
        if mode == "120000":
            links[path] = raw.decode("utf-8", "replace")
        elif b"\0" in raw[:8000]:
            if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
                odd[path] = raw.replace(b"\0", b"")
        else:
            try:
                texts[path] = raw.decode("utf-8")
            except UnicodeDecodeError:
                odd[path] = raw
    return Tree(files, texts, odd, links, unread)


class Text:
    """One text, and what has to be known about its lines. That is worked out once for each line, not for each name in it."""

    def __init__(self, path: str, text: str):
        self.path, self.text, self.here = path, text, posixpath.dirname(path)
        name = path.rsplit("/", 1)[-1]
        self.ext = "" if name == "CMakeLists.txt" else posixpath.splitext(name)[1].lower()
        self.docs = self.ext in DOCS
        self.starts = [0, *(m.end() for m in re.finditer("\n", text))]
        self._talk: dict[int, tuple[int, int]] = {}
        self._docs: list[tuple[int, int]] | None = (
            None if self.ext == ".py" and ('"""' in text or "'''" in text) else []
        )  # None: not looked yet

    def line(self, at: int) -> tuple[int, int]:
        """Where its line begins and ends."""
        i = bisect_right(self.starts, at)
        return self.starts[i - 1], self.starts[i] - 1 if i < len(self.starts) else len(self.text)

    def long(self, at: int) -> bool:
        a, b = self.line(at)
        return b - a > LONG

    def longest(self) -> int:
        return max(b - a for a, b in zip(self.starts, [*self.starts[1:], len(self.text)]))

    def talk(self, at: int, end: int = 0) -> bool:
        """Is this place a comment, or in a document? Then nothing is started from here."""
        a, b = self.line(at)
        if self.docs:
            return not (
                self.ext == ".txt" and end and self.text[a:b].strip() == self.text[at:end]
            )  # a list of names, one on each line, is for a program
        if b - a > LONG:
            return False
        if self._docs != []:
            if self._docs is None:
                self._docs = module(self.text).docs
            if (i := bisect_right(self._docs, (at, len(self.text)))) and at < self._docs[i - 1][1]:
                return True
        if a not in self._talk:
            self._talk[a] = _comment(self.text[a:b], self.ext)
        x, y = self._talk[a]
        return x <= at - a < y


def _comment(line: str, ext: str) -> tuple[int, int]:
    """From where to where a line is a comment."""
    none, rest = (0, 0), len(line) + 1
    if ext in work.C_LIKE:
        if m := re.match(r"\s*(//|/\*|\*(?!/))", line):
            close = line.find("*/", m.end()) if m[1] != "//" else -1
            return 0, close if close >= 0 else rest
        mark = re.compile(r"(?<![:'\"\\])//\s")
    elif ext in (".html", ".xml"):
        a = line.find("<!--")
        b = line.find("-->", a)
        return none if a < 0 else (a, b if b >= 0 else rest)
    elif ext in {".json", ".ipynb", ".css", ".scss", ".sql", ".vue", ".svelte", ".astro"} | BATCH:
        return none
    elif re.match(r"\s*#(?!!)", line):
        return 0, rest
    else:
        mark = re.compile(r"\s#\s")
    for m in list(mark.finditer(line))[:20]:
        if all(line.count(q, 0, m.start()) % 2 == 0 for q in "'\"`"):
            return m.start(), rest
    return none


class Hit:
    """One place that has the name of a file. base: the folder that its path begins at.

    how: “import” begins at the file that says it, “path” at base, “parts” is in pieces, “dots”, “dotted” and “from” are modules of Python, “stop” is not understood."""

    __slots__ = ("path", "at", "end", "of", "how", "base", "why")

    def __init__(self, path: str, at: int, end: int, of: str, how: str, base: str = "", why: str = ""):
        self.path, self.at, self.end, self.of, self.how, self.base, self.why = path, at, end, of, how, base, why


# ---- imports of JavaScript, TypeScript and Dart ----

_IMPORT = re.compile(
    r"""(?:\bfrom|\bimport|\bexport|<reference\s{1,9}path=|\bpart(?:\s{1,9}of)?|(?:\b(?:require|import|requireActual|requireMock|importActual|importMock|mock|unmock|doMock|dontMock|setMock|unstable_mockModule)|\brequire\.resolve|\bimport\.meta\.resolve)\s{0,9}(?:<[^<>\n]{0,200}>)?\()\s{0,200}(['"`])([^'"`\n]{1,500})\1"""
)


def imports(text: str, ext: str) -> dict[int, tuple[int, str]]:
    """Where each import begins: (where it ends, what it says). One that goes on after its quotes is put together, and is not one of these."""
    if ext not in IMPORTS:
        return {}
    return {
        m.start(2): (m.end(2), m[2])
        for m in _IMPORT.finditer(text)
        if not re.match(r"\s{0,9}\+", text[m.end() : m.end() + 10]) and "${" not in m[2]
    }


@lru_cache(4096)
def join(base: str, path: str) -> str | None:
    """The path from the top, or None when it leads out of the repository."""
    out = posixpath.normpath(posixpath.join(base, path))
    return None if out.startswith("..") or out.startswith("/") else "" if out == "." else out


def imported(tree: Tree, here: str, spec: str) -> str | None:
    """The file that an import such as “../a/b” means."""
    whole = join(posixpath.dirname(here), spec)
    if whole is None:
        return None
    tries = [
        whole,
        *(whole + e for e in (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts", ".d.ts", ".json", ".dart")),
    ]
    stem, end = posixpath.splitext(whole)
    if end in (".js", ".jsx", ".mjs", ".cjs"):  # TypeScript names the file it will become
        tries += [
            stem + e for e in {".js": (".ts", ".tsx"), ".jsx": (".tsx",), ".mjs": (".mts",), ".cjs": (".cts",)}[end]
        ]
    tries += [f"{whole}/index{e}" for e in (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")]
    return next((t for t in tries if t in tree.files), None)


# ---- names that stand for a folder ----

Q = r"""['"`]"""
SELF = r"""(?:"?\$0"?|"?\$\{0\}"?|"?\$\{BASH_SOURCE(?:\[0\])?(?::-\$0|:-\$\{0\})?\}"?|"?\$BASH_SOURCE"?)"""
REAL = rf"""(?:{SELF}|"?\$\((?:readlink -f|realpath)\s{{1,9}}(?:--\s{{1,9}})?{SELF}\)"?)"""
DIRNAME = rf"""(?:\$\(\s{{0,9}}dirname\s{{1,9}}(?:--\s{{1,9}})?{REAL}\s{{0,9}}\)|`\s{{0,9}}dirname\s{{1,9}}(?:--\s{{1,9}})?{REAL}\s{{0,9}}`|\$\{{(?:0|BASH_SOURCE(?:\[0\])?)%/\*\}})"""
_SET = {
    "sh": re.compile(
        r"^[ \t]{0,40}(?:(?:export|readonly|local|declare(?: -\w+)?)[ \t]{1,9})?(\w+)=([^\n]{1,300})$", re.M
    ),
    "ps": re.compile(r"^[ \t]{0,40}\$(?:script:)?(\w+)[ \t]{0,9}=(?!=)[ \t]{0,9}([^\n]{1,300})$", re.M | re.I),
    "py": re.compile(
        r"^[ \t]{0,40}(\w+)[ \t]{0,9}(?::[ \t]{0,9}[\w.]{1,40}[ \t]{0,9})?=(?!=)[ \t]{0,9}([^\n]{1,300})$", re.M
    ),
    "js": re.compile(r"\b(?:const|let|var)[ \t]{1,9}(\w+)[ \t]{0,9}=(?!=)[ \t]{0,9}([^\n;]{1,300})"),
}
_TAIL = r"((?:/[\w.-]{1,60}){0,9})/?"


def _kind(ext: str) -> str:
    return "sh" if ext in SHELL else "ps" if ext == ".ps1" else "py" if ext == ".py" else "js" if ext in JS else ""


def _folder(value: str, kind: str, here: str, known: dict[str, str | None]) -> str | None:
    """The folder that a value stands for, when it says so in one of the usual ways."""
    value = value.strip().rstrip(";").strip()

    def step(base: str | None, rest: str) -> str | None:
        return None if base is None else join(base, rest.strip("/") or ".")

    def var(name: str) -> str | None:
        return known.get(name.lower() if kind == "ps" else name)

    def parts(some: str) -> str:
        return "/".join(x for _, x in re.findall(r"""(['"])([^'"]*)\1""", some))

    many = r"""((?:\s{0,9},\s{0,9}(?:'[^'"\n]{0,60}'|"[^'"\n]{0,60}")){1,6})\s{0,9}"""
    if kind == "sh":
        if m := re.fullmatch(
            r'"?\$\(\s{0,9}cd\s{1,9}(?:--\s{1,9}|-P\s{1,9})?(.{1,150}?)\s{0,9}(?:>\s?/dev/null\s{1,9}(?:2>&1\s{1,9})?)?(?:&&|;)\s{0,9}pwd(?:\s-P)?\s{0,9}\)"?',
            value,
        ):
            value = m[1]
        if m := re.fullmatch(rf'"?{DIRNAME}"?{_TAIL}"?', value):
            return step(here, m[1])
        if m := re.fullmatch(rf'"?\$(?:(\w+)|\{{(\w+)\}})"?{_TAIL}"?', value):
            return step(var(m[1] or m[2]), m[3])
    elif kind == "ps":
        value = re.sub(r"^\(\s?(.*?)\s?\)$", r"\1", value)
        if m := re.fullmatch(r"\$\{?(\w+)\}?", value):
            return var(m[1])
        if re.fullmatch(
            r"Split-Path(?:\s-Parent|\s-Path){0,2}\s\$(?:MyInvocation\.MyCommand\.(?:Path|Definition)|PSCommandPath)(?:\s-Parent)?",
            value,
            re.I,
        ):
            return here
        if m := re.fullmatch(r"(?:Split-Path)(?:\s-Parent)?(?:\s-Path)?\s\$(\w+)(?:\s-Parent)?", value, re.I):
            return step(var(m[1]), "..")
        if m := re.fullmatch(
            r"(?:Resolve-Path\s\(?)?(?:Join-Path\s\$(\w+)\s['\"]?([\w./\\-]{1,80})['\"]?|\"\$(\w+)[\\/]([\w./\\-]{1,80})\")\)?",
            value,
            re.I,
        ):
            return step(var(m[1] or m[3]), (m[2] or m[4]).replace("\\", "/"))
    elif kind == "py":
        value = re.sub(r"^(?:str|os\.fspath)\((.*)\)$", r"\1", value)
        if m := re.fullmatch(
            r"(?:pathlib\.)?Path\(\s?__file__\s?\)(?:\.(?:resolve|absolute)\(\))?((?:\.parent)+|\.parents\[(\d)\])((?:\s?/\s?(?:'[^'\"\n]{0,60}'|\"[^'\"\n]{0,60}\")){0,6})",
            value,
        ):
            return step(here, "/".join([*[".."] * (int(m[2]) if m[2] else m[1].count(".parent") - 1), parts(m[3])]))
        if m := re.fullmatch(
            r"((?:(?:os\.)?path\.dirname\(|dirname\()+)(?:(?:os\.)?path\.(?:abspath|realpath)\(\s?__file__\s?\)|__file__)(\)+)",
            value,
        ):
            return step(here, "/".join([".."] * (m[1].count("dirname") - 1)))
        if m := re.fullmatch(r"(\w+)((?:\.parent)*)((?:\s?/\s?(?:'[^'\"\n]{0,60}'|\"[^'\"\n]{0,60}\")){0,6})", value):
            return step(var(m[1]), "/".join([*[".."] * m[2].count(".parent"), parts(m[3])]))
        if m := re.fullmatch(
            rf"(?:os\.)?(?:path\.)?(?:abspath\(|normpath\(|realpath\()?(?:os\.)?(?:path\.)?join\(\s?(\w+){many}\){{1,2}}",
            value,
        ):
            return step(var(m[1]), parts(m[2]))
    elif kind == "js":
        if re.fullmatch(
            r"(?:path\.)?dirname\(\s?(?:(?:url\.)?fileURLToPath\(\s?import\.meta\.url\s?\)|__filename|import\.meta\.filename)\s?\)",
            value,
        ):
            return here
        if m := re.fullmatch(
            r"(?:url\.)?fileURLToPath\(\s?new URL\(\s?['\"](\.[./\w-]{0,80})['\"]\s?,\s?import\.meta\.url\s?\)\s?\)",
            value,
        ):
            return step(here, m[1]) if m[1].endswith(("/", ".")) else None
        if m := re.fullmatch(r"(__dirname|import\.meta\.dirname|\w+)", value):
            return var(m[1])
        if m := re.fullmatch(rf"(?:path\.)?(?:join|resolve)\(\s?(__dirname|import\.meta\.dirname|\w+){many}\)", value):
            return step(var(m[1]), parts(m[2]))
    return None


def folders(t: Text) -> dict[str, str | None]:
    """The names in one script that stand for a folder of the repository. None: it is set, but to what cannot be told."""
    kind = _kind(t.ext)
    if not kind:
        return {}
    known: dict[str, str | None] = {
        "ps": {"psscriptroot": t.here},
        "js": {"__dirname": t.here, "import.meta.dirname": t.here},
    }.get(kind, {})
    seen: set[str] = set()
    for m in _SET[kind].finditer(t.text):
        name = m[1].lower() if kind == "ps" else m[1]
        got = _folder(m[2], kind, t.here, known)
        known[name] = got if name not in seen else None
        seen.add(name)
    return known


# ---- paths ----

_TOKEN = re.compile(r"[\w@~.+/\\-]+")
_JOINED = re.compile(r"""((?:(['"])[\w@.-]{1,80}(?:/[\w@.-]{1,80}){0,9}\2\s{0,9}[,/]\s{0,9}){1,9})(['"])$""")
_STARTS = re.compile(
    r"(?:\b(?:node|nodemon|tsx|ts-node|bun|deno|zx|jiti)(?:\s{1,3}(?:run|watch|--?[\w-]{1,30}(?:=\S{1,40})?)){0,4}\s{1,3})$"
)


def _command(t: Text, at: int) -> str:
    """What the line says before this place. In .json, only what the same string says."""
    line = t.text[max(t.line(at)[0], at - 2000) : at]
    return re.split(r'(?<!\\)"', line)[-1] if t.ext == ".json" else line


def elsewhere(t: Text, at: int) -> bool:
    """Does the line work in another folder?"""
    return bool(
        re.search(r"\bcd\s|--prefix|--dir|--cwd|\s-C\s|\bpushd\s|\bPush-Location\s|\bSet-Location\s", _command(t, at))
    )


def _place(tree: Tree, t: Text, said: str, at: int, known: dict[str, str | None]) -> tuple[str, str, int, str]:
    """(file, base, where its path begins, why not) for a path in a text that is no import. The file is empty when it cannot be told."""
    text, path = t.text, t.path
    before = text[max(0, at - 1) : at]
    if "//" in said.replace("\\", "/") and before == ":":
        return "", "", at, "is named in an address on the internet"
    said = re.sub(r"[\\/]+", "/", said) if "\\\\" in said else said.replace("\\", "/")
    base: str | None = None
    if t.ext in BATCH and before == "%" and said.lower().startswith("~dp0"):
        said, at, base = said[4:], at + 4, t.here
        if said.startswith("/"):
            said, at = said[1:], at + 1
    elif before in ("$", "%", ":") and "/" in said and not said.startswith("."):  # $ROOT/scripts/a.sh, $env:ROOT/…
        cut = said.index("/")
        name = said[:cut]
        base = known.get(name.lower() if t.ext == ".ps1" else name) if before == "$" else None
        said, at, before = said[cut:], at + cut, "}"
    elif said.startswith("/"):
        back = text[max(0, at - 120) : at]
        if m := re.search(
            (r"\$?" if t.ext == ".py" else r"\$") + r"\{([\w.]{1,60})\}\"?$|\$(\w{1,60})\"$", back
        ):  # "$ROOT"/scripts/a.sh, ${ROOT}/scripts/a.sh
            name = m[1] or m[2]
            base, before = known.get(name.lower() if t.ext == ".ps1" else name), "}"
        elif t.ext in SHELL and re.search(DIRNAME + r"\"?$", back):
            base, before = t.here, "}"
        elif re.search(r"[$%}]\w{0,60}[}%]?['\"]$", back):
            before = "}"
        elif re.search(r"\+\s{0,9}['\"`]$", back):  # ROOT + "/scripts/a.js"
            before = "}"
            if m := re.search(r"([\w.]{1,60})\s{0,9}\+\s{0,9}['\"`]$", back):
                base = known.get(m[1])
    hole = said.startswith("/")
    if hole:
        said, at = said[1:], at + 1
        if before not in ("}", ")", "%", ">") and not (
            before in ("", " ", "\n", "\t", "!") and path.rsplit("/", 1)[-1] in ROOTED
        ):
            return "", "", at, "is named with a path that begins at the top of a computer"
    if said.startswith("~") or not said:
        return "", "", at, "is named in the folder of a person"
    if base is None and not hole:
        base, at_parts = _beside(t, at, known)
        if at_parts is None:
            base = None
    if base is not None:
        whole = join(base, said)
        if whole in tree.files:
            return whole, base, at, ""
        return "", "", at, "is named with a path that leads nowhere from there"
    ends = said
    while ends.startswith(("./", "../")):
        ends = ends.split("/", 1)[1]
    like = tree.ending(ends)
    if hole:
        if len(like) != 1 or "/" not in ends or ends != said:
            return "", "", at, "has a path that is put together while the code runs"
        return like[0], like[0][: -len(ends)].rstrip("/"), at, ""
    found: dict[str, str] = {}
    for b in ["", *above(path)]:
        if (whole := join(b, said)) in tree.files:
            found.setdefault(whole, b)
    other = elsewhere(t, at)
    if other and (
        m := re.fullmatch(
            r"(?:.{0,40}\brun:\s{1,9})?\s{0,40}cd\s{1,9}([\w@./-]{1,200})\s{0,9}&&(?:(?!\bcd\s|\bpushd\s|--prefix|--dir|--cwd|\s-C\s)[^\n]){0,1900}",
            _command(t, at),
        )
    ):
        b = join(t.here if path.rsplit("/", 1)[-1] == "package.json" else "", m[1])  # “cd app && node a.js” says it all
        if b in tree.folders and (whole := join(b, said)) in tree.files:
            return whole, b, at, ""
    package = path.rsplit("/", 1)[-1] == "package.json"  # its scripts begin in its own folder
    if package and not other and (own := join(t.here, said)) in tree.files:
        return own, t.here, at, ""
    if len(found) == 1 and len(like) <= 1:
        ((whole, b),) = found.items()
        if "/" not in ends and b != "" and not other:
            return "", "", at, BARE
        return whole, b, at, ""
    if (
        not found and len(like) == 1 and "/" in ends and ends == said.removeprefix("./")
    ):  # “cd app && node scripts/a.js”
        return like[0], like[0][: -len(ends)].rstrip("/"), at, ""
    return (
        "",
        "",
        at,
        BARE
        if "/" not in ends
        else "has the same name as another file, and it is not clear which one is meant"
        if len(like) > 1
        else "is named with a path that leads nowhere from there",
    )


def _beside(t: Text, at: int, known: dict[str, str | None]) -> tuple[str | None, int | None]:
    """join(HERE, "a.js"), HERE / "sub" / "a.py", Join-Path $PSScriptRoot 'a.ps1': the folder that its last part begins at."""
    if not known and t.ext != ".py":
        return None, None
    back = t.text[max(0, at - 300) : at]
    middle = ""
    if j := _JOINED.search(back):
        middle = "/".join(x for _, x in re.findall(r"""(['"])([^'"]*)\1""", j[1]))
        back = back[: j.start()]
    if t.ext == ".ps1":
        m = re.search(
            r"Join-Path\s(?:-Path\s)?\$(\w{1,60})((?:\s(?:'[\w./\\-]{1,80}'|\"[\w./\\-]{1,80}\")){0,6})\s(?:-ChildPath\s)?['\"]?$",
            back,
            re.I,
        )
        name = m and m[1].lower()
        middle = "/".join(re.findall(r"[\w./-]+", m[2].replace("\\", "/"))) if m else ""
    elif t.ext == ".py" and (
        m := re.search(r"Path\(\s?__file__\s?\)(?:\.(?:resolve|absolute)\(\))?((?:\.parent)+)\s?/\s?['\"]?$", back)
    ):
        return join(t.here, "/".join([*[".."] * (m[1].count(".parent") - 1), middle]) or "."), at
    elif t.ext == ".py" and re.search(
        r"join\(\s?(?:os\.)?path\.dirname\((?:(?:os\.)?path\.(?:abspath|realpath)\(\s?__file__\s?\)|__file__)\),\s?['\"]?$",
        back,
    ):
        return join(t.here, middle or "."), at
    else:
        m = re.search(
            r"(?:\b(?:join|resolve|joinpath)\(\s{0,9}((?:import\.meta\.dirname)|\w{1,60})\s{0,9},|(?<![\w.)\]])(\w{1,60})\s{0,9}/)\s{0,9}['\"]?$",
            back,
        )
        name = m and (m[1] or m[2])
    if not name or known.get(name) is None or back[-1:] not in ("'", '"') and not middle and t.ext != ".ps1":
        return None, None
    return join(known[name], middle or "."), at


def _in_parts(tree: Tree, t: Text, at: int, end: int, said: str) -> str:
    """The file that join(ROOT, "scripts", "a.ts") and ROOT / "scripts" / "a.py" mean."""
    if t.text[end : end + 1] not in ("'", '"') or not (j := _JOINED.search(t.text[max(0, at - 300) : at])):
        return ""
    whole = "/".join([*(x for _, x in re.findall(r"""(['"])([^'"]*)\1""", j[1])), said])
    while whole.startswith(("../", "./")):
        whole = whole.split("/", 1)[1]
    like = tree.ending(whole)
    return like[0] if len(like) == 1 and "/" in whole else ""


def _called(text: str, at: int) -> bool:
    """Is this place between the brackets of a call that takes the name of a file or a module?"""
    back = text[max(0, at - 300) : at]
    began = max(
        back.rfind(f"{w}(")
        for w in (
            "join",
            "resolve",
            "require",
            "import",
            "joinpath",
            "import_module",
            "__import__",
            "run_module",
            "run_path",
        )
    )
    return began >= 0 and back.count("(", began) > back.count(")", began)


def _last_part(t: Text, at: int, end: int, p: str) -> bool:
    """Is “seed” the last part of a path in pieces, such as join(ROOT, 'scripts', 'seed')? It may mean seed.js."""
    text = t.text
    if not re.match(r"['\"`]\s{0,9}\)", text[end : end + 12]):
        return False
    if not _called(text, at):
        return False
    back = text[max(0, at - 300) : at]
    if j := _JOINED.search(back):
        near = [x for _, x in re.findall(r"""(['"])([^'"]*)\1""", j[1])][-1].rsplit("/", 1)[-1]
        return near in ("..", ".") or near == posixpath.dirname(p).rsplit("/", 1)[-1]
    return True


# ---- names that are put together ----

_HOLES = r"\$\{\{[^{}\n]{1,80}\}\}|\$\{[^{}\n]{1,60}\}|\$\([^()\n]{1,60}\)|\$\w{1,60}|\$[*@<^?]|\{[^{}\s]{0,60}\}|(?<=[\w/.\\-])\{[^{}\n]{0,60}\}|%[sd]|%[\w~]{1,40}%|%%?~?\w|\([^()\s]{0,80}\|[^()\s]{0,80}\)|\*{1,2}"
_HOLE = re.compile(_HOLES)
_PIECES = re.compile(r"(?:[\w@~/.\\-]+|" + _HOLES + ")+")
_FEW = re.compile(
    r"\$\{[^{}\n]{1,60}\}|\$\w{1,60}|%[sd]|\([^()\s]{0,80}\|[^()\s]{0,80}\)|\*{1,2}"
)  # in JavaScript and the like { } is code
_PLUS = re.compile(
    r"""(['"`])([\w@~/.\\-]{0,200})\1\s{0,9}\+(?:\s{0,9}[\w.$\[\]()]{1,60}\s{0,9}\+\s{0,9}(['"`])([\w@~/.\\-]{0,200})\3)?|\+\s{0,9}(['"`])([\w@~/.\\-]{1,200})\5"""
)


def _loop(t: Text, piece: str, known: dict[str, list[str]]) -> list[str]:
    """“for t in lint build; do bash scripts/$t.sh”: the names that this can be. Empty when it cannot be told."""
    if (
        t.ext not in SHELL | {"", ".yml", ".yaml", ".mk"}
        or "for " not in t.text
        or not (var := re.search(r"\$\{?([A-Za-z_]\w{0,60})\}?", piece))
        or len(_HOLE.findall(piece)) != 1
    ):
        return []
    if (name := var[1]) not in known:
        once = len(re.findall(rf"\bfor\s{{1,9}}{name}\b", t.text)) == 1 and not re.search(
            rf"\b{name}=|\bread\b[^\n]{{0,60}}\b{name}\b", t.text
        )
        loop = once and re.search(rf"\bfor\s{{1,9}}{name}\s{{1,9}}in\s{{1,9}}([\w.\- \t]{{1,2000}})(?:;|\n)", t.text)
        known[name] = loop[1].split() if loop else []
    return [piece.replace(var[0], x) for x in known[name]]


_EITHER = re.compile(r"\(([^()\s]{0,80}\|[^()\s]{0,80})\)")
_NAME = re.compile(r"[\w@~/.\\-]")


def _holed(text: str, holes: re.Pattern = _HOLE) -> list[tuple[int, str]]:
    """Every name with a part that is not known, and where it begins. Also one in such a part: $(cat scripts/$x.sh)."""
    out: list[tuple[int, str]] = []
    done = 0
    for hole in holes.finditer(text):
        a = hole.start()
        if a < done:
            continue
        while a > done and hole.start() - a < 200 and _NAME.match(text, a - 1):
            a -= 1
        piece = _PIECES.match(text, a)[0]
        done = max(a + len(piece), hole.end())
        if len(piece) > 400:
            continue
        if m := _EITHER.search(piece):  # scripts/(old|legacy) in an expression: each of them, and all that begins so
            out += [
                (a, y)
                for x in m[1].split("|")[:20]
                for more in ("", "%s")
                if "/" in (y := piece.replace(m[0], x) + more)
            ]
        elif _HOLE.sub("", piece):
            out.append((a, piece))
        out += [
            (a, x[0])
            for h in _HOLE.findall(piece)
            if len(h) > 5
            for x in _PIECES.finditer(h[2:-1])
            if _HOLE.sub("", x[0]) not in ("", x[0])
        ]
    return out


def _made(t: Text, targets: list[str], out: list[Hit]) -> None:
    """Which files could a name mean that this text puts together from parts? “\\0” is the part that is not known."""
    kinds: dict[str, list[int]] = defaultdict(list)
    lists: dict[str, list[str]] = {}
    whole = {posixpath.basename(p): p for p in targets}
    seen: dict[str, str] = {}
    for at, piece in _holed(t.text, _FEW if t.ext in work.C_LIKE else _HOLE):
        if piece not in seen:
            seen[piece] = ""
            some = _loop(t, piece, lists) if _HOLE.search(piece) else [re.sub(r"\\+\.", ".", piece)]
            for x in some:
                if (p := whole.get(re.sub(r"[\\/]+", "/", x).rsplit("/", 1)[-1])) and not t.talk(at):
                    out.append(Hit(t.path, at, at + 1, p, "stop", why=PUT_TOGETHER))
            if not some:
                if any(
                    h.strip("*") for h in _HOLE.findall(piece)
                ):  # else it is a pattern such as *.py, and patterns() looks at those
                    seen[piece] = _HOLE.sub("\0", piece)
        if (x := seen[piece]) and len(kinds[x]) < 100:
            kinds[x].append(at)
    if t.ext in work.CODE:
        for m in _PLUS.finditer(t.text):
            kinds[f"{m[2]}\0{m[4] or ''}" if m[2] is not None else f"\0{m[6]}"].append(m.start())
    forms: dict[tuple, int] = {}
    places = {posixpath.basename(posixpath.dirname(p)) for p in targets}
    loads = t.ext in work.CODE and bool(
        re.search(r"\brequire\(|import_module|__import__|\brunpy\b|\bimport\(|\b(?:join|resolve)\(", t.text)
    )
    names = {
        p: (
            n,
            posixpath.splitext(n)[0],
            [n, *([posixpath.splitext(n)[0] + ".js"] if n.endswith((".ts", ".tsx")) else [])],
        )
        for p in targets
        for n in [posixpath.basename(p)]
    }
    for k, places_ in kinds.items():
        k = re.sub(r"\\+\.", ".", k)
        *up, last = re.sub(r"[\\/]+", "/", k).strip("^").split("/")
        if "\0" not in last or not up and not re.search(r"\w", last):
            continue
        if not up and posixpath.splitext(last)[1].lower() not in work.CODE | {".\0"}:
            places_ = [
                a for a in places_ if loads and _called(t.text, a)
            ]  # else it is a word with something behind it, and no name of a file
        literal = []
        for x in reversed(up):
            if "\0" in x:
                break
            literal.insert(0, x)
        near = posixpath.normpath("/".join(x for x in literal if x not in ("", "~")) or ".")
        while near.startswith("../"):
            near = near[3:]
        near = "" if near in (".", "..") else near
        if near and near.rsplit("/", 1)[-1] not in places:
            continue
        if not near and not last.strip("\0"):
            places_ = [a for a in places_ if loads and _called(t.text, a)]
        pieces, end = last.split("\0"), posixpath.splitext(last)[1]
        fits = [
            p
            for p, (_, stem, some) in names.items()
            if any(work._fits(pieces, n) for n in some) or ("\0" in end or not end) and work._fits(pieces, stem)
        ]
        if fits and (at := next((a for a in places_ if not t.talk(a)), None)) is not None:
            forms.setdefault(
                (last, near, k.startswith(("./", "../")) and "\0" not in "".join(up), "/".join(up), tuple(fits)), at
            )
    if not forms:
        return
    words, near_by = None, None

    def quoted() -> set[str]:
        return {
            f"/{m[1]}"
            for m in re.finditer(r"""(?<=["'`/=])([\w@.-]{1,100})/?(?=["'`\n;])""", t.text)
            if not t.talk(m.start())
        }

    def said() -> set[str]:
        """All words of it. With its ending a name is a path, and those are looked at already, as are imports."""
        text = t.text
        if t.ext in IMPORTS:
            text = _IMPORT.sub(lambda m: " " * len(m[0]), text)
        return {m[0] for m in re.finditer(r"[\w-]+(?:\.\w+)?", text) if not t.talk(m.start())}

    for p in targets:
        d, stem = posixpath.dirname(p), names[p][1]
        for (last, near, relative, up, fits), at in forms.items():
            end = posixpath.splitext(last)[1]
            if p not in fits:
                continue
            if near:
                if not (d == near or d.endswith("/" + near)):
                    continue
            elif relative:
                if d not in {join(t.here, up), join("", up)}:
                    continue
            elif sum(map(str.isalnum, re.sub(r"test|spec|e2e|\0", "", posixpath.splitext(last)[0], flags=re.I))) < 4:
                if p == t.path:
                    continue
                if end.lower() in work.CODE:  # join(DIR, name + ".js"), and it speaks of that folder
                    near_by = quoted() if near_by is None else near_by
                    if d == t.here or f"/{posixpath.basename(d)}" in near_by:
                        out.append(Hit(t.path, at, at + 1, p, "stop", why=PUT_TOGETHER))
                        break
                if last.strip("\0") == "" and not re.search(r"[-_\d]", stem):
                    continue
                words = (
                    said() if words is None else words
                )  # nothing to go by: then it counts when the rest of the name is in this text too
                if stem not in words:
                    continue
            out.append(Hit(t.path, at, at + 1, p, "stop", why=PUT_TOGETHER))
            break


# ---- programs that go through a folder ----

_CALLS = r"\b(?:readdir|readdirSync|opendir|opendirSync|listdir|scandir|iterdir|i?glob|globSync|listSync|fg|iter_modules|walk_packages|context|requireDir|require_dir|autoload)\s{0,9}\("
_LISTS = re.compile(_CALLS)
_LISTS_SH = re.compile(
    _CALLS
    + r"|(?<![\w$.-])(?:[Gg]et-[Cc]hild[Ii]tem|gci|GCI|dir|DIR|ls|LS)\b(?!\s?=)|\bfind\s|\bfor\s{1,9}\w{1,60}\s{1,9}in\s"
)


def _lists(t: Text, targets: list[str], out: list[Hit]) -> None:
    """What goes through one folder finds nothing in a folder that is in it. What goes through all of them finds a file at its new place too."""
    text, shell = t.text, t.ext not in work.CODE - SHELL - {".ps1"}
    calls: dict[
        tuple[str, str, str], int
    ] = {}  # what it is given, its name, and the one file it looks for if that is certain
    for m in (_LISTS_SH if shell or t.ext == ".ps1" else _LISTS).finditer(text):
        a, b = t.line(m.start())
        if t.talk(m.start()):
            continue
        rest = text[m.end() : min(b, m.end() + 300)]
        word, only = m[0].split()[0].rstrip("( ").lower(), ""
        if m[0].endswith("("):
            if word in ("context", "autoload") and "require." not in text[max(0, m.start() - 9) : m.start()]:
                continue
            depth = 1
            for i, c in enumerate(rest):
                depth += (c == "(") - (c == ")")
                if depth == 0:
                    more, rest = rest[i : i + 1], rest[:i]
                    break
            else:
                more = ""
            if re.match(r"\s{0,9}[fr]?['\"`](?:\./)?\*\*/", rest) or re.search(r"recursive\s?[:=]\s?true", rest, re.I):
                continue
            # root.glob(depth + "/train.log") looks for this one name, whatever comes before it. Only when nothing else is in the call.
            if (
                more
                and word in ("glob", "iglob", "globsync", "fg")
                and (
                    one := re.fullmatch(
                        r"\s{0,9}(?:[\w.]{1,60}\s{0,9}\+\s{0,9})?[fr]?['\"`][^'\"`\n{},]{0,200}/([\w@-]{1,100}\.\w{1,8})['\"`]\s{0,9}",
                        rest,
                    )
                )
            ):
                only = one[1]
            if word in ("glob", "iglob", "iterdir") and more is not None:  # Path(…).glob(…): the folder is before it
                rest = text[max(a, m.start() - 160) : m.start()] + rest
        elif word in ("get-childitem", "gci", "dir", "ls"):
            if t.ext == ".ps1":
                if re.search(r"-Recurse|-r\b", rest, re.I):
                    continue
            elif (
                not shell
                or word == "dir"
                and t.ext not in BATCH
                or word in ("gci", "get-childitem")
                or not re.match(r"\s{1,9}[\"'$.\w/-]", rest)
            ):
                continue
        elif word == "find":
            if not shell or "-maxdepth" not in rest:
                continue
        elif not shell or "*" not in rest:
            continue
        calls.setdefault((rest, word, only), m.start())
        if len(calls) > 500:  # no person wrote that. Then it could be about any folder
            calls = {("", "", ""): m.start()}
            break
    if not calls:
        return
    words = lru_cache(1)(lambda: _speaks_of(t))
    for p in targets:
        d, name = posixpath.split(p)
        folder = d.rsplit("/", 1)[-1]
        if (at := _goes_through(t, d, folder, name, calls, words)) >= 0:
            out.append(Hit(t.path, at, at + 1, p, "stop", why=GOES_THROUGH))


def _speaks_of(t: Text) -> set[str]:
    """The words that stand alone in quotes or between bars, and what it brings in. One of them may be the folder."""
    loose = r"\s" if t.ext not in work.CODE - SHELL else ""
    quoted = {
        m[1]
        for m in re.finditer(rf"""(?<=["'`/{loose}])([\w@.-]{{1,100}})/?(?=["'`{loose}])""", t.text)
        if not t.talk(m.start())
    }
    return quoted | {
        w
        for x in re.findall(r"^[ \t]{0,40}(?:import|from)\s{1,9}([^\n]{1,200})", t.text, re.M)
        for w in re.findall(r"\w+", x)
    }


def _goes_through(
    t: Text, d: str, folder: str, name: str, calls: dict[tuple[str, str, str], int], words: Callable[[], set[str]]
) -> int:
    """Where it goes through this folder, or -1."""
    for (rest, word, only), at in calls.items():
        if only and only != name:
            continue
        said = [
            x or y
            for x, y in re.findall(r"""['"`]([^'"`\n]{0,200})['"`]|((?:[\w@~.*{}\[\]?-]*/)+[\w@~.*{}\[\]?-]*)""", rest)
        ]
        said = [
            x
            for x in said
            if re.fullmatch(r"[\w@~./\\*{},\[\]?$()-]+", x) and not re.fullmatch(r"utf-?8|\.{1,2}/?|-+\w*", x, re.I)
        ]
        stars = [x for x in said if "*" in x.replace("\\", "/").rsplit("/", 1)[-1]]
        if stars and not any(
            match(re.sub(r"\$\{?\w*\}?", "*", x.replace("\\", "/").rsplit("/", 1)[-1]), name) in (True, None)
            for x in stars
        ):
            continue  # it looks for other names
        if (
            not stars
            and word in ("glob", "iglob", "globsync", "fg")
            and said
            and re.fullmatch(r"[\w@.-]*\.\w{1,8}", x := said[-1].rsplit("/", 1)[-1])
            and x != name
        ):
            continue  # and here for one other name
        if folder and re.search(rf"(?<![\w-]){re.escape(folder)}(?![\w-])", rest):
            return at
        if any(
            "/" not in x.replace("\\", "/") for x in stars
        ):  # glob('*.py' if all else 'jobs/main.py'): the second is a file, and not where the first one looks
            said = [x for x in said if x in stars or not re.search(r"[/\\][^/\\]*\.\w{1,8}$", x)]
        places = [
            x
            for x in (
                x.replace("\\", "/").rsplit("/", 1)[0]
                if x in stars and "/" in x.replace("\\", "/")
                else ""
                if x in stars
                else x
                for x in said
            )
            if x.strip("./")
        ]
        if places:
            if folder and any(
                x.rstrip("/").rsplit("/", 1)[-1] == folder
                or x.rstrip("/").endswith("*")
                and {y for y in x.split("/") if re.fullmatch(r"[\w@.-]+", y)} <= {".", "..", *d.split("/")}
                or "$" in x.rstrip("/").rsplit("/", 1)[-1]
                and d == t.here
                for x in places
            ):
                return at
            continue
        if d == t.here:
            return at
        if folder and folder in words():
            return at
    return -1


# ---- modules of Python ----


class Module:
    """What one file of Python brings in: (dots, module, names, where the statement begins and ends)."""

    def __init__(self, text: str):
        self.froms: list[tuple[int, str, list[str], int, int]] = []
        self.plain: list[tuple[str, str]] = []  # (module, the name it gets or "")
        self.strings: list[str] = []
        self.docs: list[tuple[int, int]] = []  # where a text for people begins and ends
        self.good = len(text) <= 1_000_000
        if not self.good:
            return
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                tree = ast.parse(text.removeprefix("\ufeff"))
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            self.good = False
            return
        lines = (
            text.splitlines(keepends=True)
            if not re.search(r"[\f\v\x1c-\x1e\x85\u2028\u2029]", text)
            else re.split(r"(?<=\n)", text)
        )
        starts, at = [], 0
        if text.startswith("\ufeff"):
            lines[0], at = lines[0][1:], 1
        for line in lines:
            starts.append(at)
            at += len(line)

        def place(row: int, col: int) -> int:
            line = lines[row - 1]
            return starts[row - 1] + (col if line.isascii() else len(line.encode()[:col].decode("utf-8", "ignore")))

        for n in ast.walk(tree):
            if (
                isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                and n.body
                and isinstance(n.body[0], ast.Expr)
                and isinstance(n.body[0].value, ast.Constant)
                and isinstance(n.body[0].value.value, str)
            ):
                x = n.body[0]
                self.docs.append((place(x.lineno, x.col_offset), place(x.end_lineno, x.end_col_offset)))
            if isinstance(n, ast.ImportFrom):
                self.froms.append(
                    (
                        n.level,
                        n.module or "",
                        [x.name for x in n.names],
                        place(n.lineno, n.col_offset),
                        place(n.end_lineno, n.end_col_offset),
                    )
                )
            elif isinstance(n, ast.Import):
                self.plain += [(x.name, x.asname or "") for x in n.names]
            elif isinstance(n, ast.Constant) and isinstance(n.value, str) and len(n.value) < 5000:
                self.strings.append(n.value)
        self.docs.sort()

    def first(self) -> set[str]:
        """The first word of all that it brings in from elsewhere."""
        return {m.split(".")[0] for m, _ in self.plain} | {m.split(".")[0] for level, m, *_ in self.froms if not level}

    def bound(self) -> set[str]:
        return {a or m.split(".")[0] for m, a in self.plain} | {x for *_, names, _, _ in self.froms for x in names}


@lru_cache(512)
def module(text: str) -> Module:
    return Module(text)


def _known(tree: Tree, name: str) -> list[str]:
    """The files that a module such as app.jobs.daily can be, wherever its first folder is."""
    return tree.ending(name.replace(".", "/") + ".py")


_DOTTED = re.compile(r"(?<![\w./\\-])[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+")


class _Modules:
    """Modules of Python, in whatever file they are named."""

    def __init__(self, tree: Tree, t: Text, stems: dict[str, list[str]], out: list[Hit]) -> None:
        self.tree, self.t, self.stems, self.out = tree, t, stems, out
        self.mine = {p for ps in stems.values() for p in ps if p.endswith(".py")}
        self.whole: set[str] = set()  # brought in as “import scripts.check_a”, and named like that in the code
        self.bound: set[str] = set()

    def like(self, name: str) -> tuple[list[str], set[str]]:
        """The files that this name can mean, and which of them may move."""
        like = _known(self.tree, name)
        return like, set(like) & self.mine

    def stop(self, some, why: str, a: int = 0, b: int = 0) -> None:
        self.out.extend(Hit(self.t.path, a, b, p, "stop", why=why) for p in some if p != self.t.path)

    def hit(self, a: int, b: int, p: str, how: str, base: str = "") -> None:
        self.out.append(Hit(self.t.path, a, b, p, how, base))

    # ---- in Python itself ----

    def python(self, mod) -> None:
        self.bound = mod.bound()
        for name, _ in mod.plain:
            self._import(name)
        for level, name, names, a, b in mod.froms:
            self._from(level, name, names, a, b)
        for s in mod.strings:
            self._string(s)

    def unreadable(self) -> None:
        for m in re.finditer(r"\w+", self.t.text):
            self.stop(
                [p for p in self.stems.get(m[0], ()) if p in self.mine],
                "may be brought in by a Python file that cannot be read",
                m.start(),
                m.end(),
            )

    def _import(self, name: str) -> None:
        like, some = self.like(name)
        if not some:
            return
        if "." not in name:
            at = re.search(rf"\bimport\b[^\n]{{0,300}}?\b{re.escape(name)}\b", self.t.text)
            self.stop(some, BARE_MODULE, *(at.span() if at else (0, 0)))
        elif len(like) > 1:
            self.stop(some, UNCLEAR)
        else:
            self.whole.add(name)

    def _from(self, level: int, name: str, names: list[str], a: int, b: int) -> None:
        """from … import …, with as many dots as level."""
        head = re.match(r"from[ \t]{0,99}(\.{0,20})((?!import\b)[\w.]{0,300})", self.t.text[a:b])
        as_said = head and head[1].count(".") == level and head[2] == name
        into = name.replace(".", "/")
        if level:
            base = join(self.t.here, "/".join([".."] * (level - 1)) or ".")
            if base is None:
                return
            into = posixpath.join(base, into) if name else base

        def named(path: str, dotted: str) -> tuple[list[str], set[str]]:
            if not level:
                return self.like(dotted)
            like = [path] if path in self.tree.files else []
            return like, set(like) & self.mine

        like, some = named(f"{into}.py", name)
        if some and not as_said:
            self.stop(some, "cannot be named in the way it is there", a, b)
        elif some and len(like) > 1:
            self.stop(some, UNCLEAR, a, b)
        elif some and level:
            self.hit(a + head.start(1), a + head.end(2), like[0], "dotted")
        elif some and "." not in name:
            self.stop(some, BARE_MODULE, a, b)
        elif some:
            self.hit(a + head.start(2), a + head.end(2), like[0], "dots", _above(like[0], name))
        for x in names:
            if x == "*" and not level:
                continue
            like, some = named(posixpath.join(into, f"{x}.py").removeprefix("/"), f"{name}.{x}")
            if some and (len(names) > 1 or len(like) > 1 or not as_said):
                self.stop(some, TOGETHER, a, b)
            elif some:
                self.hit(
                    a + head.start(1 if level else 2),
                    a + head.end(2),
                    like[0],
                    "from",
                    "" if level else _above(like[0], f"{name}.{x}"),
                )

    def _string(self, s: str) -> None:
        text, path = self.t.text, self.t.path
        if path.endswith("__init__.py") and s in self.stems:  # __all__ = ["check_a"]
            self.stop([p for p in set(self.stems[s]) & self.mine if posixpath.dirname(p) == self.t.here], TOGETHER)
        if (
            "import" in s
            or s in self.stems
            and re.search(r"import_module|__import__|runpy|spec_from_file|run_module|py_modules|hiddenimports", text)
        ):
            for w in set(re.findall(r"\w+", s)) & set(self.stems):
                if s == w or re.search(
                    rf"\bimport\b[^\n]{{0,300}}\b{w}\b|\bfrom\s{{1,9}}[\w.]{{0,200}}\b{w}\s{{1,9}}import\b", s
                ):
                    self.stop(set(self.stems[w]) & self.mine, PUT_TOGETHER)

    # ---- in any file ----

    def dotted(self, heads: list[tuple[int, int]]) -> None:
        """scripts.check_a. heads: where Python says from … import, which was read already."""
        text, stems = self.t.text, self.stems
        for m in _DOTTED.finditer(text):
            if heads and (i := bisect_right(heads, (m.start(), len(text)))) and m.start() < heads[i - 1][1]:
                continue
            parts = m[0].split(".")
            for n in range(len(parts), 1, -1):  # the longest name that means a file
                if parts[n - 1] in stems and self.like(name := ".".join(parts[:n]))[1]:
                    self._one_dotted(name, parts[0], m.start())
                    break

    def _one_dotted(self, name: str, first: str, a: int) -> None:
        t, text, b = self.t, self.t.text, a + len(name)
        like, some = self.like(name)
        quoted, back = text[max(0, a - 1) : a] in ("'", '"', "`"), text[max(0, a - 40) : a]
        started = bool(re.search(r"(?:^|[\s\"'])-m[\s\"',]{1,9}$", back))
        called = (
            started
            or bool(re.match(r":[A-Za-z_]", text[b : b + 2]))
            or bool(re.search(r"\b(?:patch|import_module|run_module)\(\s{0,9}['\"]$|-c\s['\"](?:from|import)\s$", back))
        )
        base = _above(like[0], name)
        clear = len(like) == 1 and not t.long(a)
        if t.ext == ".py" and not quoted and not started:
            if name in self.whole:
                self.hit(a, b, like[0], "dots", base)
            elif first in self.bound and not t.talk(a):
                self.stop(some, TOGETHER, a, b)
        elif t.talk(a):
            if clear and (called or base == ""):
                self.hit(a, b, like[0], "dots", base)
        elif called and clear:
            self.hit(a, b, like[0], "dots", base)
        elif quoted or t.ext not in work.C_LIKE:
            self.stop(some, PUT_TOGETHER, a, b)

    def bare(self) -> None:
        """Its bare name: python -m check_a, server:app, python -c "from scripts import check_a"."""
        t, text = self.t, self.t.text
        for m in re.finditer(
            r"(?:^|[\s\"'])-m[\s\"',]{1,9}(\w+)(?![\w.])|(?<![\w./:-])(\w+):[A-Za-z_]\w*(?![\w:/])", text
        ):
            w = m[1] or m[2]
            if (
                w in self.stems
                and not t.talk(m.start())
                and (m[1] or t.ext not in work.CODE - SHELL - {".py", ".ps1"} | {".css", ".scss", ".html"})
            ):
                self.stop(set(self.stems[w]) & self.mine, BARE_MODULE, m.start(), m.end())
        if t.ext == ".py":
            return
        for m in re.finditer(r"-c\b" if t.ext in work.C_LIKE else r"\bimport\s|\bpy_modules\b|\bhiddenimports\b", text):
            if t.talk(m.start()):
                continue
            a, b = t.line(m.start())
            for w in set(
                re.findall(r"(?<![\w.])\w+(?![\w.])", text[max(a, m.start() - 300) : min(b, m.end() + 600)])
            ) & set(self.stems):
                self.stop(
                    set(self.stems[w]) & self.mine, BARE_MODULE if m[0] != "-c" else PUT_TOGETHER, m.start(), m.end()
                )


def _above(path: str, name: str) -> str:
    """The folder that a module is named from: tools for tools/scripts/a.py, when it is called scripts.a."""
    return path[: -len(name) - 3].rstrip("/")


def _python(tree: Tree, t: Text, stems: dict[str, list[str]], out: list[Hit]) -> None:
    look = _Modules(tree, t, stems, out)
    if not look.mine:
        return
    heads: list[tuple[int, int]] = []
    if t.ext == ".py":
        mod = module(t.text)
        if not mod.good:
            return look.unreadable()
        look.python(mod)
        heads = sorted((a, b) for *_, a, b in mod.froms)
    look.dotted(heads)
    look.bare()


def _loaded(t: Text, targets: list[str], out: list[Hit]) -> None:
    """import_module("scripts." + name) and f"scripts.{name}" can mean every module in that folder."""
    if not re.search(r"import_module|__import__|\brunpy\b|['\"]-m['\"]", t.text):
        return
    for m in re.finditer(r"""['"]([\w.]{0,200})\.(?:['"]\s{0,9}(?:\+|%)|\{|%s)""", t.text):
        into = m[1].replace(".", "/")
        for p in targets:
            d = posixpath.dirname(p)
            if p.endswith(".py") and p != t.path and (d == into or d.endswith("/" + into) or not into and d == t.here):
                out.append(Hit(t.path, m.start(), m.end(), p, "stop", why=PUT_TOGETHER))


# ---- all of it ----


def find(
    tree: Tree,
    targets: list[str],
    progress: Progress = lambda **_: None,
    cancelled: Callable[[], bool] = lambda: False,
    only: set[str] | None = None,
) -> list[Hit]:
    """Every place that has the name of one of these files, and how it is to be read. only: look in these files alone."""
    names: dict[str, list[str]] = defaultdict(list)  # with the ending
    stems: dict[str, list[str]] = defaultdict(list)  # without, as imports have it
    for p in targets:
        name = p.rsplit("/", 1)[-1]
        names[name].append(p)
        stem, ext = posixpath.splitext(name)
        stems[stem].append(p)
        if ext in (".ts", ".tsx", ".mts", ".cts"):
            names[stem + {".ts": ".js", ".tsx": ".js", ".mts": ".mjs", ".cts": ".cjs"}[ext]].append(p)
    low = {n.lower(): ps for n, ps in names.items()}
    short = {s.lower() for s in stems}
    places = {posixpath.dirname(p) for p in targets}
    bits = {w for s in short for w in re.split(r"[-_.\d]+", s) if len(w) > 2} | {
        posixpath.basename(d).lower() for d in places if d
    }  # a name that is put together has at least one of these in one piece
    bits |= {s for s in short if not any(w in s for w in bits)}
    keys = set(low) | short
    out: list[Hit] = []
    for path, leads in tree.links.items():
        for p in targets:
            if posixpath.basename(leads.replace("\\", "/")).lower() == posixpath.basename(p).lower():
                out.append(Hit(path, 0, 0, p, "stop", why="is what a link in the repository leads to"))
    for path, raw in tree.odd.items():
        for name, ps in names.items():
            if name.encode() in raw:
                out += [
                    Hit(path, 0, 0, p, "stop", why="is named in a file with letters that cannot be read") for p in ps
                ]
    for i, (path, text) in enumerate(tree.texts.items()):
        if only is not None and path not in only:
            continue
        if i % 100 == 0 or len(text) > 100_000:
            if cancelled():
                raise Cancelled
            progress(stage="Looking who names them", done=i, total=len(tree.texts), at=path)
        t = Text(path, text)
        if t.docs and (
            tools._FOREIGN & set(path.lower().split("/")[:-1]) - {"fixtures", "testdata"} or PAST.search(path)
        ):
            continue
        some: list[Hit] = []
        small = text.lower()
        if any(s in small for s in short):
            _paths(tree, t, names, stems, low, keys, cancelled, some)
            _python(tree, t, stems, some)
        if t.ext == ".py":
            _loaded(t, targets, some)
        if not t.docs:
            if t.here in places or any(w in small for w in bits):
                _made(t, targets, some)
            if t.ext in work.CODE | BATCH | {".ipynb", ".vue", ".svelte", ".astro"} or work._user(path, t.ext) in (
                "ci",
                "run",
            ):
                _lists(t, targets, some)
        if t.ext == ".ipynb":
            for h in some:
                h.how, h.why = "stop", "is named in a notebook"
        out += some
    return out


def _paths(
    tree: Tree,
    t: Text,
    names: dict[str, list[str]],
    stems: dict[str, list[str]],
    low: dict[str, list[str]],
    keys: set[str],
    cancelled: Callable[[], bool],
    out: list[Hit],
) -> None:
    text, path, ext = t.text, t.path, t.ext
    spans = sorted((a, b, spec) for a, (b, spec) in imports(text, ext).items())
    begins = [a for a, _, _ in spans]
    known: dict[str, str | None] | None = None
    docker = "dockerfile" in path.rsplit("/", 1)[-1].lower() or path.endswith("Containerfile")

    def stop(some, a: int, b: int, why: str) -> None:
        out.extend(Hit(path, a, b, p, "stop", why=why) for p in some)

    for count, m in enumerate(_TOKEN.finditer(text)):
        if count % 50_000 == 49_999 and cancelled():
            raise Cancelled
        raw = m[0].rstrip("@~.+/\\")
        at, end = m.start(), m.start() + len(raw)
        said = raw.replace("\\", "/")
        last = said.rsplit("/", 1)[-1]
        if last.lower() not in keys:
            if (
                "\\." in raw
                and (plain := re.sub(r"\\+([./-])", r"\1", raw).rsplit("/", 1)[-1]).lower() in low
                and not t.talk(at)
            ):
                stop(low[plain.lower()], at, end, "is named in a pattern")
            elif "+" in last and last.rsplit("+", 1)[-1].lower() in low and not t.talk(at):
                stop(low[last.rsplit("+", 1)[-1].lower()], at, end, PUT_TOGETHER)
            elif ext in BATCH and last.lower().startswith("~dp0") and last[4:].lower() in low:
                last = last[4:]
            else:
                continue
            if last.lower() not in keys:
                continue
        some = names.get(last)
        if not some and last.lower() in low:
            if last not in tree.named and not t.talk(at, end):
                stop(low[last.lower()], at, end, "is named with other capital letters")
            continue
        i = bisect_right(begins, at) - 1
        if i >= 0 and at < spans[i][1]:
            _an_import(tree, t, spans[i], end, last, some or stems.get(last, []), out)
            continue
        talk = t.talk(at, end)
        if not some:  # only its name without the ending
            if last in stems and not talk:
                _no_ending(tree, t, stems[last], said, last, at, end, out)
            continue
        if path in some and "/" not in said:
            continue  # it says its own name, and that stays
        if "node_modules/" in said:
            continue
        if t.long(at) and not t.docs:
            stop(some, at, end, "is named in a line that is too long to read")
            continue
        if known is None:
            known = folders(t)
        whole, base, begin, why = _place(tree, t, raw, at, known)
        if whole in some:
            out.append(Hit(path, begin, end, whole, "path", base))
        elif whole or talk:
            continue  # another file of that name, or nothing is started from here
        elif parts := _in_parts(tree, t, at, end, said):
            if parts in some:
                out.append(Hit(path, at, end, parts, "parts"))
        elif "internet" in why:
            stop([p for p in some if said.endswith("/" + p)], at, end, why)
        elif (
            docker
            and "computer" in why
            and all(
                re.search(rf"^(?:COPY|ADD)\s[^\n]{{0,300}}(?<![\w/]){re.escape(p)}\s", text, re.M | re.I) for p in some
            )
        ):
            continue  # it was copied to there, one line up, and that line is followed
        else:
            stop(some, at, end, why)


def _an_import(
    tree: Tree, t: Text, span: tuple[int, int, str], end: int, last: str, some: list[str], out: list[Hit]
) -> None:
    begin, close, spec = span
    if end != close and t.text[end] not in "?#":
        return  # the name of a folder on the way
    spec = spec[: end - begin]
    if spec.startswith("."):
        got = imported(tree, t.path, spec)
        if got in some:
            out.append(Hit(t.path, begin, end, got, "import"))
        elif (
            got is None
            and t.ext in JS
            and (
                built := [
                    p
                    for p in some
                    if posixpath.splitext(p)[1] in (".ts", ".tsx", ".mts", ".cts") and posixpath.splitext(spec)[1]
                ]
            )
        ):
            out.extend(
                Hit(t.path, begin, end, p, "stop", why="is started from the place where a build puts it") for p in built
            )
    elif spec.startswith(("package:", "/")) or "/" in spec and not spec.startswith(("node:", "http")):
        rest = posixpath.splitext(spec.split("/", 1)[1])[0]
        out.extend(
            Hit(t.path, begin, end, p, "stop", why="is brought in under a short name, such as @/ or package:")
            for p in some
            if f"/{posixpath.splitext(p)[0]}".endswith("/" + rest)
        )
    elif t.ext == ".dart" and ":" not in spec and (got := imported(tree, t.path, "./" + spec)) in some:
        out.append(Hit(t.path, begin, end, got, "import"))


def _no_ending(tree: Tree, t: Text, some: list[str], said: str, last: str, at: int, end: int, out: list[Hit]) -> None:
    """“node tools/cli”, join(ROOT, "tools", "cli") and DIR + "/cli" can all mean tools/cli.js."""
    text = t.text
    before = text[at - 1 : at] if at else ""
    quoted = before in ("'", '"', "`") and text[end : end + 1] == before
    if (
        "/" in said
        and said[0] not in "/~"
        and before in ("", " ", '"', "'")
        and _STARTS.search(text[max(0, at - 200) : at])
        and not elsewhere(t, at)
    ):
        base = t.here if t.path.rsplit("/", 1)[-1] == "package.json" else ""
        whole = join(base, said)
        like = [p for e in JS if (p := f"{whole}{e}") in tree.files]
        if len(like) == 1 and whole not in tree.folders:
            if like[0] in some:
                out.append(Hit(t.path, at, end, like[0], "path", base))
            return
    for p in some:
        if p == t.path:
            continue
        stem = posixpath.splitext(p)[0]
        ends = said.lstrip("./~")
        if "/" in said:
            more = "/" in ends and (
                stem == ends
                or stem.endswith("/" + ends)
                or any(join(b, said.lstrip("/")) == stem for b in ["", *above(t.path)])
            )
            open_ = "/" not in ends and (
                said.startswith(("./", "../"))
                and (join(t.here, said) == stem or join("", said) == stem)
                or said.startswith("/")
                and (
                    before in ("}", ")", "%")
                    or bool(re.search(r"\+\s{0,9}['\"`]$|\$\{?\w{1,60}\}?['\"]$", text[max(0, at - 80) : at]))
                )
            )
            first = said.split("/", 1)[0]
            var = (
                before == "$"
                and said.count("/") >= 1
                and (stem == said[len(first) + 1 :] or stem.endswith("/" + said[len(first) + 1 :]))
            )
            if more or open_ or var:
                out.append(Hit(t.path, at, end, p, "stop", why="is named without its ending"))
        elif quoted and t.ext in work.CODE and _last_part(t, at, end, p):
            out.append(Hit(t.path, at, end, p, "stop", why="is named without its ending"))
        elif posixpath.splitext(p)[1] in JS and _STARTS.search(text[max(0, at - 200) : at]):
            out.append(Hit(t.path, at, end, p, "stop", why="is named without its ending"))


# ---- patterns ----

GLOB = re.compile(r"[\w@~./\\{},?!\[\]*+-]+")
_STAR = re.compile(r"[\w./\\\]}?*]\*|\*[\w./\\\[{?]")
_OF_GLOB = set("@~./\\{},?![]*+-_")


def globs(text: str) -> list[tuple[int, str]]:
    """All that looks like a pattern with a star, and where it begins."""
    out, done = [], 0
    for m in _STAR.finditer(text):
        a = m.start()
        if a < done:
            continue
        while a > done and m.start() - a < 300 and (text[a - 1].isalnum() or text[a - 1] in _OF_GLOB):
            a -= 1
        got = GLOB.match(text, a)
        done = got.end() if got else m.end()
        if got and len(got[0]) < 500:
            out.append((a, got[0]))
    return out


def braces(glob: str) -> list[str] | None:
    """a/{b,c}.py is a/b.py and a/c.py. None: more than a person writes, or not closed."""
    out = [glob]
    for _ in range(5):
        if not any("{" in g for g in out):
            return out
        new = []
        for g in out:
            if m := re.search(r"\{([^{}]*)\}", g):
                new += [g[: m.start()] + x + g[m.end() :] for x in m[1].split(",")]
            else:
                new.append(g)
        if len(new) > 64 or new == out:
            return None
        out = new
    return None


@lru_cache(4096)
def _bits(part: str) -> tuple[tuple[str, frozenset[str] | bool], ...] | None:
    """One part of a pattern in pieces: a letter, any letter, one of some letters, or any number of letters."""
    out, i = [], 0
    while i < len(part):
        c = part[i]
        if c == "*":
            if not out or out[-1][0] != "*":
                out.append(("*", True))
        elif c == "?":
            out.append(("?", True))
        elif c == "[":
            j = part.find("]", i + 2)
            if j < 0:
                return None
            inner = part[i + 1 : j]
            no = inner[:1] in "!^"
            inner, letters = inner[no:], set()
            k = 0
            while k < len(inner):
                if inner[k + 1 : k + 2] == "-" and k + 2 < len(inner):
                    if ord(inner[k + 2]) - ord(inner[k]) > 300:
                        return None
                    letters |= {chr(x) for x in range(ord(inner[k]), ord(inner[k + 2]) + 1)}
                    k += 3
                else:
                    letters.add(inner[k])
                    k += 1
            out.append(("!" if no else "[", frozenset(letters)))
            i = j
        else:
            out.append((c if c not in "![" else "[", True if c not in "![" else frozenset(c)))
        i += 1
    return tuple(out)


def _part(bits: tuple, name: str) -> bool:
    """Whether one part of a path fits. It goes back at most once for each letter, so no pattern can make it slow."""
    i = k = 0
    star, mark = -1, 0
    while k < len(name):
        if i < len(bits):
            kind, what = bits[i]
            if kind == "*":
                star, mark = i, k
                i += 1
                continue
            if (
                kind == "?"
                or what is True
                and kind == name[k]
                or what is not True
                and (name[k] in what) == (kind == "[")
            ):
                i, k = i + 1, k + 1
                continue
        if star < 0:
            return False
        mark += 1
        i, k = star + 1, mark
    return all(b[0] == "*" for b in bits[i:])


@lru_cache(20_000)
def match(glob: str, path: str) -> bool | None:
    """Whether a pattern such as scripts/**/*.ts takes in a path. None: the pattern is not understood."""
    if len(glob) > 300 or glob.count("*") > 20 or (some := braces(glob)) is None:
        return None
    for g in some:
        parts, names = g.split("/"), path.split("/")
        bits = [None if x == "**" else _bits(x) for x in parts]
        if any(b is None and x != "**" for b, x in zip(bits, parts)):
            return None
        there = {0}  # how many names can be used up so far
        for n, b in enumerate(bits):
            if b is None:
                least = min(there, default=len(names) + 1)
                there = set(range(least + (n == len(bits) - 1), len(names) + 1))
            else:
                there = {k + 1 for k in there if k < len(names) and _part(b, names[k])}
        if len(names) in there:
            return True
    return False


def patterns(tree: Tree, moves: dict[str, str]) -> dict[str, tuple[str, str]]:
    """Patterns that take in a file at its old place and not at its new one, or the other way round."""
    out: dict[str, tuple[str, str]] = {}
    for path, text in tree.texts.items():
        ext = posixpath.splitext(path)[1].lower()
        if ext in DOCS or "*" not in text:
            continue
        runs = ext in work.CODE | BATCH or work._user(path, ext) in ("ci", "run")
        here = posixpath.dirname(path)
        seen: set[tuple[str, bool]] = set()
        went = (
            {
                w
                for m in re.finditer(
                    r"(?:\bcd|\bpushd|-C|Set-Location|Push-Location|working-directory:)\s{1,9}([^\n]{0,200})", text
                )
                for w in re.findall(r"[\w@.-]+", m[1])
            }
            if runs
            else set()
        )
        for a, said in globs(text):
            before = text[a - 1] if a else ""
            seen.add(
                (said, before == "$" and said[0] not in "*.!" or before != "" and before in '})"%' and said[0] == "/")
            )
        for said, hole in seen:
            glob = said.replace("\\", "/").lstrip("!").removeprefix("./").strip(",")
            if hole and not glob.startswith("/"):
                glob = glob.partition("/")[2]
            if not re.search(r"\w", glob) or glob.startswith(("/*", "*/")) and not re.search(r"\.\w", glob):
                continue
            glob = glob.lstrip("/")
            if "/" not in glob:
                if not runs:
                    continue
                for p in moves:  # “for f in *.sh”, in the folder itself or in one it went to
                    d, name = posixpath.split(p)
                    if (
                        (d == here or posixpath.basename(d) in went)
                        and ext not in work.C_LIKE | {".py", ".json"}
                        and match(glob, name) is not False
                    ):
                        out.setdefault(p, (path, said))
                continue
            first = re.split(r"[*?\[{]", glob, maxsplit=1)[0].rpartition("/")[0]
            for p, new in moves.items():
                if p in out:
                    continue
                for b in ["", *above(path), *(above(p) if hole else ())]:
                    a, z = (x[len(b) + 1 :] if b and x.startswith(b + "/") else x if not b else None for x in (p, new))
                    if a is None or z is None or first and not (a.startswith(first + "/") or z.startswith(first + "/")):
                        continue
                    was, now = match(glob, a), match(glob, z)
                    if was is None and (folder := posixpath.basename(posixpath.dirname(p))) and folder not in glob:
                        continue  # most likely no pattern for files, and it does not name the folder
                    if was is None or was != now:
                        out[p] = (path, said)
                        break
    return out


def ignored(tree: Tree, old: str, new: str) -> str:
    """The file, such as .gitignore, that leaves out the new place."""
    for path, text in tree.texts.items():
        if path.rsplit("/", 1)[-1] not in (
            ".gitignore",
            ".dockerignore",
            ".npmignore",
            ".gcloudignore",
            ".vercelignore",
        ):
            continue
        base = posixpath.dirname(path)
        if base and not new.startswith(base + "/"):
            continue
        was, now = (
            ["/".join(x.split("/")[:n]) for n in range(1, x.count("/") + 2)]
            for x in (old[len(base) :].strip("/"), new[len(base) :].strip("/"))
        )
        for line in map(str.strip, text.split("\n")):
            if not line or line[0] in "#!":
                continue
            deep = "/" in line.rstrip("/")
            hit = [[match(line.strip("/"), x if deep else x.rsplit("/", 1)[-1]) for x in some] for some in (was, now)]
            if any(x is not False for x in hit[1]) and True not in hit[0]:
                return path
    return ""
