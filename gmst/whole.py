"""One patch for a whole repository: all that nobody uses and that can be taken out without a question. It is made, and not put in place.

An agent that has to clean a repository spends most of its time on finding things, and on editing them one by one. Both are done here. What is left
for whoever puts the patch in place is to run the tests of the project, which gmst never does by itself.
"""

from __future__ import annotations

import ast
import difflib
import os
import posixpath
import re
import sys
import time
from collections import Counter, defaultdict
from collections.abc import Callable

from . import drop, ends, fix, git, job, keep, once, once_js, once_over, once_page, shape, tools, unused, work
from .steps import many

# Files that are loaded for what they bring in, or that others ask for names that nobody can see.
_FOR_OTHERS = re.compile(
    r"^(?:__init__|conftest|settings\w*|\w*_settings|urls|models|admin|apps|signals|tasks|celery\w*|[wa]sgi)\.py$", re.I
)
MOST = 20  # copies that have to stay, in words
TURNS = 5  # how often it looks for another way when fix.py does not take what stands in several files
_QUIET = re.compile(r"#\s*(?:noqa|type:|pylint|pyright|ruff|isort|nopycln|pragma)", re.I)


def look(
    repo: str,
    version: str = "HEAD",
    progress: Callable[..., None] = lambda **_: None,
    cancelled: Callable[[], bool] = lambda: False,
    merge: bool = True,
) -> dict:
    began = time.monotonic()
    at = git.commit(repo, version)
    if not at:
        raise ValueError(f"There is no version “{version}” in {repo}.")
    v = drop.Version(repo, at)
    uses = v.uses(progress, cancelled)
    stays = keep.stays(repo, at)
    found = [
        x
        for x in uses.look()
        if x["by"] == "nobody"
        and not any(stays(p, n) for p, n in [(x["path"], x["name"]), *((w[0], w[2]) for w in x["with"])])
    ]
    unsure = [x for x in found if _may_do_more(v, x)]
    found = [x for x in found if x not in unsure]
    progress(stage="Making the patch", done=0, total=0)
    brought: list[list] = []
    small: list[list] = []
    merged: list[dict] = []
    copies: list[dict] = []

    v.ready(".py")

    def more(texts: dict[str, str | None], gone: ends.Gone) -> None:
        said = _said(v)
        brought.extend(_imports(v, texts, gone, said, stays))
        small.extend(_small(v, texts, said, stays))
        if merge:
            progress(stage="Looking for what is there twice", done=0, total=0)
            one, more_than_once = _merged(v, texts, stays, cancelled)
            merged.extend(one)
            copies.extend(more_than_once)

    got = drop.draft(v, [x | {"also": len(x["with"])} for x in found], more, stays)
    return {
        "repo": repo,
        "commit": at,
        "patch": got["patch"],
        "files": got["files"],
        "done": [_short(found[i]) for i in got["in"]],
        "along": got["along"],
        "texts": got["texts"],
        "imports": brought,
        "small": small,
        "merged": merged,
        "copies": copies,
        "merge": merge,
        "look": [_short(found[i]) for i in got["calls"]],
        "left": [[*_short(found[i]), why] for i, why in got["out"]]
        + [[*_short(x), "a call makes it, and that may do more than give a value"] for x in unsure],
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


def _may_do_more(v: drop.Version, x: dict) -> bool:
    """const off = bus.on("mow", …): nobody uses off, and yet somebody listens from then on."""
    uses = v.uses()
    for path, line, name in [_short(x), *(w[:3] for w in x["with"])]:
        f = uses.files[uses.at[path]]
        if f.ext in shape.JS and any(
            p.kind == "value"
            and p.line == line
            and p.name == name
            and not drop.is_only_made(drop.lines_of(v.text(path), p), f.ext)
            for p in f.pieces
        ):
            return True
    return False


# ---- what settings and texts ask for by name ----

_DOTTED = re.compile(r"(?<![\w.])[A-Za-z_]\w{0,80}(?:[.:][A-Za-z_]\w{0,80}){1,12}")
_QUOTED = re.compile(r"['\"]([A-Za-z_]\w{0,80}(?:[.:][A-Za-z_]\w{0,80}){0,12})['\"]")
_LISTS = re.compile(r"(?:^|[/.-])lock(?:\b|$)|\.(?:lock|sum|po|pot|svg|css|scss|less|csv|tsv|map|snap)$", re.I)


def _said(v: drop.Version) -> dict:
    """two: each two names that stand together in a setting, a script, a page or a text in Python, such as garden.cli:main. one: (file, word) for each single word between quotes in a test that loads this file"""
    out: dict = {"two": set(), "one": set()}

    uses = v.uses()
    tests = {f.path: uses.loads(i) for i, f in enumerate(uses.files) if f.role == "test" and f.ext == ".py"}
    for path, ext, text in v.every(lambda p, e: (e == ".py" or e not in unused.READS) and not _LISTS.search(p)):
        for one in {m[1] for m in _QUOTED.finditer(text)} if ext == ".py" else set(_DOTTED.findall(text)):
            names = re.split(r"[.:]", one)
            out["two"].update(zip(names, names[1:]))
            if len(names) == 1:
                out["one"].update((j, one) for j in tests.get(path, ()))
    return out


# ---- Python: names that are brought in, and that nothing in the file says ----

# A name that is brought in for what loading it does: from sklearn.experimental import enable_halving_search_cv
_DOES = re.compile(
    r"(?:^|[._])(?:enable|patch|install|regist|setup|init|load|activate|plugin|experimental|auto|hook|signals?|handlers?|compat|mpl_toolkits|future|builtins|unsloth|comet_ml|ddtrace)",
    re.I,
)
_LOUD = {"readline", "rlcompleter", "antigravity", "this", "site", "sitecustomize", "__future__"}
_WHOLE_FILE = re.compile(r"^\s*#\s*(?:ruff|flake8)\s*:\s*noqa", re.M | re.I)


def _imports(
    v: drop.Version, texts: dict[str, str | None], gone: ends.Gone, said: dict, stays: drop.Stays
) -> list[list]:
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
        if top is None or _WHOLE_FILE.search(text) or drop.hands_on(top):
            continue
        lines = text.split("\n")
        # Only what stands on top, and not in an if or a try: there it can be a question whether something is there.
        mine = {
            (x.lineno, a.asname or a.name): kind
            for x in top.body
            if isinstance(x, (ast.Import, ast.ImportFrom))
            and not _QUIET.search("\n".join(lines[x.lineno - 1 : x.end_lineno]))
            for a in x.names
            if not stays(f.path, a.asname or a.name) and (kind := _is_idle(uses, i, x, a, lines, asked["one"], said))
        }
        try:
            drop._now(v, texts, f.path)
        except drop._Out:
            continue
        # A file from here may do something when it is loaded, or what it loads: then it has to be loaded in another way too.
        for some in (set(mine), {x for x, kind in mine.items() if kind == "other"}):
            after, _ = ends.python(text, lambda x, a: (x.lineno, a.asname or a.name) in some)
            after = after if text.startswith("\n") else after.lstrip("\n")
            left = shape.tree(after)
            if after == text or left is None:
                break
            then = gone.copy()
            if then.quiet(unused.read(f.path, after, ".py")):
                continue
            gone._loads = then._loads
            here = {
                a.asname or a.name for x in left.body if isinstance(x, (ast.Import, ast.ImportFrom)) for a in x.names
            }
            texts[f.path] = after
            out += [[f.path, n] for n in sorted(n for _, n in some if n not in here)]
            break
    return out


def _asked(uses: unused.Repo) -> dict:
    """What other files ask of a file by name: all: everything of it, one: (file, name)."""
    out: dict = {"all": set(), "one": set()}
    for f in uses.files:
        if f.ext != ".py":
            continue
        for where, names in f.gives:
            to = uses.means(f, where)
            out["all" if names is None else "one"].update(to if names is None else ((j, n) for j in to for n in names))
        loads = [j for where in set(f.takes) for j in uses.means(f, where)]
        parts = set().union(*(p.parts for p in (f.top, *f.pieces)))
        out["one"].update((j, n) for j in loads for n in parts)  # beds.cut, where cut is from tools
    return out


def _is_idle(
    uses: unused.Repo,
    i: int,
    x: ast.Import | ast.ImportFrom,
    a: ast.alias,
    lines: list[str],
    asked: set[tuple[int, str]],
    said: dict,
) -> str:
    """Can this import go? "here": yes, when what it loads from this repository does nothing. "other": yes. Empty: no."""
    f = uses.files[i]
    name = a.asname or a.name.split(".")[0]
    stem = posixpath.basename(f.path)[:-3]
    if a.name in ("*", a.asname) or (i, name) in asked or (stem, name) in said["two"] or (i, name) in said["one"]:
        return ""
    if re.search(rf"\b{re.escape(name)}\b", "\n".join([*lines[: x.lineno - 1], *lines[x.end_lineno :]])):
        return ""  # also in a remark or a text: a type can stand there
    if sum(1 for b in x.names if (b.asname or b.name.split(".")[0]) == name) > 1:
        return ""
    if isinstance(x, ast.Import):
        # import garden.signals: nobody says the name, and it may be there for what it does. import importlib.util: another file may live on that
        plain = a.name in sys.stdlib_module_names and a.name not in _LOUD or a.name == "os.path"
        return "other" if plain and not uses.means(f, a.name) else ""
    base = "." * x.level + (x.module or "")
    whole = f"{base}{'' if base.endswith('.') else '.'}{a.name}"
    if mine := uses.means(f, base):
        if f.role == "test" or uses.for_others(f.path):
            return (
                ""  # pytest finds its helpers that way, and somebody who installs a package can ask for any name in it
            )
        return "" if set(uses.means(f, whole)) - set(mine) else "here"  # a file of its own is loaded by this
    if x.level or uses.means(f, whole) or base.split(".")[0] in _LOUD:
        return ""
    if base.split(".")[0] in sys.stdlib_module_names:
        return "other"
    return "" if f.role == "test" or _DOES.search(whole) else "other"


# ---- what is there more than once ----


def _merged(
    v: drop.Version, texts: dict[str, str | None], stays: drop.Stays, cancelled: Callable[[], bool]
) -> tuple[list[dict], list[dict]]:
    """Takes the copies out of the texts: [{"name", "to": where it is now, "at": [[path, line]] of each place as it was, "saves"}], and those that
    have to stay: [{"name", "at", "why"}]"""
    out = []
    code: dict[tuple[str, str], fix.Code] = {}  # files that were taken apart, as most stay the same from step to step
    known: dict[tuple[str, str], once_js._File] = {}
    plan = fix.plan(v.repo, v.commit, most=200, product=True, cancelled=cancelled, texts=texts, seen=code)
    for f in plan["fixes"]:
        at = _were(v, texts, f["at"])
        texts.update({p: t.replace("\r\n", "\n") for p, t in f["texts"].items()} | f["added"])
        out.append({"name": f["name"], "to": f["keep"], "at": at, "saves": f["saves"]})
    v.ready(tuple(shape.JS))
    files = {
        f.path: f.ext
        for f in v.uses().files
        if (f.ext == ".py" or f.ext in shape.JS)
        and not (f.made or f.path.endswith(".d.ts") or work.aside(f.path) or tools._aside(f.path) or stays(f.path, ""))
    }

    def text(path: str) -> str | None:
        return texts.get(path, v.text(path) if path in v.files else None)

    # Over the files first: then a file says the name of what it shares with others, and keeps nothing of its own that only calls that
    groups: dict[tuple[str, str], dict[str, tuple[str, str]]] = defaultdict(dict)
    for path, ext in files.items():
        if ext != ".py" and (now := text(path)) is not None:
            groups[fix.pack(path, v.files), work.role(path)][path] = now, ext
    if over := _over_files(v, texts, groups, stays, cancelled, code, known):
        out.extend(over[0])
        plan = over[1]
    made = {x["name"] for x in over[0]} if over else set()
    left = [{"name": x["name"], "at": _were(v, texts, x["at"]), "why": x["why"]} for x in plan["edges"]]
    for path, ext in files.items():
        if (now := text(path)) is None:
            continue

        def kept(name: str, path: str = path) -> bool:
            return stays(path, name)

        after, done = once.merge(now, kept) if ext == ".py" else once_js.merge(now, ext, kept, made, known)
        try:
            if done:
                drop._now(v, texts, path)
        except drop._Out:
            continue
        for x in done:
            at = _were(v, texts, [[path, n] for n in x["at"]])
            out.append({"name": x["name"], "to": path, "at": at, "saves": x["saves"]})
        if done:
            texts[path] = after
    new, done = _pages(v, texts, stays)
    for x in done:
        out.append({"name": "a page", "to": x["name"], "at": _were(v, texts, x["at"]), "saves": x["saves"]})
    texts.update(new)
    return out, left


def _over_files(
    v: drop.Version,
    texts: dict[str, str | None],
    groups: dict[tuple[str, str], dict[str, tuple[str, str]]],
    stays: drop.Stays,
    cancelled: Callable[[], bool],
    code: dict[tuple[str, str], fix.Code],
    known: dict[tuple[str, str], once_js._File],
) -> tuple[list[dict], dict] | None:
    """What stands in several files. Changes the texts, and gives the merges and what fix.py says last. None when there is nothing of the kind."""
    out: set[tuple[int, ...]] = set()
    for _ in range(TURNS):
        new: dict[str, str] = {}
        made: list[dict] = []
        for some in groups.values():
            now, done = once_over.merge(some, stays, out, {x["name"] for x in made}, known)
            new |= now
            made += done
        for path in [*new]:
            try:
                drop._now(v, texts, path)
            except drop._Out:
                out |= {x["key"] for x in made if path in {p for p, _ in x["at"]}}
        if not made:
            return None
        plan = fix.plan(
            v.repo,
            v.commit,
            most=200,
            product=True,
            cancelled=cancelled,
            texts=texts | new,
            seen=code,
            apart={x["name"] for x in made},
        )
        got = {f["name"]: f for f in plan["fixes"]}
        bad = {
            x["key"]
            for x in made
            if x["key"] in out
            or x["name"] not in got
            or {p for p, _ in got[x["name"]]["at"]} != {p for p, _ in x["at"]}
        }
        if not bad:
            break
        out |= bad
    else:
        return None
    mine, before = {x["name"]: x for x in made}, dict(texts)
    merged = []
    for f in plan["fixes"]:
        x = mine.get(f["name"])
        at = _were(v, before, x["at"]) if x else _were(v, texts | new, f["at"])
        merged.append({"name": f["name"], "to": f["keep"], "at": at, "saves": x["saves"] if x else f["saves"]})
    texts.update(new)
    for f in plan["fixes"]:
        texts.update({p: t.replace("\r\n", "\n") for p, t in f["texts"].items()} | f["added"])
    return merged, plan


def _pages(v: drop.Version, texts: dict[str, str | None], stays: drop.Stays) -> tuple[dict[str, str], list[dict]]:
    """The pages of Django, when this is a project with Django."""
    if not any("django" in where for f in v.uses().files if f.ext == ".py" for where in f.takes):
        return {}, []
    pages = {
        p: texts.get(p, t)
        for p, _, t in v.every(lambda p, e: e == ".html" and not work.aside(p) and not tools._aside(p))
    }
    tags = {
        posixpath.splitext(posixpath.basename(f.path))[0]: v.text(f.path)
        for f in v.uses().files
        if f.ext == ".py" and "/templatetags/" in f"/{f.path}"
    }
    return once_page.merge({p: t for p, t in pages.items() if t is not None}, tags, lambda path: stays(path, ""))


def _were(v: drop.Version, texts: dict[str, str | None], at: list[list]) -> list[list]:
    """The same places in the files as they are in this version, before anything was taken out."""
    out = []
    for path, line in at:
        now = texts.get(path)
        if now is not None and path in v.files and now != (then := v.text(path).replace("\r\n", "\n")):
            same = difflib.SequenceMatcher(None, now.split("\n"), then.split("\n"), autojunk=False)
            last = [b for b in same.get_matching_blocks() if b.size and b.a < line][-1:]
            line = last[0].b + min(line - last[0].a, last[0].size) if last else 1
        out.append([path, line])
    return out


# ---- what is empty, and pages ----

_STYLE = re.compile(r"^<style(?![^>]{0,500}\bsrc\b)[^>]{0,500}>\s{0,500}</style>[ \t]{0,99}(?:\n|\Z)", re.M)
_LOAD = re.compile(r"\{%-?\s{0,20}load\s{1,20}(\w[\w. ]{0,300}?)\s{0,20}-?%\}([ \t]{0,99}\n)?")
# Names that Django puts together by itself: garden/bed_list.html for a list of beds, 404.html, registration/login.html
_BY_NAME = re.compile(
    r"_(?:list|detail|form|confirm_delete|archive\w*)\.html$|(?:^|/)\d{3}\.html$|^(?:registration|admin|account|socialaccount|flatpages|sitemap)\b"
)
_PAGE = re.compile(r"['\"]([\w./-]{1,200}\.(?:html|txt|jinja2?))['\"]")
_TAGS = {  # Django: what one of these gives to a page. Of another one gmst does not know all names
    "static": {"static", "get_static_prefix", "get_media_prefix"},
    "i18n": set(
        "trans translate blocktrans blocktranslate language language_name language_name_local language_name_translated language_bidi get_available_languages get_language_info get_language_info_list get_current_language get_current_language_bidi".split()
    ),
    "humanize": {"apnumber", "intcomma", "intword", "naturalday", "naturaltime", "ordinal"},
}


def _small(v: drop.Version, texts: dict[str, str | None], said: dict, stays: drop.Stays) -> list[list]:
    """Takes them out of the texts: [[path, what]]"""
    uses, out = v.uses(), []
    brought = {
        j for i, f in enumerate(uses.files) for where in {*f.takes, *f.later} for j in uses.means(f, where) if j != i
    }
    shown = _shown(v, texts)
    for path, ext, text in v.every(lambda _, e: e in (".py", ".vue", ".svelte", ".html")):
        after, what = texts.get(path, text), ""
        if after is None or stays(path, ""):
            continue
        if ext == ".py":
            i = uses.at.get(path)
            folder, file = posixpath.split(path)
            if (
                file != "__init__.py"
                and not text.strip()
                and f"{folder}/__init__.py" in v.files
                and (file == "tests.py" or work.role(path) == "product")
                and (posixpath.basename(folder), file[:-3]) not in said["two"]
                and i is not None
                and i not in brought
                and not uses._is_named(path)
            ):
                after, what = None, "the file, which is empty"
        elif ext != ".html":
            after, n = _unstyled(after)
            what = "a style block with nothing in it" if n else ""
        elif path in shown:
            after, what = None, "the page, which only that code showed"
        else:
            after, gone = _unloaded(after)
            what = f"load {' '.join(gone)}" if gone else ""
        if what:
            try:
                drop._now(v, texts, path)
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
    pages = {
        x: [p for p in v.files if p.endswith(f"/templates/{x}") or p == f"templates/{x}"]
        for x in said
        if not _BY_NAME.search(x)
    }
    pages = {x: some[0] for x, some in pages.items() if len(some) == 1}
    # A list of translations says where each text came from, and that is no use.
    for path, ext, text in v.every(lambda _, e: e not in (".po", ".pot")) if pages else ():
        text = texts.get(path, text) or ""
        made = drop.holes(text) if ext in unused.READS | unused.PAGES else ()
        for x in [
            x
            for x in pages
            if x in text
            or path != pages[x]
            and re.search(rf"[\"'/]{re.escape(posixpath.basename(x))}[\"']", text)
            or any(x.startswith(a) and x.endswith(b) for a, b in made)
        ]:
            del pages[x]
    return set(pages.values())


def _unstyled(text: str) -> tuple[str, int]:
    out, at, n = "", 0, 0
    for m in _STYLE.finditer(text):
        above = text[at : m.start()].rstrip("\n")
        out, at, n = out + above + ("\n" if above else ""), m.end(), n + 1
    return out + text[at:], n


def _words(text: str) -> set[str]:
    """What stands in the {% … %} and {{ … }} of a page."""
    out: set[str] = set()
    at, ends_at = 0, {"%": 0, "{": 0}
    while (at := text.find("{", at)) >= 0:
        kind = text[at + 1 : at + 2]
        if kind not in ends_at:
            at += 1
            continue
        end = text.find("%}" if kind == "%" else "}}", at + 2)
        if end < 0:  # no more of these: look only for the other kind
            del ends_at[kind]
            at += 2
            continue
        out.update(re.findall(r"\w+", text[at + 2 : end]))
        at = end
    return out


def _unloaded(text: str) -> tuple[str, list[str]]:
    gone: list[str] = []
    words = _words(_LOAD.sub("", text))

    def without(m: re.Match) -> str:
        names = m[1].split()
        idle = [x for x in names if x in _TAGS and not _TAGS[x] & words]
        if "from" in names or not idle:
            return m[0]
        gone.extend(idle)
        left = [x for x in names if x not in idle]
        if left:
            return m[0].replace(m[1], " ".join(left))
        return "" if text[max(0, m.start() - 1) : m.start()] in ("", "\n") else m[2] or ""

    after = _LOAD.sub(without, text)
    return after, sorted(gone)


# ---- in words ----


def text(got: dict, file: str) -> str:
    done, brought, small = got["done"], got["imports"], got["small"]
    left = [f"  {path}{f':{line} {name}' if line else ''}: {why}" for path, line, name, why in got["left"]]
    if not got["patch"]:
        left = ["", "Nobody uses these, and they need a person or an agent:", *left] if left else []
        return "\n".join(["Nothing can go without a question. gmst first . says what else there is.", *left]) + "\n"
    kinds = [many(len(done), "thing that nobody uses", "things that nobody uses")] if done else []
    kinds += (
        [many(len(brought), "import that its file does not use", "imports that their files do not use")]
        if brought
        else []
    )
    kinds += [many(len(small), "small thing", "small things")] if small else []
    merged = got["merged"]
    if merged:
        kinds.append(many(len(merged), "thing that was there more than once", "things that were there more than once"))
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
    for path, name in got["along"]:
        by.setdefault(path, []).append(
            f"{name}, which only that used" if name else "then the whole file, as nothing is left in it"
        )
    for path, name in brought:
        by.setdefault(path, []).append(f"import {name}")
    for path, name in small:
        by.setdefault(path, []).append(name)
    out += [f"  {path}: {', '.join(some)}" for path, some in sorted(by.items())]
    if got["texts"]:
        out += ["", "Texts that only this code showed, out of every list of translations:"]
        out += [f"  {key} (in {many(n, 'file')})" for key, n in got["texts"]]
    if merged:
        out += [
            "",
            "What was there more than once, and is one now. gmst made up the names of those that it wrote, such as setUp or one that begins with _, so give them better ones:",
        ]
        for x in merged:
            places = ", ".join(f"{p}:{n}" for p, n in x["at"][:6]) + (", …" if len(x["at"]) > 6 else "")
            out.append(f"  {x['name']} in {x['to']}, for {len(x['at'])} places: {places}")
    if got["look"]:
        out += ["", "Look at these: a call makes them when their file is loaded. Does it do more than give a value?"]
        out += [f"  {path}:{line} {name}" for path, line, name in got["look"]]
    if left:
        out += ["", "Nobody uses these either. They are not in the patch:", *left]
    if stay := got["copies"]:
        out += ["", "These are there more than once, and stay so:"]
        for x in stay[:MOST]:
            places = ", ".join(f"{p}:{n}" for p, n in x["at"][:3]) + (", …" if len(x["at"]) > 3 else "")
            out.append(f"  {x['name']} ({places}): {x['why']}")
        out += [f"  And {len(stay) - MOST} more."] * (len(stay) > MOST)
    what = "copies that are not quite the same" if got["merge"] else "code that is there more than once"
    out += ["", f"Not in it: what only tests use, and {what}. gmst first . has those."]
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
