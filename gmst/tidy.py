"""Tidy my code: which scripts could go into folders by what they do, and every line that would have to change with them.

This only reads, through git, what was committed. It makes a plan: files that move, and edits to what points at them. branch.py can try it.

One rule keeps it safe. A file may move only when every place that has its name is understood: it is a path that can be
followed to this very file and written anew, or it is talk, such as a comment, that starts nothing. One place that is not
understood, and the file stays where it is, with the reason. The same goes for what a script knows of its own place.
At the end the result is read once more, as if it was there, and all paths have to lead where they led before.
Who names a file is found in mentions.py. Here is what a script knows of its own place, and the plan.
"""

from __future__ import annotations

import os
import posixpath
import re
import time
from collections import Counter, defaultdict
from collections.abc import Callable

from . import debt, git, mentions, tools, work
from .mentions import (
    DIRNAME,
    DOCS,  # noqa: F401  (for who uses this, as are Tree and read)
    GOES_THROUGH,
    JS,
    PUT_TOGETHER,
    REAL,
    SHELL,
    Hit,
    Text,
    Tree,
    above,
    find,
    imported,
    imports,
    module,
    read,
)
from .scan import Cancelled, Progress

FOLLOWS = JS | SHELL | {".py", ".dart", ".ps1"}  # the languages whose paths it can follow
CROWDED = 8  # loose scripts in one folder, from which on folders help
GROUP = 3  # scripts that make a new folder worth it

# The folder for each kind of work, and the names under which people may have it already. The first is the one that is made.
FOLDERS = {
    "Check": ("check", "checks", "validate", "verify", "lint", "audit"),
    "Clean up": ("cleanup", "clean", "maintenance"),
    "Release": ("release", "deploy", "deployment", "releases"),
    "Copy, back up and restore": ("backup", "backups"),
    "Fill and repair data": ("data", "seed", "seeds", "fixes", "migrations"),
    "Find and report": ("report", "reports"),
    "Start and stop": ("dev", "local"),
    "Watch": ("watch", "monitor", "monitoring"),
    "Make": ("make", "generate", "gen", "create"),
}
DONE = ("done", "one-off", "oneoff", "one_off", "archive", "archived")
CLOSED = {
    "bin",
    ".github",
    "hooks",
    "githooks",
    "ci",
}  # what is in these is found there by a program or a person who types it


def commit(repo: str, version: str = "HEAD") -> str:
    got = git.ask(repo, "rev-parse", "--verify", "-q", "--end-of-options", version + "^{commit}")
    if not got:
        raise ValueError(f"{repo} cannot be read with git at {version}.")
    return got.strip()


# ---- what a script knows of its own place ----


def own(path: str, new: str, text: str, moved: Callable[[str], str]) -> tuple[list[tuple[int, int, str]], str]:
    """The edits that let a script find the same things from its new place, or why that cannot be told.

    What stands for its folder is written so that it stands for the old folder. Then all that is built on it stays right."""
    ext, old_dir, new_dir = posixpath.splitext(path)[1].lower(), posixpath.dirname(path), posixpath.dirname(new)
    up = posixpath.relpath(old_dir or ".", new_dir or ".")
    steps = up.count("..") if set(up.split("/")) == {".."} else 0
    edits: list[tuple[int, int, str]] = []
    done: list[tuple[int, int]] = []
    t = Text(path, text)
    if t.longest() > mentions.LONG or len(text) > work.MOST:
        return [], "has lines that are too long to read"

    def edit(a: int, b: int, to: str, m: re.Match) -> None:
        if not any(x <= a < y or a <= x < b for x, y, _ in edits):
            edits.append((a, b, to))
        done.append(m.span())

    def fine(pattern: str) -> None:
        done.extend(m.span() for m in re.finditer(pattern, text))

    def fine_with(mark: str, *others: str) -> None:
        """A line that has all of these is fine as a whole. Simple looks, one after the other: one pattern for all could take for ever."""
        looked = -1
        for m in re.finditer(mark, text):
            a, b = t.line(m.start())
            if a != looked and all(re.search(x, text[a:b]) for x in others):
                done.append((a, b))
            looked = a

    if ext in JS:
        for a, (b, spec) in imports(text, ext).items():
            if spec.startswith("."):
                edits.append((a, b, _spec(path, new, spec, moved)))
        for m in re.finditer(rf"new URL\(\s*({mentions.Q})(\.[^'\"`$]*)\1\s*,\s*import\.meta\.url\s*\)", text):
            edit(m.start(2), m.end(2), _spec(path, new, m[2], moved), m)
        for m in re.finditer(
            r"((?:path\.)?dirname)\(\s*(?:(?:url\.)?fileURLToPath\(\s*import\.meta\.url\s*\)|__filename|import\.meta\.filename)\s*\)",
            text,
        ):
            if not steps:
                return [], "asks where it is itself"
            edit(m.start(), m.end(), f"{m[1]}(" * steps + m[0] + ")" * steps, m)
        here = r"(?:__dirname|import\.meta\.dirname)"
        if re.search(
            r"(?:const|let|var)\s+__dirname\s*=", text
        ):  # then it is made from one of the others, and that one was written anew
            fine(r"__dirname")
            here = r"import\.meta\.dirname"
        for m in re.finditer(rf"\b(?:join|resolve)\(\s*{here}\s*,", text):
            quote = next((c for c in text[m.end() : m.end() + 3] if c in "'\""), '"')
            edit(m.end(), m.end(), f" {quote}{up}{quote},", m)
        for m in re.finditer(rf"\$\{{{here}\}}", text):
            edit(m.end(), m.end(), f"/{up}", m)
        for m in re.finditer(rf"{here}(?=\s*\+\s*['\"`]/)", text):
            edit(m.end(), m.end(), f' + "/{up}"', m)
        fine_with(r"process\.argv\[1\]", r"import\.meta\.(?:url|filename)|__filename")
        for m in re.finditer(
            r"(?:(\w+)\s{0,9}=\s{0,9})?createRequire\(\s{0,9}(?:import\.meta\.url|__filename|import\.meta\.filename)\s{0,9}\)(\(?)",
            text,
        ):
            if (
                m[2]
                or not m[1]
                or m[1] != "require"
                and re.search(rf"\b{m[1]}(?:\.resolve)?\(\s{{0,9}}(?!\s{{0,9}}['\"][\w@])", text)
            ):
                return [], "asks where it is itself"
            done.append(m.span())
        fine(
            r"basename\(\s*(?:__filename|process\.argv\[1\]|import\.meta\.filename|fileURLToPath\(import\.meta\.url\))|process\.argv\[1\]\??\.(?:endsWith|includes|match)|(?:const|let|var)\s+__filename\s*=\s*(?:url\.)?fileURLToPath\(import\.meta\.url\)"
        )
        marks = r"__dirname|__filename|import\.meta\.(?:url|dirname|filename|glob\w*)|process\.argv\[1\]|require\.main\.(?:filename|path|paths)|process\.mainModule|\bmodule\.(?:path|paths|filename|parent)\b|require\.context"
        spans = sorted((a, b) for a, (b, _) in imports(text, ext).items())
        for m in re.finditer(
            r"\b(?:require|import)(?:\.resolve)?\s{0,9}\(([^)\n]{0,200})", text
        ):  # require('./part-' + name)
            if (
                re.search(r"['\"`]\.{1,2}/", m[1])
                and not any(a <= m.end() and m.start() <= b for a, b in spans)
                and not t.talk(m.start())
            ):
                return [], "brings in what is beside it by a name that is put together"
    elif ext == ".dart":
        for a, (b, spec) in imports(text, ext).items():
            if ":" not in spec:
                edits.append((a, b, _spec(path, new, spec, moved).removeprefix("./")))
        marks = r"Platform\.script|Platform\.packageConfig"
    elif ext == ".py":
        for m in re.finditer(
            r"\bPath\(\s*__file__\s*\)(?:\.(?:resolve|absolute)\(\s*(?:strict=\w+)?\s*\))*\.(?:parents\[\s*(\d+)\s*\]|parent\b)",
            text,
        ):
            if not steps:
                return [], "asks where it is itself"
            if m[1]:
                edit(m.start(1), m.end(1), str(int(m[1]) + steps), m)
            else:
                edit(m.end(), m.end(), ".parent" * steps, m)
        for m in re.finditer(
            r"((?:os\.)?path\.dirname|\bdirname)\(\s*(?:(?:os\.)?path\.(?:abspath|realpath)\(\s*__file__\s*\)|__file__)\s*\)",
            text,
        ):
            if not steps:
                return [], "asks where it is itself"
            if "path(" in m[0]:
                edit(m.start(), m.end(), f"{m[1]}(" * steps + m[0] + ")" * steps, m)
            else:  # “python a.py” in its folder: there __file__ has no folder to go up from
                edit(
                    m.start(),
                    m.end(),
                    f"{m[1]}(" * steps
                    + m[0].replace("__file__", f"{m[1].removesuffix('dirname')}abspath(__file__)")
                    + ")" * steps,
                    m,
                )
        fine(
            r"basename\(\s*__file__|Path\(\s*__file__\s*\)\.(?:name|stem)\b|open\(\s*__file__|Path\(\s*__file__\s*\)\.read_"
        )
        fine(r"basename\(\s*sys\.argv\[0\]|Path\(\s*sys\.argv\[0\]\s*\)\.(?:name|stem)\b")
        fine_with(r"sys\.argv\[0\]", r"[Uu]sage")
        mod = module(text)
        if not mod.good:
            return [], "is Python that cannot be read"
        for level, _, _, a, _ in mod.froms:
            if level:
                if (
                    not steps
                    or not (m := re.match(r"from[ \t]{0,99}(\.{1,20})", text[a : a + 200]))
                    or len(m[1]) != level
                ):
                    return [], "brings in what is beside it"
                edits.append((a + m.start(1), a + m.end(1), m[1] + "." * steps))
        marks = r"__file__|sys\.path\[0\]|\bpkgutil\b|importlib\.resources|sys\.argv\[0\]|__package__|__spec__|__path__|__main__\.|\binspect\.(?:getfile|getsourcefile|stack|currentframe)|co_filename"
    elif ext in SHELL:
        form = DIRNAME
        for m in re.finditer(form, text):
            if re.search(r"dirname\s+(?:--\s+)?[\"']?$", text[: m.start()][-40:]):
                return [], "asks where it is itself"
            edit(m.end(), m.end(), f"/{up}", m)
        if (
            edits
            and re.search(r"dirname\s+(?:--\s+)?[\"']?\$\{?[A-Za-z_]", text.replace("BASH_SOURCE", ""))
            and not re.search(rf"cd\s+(?:--\s+)?(?:-P\s+)?[\"']?(?:{form})", text)
        ):
            return [], "asks where it is itself"
        fine_with(r"BASH_SOURCE", r"\[\s", r"\$\{?0")
        fine(rf"basename\s+(?:--\s+)?{REAL}")
        marks = r"BASH_SOURCE|\$\{0(?!\}|##)|\$\{\(%\)|funcsourcetrace|\$0:|\bpath_helper\b|\w{1,60}=\"?\$\{?0\b"
        for m in re.finditer(r"\$\{?0\b", text):
            before = text[t.line(m.start())[0] : m.start()]
            if (
                (k := max(before.rfind(w) for w in ("dirname", "readlink", "realpath"))) >= 0
                and ")" not in before[k:]
                and not any(a <= m.start() < b for a, b in done)
                and not t.talk(m.start())
            ):
                return [], "asks where it is itself"
    else:  # PowerShell
        for m in re.finditer(r"(?i)\$(?:PSScriptRoot\b|\{PSScriptRoot\})", text):
            if not steps:
                return [], "asks where it is itself"
            a, b = t.line(m.start())
            before = text[a : m.start()]
            if t.talk(m.start()):
                continue
            inside = before.count('"') % 2 == 1
            if '@"' in text or not inside and before.count("'") % 2:
                return [], "asks where it is itself"
            to = "(Split-Path " * steps + "$PSScriptRoot" + ")" * steps
            if inside:
                edit(m.start(), m.end(), "$" + to, m)
            elif word := re.match(
                r"[\\/][^\s\"'(){};,|&]*", text[m.end() : b]
            ):  # . $PSScriptRoot\common.ps1 is one word, and only quotes keep it one
                edit(m.start(), m.end(), f'"${to}', m)
                edits.append((m.end() + word.end(), m.end() + word.end(), '"'))
            else:
                edit(m.start(), m.end(), to, m)
        for m in re.finditer(
            r"(?i)Split-Path(?:\s-Parent|\s-Path){0,2}\s\$(?:MyInvocation\.MyCommand\.(?:Path|Definition)|PSCommandPath)\b(?:\s-Parent)?",
            text,
        ):
            if not steps or '@"' in text:
                return [], "asks where it is itself"
            edit(m.start(), m.end(), "Split-Path (" * steps + m[0] + ")" * steps, m)
        marks = r"(?i)\$\{?PSCommandPath|\$MyInvocation\.(?:MyCommand\.(?:Path|Definition|Source)|InvocationName|PSScriptRoot)"
    for m in re.finditer(marks, text):
        if not any(a <= m.start() < b for a, b in done) and not t.talk(m.start()):
            return [], "asks where it is itself"
    return edits, ""


def _spec(path: str, new: str, spec: str, moved: Callable[[str], str]) -> str:
    """An import or address that begins at the file, written for its new place."""
    whole = posixpath.normpath(posixpath.join(posixpath.dirname(path) or ".", spec))
    whole = moved(whole)
    out = posixpath.relpath(whole, posixpath.dirname(new) or ".")
    out = out if out.startswith("..") else "./" + out if out != "." else "."
    return out + "/" if spec.endswith("/") and not out.endswith("/") else out


def beside(tree: Tree, path: str, new: str, text: str) -> str:
    """Why a script needs what is beside it: Python brings that in by its bare name, and JavaScript belongs to the package above it."""
    here, there, ext = posixpath.dirname(path), posixpath.dirname(new), posixpath.splitext(path)[1].lower()
    if ext == ".py":
        mod = module(text)
        for first in sorted(mod.first()):
            at = posixpath.join(here, first)
            if f"{at}.py" in tree.files or at in tree.folders and (not here or first != here.split("/")[0]):
                return f"brings in {first}, which is beside it"
            if f"{(x := posixpath.join(there, first))}.py" in tree.files or x in tree.folders and there:
                return f"would find another {first} beside it"
        if re.search(r"import_module|__import__|runpy|spec_from_file", text):
            for s in mod.strings:
                if (
                    re.fullmatch(r"[A-Za-z_]\w*", s)
                    and posixpath.join(here, f"{s}.py") in tree.files
                    and posixpath.join(here, f"{s}.py") != path
                ):
                    return f"brings in {s}, which is beside it"
        if (
            f"{here}/__init__.py" in tree.files
            and f"{there}/__init__.py" not in tree.files
            and any(
                re.search(r"find_packages|\bpackages\b|build-backend", tree.texts.get(x, ""))
                for x in tree.texts
                if x.rsplit("/", 1)[-1] in ("setup.py", "setup.cfg", "pyproject.toml")
            )
        ):
            return "is part of a package that is built, and its new folder is not (it has no __init__.py)"
    elif ext in JS | {".dart"}:
        for name in ("package.json", "tsconfig.json") if ext in JS else ("pubspec.yaml",):
            old, now = (
                next(
                    (
                        d
                        for d in [posixpath.dirname(x), *above(posixpath.dirname(x)), ""]
                        if posixpath.join(d, name) in tree.files
                    ),
                    None,
                )
                for x in (path, new)
            )
            if old != now:
                return f"would belong to another {name}"
        if ext in JS:
            spans = imports(text, ext)
            for m in re.finditer(r"""(['"`])(\.{1,2}/[\w@./-]{1,200})\1""", text):
                if (
                    m.start(2) not in spans
                    and (got := imported(tree, path, m[2]))
                    and got != imported(tree, "x", m[2])
                    and not re.match(r"\s{0,9},\s{0,9}import\.meta\.url", text[m.end() : m.end() + 40])
                    and not re.search(r"(?:join|resolve)\([^()\n]{0,150}$", text[max(0, m.start() - 160) : m.start()])
                ):
                    return f"names {m[2]}, which is beside it"
    return ""


# ---- the plan ----


def _line(text: str, at: int) -> int:
    return text.count("\n", 0, at) + 1


def _short(a: str, b: str) -> tuple[str, str]:
    """A long line, before and after, cut to the part that changes. “…” says that it was cut."""
    if max(len(a), len(b)) <= 400:
        return a, b
    n = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    k = next((i for i, (x, y) in enumerate(zip(reversed(a[n:]), reversed(b[n:]))) if x != y), min(len(a), len(b)) - n)
    first, last = max(0, n - 60), max(0, k - 60)
    out = (("…" if first else "") + x[first : len(x) - last] + ("…" if last else "") for x in (a, b))
    return tuple(x if len(x) <= 2000 else f"{x[:900]} … more changes in between … {x[-900:]}" for x in out)


def _rewrite(hit: Hit, text: str, moves: dict[str, str]) -> tuple[int, int, str] | None:
    """The new text for one place, or None when it cannot be written."""
    old, new, said = hit.of, moves[hit.of], text[hit.at : hit.end]
    if hit.how in ("dots", "dotted", "from"):
        whole = posixpath.dirname(new) if hit.how == "from" else posixpath.splitext(new)[0]
        if any(not re.fullmatch(r"[A-Za-z_]\w*", x) for x in whole.split("/") if x):
            return None
        if hit.how == "dots" or hit.how == "from" and not said.startswith("."):
            if hit.base and not whole.startswith(hit.base + "/") or whole == hit.base:
                return None
            return hit.at, hit.end, whole[len(hit.base) :].strip("/").replace("/", ".")
        rel = posixpath.relpath(whole or ".", posixpath.dirname(moves.get(hit.path, hit.path)) or ".")
        return (
            hit.at,
            hit.end,
            "." * (rel.split("/").count("..") + 1) + ".".join(x for x in rel.split("/") if x not in ("..", ".")),
        )
    if hit.how == "parts":
        between = posixpath.relpath(posixpath.dirname(new), posixpath.dirname(old) or ".")
        if between.startswith(".."):
            return None
        before, quote = text[: hit.at - 1], text[hit.at - 1]
        sep = "," if before.rstrip().endswith(",") else " /"
        return hit.at, hit.end, f"{quote}{sep} {quote}".join([*between.split("/"), said])
    around = (
        said if re.search(r"[\\/]", said) else re.search(r"[\\/]*$", text[max(0, hit.at - 2) : hit.at])[0]
    )  # “%~dp0a.ps1” has none
    slash = (
        "\\\\"
        if "\\\\" in around
        else "\\"
        if "\\" in around or not around and hit.path.lower().endswith((".cmd", ".bat"))
        else "/"
    )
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


def plan(
    repo: str,
    at: str,
    moves: dict[str, str],
    others: list[dict] = (),
    progress: Progress = lambda **_: None,
    cancelled: Callable[[], bool] = lambda: False,
    tree: Tree | None = None,
) -> dict:
    """moves: {from: to}. others: more repositories, that may start these files too. Nothing is changed.

    Returns the moves that can be made, the edits of each file as (line, before, after), its new text, and what stays with the reason."""
    tree = tree or read(repo, at, progress, cancelled)
    stays: dict[str, dict] = {}

    every: dict[str, set[tuple[str, str, int]]] = defaultdict(
        set
    )  # all that holds it back, and not only the first thing
    never: set[str] = set()  # no change of one line would help these

    def stop(p: str, why: str, path: str = "", line: int = 0, firm: bool = False) -> None:
        stays.setdefault(p, {"path": p, "to": moves[p], "why": why, "by": path, "line": line})
        every[p].add((why, path or p, line))
        never.update({p} if firm else ())

    low = Counter(new.lower() for new in moves.values())
    lower = {p.lower(): p for p in tree.files}
    for p, new in moves.items():
        ext = posixpath.splitext(p)[1].lower()
        if p not in tree.files:
            stop(p, "is not in this version", firm=True)
        elif not _good(new) or posixpath.basename(new) != posixpath.basename(p):
            stop(p, "would get a name that does not work everywhere", firm=True)
        elif low[new.lower()] > 1 or lower.get(new.lower(), p) != p or any(d.lower() in lower for d in above(new)):
            stop(p, "would land on another file", firm=True)
        elif not re.fullmatch(r"[\w@.+/-]+", p):
            stop(p, "has a space or a sign in its path that makes it hard to find who names it", firm=True)
        elif rule := mentions.ignored(tree, p, new):
            stop(p, f"would land where a rule in {rule} leaves it out", rule, firm=True)
        elif ext not in FOLLOWS:
            stop(p, "is in a language that it cannot follow yet", firm=True)
        elif p not in tree.texts:
            stop(p, "has letters that cannot be read", firm=True)
        elif posixpath.splitext(posixpath.basename(p))[0].lower() in ("index", "__init__", "__main__", "conftest"):
            stop(p, "has a name that stands for its folder", firm=True)
        elif why := beside(tree, p, new, tree.texts[p]):
            stop(p, why)
    some = [p for p in moves if p not in stays]
    hits = find(tree, some, progress, cancelled)
    also = [
        p for p in stays if p not in never
    ]  # these stay for what they say themselves. Who names them is still worth to know
    for h in [*hits, *(find(tree, also, progress, cancelled) if also else [])]:
        if h.how == "stop":
            stop(h.of, h.why, h.path, _line(tree.texts.get(h.path, ""), h.at) if h.end else 0)
    for p, (path, said) in mentions.patterns(tree, {p: moves[p] for p in [*some, *also]}).items():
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
        lines = [
            (i + 1, *_short(a.rstrip("\r"), b.rstrip("\r"))) for i, (a, b) in enumerate(zip(before, after)) if a != b
        ]
        if lines:
            shown.append({"path": p, "to": good.get(p, p), "lines": lines})
    return {
        "repo": repo,
        "commit": at,
        "moves": [{"from": p, "to": new} for p, new in sorted(good.items(), key=lambda x: (x[1], x[0]))],
        "edits": shown,
        "stays": sorted(stays.values(), key=lambda s: s["path"]),
        "frees": frees({p: r for p, r in every.items() if p not in never}),
        "unread": sorted(tree.unread),
        "texts": {p: t for p, t in texts.items() if t != tree.texts[p]},
    }


def _good(path: str) -> bool:
    return (
        bool(path)
        and all(
            re.fullmatch(r"[\w@+ .()\[\]-]{1,100}", x)
            and x.strip(" .")
            and not x.endswith((".", " "))
            and x.lower() != ".git"
            and not re.fullmatch(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", x, re.I)
            for x in path.split("/")
        )
        and len(path) < 200
    )


def _edits(tree: Tree, moves: dict[str, str], hits: list[Hit], stop: Callable) -> dict[str, list[tuple[int, int, str]]]:
    out: dict[str, list[tuple[int, int, str]]] = defaultdict(list)

    def moved(whole: str) -> str:
        """Where a path without its ending goes to."""
        for p, new in moves.items():
            if (
                whole == p
                or whole == posixpath.splitext(p)[0]
                or posixpath.splitext(whole)[0] == posixpath.splitext(p)[0]
                and posixpath.splitext(whole)[1] in (".js", ".mjs", ".cjs", ".jsx")
            ):
                return posixpath.join(posixpath.dirname(new), posixpath.basename(whole))
        return whole

    for p, new in moves.items():
        some, why = own(p, new, tree.texts[p], moved)
        if why:
            stop(p, why)
        out[p] += some
    for h in hits:
        if h.of in moves and h.how != "stop":
            if (
                h.path in moves
                and h.how in ("import", "dotted")
                or h.path in moves
                and h.how == "from"
                and tree.texts[h.path][h.at : h.end].startswith(".")
            ):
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
    for h in find(
        after, list(moves.values()), only={p for p, _ in was} | set(moves.values()) | {moves.get(p, p) for p in texts}
    ):
        if h.how == "stop" and h.why not in (PUT_TOGETHER, GOES_THROUGH):
            out[back[h.of]] = "could not be followed any more after the move"
        elif h.how != "stop":
            now[h.path, h.of] += 1
    for (path, new), n in was.items():
        if now[path, new] < n:
            out[back[new]] = "could not be followed any more after the move"
    for p, new in moves.items():
        ext = posixpath.splitext(p)[1].lower()
        first, then = (
            [s for _, (_, s) in sorted(imports(t, ext).items()) if s.startswith(".")]
            for t in (tree.texts[p], after.texts[new])
        )
        for a, b in zip(first, then):
            x, y = imported(tree, p, a), imported(after, new, b)
            if moves.get(x, x) != y:
                out[p] = "could not be followed any more after the move"
    return out


def _abroad(
    repo: str, tree: Tree, targets: list[str], others: list[dict], cancelled: Callable[[], bool]
) -> list[tuple[str, str]]:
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
        want = [
            (p, b)
            for p, b, size in files
            if size <= work.MOST
            and (os.path.splitext(p)[1].lower() in work.TEXT)
            and work._user(p, os.path.splitext(p)[1].lower()) != "docs"
            and not work.aside(p)
        ]
        for i, ((p, _), raw) in enumerate(zip(want, git.read(r["path"], [w[1] for w in want]))):
            if i % 200 == 0 and cancelled():
                raise Cancelled
            out += [
                (f"{folders[n].replace(os.sep, '/').rsplit('/', 1)[-1]}: {p}", t)
                for at, t in who.named(n, raw.decode("utf-8", "replace"))
                if at == 0
            ]
    return out


def suggest(items: list[dict], tree: Tree, now: float, twins: set[str] = frozenset()) -> list[dict]:
    """Which scripts could go into which folder. items: the tools of this one repository, from the list of tools. twins: files that exist twice, for a person to choose from."""
    out: list[dict] = []
    crowd: dict[str, list[dict]] = defaultdict(list)
    for e in items:
        d = posixpath.dirname(e["path"])
        if (
            e["kind"] == "tool"
            and e["path"] in tree.files
            and d
            and d.rsplit("/", 1)[-1].lower() in work.TOOLS - CLOSED
            and not CLOSED & set(d.lower().split("/"))
        ):
            crowd[d].append(e)
    for d, some in sorted(crowd.items()):
        if len(some) < CROWDED:
            continue
        there = {x[len(d) + 1 :].lower(): x for x in tree.folders if posixpath.dirname(x) == d}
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
                out += [
                    {
                        "from": e["path"],
                        "to": f"{have or f'{d}/{names[0]}'}/{posixpath.basename(e['path'])}",
                        "why": why,
                        "does": e["does"],
                    }
                    for e, why in mine
                ]
    return out


def frees(every: dict[str, set[tuple[str, str, int]]], most: int = 5) -> list[dict]:
    """What to change first, and how many scripts could move then. A script moves only when all that holds it back is gone, so some changes only help together."""
    out, done, left = [], set(), dict(every)
    while left and len(out) < most:
        best = None
        for need in {frozenset(r - done) for r in left.values()}:
            some = sorted(p for p, r in left.items() if r <= done | need)
            rank = (len(some) / len(need), len(some), sorted(need))
            if best is None or rank > best[0]:
                best = rank, need, some
        _, need, some = best
        out.append(
            {"changes": [{"why": why, "by": path, "line": line} for why, path, line in sorted(need)], "paths": some}
        )
        done |= need
        left = {p: r for p, r in left.items() if p not in some}
    return out


def held(stays: list[dict]) -> list[dict]:
    """What keeps scripts where they are, the place that holds back the most first. One line can hold back a whole folder, and then that is the one to look at."""
    by: dict[tuple, list[str]] = defaultdict(list)
    for s in stays:
        by[s["why"], s["by"], s["line"]].append(s["path"])
    return [
        {"why": why, "by": path, "line": line, "paths": paths}
        for (why, path, line), paths in sorted(by.items(), key=lambda x: -len(x[1]))
    ]


def look(
    repos: list[dict],
    repo: str,
    moves: dict[str, str] | None = None,
    progress: Progress = lambda **_: None,
    cancelled: Callable[[], bool] = lambda: False,
) -> dict:
    """The plan for one of these repositories, and it is kept for the page. moves: what a person chose. Without it: what this suggests."""
    if not (this := next((r for r in repos if r["path"] == repo), None)):
        raise ValueError("Choose one of your repositories first.")
    at = commit(repo, this["version"])
    tree = read(repo, at, progress, cancelled)
    why: dict[str, dict] = {}
    if moves is None:
        found = work.load("tools")
        mine = next(
            (
                i
                for i, r in enumerate((found or {"repos": []})["repos"])
                if r["path"] == repo and r["version"] == this["version"]
            ),
            None,
        )
        if mine is None:
            tools.look(repos, progress, cancelled)
            found = work.load("tools")
            mine = next(i for i, r in enumerate(found["repos"]) if r["path"] == repo)
        twins = {
            found["items"][i]["path"]
            for k in ("drift", "twins")
            for x in found["worth"][k]
            for i in x["items"]
            if found["items"][i]["repo"] == mine
        }
        why = {
            x["from"]: x
            for x in suggest(
                [e for e in found["items"] if e["repo"] == mine and e["kind"] != "command"], tree, time.time(), twins
            )
        }
        moves = {p: x["to"] for p, x in why.items()}
    else:
        why = {x["from"]: x for x in ((work.load("tidy") or {}).get("all") or []) if x["from"] in moves}
    got = plan(repo, at, moves, [r for r in repos if r["path"] != repo], progress, cancelled, tree)
    del got["texts"]
    of = Counter(posixpath.dirname(p) for p in tree.files)
    out = got | {
        "held": held(got["stays"]),
        "at": time.time(),
        "version": this["version"],
        "name": os.path.basename(repo.rstrip("/\\")),
        "all": list(why.values()),
        "moves": [
            m | {"why": why.get(m["from"], {}).get("why", ""), "does": why.get(m["from"], {}).get("does", "")}
            for m in got["moves"]
        ],
        "before": {d: of[d] for d in sorted({posixpath.dirname(m["from"]) for m in got["moves"]})},
    }
    work.save("tidy", out)
    return {"moves": len(out["moves"]), "stays": len(out["stays"]), "edits": sum(len(e["lines"]) for e in out["edits"])}
