"""Tidy my code: which scripts could go into folders by what they do, and every line that would have to change with them.

This only reads, through git, what was committed. It makes a plan: files that move, and edits to what points at them.

One rule keeps it safe. A file may move only when every place that has its name is understood: it is a path that can be
followed to this very file and written anew, or it is talk, such as a comment, that starts nothing. One place that is not
understood, and the file stays where it is, with the reason. The same goes for what a script knows of its own place.
At the end the result is read once more, as if it was there, and all paths have to lead where they led before.
"""

from __future__ import annotations

import os
import posixpath
import re
import time
from collections import Counter, defaultdict
from collections.abc import Callable
from fnmatch import translate
from functools import lru_cache

from . import debt, git, tools, work
from .scan import Cancelled, Progress

JS = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts"}
SHELL = {".sh", ".bash", ".zsh"}
FOLLOWS = JS | SHELL | {".py", ".dart", ".ps1"}  # the languages whose paths it can follow
DOCS = {".md", ".mdx", ".txt", ".rst", ".adoc"}
PAST = re.compile(r"(^|/)(change-?log|history|news|releases?)[^/]*$|(^|/)(archives?|_archives?|handoffs?|changelogs?)/|[-_.]archived?\.\w+$", re.I)  # they say how it was then
MOST = 5_000_000   # bytes. What is bigger is not read
CROWDED = 8        # loose scripts in one folder, from which on folders help
GROUP = 3          # scripts that make a new folder worth it
ROOTED = {"CODEOWNERS", ".gitignore", ".gitattributes", ".dockerignore", ".prettierignore", ".eslintignore"}  # in these a path that begins with / begins at the top

# The folder for each kind of work, and the names under which people may have it already. The first is the one that is made.
FOLDERS = {"Check": ("check", "checks", "validate", "verify", "lint", "audit"), "Clean up": ("cleanup", "clean", "maintenance"), "Release": ("release", "deploy", "deployment", "releases"),
           "Copy, back up and restore": ("backup", "backups"), "Fill and repair data": ("data", "seed", "seeds", "fixes", "migrations"), "Find and report": ("report", "reports"),
           "Start and stop": ("dev", "local"), "Watch": ("watch", "monitor", "monitoring"), "Make": ("make", "generate", "gen", "create")}
DONE = ("done", "one-off", "oneoff", "one_off", "archive", "archived")
CLOSED = {"bin", ".github", "hooks", "githooks", "ci"}  # what is in these is found there by a program or a person who types it


class Tree:
    """All files of one version of a repository, and the text of those that are text."""

    def __init__(self, files: dict[str, tuple[str, str]], texts: dict[str, str], odd: dict[str, bytes], links: dict[str, str]):
        self.files, self.texts, self.odd, self.links = files, texts, odd, links  # path: (mode, id of its content); odd: not UTF-8; links: where they lead
        self.folders = {""} | {d for p in files for d in _above(p)}
        self.named: dict[str, list[str]] = defaultdict(list)
        for p in files:
            self.named[p.rsplit("/", 1)[-1]].append(p)

    def after(self, moves: dict[str, str], texts: dict[str, str]) -> Tree:
        return Tree({moves.get(p, p): v for p, v in self.files.items()}, {moves.get(p, p): texts.get(p, t) for p, t in self.texts.items()}, self.odd, self.links)


def _above(path: str) -> list[str]:
    """The folders that it is in, from the inside out, without the top."""
    out = []
    while path := posixpath.dirname(path):
        out.append(path)
    return out


def commit(repo: str, version: str = "HEAD") -> str:
    got = git.ask(repo, "rev-parse", "--verify", "-q", "--end-of-options", version + "^{commit}")
    if not got:
        raise ValueError(f"{repo} cannot be read with git at {version}.")
    return got.strip()


def read(repo: str, at: str, progress: Progress = lambda **_: None, cancelled: Callable[[], bool] = lambda: False) -> Tree:
    got = git.ask(repo, "ls-tree", "-r", "-l", "-z", "--full-tree", at)
    if got is None:
        raise ValueError(f"{repo} cannot be read with git.")
    files, want, texts, odd, links = {}, [], {}, {}, {}
    for line in filter(None, got.split("\0")):
        head, _, path = line.partition("\t")
        mode, kind, blob, size = head.split()
        files[path] = (mode, blob)
        if kind == "blob" and int(size) <= MOST and os.path.splitext(path)[1].lower() not in tools._NOT_READ | {".jsonl"}:
            want.append((path, blob, mode))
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
    return Tree(files, texts, odd, links)


# ---- places in a text that name a file ----

_TOKEN = re.compile(r"[\w@~.+/\\-]*[\w-]")
_IMPORT = re.compile(r"""(?:\bfrom|\bimport|\bexport|\bpart(?:\s+of)?|\b(?:require|import|requireActual|requireMock|importActual|importMock|mock|unmock|doMock|dontMock|setMock|unstable_mockModule|resolve)\s*(?:<[^<>\n]*>)?\()\s*(['"`])([^'"`\n]+)\1""")
_COMMENT = {"c": re.compile(r"^\s*(?://|/?\*)|(?<![:'\"])//\s"), "hash": re.compile(r"^\s*#(?!!)|\s#\s"), "docs": re.compile("")}
_GLOB = re.compile(r"[\w@~./\\{},?!\[\]*+-]+")
# Goes through one folder, and not through the folders in it. What goes through all of them finds a file at its new place too.
_LISTS = re.compile(r"\b(?:readdir|readdirSync|opendir|opendirSync|listdir|scandir|iterdir|glob|globSync|listSync|fg)\s*\((?!\s*[fr]?['\"`]\*\*/)|\b(?:Get-ChildItem|gci)\b(?![^\n]*-Recurse)")
_LISTS_SH = re.compile(r"\bls\s+[\"'$.\w/-]|\bfind\s[^\n]*-maxdepth|\bfor\s+\w+\s+in\s[^\n]*\*")
_PY_IMPORT = re.compile(r"^[ \t]*(?:from[ \t]+(\.*)([\w.]*)[ \t]+import[ \t]+(\([^)]*\)|[^\n#;]*)|import[ \t]+([^\n#;]+))", re.M)


def _talk(path: str, text: str, at: int, ext: str) -> bool:
    """Is this place a comment, or in a document? Then nothing is started from here."""
    if ext in DOCS:
        return True
    start = text.rfind("\n", 0, at) + 1
    before = text[start:at]
    if ext in work.C_LIKE:
        return bool(_COMMENT["c"].search(before))
    if ext in (".html", ".xml"):
        return "<!--" in before
    if ext == ".json":
        return False
    m = _COMMENT["hash"].search(before)
    return bool(m) and before[:m.start()].count('"') % 2 == 0 and before[:m.start()].count("'") % 2 == 0


class Hit:
    """One place that has the name of a file. base: the folder that its path begins at. how: “import” begins at the file that says it, “path” at base, “stop” is not understood."""
    __slots__ = ("path", "at", "end", "of", "how", "base", "why")

    def __init__(self, path: str, at: int, end: int, of: str, how: str, base: str = "", why: str = ""):
        self.path, self.at, self.end, self.of, self.how, self.base, self.why = path, at, end, of, how, base, why


def _import_spans(text: str, ext: str) -> dict[int, tuple[int, str]]:
    return {m.start(2): (m.end(2), m[2]) for m in _IMPORT.finditer(text)} if ext in JS | {".dart", ".vue", ".svelte", ".astro"} else {}


@lru_cache(4096)
def _join(base: str, path: str) -> str | None:
    """The path from the top, or None when it leads out of the repository."""
    out = posixpath.normpath(posixpath.join(base, path))
    return None if out.startswith("..") or out.startswith("/") else "" if out == "." else out


def _imported(tree: Tree, here: str, spec: str) -> str | None:
    """The file that an import such as “../a/b” means."""
    whole = _join(posixpath.dirname(here), spec)
    if whole is None:
        return None
    tries = [whole, *(whole + e for e in (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts", ".d.ts", ".json", ".dart"))]
    stem, end = posixpath.splitext(whole)
    if end in (".js", ".jsx", ".mjs", ".cjs"):  # TypeScript names the file it will become
        tries += [stem + e for e in {".js": (".ts", ".tsx"), ".jsx": (".tsx",), ".mjs": (".mts",), ".cjs": (".cts",)}[end]]
    tries += [f"{whole}/index{e}" for e in (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")]
    return next((t for t in tries if t in tree.files), None)


def _place(tree: Tree, path: str, text: str, m: re.Match, target_ends: str) -> tuple[str, str, int, str]:
    """(file, base, where its path begins, why not) for a path in a text that is no import. The file is empty when it cannot be told."""
    said, at = m[0].replace("\\", "/"), m.start()
    before = text[max(0, at - 1):at]
    if "//" in said:
        return "", "", at, "is named in an address on the internet"
    if before in ("$", "%", ":") and "/" in said and not said.startswith("."):  # $ROOT/scripts/a.sh, $env:ROOT/…
        cut = said.index("/")
        said, at, before = said[cut:], at + cut, "}"
    if said.startswith("/") and before in ("'", '"') and re.search(r"[$%}]\w*[}%]?['\"]$", text[max(0, at - 60):at]):  # "$ROOT"/scripts/a.sh
        before = "}"
    hole = said.startswith("/")
    if hole:
        said, at = said[1:], at + 1
        if before not in ("}", ")", "%", ">") and not (before in ("", " ", "\n", "\t", "!") and path.rsplit("/", 1)[-1] in ROOTED):
            return "", "", at, "is named with a path that begins at the top of a computer"
    if said.startswith("~") or not said:
        return "", "", at, "is named in the folder of a person"
    ends = said
    while ends.startswith(("./", "../")):
        ends = ends.split("/", 1)[1]
    like = [p for p in tree.named.get(ends.rsplit("/", 1)[-1], ()) if p == ends or p.endswith("/" + ends)]
    if hole:
        if len(like) != 1 or "/" not in ends or ends != said:
            return "", "", at, "has a path that is put together while the code runs"
        return like[0], like[0][:-len(ends)].rstrip("/"), at, ""
    found = {}
    for base in ["", *_above(path)]:
        if (whole := _join(base, said)) in tree.files:
            found.setdefault(whole, base)
    if len(found) == 1 and len(like) <= 1 or len(found) == 1 and path.endswith("package.json") and posixpath.dirname(path) in found.values() and not _elsewhere(text, at):
        (whole, base), = found.items()
        if "/" not in ends and base != "" and not _elsewhere(text, at) and not path.endswith("package.json"):
            return "", "", at, "is named without its folder"
        return whole, base, at, ""
    if not found and len(like) == 1 and "/" in ends and ends == said.removeprefix("./"):  # “cd app && node scripts/a.js”
        return like[0], like[0][:-len(ends)].rstrip("/"), at, ""
    return "", "", at, "is named without its folder" if "/" not in ends else "has the same name as another file, and it is not clear which one is meant" if len(like) > 1 else "is named with a path that leads nowhere from there"


def _elsewhere(text: str, at: int) -> bool:
    """Does the line work in another folder?"""
    line = text[text.rfind("\n", 0, at) + 1:at]
    return bool(re.search(r"\bcd\s|--prefix|--dir|--cwd|\s-C\s|\bpushd\s", line))


_JOINED = re.compile(r"""((?:(['"])[\w@.-]+(?:/[\w@.-]+)*\2\s*(?:,|/)\s*)+)(['"])$""")


def _in_parts(tree: Tree, text: str, m: re.Match) -> tuple[str, int] | None:
    """join(ROOT, "scripts", "a.ts") and ROOT / "scripts" / "a.py": (the file, where its first part begins)."""
    if text[m.end():m.end() + 1] not in ("'", '"') or not (j := _JOINED.search(text[max(0, m.start() - 200):m.start()])):
        return None
    said = "/".join([*(x for _, x in re.findall(r"""(['"])([^'"]*)\1""", j[1])), m[0]])
    while said.startswith("../"):
        said = said[3:]
    like = [p for p in tree.named.get(said.rsplit("/", 1)[-1], ()) if p == said or p.endswith("/" + said)]
    return (like[0], m.start()) if len(like) == 1 and said.count("/") else None


def find(tree: Tree, targets: list[str], progress: Progress = lambda **_: None, cancelled: Callable[[], bool] = lambda: False, only: set[str] | None = None) -> list[Hit]:
    """Every place that has the name of one of these files, and how it is to be read. only: look in these files alone."""
    names: dict[str, list[str]] = defaultdict(list)   # with the ending
    stems: dict[str, list[str]] = defaultdict(list)   # without, as imports have it
    for p in targets:
        name = p.rsplit("/", 1)[-1]
        names[name].append(p)
        stem, ext = posixpath.splitext(name)
        stems[stem].append(p)
        if ext in (".ts", ".tsx", ".mts", ".cts"):
            names[stem + {".ts": ".js", ".tsx": ".js", ".mts": ".mjs", ".cts": ".cjs"}[ext]].append(p)
    modules = {posixpath.splitext(p)[0].replace("/", "."): p for p in targets if p.endswith(".py")}
    wanted, known, out = {n: ps for n, ps in work._wanted(targets).items() if "." in n}, {}, []
    for path, leads in tree.links.items():
        for p in names.get(leads.rsplit("/", 1)[-1], ()):
            out.append(Hit(path, 0, 0, p, "stop", why="is what a link in the repository leads to"))
    for path, raw in tree.odd.items():
        for name, ps in names.items():
            if name.encode() in raw:
                out += [Hit(path, 0, 0, p, "stop", why="is named in a file with letters that cannot be read") for p in ps]
    for i, (path, text) in enumerate(tree.texts.items()):
        if only is not None and path not in only:
            continue
        if i % 200 == 0:
            if cancelled():
                raise Cancelled
            progress(stage="Looking who names them", done=i, total=len(tree.texts), at=path)
        ext = posixpath.splitext(path)[1].lower()
        docs = ext in DOCS
        if tools._FOREIGN & set(path.lower().split("/")[:-1]) - {"fixtures", "testdata"} and docs or docs and PAST.search(path):
            continue
        runs = ext in work.CODE or ext in (".bat", ".cmd") or work._user(path, ext) in ("ci", "run")
        lists = runs and (_LISTS.search(text) or ext not in work.CODE - SHELL and _LISTS_SH.search(text))
        spans = _import_spans(text, ext)
        if any(name in text for name in modules):
            _dots(path, text, ext, modules, out)
        if ext == ".py":
            _python(tree, path, text, stems, out)
        for m in _TOKEN.finditer(text):
            said = m[0].replace("\\", "/")
            last = said.rsplit("/", 1)[-1]
            some = names.get(last)
            if not some and not ("/" in said and last in stems) and last not in stems:
                continue
            if m.start() in spans or any(a <= m.start() < e for a, (e, _) in spans.items()):
                end, spec = next((e, s) for a, (e, s) in spans.items() if a <= m.start() < e)
                begin = next(a for a, (e, _) in spans.items() if a <= m.start() < e)
                if m.end() != end and text[m.end()] not in "?#":
                    continue  # the name of a folder on the way
                spec, end = spec[:m.end() - begin], m.end()
                if spec.startswith("."):
                    got = _imported(tree, path, spec)
                    if got in (some or stems[last]):
                        out.append(Hit(path, begin, end, got, "import"))
                elif spec.startswith("package:") or "/" in spec and not spec.startswith(("node:", "http")):
                    rest = spec.split("/", 1)[1]
                    out += [Hit(path, begin, end, p, "stop", why="is brought in under a short name, such as @/ or package:") for p in some or stems[last]
                            if f"/{posixpath.splitext(p)[0]}".endswith("/" + posixpath.splitext(rest)[0]) or f"/{p}".endswith("/" + rest)]
                continue
            talk = _talk(path, text, m.start(), ext)
            if not some:  # only its name without the ending
                quoted = text[m.start() - 1:m.start()] in ("'", '"', "`") and text[m.end():m.end() + 1] == text[m.start() - 1:m.start()]
                if talk:
                    continue
                if "/" in said:
                    whole = {p for p in stems[last] if any(_join(b, said.lstrip("/")) == posixpath.splitext(p)[0] for b in ["", *_above(path)])}
                    out += [Hit(path, m.start(), m.end(), p, "stop", why="is named without its ending") for p in whole]
                elif quoted and ext in work.CODE and re.search(r"[-_\d]", last) and len(last) > 5 and any(lists or ext == ".py" and re.search(r"import_module|__import__|runpy|spec_from_file", text) or f"{posixpath.dirname(p).rsplit('/', 1)[-1]}/" in text for p in stems[last]):
                    out += [Hit(path, m.start(), m.end(), p, "stop", why="may be called by a name that is put together while the code runs") for p in stems[last] if p != path]
                continue
            if path in some and "/" not in said:
                continue  # it says its own name, and that stays
            whole, base, at, why = _place(tree, path, text, m, last)
            if whole in some:
                out.append(Hit(path, at, m.end(), whole, "path", base))
            elif whole:
                continue  # another file of that name
            elif not talk and (parts := _in_parts(tree, text, m)) and parts[0] in some:
                out.append(Hit(path, m.start(), m.end(), parts[0], "parts"))
            elif not talk:
                above = said.split("/")[-2] if "/" in said.strip("./") else ""
                out += [Hit(path, m.start(), m.end(), p, "stop", why=why) for p in some if last == p.rsplit("/", 1)[-1] and (not above or above == p.split("/")[-2:-1][0:1][0] if "/" in p else not above)]
        if not runs:
            continue
        for p in work._put_together(path, text, wanted, known):
            out.append(Hit(path, 0, 0, p, "stop", why="may be called by a name that is put together while the code runs"))
        if lists:
            for d in {posixpath.dirname(p) for p in targets} - {""}:
                *above, last = d.split("/")
                if above and above[-1] not in text and not path.startswith("/".join(above) + "/"):
                    continue  # another folder of that name
                loose = r"\s" if ext not in work.CODE - SHELL else ""
                for m in re.finditer(rf"""["'`/{loose}]{re.escape(last)}/?["'`{loose}]""", text):
                    if not _talk(path, text, m.start() + 1, ext):
                        out += [Hit(path, m.start(), m.end(), p, "stop", why="is in a folder that a program goes through") for p in targets if posixpath.dirname(p) == d]
                        break
    return out


def _dots(path: str, text: str, ext: str, modules: dict[str, str], out: list[Hit]) -> None:
    """Modules of Python by their whole name: scripts.check_a, also in “python -m scripts.check_a” and “scripts.check_a:main”."""
    for m in re.finditer(r"(?<![\w./\\-])\w+(?:\.\w+)+", text):
        parts = m[0].split(".")
        for n in range(len(parts), 1, -1):
            if p := modules.get(name := ".".join(parts[:n])):
                started = re.search(r"-m[\s\"',]{1,9}$", text[max(0, m.start() - 12):m.start()])
                if started or ext not in work.CODE - {".py"} | {".json"}:
                    out.append(Hit(path, m.start(), m.start() + len(name), p, "dots"))
                elif text[m.start() - 1:m.start()] in ("'", '"', "`") and not _talk(path, text, m.start(), ext):
                    out.append(Hit(path, m.start(), m.end(), p, "stop", why="may be called by a name that is put together while the code runs"))
                break


def _python(tree: Tree, path: str, text: str, stems: dict[str, list[str]], out: list[Hit]) -> None:
    """What a file of Python brings in."""
    here = posixpath.dirname(path)
    for m in _PY_IMPORT.finditer(text):
        dots, module, names = m[1], m[2], m[3]
        if m[4]:
            for x in m[4].split(","):
                first = x.split()[0] if x.split() else ""
                if first in stems and "." not in first:
                    out += [Hit(path, m.start(4), m.end(4), p, "stop", why="is brought in by its bare name, which only works in one folder") for p in stems[first] if p.endswith(".py") and p != path]
            continue
        if dots:
            base = "/".join([*here.split("/")][:len(here.split("/")) - len(dots) + 1]) if here else ""
            whole = posixpath.normpath(posixpath.join(base, *module.split("."))) if module else base
            if f"{whole}.py" in tree.files and any(f"{whole}.py" in ps for ps in stems.values()):
                out.append(Hit(path, m.start(1), m.end(2), f"{whole}.py", "dotted"))
        else:
            whole = module.replace(".", "/")
            if module in stems:
                out += [Hit(path, m.start(2), m.end(2), p, "stop", why="is brought in by its bare name, which only works in one folder") for p in stems[module] if p.endswith(".py") and p != path]
        for name in re.findall(r"(\w+)(?:\s+as\s+\w+)?\s*(?:,|\)|$)", names):
            if name in stems and (p := f"{whole}/{name}.py".lstrip("/")) in stems[name]:
                out.append(Hit(path, m.start(), m.end(), p, "stop", why="is brought in together with its folder"))


# ---- what a script knows of its own place ----

_Q = r"""['"`]"""
_SELF = r"""(?:"?\$0"?|"?\$\{0\}"?|"?\$\{BASH_SOURCE(?:\[0\])?(?::-\$0|:-\$\{0\})?\}"?|"?\$BASH_SOURCE"?)"""
_REAL = rf"""(?:{_SELF}|"?\$\((?:readlink -f|realpath)\s+(?:--\s+)?{_SELF}\)"?)"""


def own(path: str, new: str, text: str, moved: Callable[[str], str]) -> tuple[list[tuple[int, int, str]], str]:
    """The edits that let a script find the same things from its new place, or why that cannot be told.

    What stands for its folder is written so that it stands for the old folder. Then all that is built on it stays right."""
    ext, old_dir, new_dir = posixpath.splitext(path)[1].lower(), posixpath.dirname(path), posixpath.dirname(new)
    up = posixpath.relpath(old_dir or ".", new_dir or ".")
    steps = up.count("..") if set(up.split("/")) == {".."} else 0
    edits: list[tuple[int, int, str]] = []
    done: list[tuple[int, int]] = []

    def edit(a: int, b: int, to: str, m: re.Match) -> None:
        if not any(x <= a < y or a <= x < b for x, y, _ in edits):
            edits.append((a, b, to))
        done.append(m.span())

    def fine(pattern: str) -> None:
        done.extend(m.span() for m in re.finditer(pattern, text))
    if ext in JS:
        for a, (b, spec) in _import_spans(text, ext).items():
            if spec.startswith("."):
                edits.append((a, b, _spec(path, new, spec, moved)))
        for m in re.finditer(rf"new URL\(\s*({_Q})(\.[^'\"`$]*)\1\s*,\s*import\.meta\.url\s*\)", text):
            edit(m.start(2), m.end(2), _spec(path, new, m[2], moved), m)
        for m in re.finditer(r"((?:path\.)?dirname)\(\s*(?:(?:url\.)?fileURLToPath\(\s*import\.meta\.url\s*\)|__filename|import\.meta\.filename)\s*\)", text):
            if not steps:
                return [], "asks where it is itself"
            edit(m.start(), m.end(), f"{m[1]}(" * steps + m[0] + ")" * steps, m)
        here = r"(?:__dirname|import\.meta\.dirname)"
        if re.search(r"(?:const|let|var)\s+__dirname\s*=", text):  # then it is made from one of the others, and that one was written anew
            fine(r"__dirname")
            here = r"import\.meta\.dirname"
        for m in re.finditer(rf"\b(?:join|resolve)\(\s*{here}\s*,", text):
            quote = next((c for c in text[m.end():m.end() + 3] if c in "'\""), '"')
            edit(m.end(), m.end(), f" {quote}{up}{quote},", m)
        for m in re.finditer(rf"\$\{{{here}\}}", text):
            edit(m.end(), m.end(), f"/{up}", m)
        for m in re.finditer(rf"{here}(?=\s*\+\s*['\"`]/)", text):
            edit(m.end(), m.end(), f' + "/{up}"', m)
        fine(r"[^\n]*process\.argv\[1\][^\n]*(?:import\.meta\.(?:url|filename)|__filename)[^\n]*|[^\n]*(?:import\.meta\.(?:url|filename)|__filename)[^\n]*process\.argv\[1\][^\n]*")
        fine(r"createRequire\(\s*import\.meta\.url\s*\)|basename\(\s*(?:__filename|process\.argv\[1\]|import\.meta\.filename|fileURLToPath\(import\.meta\.url\))|process\.argv\[1\]\??\.(?:endsWith|includes|match)|(?:const|let|var)\s+__filename\s*=\s*(?:url\.)?fileURLToPath\(import\.meta\.url\)")
        marks = r"__dirname|__filename|import\.meta\.(?:url|dirname|filename)|process\.argv\[1\]"
    elif ext == ".dart":
        for a, (b, spec) in _import_spans(text, ext).items():
            if ":" not in spec:
                edits.append((a, b, _spec(path, new, spec, moved).removeprefix("./")))
        marks = r"Platform\.script|Platform\.packageConfig"
    elif ext == ".py":
        for m in re.finditer(r"\bPath\(\s*__file__\s*\)(?:\.(?:resolve|absolute)\(\s*(?:strict=\w+)?\s*\))*\.(?:parents\[\s*(\d+)\s*\]|parent\b)", text):
            if not steps:
                return [], "asks where it is itself"
            if m[1]:
                edit(m.start(1), m.end(1), str(int(m[1]) + steps), m)
            else:
                edit(m.end(), m.end(), ".parent" * steps, m)
        for m in re.finditer(r"((?:os\.)?path\.dirname|\bdirname)\(\s*(?:(?:os\.)?path\.(?:abspath|realpath)\(\s*__file__\s*\)|__file__)\s*\)", text):
            if not steps:
                return [], "asks where it is itself"
            if "path(" in m[0]:
                edit(m.start(), m.end(), f"{m[1]}(" * steps + m[0] + ")" * steps, m)
            else:  # “python a.py” in its folder: there __file__ has no folder to go up from
                edit(m.start(), m.end(), f"{m[1]}(" * steps + m[0].replace("__file__", f"{m[1].removesuffix('dirname')}abspath(__file__)") + ")" * steps, m)
        fine(r"basename\(\s*__file__|Path\(\s*__file__\s*\)\.(?:name|stem)\b|open\(\s*__file__|Path\(\s*__file__\s*\)\.read_")
        for m in _PY_IMPORT.finditer(text):
            if m[1]:
                if not steps:
                    return [], "brings in what is beside it"
                edits.append((m.start(1), m.end(1), m[1] + "." * steps))
        marks = r"__file__|sys\.path\[0\]|\bpkgutil\b|importlib\.resources"
    elif ext in SHELL:
        form = rf"\$\(\s*dirname\s+(?:--\s+)?{_REAL}\s*\)|`\s*dirname\s+(?:--\s+)?{_REAL}\s*`|\$\{{(?:0|BASH_SOURCE(?:\[0\])?)%/\*\}}"
        for m in re.finditer(form, text):
            if re.search(r"dirname\s+(?:--\s+)?[\"']?$", text[:m.start()][-40:]):
                return [], "asks where it is itself"
            edit(m.end(), m.end(), f"/{up}", m)
        if edits and re.search(r"dirname\s+(?:--\s+)?[\"']?\$\{?[A-Za-z_]", text.replace("BASH_SOURCE", "")) and not re.search(rf"cd\s+(?:--\s+)?(?:-P\s+)?[\"']?(?:{form})", text):
            return [], "asks where it is itself"
        fine(r"\[\[?\s[^\n]*(?:BASH_SOURCE[^\n]*\$\{?0|\$\{?0[^\n]*BASH_SOURCE)[^\n]*\]")
        fine(rf"basename\s+(?:--\s+)?{_REAL}")
        marks = r"BASH_SOURCE|\w+=\"?\$\{?0\b|(?:readlink|realpath)[^\n]*\$\{?0\b|dirname[^\n]*\$\{?0\b"
    else:  # PowerShell
        for m in re.finditer(r"\$PSScriptRoot\b", text):
            if not steps:
                return [], "asks where it is itself"
            before = text[text.rfind("\n", 0, m.start()) + 1:m.start()]
            inside = before.count('"') % 2 == 1
            to = "(Split-Path " * steps + "$PSScriptRoot" + ")" * steps
            edit(m.start(), m.end(), ("$" if inside else "") + to, m)
        marks = r"\$PSCommandPath|\$MyInvocation\.(?:MyCommand\.(?:Path|Definition|Source)|InvocationName|PSScriptRoot)"
    for m in re.finditer(marks, text):
        if not any(a <= m.start() < b for a, b in done) and not _talk(path, text, m.start(), ext):
            return [], "asks where it is itself"
    return edits, ""


def _spec(path: str, new: str, spec: str, moved: Callable[[str], str]) -> str:
    """An import or address that begins at the file, written for its new place."""
    whole = posixpath.normpath(posixpath.join(posixpath.dirname(path) or ".", spec))
    whole = moved(whole)
    out = posixpath.relpath(whole, posixpath.dirname(new) or ".")
    out = out if out.startswith("..") else "./" + out if out != "." else "."
    return out + "/" if spec.endswith("/") and not out.endswith("/") else out


def beside(tree: Tree, path: str, text: str) -> str:
    """Why a Python script needs the files beside it: it brings one in by its bare name."""
    if not path.endswith(".py"):
        return ""
    here = posixpath.dirname(path)
    for m in _PY_IMPORT.finditer(text):
        if m[1]:
            continue
        for x in [m[2]] if m[2] else [y.split()[0] for y in m[4].split(",") if y.split()]:
            first = x.split(".")[0]
            at = posixpath.join(here, first)
            if here and (f"{at}.py" in tree.files or at in tree.folders and first != here.split("/")[0]):
                return f"brings in {first}, which is beside it"
    return ""


# ---- the plan ----

@lru_cache(2000)
def _rule(glob: str) -> re.Pattern | None:
    """A pattern for files, such as scripts/**/*.ts."""
    some = re.findall(r"\{([^{}]*)\}", glob)
    if len(some) > 2:
        return None
    try:
        if some:
            head, rest = glob.split("{", 1)
            inner, rest = rest.split("}", 1)
            return re.compile("|".join(f"(?:{r.pattern})" for x in inner.split(",") if (r := _rule(head + x + rest))))
        out = ""
        for part in re.split(r"(\*\*/|\*\*|\*|\?|\[[^\]]*\])", glob):
            out += {"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*", "?": "[^/]"}.get(part) or ("[" + re.sub(r"([\[\\~&|])", r"\\\1", part[1:-1].replace("!", "^", 1) if part[1:2] == "!" else part[1:-1]) + "]" if part.startswith("[") and part.endswith("]") and len(part) > 2 else re.escape(part))
        return re.compile(out + r"\Z")
    except re.error:
        return re.compile(translate(glob))


def _globs(tree: Tree, moves: dict[str, str]) -> dict[str, tuple[str, str]]:
    """Patterns that take in a file at its old place and not at its new one, or the other way round."""
    out: dict[str, tuple[str, str]] = {}
    for path, text in tree.texts.items():
        ext = posixpath.splitext(path)[1].lower()
        if ext in DOCS or "*" not in text or len(text) > 600_000:
            continue
        bases = ["", *_above(path)]
        for said in {x for x in _GLOB.findall(text) if "*" in x}:
            glob = said.replace("\\", "/").lstrip("!").removeprefix("./")
            if len(glob) > 200 or not re.search(r"\w", glob) or glob.startswith(("/*", "*/")) and not re.search(r"\.\w", glob):
                continue
            glob = glob.lstrip("/")
            if "/" not in glob:
                if ext not in SHELL | {".ps1"} or not glob.startswith("*."):
                    continue
                for p in moves:  # “for f in *.sh”, in the folder itself
                    if posixpath.dirname(p) == posixpath.dirname(path) and p.endswith(glob[1:]):
                        out.setdefault(p, (path, said))
                continue
            if not (rule := _rule(glob)):
                continue
            for p, new in moves.items():
                if p in out:
                    continue
                for b in bases:
                    a, z = (x[len(b) + 1:] if b and x.startswith(b + "/") else x if not b else None for x in (p, new))
                    if a is not None and z is not None and bool(rule.match(a)) != bool(rule.match(z)):
                        out[p] = (path, said)
                        break
    return out


def _line(text: str, at: int) -> int:
    return text.count("\n", 0, at) + 1


def _rewrite(hit: Hit, text: str, moves: dict[str, str]) -> tuple[int, int, str] | None:
    """The new text for one place, or None when it cannot be written."""
    old, new, said = hit.of, moves[hit.of], text[hit.at:hit.end]
    if hit.how in ("dots", "dotted"):
        folder = posixpath.dirname(new)
        if any(not re.fullmatch(r"[A-Za-z_]\w*", x) for x in folder.split("/") if x):
            return None
        if hit.how == "dots":
            return hit.at, hit.end, posixpath.splitext(new)[0].replace("/", ".")
        here = posixpath.dirname(moves.get(hit.path, hit.path))
        rel = posixpath.relpath(posixpath.splitext(new)[0], here or ".")
        ups = rel.split("/").count("..")
        return hit.at, hit.end, "." * (ups + 1) + ".".join(x for x in rel.split("/") if x != "..")
    if hit.how == "parts":
        between = posixpath.relpath(posixpath.dirname(new), posixpath.dirname(old) or ".")
        if between.startswith(".."):
            return None
        before, quote = text[:hit.at - 1], text[hit.at - 1]
        sep = "," if before.rstrip().endswith(",") else " /"
        return hit.at, hit.end, f"{quote}{sep} {quote}".join([*between.split("/"), said])
    slash = "\\\\" if "\\\\" in said else "\\" if "\\" in said else "/"
    plain = said.replace("\\\\", "/").replace("\\", "/")
    last = plain.rsplit("/", 1)[-1]
    base = posixpath.dirname(moves.get(hit.path, hit.path)) if hit.how == "import" else hit.base
    to = posixpath.join(posixpath.relpath(posixpath.dirname(new) or ".", base or "."), last)
    to = to.removeprefix("./")
    if hit.how == "import" and not to.startswith("."):
        to = "./" + to
    elif plain.startswith("./"):
        to = to if to.startswith("../") else "./" + to
    return hit.at, hit.end, to.replace("/", slash)


def plan(repo: str, at: str, moves: dict[str, str], others: list[dict] = (), progress: Progress = lambda **_: None, cancelled: Callable[[], bool] = lambda: False, tree: Tree | None = None) -> dict:
    """moves: {from: to}. others: more repositories, that may start these files too. Nothing is changed.

    Returns the moves that can be made, the edits of each file as (line, before, after), its new text, and what stays with the reason."""
    tree = tree or read(repo, at, progress, cancelled)
    stays: dict[str, dict] = {}

    def stop(p: str, why: str, path: str = "", line: int = 0) -> None:
        stays.setdefault(p, {"path": p, "to": moves[p], "why": why, "by": path, "line": line})
    low = Counter(new.lower() for new in moves.values())
    lower = {p.lower(): p for p in tree.files}
    for p, new in moves.items():
        ext = posixpath.splitext(p)[1].lower()
        if p not in tree.files:
            stop(p, "is not in this version")
        elif not _good(new) or posixpath.basename(new) != posixpath.basename(p):
            stop(p, "would get a name that does not work everywhere")
        elif low[new.lower()] > 1 or lower.get(new.lower(), p) != p or any(d.lower() in lower for d in _above(new)):
            stop(p, "would land on another file")
        elif not re.fullmatch(r"[\w@.+/-]+", p):
            stop(p, "has a space or a sign in its path that makes it hard to find who names it")
        elif rule := _ignored(tree, p, new):
            stop(p, f"would land where a rule in {rule} leaves it out", rule)
        elif ext not in FOLLOWS:
            stop(p, "is in a language that it cannot follow yet")
        elif p not in tree.texts:
            stop(p, "has letters that cannot be read")
        elif posixpath.splitext(posixpath.basename(p))[0].lower() in ("index", "__init__", "__main__", "conftest"):
            stop(p, "has a name that stands for its folder")
        elif why := beside(tree, p, tree.texts[p]):
            stop(p, why)
    some = [p for p in moves if p not in stays]
    hits = find(tree, some, progress, cancelled)
    for h in hits:
        if h.how == "stop":
            stop(h.of, h.why, h.path, _line(tree.texts.get(h.path, ""), h.at) if h.end else 0)
    for p, (path, said) in _globs(tree, {p: moves[p] for p in some}).items():
        stop(p, f"is taken in by the pattern {said[:80]}", path)
    if others and some:
        progress(stage="Looking in your other repositories")
        for path, p in _abroad(repo, tree, some, others, cancelled):
            stop(p, "is named in another of your repositories", path)
    while True:
        good = {p: new for p, new in moves.items() if p not in stays}
        edits = _edits(tree, good, hits, stop)
        if any(p in stays for p in good):
            continue
        texts = {p: _apply(tree.texts[p], e) for p, e in edits.items()}
        for p, why in _check(tree, good, hits, texts).items():
            stop(p, why)
        if not any(p in stays for p in good):
            break
    shown = []
    for p in sorted(edits):
        before, after = tree.texts[p].split("\n"), texts[p].split("\n")
        lines = [(i + 1, a.rstrip("\r")[:400], b.rstrip("\r")[:400]) for i, (a, b) in enumerate(zip(before, after)) if a != b]
        if lines:
            shown.append({"path": p, "to": good.get(p, p), "lines": lines})
    return {"repo": repo, "commit": at, "moves": [{"from": p, "to": new} for p, new in sorted(good.items(), key=lambda x: (x[1], x[0]))], "edits": shown,
            "stays": sorted(stays.values(), key=lambda s: s["path"]), "texts": {p: t for p, t in texts.items() if t != tree.texts[p]}}


def _ignored(tree: Tree, old: str, new: str) -> str:
    """The file, such as .gitignore, that leaves out the new place."""
    for path, text in tree.texts.items():
        if path.rsplit("/", 1)[-1] not in (".gitignore", ".dockerignore"):
            continue
        base = posixpath.dirname(path)
        if base and not new.startswith(base + "/"):
            continue
        was, now = (["/".join(x.split("/")[:n]) for n in range(1, x.count("/") + 2)] for x in (old[len(base):].strip("/"), new[len(base):].strip("/")))
        for line in map(str.strip, text.split("\n")):
            if not line or line[0] in "#!" or not (rule := _rule(line.strip("/"))):
                continue
            deep = "/" in line.rstrip("/")
            hit = [any(rule.match(x if deep else x.rsplit("/", 1)[-1]) for x in some) for some in (was, now)]
            if hit[1] and not hit[0]:
                return path
    return ""


def _good(path: str) -> bool:
    return bool(path) and all(re.fullmatch(r"[\w@+ .()\[\]-]{1,100}", x) and x.strip(" .") and not x.endswith((".", " ")) and x.lower() != ".git"
                              and not re.fullmatch(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", x, re.I) for x in path.split("/")) and len(path) < 200


def _edits(tree: Tree, moves: dict[str, str], hits: list[Hit], stop: Callable) -> dict[str, list[tuple[int, int, str]]]:
    out: dict[str, list[tuple[int, int, str]]] = defaultdict(list)

    def moved(whole: str) -> str:
        """Where a path without its ending goes to."""
        for p, new in moves.items():
            if whole == p or whole == posixpath.splitext(p)[0] or posixpath.splitext(whole)[0] == posixpath.splitext(p)[0] and posixpath.splitext(whole)[1] in (".js", ".mjs", ".cjs", ".jsx"):
                return posixpath.join(posixpath.dirname(new), posixpath.basename(whole))
        return whole
    for p, new in moves.items():
        some, why = own(p, new, tree.texts[p], moved)
        if why:
            stop(p, why)
        out[p] += some
    for h in hits:
        if h.of in moves and h.how != "stop":
            if h.path in moves and h.how in ("import", "dotted"):
                if h.how == "import":
                    continue  # done with the other imports of that file
                out[h.path] = [e for e in out[h.path] if not h.at <= e[0] < h.end]
            if e := _rewrite(h, tree.texts[h.path], moves):
                out[h.path].append(e)
            else:
                stop(h.of, "cannot be named in the way it is there", h.path, _line(tree.texts[h.path], h.at))
    for p, some in out.items():
        some.sort()
        for a, b in zip(some, some[1:]):
            if b[0] < a[1]:
                for h in hits:
                    if h.path == p and h.of in moves:
                        stop(h.of, "is named twice in one place", p, _line(tree.texts[p], b[0]))
                if p in moves:
                    stop(p, "has a line that would have to change twice")
    return {p: e for p, e in out.items() if e}


def _apply(text: str, edits: list[tuple[int, int, str]]) -> str:
    out, at = [], 0
    for a, b, to in edits:
        if a < at:
            continue  # it stays anyway, see above
        out += [text[at:a], to]
        at = b
    return "".join([*out, text[at:]])


def _check(tree: Tree, moves: dict[str, str], hits: list[Hit], texts: dict[str, str]) -> dict[str, str]:
    """Read the result as if it was there. Every path that led to a file has to lead to its new place, and no import may lead nowhere that led somewhere."""
    if not moves:
        return {}
    after, back = tree.after(moves, texts), {new: p for p, new in moves.items()}
    was = Counter((moves.get(h.path, h.path), moves[h.of]) for h in hits if h.of in moves and h.how != "stop")
    now = Counter()
    out = {}
    for h in find(after, list(moves.values()), only={p for p, _ in was} | set(moves.values()) | {moves.get(p, p) for p in texts}):
        if h.how == "stop" and h.why not in ("may be called by a name that is put together while the code runs", "is in a folder that a program goes through"):
            out[back[h.of]] = "could not be followed any more after the move"
        elif h.how != "stop":
            now[h.path, h.of] += 1
    for (path, new), n in was.items():
        if now[path, new] < n:
            out[back[new]] = "could not be followed any more after the move"
    for p, new in moves.items():
        ext = posixpath.splitext(p)[1].lower()
        first, then = ([s for _, (_, s) in sorted(_import_spans(t, ext).items()) if s.startswith(".")] for t in (tree.texts[p], after.texts[new]))
        for a, b in zip(first, then):
            x, y = _imported(tree, p, a), _imported(after, new, b)
            if moves.get(x, x) != y:
                out[p] = "could not be followed any more after the move"
    return out


def _abroad(repo: str, tree: Tree, targets: list[str], others: list[dict], cancelled: Callable[[], bool]) -> list[tuple[str, str]]:
    """Which files of the other repositories name one of these."""
    out, folders, bases, every = [], [repo], [{p.rsplit("/", 1)[-1] for p in tree.files}], []
    for r in others:
        try:
            every.append(git.files(r["path"], r["version"]))
        except ValueError:
            every.append([])
        folders.append(r["path"])
        bases.append({p.rsplit("/", 1)[-1] for p, _, _ in every[-1]})
    who = work.Others(folders, [targets, *([] for _ in others)], bases)
    for n, (r, files) in enumerate(zip(others, every), 1):
        want = [(p, b) for p, b, size in files if size <= work.MOST and (os.path.splitext(p)[1].lower() in work.TEXT) and work._user(p, os.path.splitext(p)[1].lower()) != "docs" and not work.aside(p)]
        for i, ((p, _), raw) in enumerate(zip(want, git.read(r["path"], [w[1] for w in want]))):
            if i % 200 == 0 and cancelled():
                raise Cancelled
            out += [(f"{folders[n].replace(os.sep, '/').rsplit('/', 1)[-1]}: {p}", t) for at, t in who.named(n, raw.decode("utf-8", "replace")) if at == 0]
    return out


def suggest(items: list[dict], tree: Tree, now: float, twins: set[str] = frozenset()) -> list[dict]:
    """Which scripts could go into which folder. items: the tools of this one repository, from the list of tools. twins: files that exist twice, for a person to choose from."""
    out: list[dict] = []
    crowd: dict[str, list[dict]] = defaultdict(list)
    for e in items:
        d = posixpath.dirname(e["path"])
        if e["kind"] == "tool" and e["path"] in tree.files and d and d.rsplit("/", 1)[-1].lower() in work.TOOLS - CLOSED and not CLOSED & set(d.lower().split("/")):
            crowd[d].append(e)
    for d, some in sorted(crowd.items()):
        if len(some) < CROWDED:
            continue
        there = {x[len(d) + 1:].lower(): x for x in tree.folders if posixpath.dirname(x) == d}
        groups: dict[tuple[str, ...], list[tuple[dict, str]]] = defaultdict(list)
        for e in some:
            if e["path"] in twins or e["also"]:
                continue
            if why := debt.once(e, now):
                groups[DONE].append((e, f"It may have done its one job. {why}"))
            elif names := FOLDERS.get(title := tools.job(e)):
                groups[names].append((e, title))
        for names, mine in groups.items():
            have = next((there[n] for n in names if n in there), "")
            if have or len(mine) >= GROUP:
                out += [{"from": e["path"], "to": f"{have or f'{d}/{names[0]}'}/{posixpath.basename(e['path'])}", "why": why, "does": e["does"]} for e, why in mine]
    return out


def look(repos: list[dict], repo: str, moves: dict[str, str] | None = None, progress: Progress = lambda **_: None, cancelled: Callable[[], bool] = lambda: False) -> dict:
    """The plan for one of these repositories, and it is kept for the page. moves: what a person chose. Without it: what this suggests."""
    if not (this := next((r for r in repos if r["path"] == repo), None)):
        raise ValueError("Choose one of your repositories first.")
    at = commit(repo, this["version"])
    tree = read(repo, at, progress, cancelled)
    why: dict[str, dict] = {}
    if moves is None:
        found = work.load("tools")
        mine = next((i for i, r in enumerate((found or {"repos": []})["repos"]) if r["path"] == repo and r["version"] == this["version"]), None)
        if mine is None:
            tools.look(repos, progress, cancelled)
            found = work.load("tools")
            mine = next(i for i, r in enumerate(found["repos"]) if r["path"] == repo)
        twins = {found["items"][i]["path"] for k in ("drift", "twins") for x in found["worth"][k] for i in x["items"] if found["items"][i]["repo"] == mine}
        why = {x["from"]: x for x in suggest([e for e in found["items"] if e["repo"] == mine and e["kind"] != "command"], tree, time.time(), twins)}
        moves = {p: x["to"] for p, x in why.items()}
    else:
        why = {x["from"]: x for x in ((work.load("tidy") or {}).get("all") or []) if x["from"] in moves}
    got = plan(repo, at, moves, [r for r in repos if r["path"] != repo], progress, cancelled, tree)
    del got["texts"]
    of = Counter(posixpath.dirname(p) for p in tree.files)
    out = got | {"at": time.time(), "version": this["version"], "name": os.path.basename(repo.rstrip("/\\")), "all": list(why.values()),
                 "moves": [m | {"why": why.get(m["from"], {}).get("why", ""), "does": why.get(m["from"], {}).get("does", "")} for m in got["moves"]],
                 "before": {d: of[d] for d in sorted({posixpath.dirname(m["from"]) for m in got["moves"]})}}
    work.save("tidy", out)
    return {"moves": len(out["moves"]), "stays": len(out["stays"]), "edits": sum(len(e["lines"]) for e in out["edits"])}
