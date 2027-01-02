"""One patch for a whole repository: all that nobody uses and that can be taken out without a question. It is made, and not put in place.

An agent that has to clean a repository spends most of its time on finding things, and on editing them one by one. Both are done here. What is left
for whoever puts the patch in place is to run the tests of the project, which gmst never does by itself.
"""

from __future__ import annotations

import ast
import os
import posixpath
import re
import sys
import time
from collections import Counter
from collections.abc import Callable

from . import drop, ends, git, job, keep, shape, tools, unused
from .steps import many

# Files that are loaded for what they bring in, or that others ask for names that nobody can see.
_FOR_OTHERS = re.compile(
    r"^(?:__init__|conftest|settings\w*|\w*_settings|urls|models|admin|apps|signals|tasks|celery\w*|[wa]sgi)\.py$", re.I
)
_QUIET = re.compile(r"#\s*(?:noqa|type:|pylint|pyright|ruff|isort|nopycln|pragma)", re.I)


def look(
    repo: str,
    version: str = "HEAD",
    progress: Callable[..., None] = lambda **_: None,
    cancelled: Callable[[], bool] = lambda: False,
) -> dict:
    began = time.monotonic()
    at = git.commit(repo, version)
    if not at:
        raise ValueError(f"There is no version “{version}” in {repo}.")
    v = drop.Version(repo, at)
    uses = v.uses(progress, cancelled)
    stays = keep.read(repo, at)
    found = [
        x
        for x in uses.look()
        if x["by"] == "nobody"
        and all(keep.why(stays, p, n) is None for p, n in [(x["path"], x["name"]), *((w[0], w[2]) for w in x["with"])])
    ]
    progress(stage="Making the patch", done=0, total=0)
    brought: list[list] = []
    small: list[list] = []

    def more(texts: dict[str, str | None]) -> None:
        brought.extend(_imports(v, texts))
        small.extend(x for x in _small(v, texts) if keep.why(stays, x[0], "") is None)

    got = drop.draft(v, [x | {"also": len(x["with"])} for x in found], more)
    return {
        "repo": repo,
        "commit": at,
        "patch": got["patch"],
        "files": got["files"],
        "done": [_short(found[i]) for i in got["in"]],
        "imports": brought,
        "small": small,
        "look": [_short(found[i]) for i in got["calls"]],
        "left": [[*_short(found[i]), why] for i, why in got["out"]],
        "tests": job._tests(repo, at),
        "lines": Counter(
            line[:1]
            for line in got["patch"].decode("utf-8", "replace").split("\n")
            if line[:1] in "+-" and not line.startswith(("+++ ", "--- "))
        ),
        "seconds": round(time.monotonic() - began, 1),
    }


def _short(x: dict) -> list:
    return [x["path"], x["line"], x["name"]]


# ---- Python: names that are brought in, and that nothing in the file says ----


def _imports(v: drop.Version, texts: dict[str, str | None]) -> list[list]:
    """Takes them out of the texts. An import can do something by itself, so only those that do not, as far as anybody can see."""
    uses, out = v.uses(), []
    asked = _asked(uses)
    for i, f in enumerate(uses.files):
        if f.ext != ".py" or f.made or f.role not in ("product", "test", "tool") or f.path not in v.files:
            continue
        text = texts.get(f.path, v.text(f.path))
        if text is None or _FOR_OTHERS.search(posixpath.basename(f.path)) or i in asked["all"] or "__all__" in text:
            continue
        top = shape.tree(text)
        if top is None:
            continue
        lines, gone = text.split("\n"), []
        # Only what stands on top, and not in an if or a try: there it can be a question whether something is there.
        mine = {
            (x.lineno, a.asname or a.name)
            for x in top.body
            if isinstance(x, (ast.Import, ast.ImportFrom))
            and not _QUIET.search("\n".join(lines[x.lineno - 1 : x.end_lineno]))
            for a in x.names
            if _is_idle(uses, i, x, a, lines, asked)
        }
        if not mine:
            continue

        def dead(x, a) -> bool:
            return (x.lineno, a.asname or a.name) in mine

        after, _ = ends.python(text, dead)
        left = shape.tree(after)
        if after == text or left is None:
            continue
        try:
            drop._now(v, texts, f.path)
        except drop._Out:
            continue
        here = {a.asname or a.name for x in left.body if isinstance(x, (ast.Import, ast.ImportFrom)) for a in x.names}
        gone = sorted(n for _, n in mine if n not in here)
        texts[f.path] = after
        out += [[f.path, n] for n in gone]
    return out


def _asked(uses: unused.Repo) -> dict:
    """What other files ask of a file by name: all: everything of it, (file, name), and the end of every text that looks like garden.beds.cut, for a test that puts something in its place."""
    out: dict = {"all": set(), "one": set(), "said": set()}
    for f in uses.files:
        if f.ext != ".py":
            continue
        for where, names in f.gives:
            to = uses.means(f, where)
            out["all" if names is None else "one"].update(to if names is None else ((j, n) for j in to for n in names))
        for p in (f.top, *f.pieces):
            out["said"].update(tuple(says.split(".")[-2:]) for says in p.says if "." in says)
        loads = [j for where in set(f.takes) for j in uses.means(f, where)]
        parts = set().union(*(p.parts for p in (f.top, *f.pieces)))
        out["one"].update((j, n) for j in loads for n in parts)  # beds.cut, where cut is from tools
    return out


def _is_idle(
    uses: unused.Repo, i: int, x: ast.Import | ast.ImportFrom, a: ast.alias, lines: list[str], asked: dict
) -> bool:
    f = uses.files[i]
    name = a.asname or a.name.split(".")[0]
    stem = posixpath.basename(f.path)[:-3]
    if a.name in ("*", a.asname) or (i, name) in asked["one"] or (stem, name) in asked["said"]:
        return False
    if re.search(rf"\b{re.escape(name)}\b", "\n".join([*lines[: x.lineno - 1], *lines[x.end_lineno :]])):
        return False  # also in a remark or a text: a type can stand there
    if sum(1 for b in x.names if (b.asname or b.name.split(".")[0]) == name) > 1:
        return False
    base = (
        "." * getattr(x, "level", 0) + (getattr(x, "module", None) or "") if isinstance(x, ast.ImportFrom) else a.name
    )
    if base == "__future__":
        return False
    if base.split(".")[0] in sys.stdlib_module_names:
        return True
    if isinstance(x, ast.Import):
        return False  # import garden.signals: nobody says the name, and it may be there for what it does
    if f.role == "test":
        return False  # a test can need a name that it only brings in: pytest finds its helpers that way
    whole = f"{base}{'' if base.endswith('.') else '.'}{a.name}"
    if set(uses.means(f, whole)) - set(uses.means(f, base)):
        return False  # that is a file, and it is loaded by this
    mine = uses.means(f, base)
    return not any(uses.acts(j) for j in mine) if mine else not base.startswith(".")


# ---- what is empty, and pages ----

_STYLE = re.compile(r"\n*^<style(?![^>]*\bsrc\b)[^>]*>\s*</style>[ \t]*(?:\n|\Z)", re.M)
_LOAD = re.compile(r"\{%-?\s*load\s+([\w. ]+?)\s*-?%\}[ \t]*\n?")
_PAGE = re.compile(r"['\"]([\w./-]{1,200}\.(?:html|txt|jinja2?))['\"]")
_TAGS = {  # Django: what one of these gives to a page. Of another one gmst does not know all names
    "static": {"static", "get_static_prefix", "get_media_prefix"},
    "i18n": set(
        "trans translate blocktrans blocktranslate language language_name language_name_local language_name_translated language_bidi get_available_languages get_language_info get_language_info_list get_current_language get_current_language_bidi".split()
    ),
    "humanize": {"apnumber", "intcomma", "intword", "naturalday", "naturaltime", "ordinal"},
}


def _small(v: drop.Version, texts: dict[str, str | None]) -> list[list]:
    """Takes them out of the texts: [[path, what]]"""
    uses, out = v.uses(), []
    brought = {
        j for i, f in enumerate(uses.files) for where in {*f.takes, *f.later} for j in uses.means(f, where) if j != i
    }
    shown = _shown(v, texts)
    for path, ext, text in v.every(lambda _, e: e in (".py", ".vue", ".svelte", ".html")):
        after, what = texts.get(path, text), ""
        if after is None or re.search(r"[\"\\\x00-\x1f]", path):
            continue
        if ext == ".py":
            i = uses.at.get(path)
            if (
                posixpath.basename(path) != "__init__.py"
                and not text.strip()
                and i is not None
                and i not in brought
                and not uses._is_named(path)
            ):
                after, what = None, "the file, which is empty"
        elif ext != ".html":
            after, n = _STYLE.subn("\n", after)
            what = "a style block with nothing in it" if n else ""
        elif path in shown:
            after, what = None, "the page, which only that code showed"
        else:
            after, gone = _unloaded(after)
            what = f"load {' '.join(gone)}" if gone else ""
        if what:
            try:
                drop._now(v, {}, path)
            except drop._Out:
                continue
            texts[path] = after
            out.append([path, what])
    return out


def _shown(v: drop.Version, texts: dict[str, str | None]) -> set[str]:
    """The pages that only the code named that goes now. One that nothing ever named can be found by its name, and is left alone."""
    said: set[str] = set()
    for path, now in texts.items():
        if path.endswith(".py"):
            said |= {m[1] for m in _PAGE.finditer(v.text(path))} - {m[1] for m in _PAGE.finditer(now or "")}
    pages = {x: [p for p in v.files if p.endswith(f"/templates/{x}") or p == f"templates/{x}"] for x in said}
    pages = {x: some[0] for x, some in pages.items() if len(some) == 1}
    # A list of translations says where each text came from, and that is no use.
    for path, _, text in v.every(lambda _, e: e not in (".po", ".pot")) if pages else ():
        text = texts.get(path, text) or ""
        for x in [
            x
            for x in pages
            if x in text or path != pages[x] and re.search(rf"[\"'/]{re.escape(posixpath.basename(x))}[\"']", text)
        ]:
            del pages[x]
    return set(pages.values())


def _unloaded(text: str) -> tuple[str, list[str]]:
    gone: list[str] = []
    for m in reversed(list(_LOAD.finditer(text))):
        names = m[1].split()
        if "from" in names:
            continue
        rest = text[: m.start()] + text[m.end() :]
        words = set(re.findall(r"\w+", " ".join(re.findall(r"\{[%{].*?[%}]\}", rest, re.S))))
        idle = [x for x in names if x in _TAGS and not _TAGS[x] & words]
        if not idle:
            continue
        gone += idle
        left = [x for x in names if x not in idle]
        text = text[: m.start()] + (m[0].replace(m[1], " ".join(left)) if left else "") + text[m.end() :]
    return text, sorted(gone)


# ---- in words ----


def text(got: dict, file: str) -> str:
    done, brought, small = got["done"], got["imports"], got["small"]
    if not got["patch"]:
        return "Nothing can go without a question. gmst first . says what else there is.\n"
    kinds = [many(len(done), "thing that nobody uses", "things that nobody uses")] if done else []
    kinds += (
        [many(len(brought), "import that its file does not use", "imports that their files do not use")]
        if brought
        else []
    )
    kinds += [many(len(small), "small thing", "small things")] if small else []
    out = [
        f"{file}: {', '.join(kinds)}, in {many(got['files'], 'file')}. {got['lines']['-']:,} lines go, {got['lines']['+']:,} come. Made in {got['seconds']} seconds.",
        "",
        "Nothing was changed yet, and nobody ran it. Now:",
        f"  1. git apply --index {tools.quoted(file)}",
        f"  2. Run the tests: {got['tests'] or 'gmst found none here, so look through the patch'}",
        "  3. Run your formatter, if you have one.",
        f"  Back: git apply --index --reverse {tools.quoted(file)}",
        "",
        "Every name in it was followed through the whole repository, and searched for in settings, pages and scripts. What a person outside of this repository uses, gmst cannot see.",
        "",
        "What goes:",
    ]
    by: dict[str, list[str]] = {}
    for path, _, name in done:
        by.setdefault(path, []).append(name or "the whole file")
    for path, name in brought:
        by.setdefault(path, []).append(f"import {name}")
    for path, name in small:
        by.setdefault(path, []).append(name)
    out += [f"  {path}: {', '.join(some)}" for path, some in sorted(by.items())]
    if got["look"]:
        out += ["", "Look at these: a call makes them when their file is loaded. Does it do more than give a value?"]
        out += [f"  {path}:{line} {name}" for path, line, name in got["look"]]
    if got["left"]:
        out += ["", "Nobody uses these either. They are not in the patch:"]
        out += [f"  {path}{f':{line} {name}' if line else ''}: {why}" for path, line, name, why in got["left"]]
    out += ["", "Not in it: what only tests use, and code that is there twice. gmst first . has those."]
    return "\n".join(out) + "\n"


def write(got: dict, file: str) -> None:
    with open(file, "xb") as f:  # a file that is there is never written over
        f.write(got["patch"])


def name(folder: str) -> str:
    """A name that is free."""
    for n in range(1, 1000):
        if not os.path.lexists(one := os.path.join(folder, f"gmst{'' if n == 1 else f'-{n}'}.patch")):
            return one
    raise ValueError("There are 999 patches here already.")
