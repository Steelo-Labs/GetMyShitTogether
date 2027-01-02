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
    got = drop.draft(v, [x | {"also": len(x["with"])} for x in found], lambda texts: brought.extend(_imports(v, texts)))
    return {
        "repo": repo,
        "commit": at,
        "patch": got["patch"],
        "files": got["files"],
        "done": [_short(found[i]) for i in got["in"]],
        "imports": brought,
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
            if isinstance(x, (ast.Import, ast.ImportFrom)) and not _QUIET.search("\n".join(lines[x.lineno - 1 : x.end_lineno]))
            for a in x.names
            if _is_idle(uses, i, x, a, lines, asked)
        }
        if not mine:
            continue

        def dead(x, a) -> bool:
            return (x.lineno, a.asname or a.name) in mine  # noqa: B023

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


def _is_idle(uses: unused.Repo, i: int, x: ast.Import | ast.ImportFrom, a: ast.alias, lines: list[str], asked: dict) -> bool:
    f = uses.files[i]
    name = a.asname or a.name.split(".")[0]
    stem = posixpath.basename(f.path)[:-3]
    if a.name == "*" or a.asname == a.name or (i, name) in asked["one"] or (stem, name) in asked["said"]:
        return False
    if re.search(rf"\b{re.escape(name)}\b", "\n".join([*lines[: x.lineno - 1], *lines[x.end_lineno :]])):
        return False  # also in a remark or a text: a type can stand there
    if sum(1 for b in x.names if (b.asname or b.name.split(".")[0]) == name) > 1:
        return False
    base = "." * getattr(x, "level", 0) + (getattr(x, "module", None) or "") if isinstance(x, ast.ImportFrom) else a.name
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


# ---- in words ----


def text(got: dict, file: str) -> str:
    done, brought = got["done"], got["imports"]
    if not got["patch"]:
        return "Nothing can go without a question. gmst first . says what else there is.\n"
    kinds = [many(len(done), "thing that nobody uses", "things that nobody uses")] if done else []
    kinds += [many(len(brought), "import that its file does not use", "imports that their files do not use")] if brought else []
    out = [
        f"{file}: {' and '.join(kinds)}, in {many(got['files'], 'file')}. {got['lines']['-']:,} lines go, {got['lines']['+']:,} come. Made in {got['seconds']} seconds.",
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
