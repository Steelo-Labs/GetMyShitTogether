"""Before you write it: is it here already? One answer, with what it rests on.

It knows the functions, classes, scripts and commands of a repository, by its name, by the comment above it and by what it calls. The question
is what somebody is about to write, in plain words. The answer is one of four:

  use     it is here, and this is how to reach it
  extend  something here does a part of it, and this is what the question asks for on top
  merge   it is here more than once: which one to keep, what the others can do that it cannot, and who has to move
  new     nothing here does it, and this is where things like it live

It reads what was committed, and changes nothing. It can be wrong, so it always says where to look.
"""

from __future__ import annotations

import ast
import os
import posixpath
import re
import sys
import time
from collections import Counter, defaultdict
from collections.abc import Callable

from . import crew, git, keep, meaning, shape, tools, unused, work
from .scan import Cancelled, Progress

ORDER = 25  # goes up when what is kept has another shape
ARCHIVES = {"archive", "archives", "_archive", "_archives", "deprecated"}
NEAR = 240  # how many the words pick, and how many the language model
BOTH = 0.05  # how much the words of the question count next to what it means
SAME = 0.8  # as near as this is the same job, whatever the words
JOB = 0.74  # and this near with WHOLE of the words too
CLOSE = 0.71  # below this it is no answer. Questions about chess, sheet music and faxes came to .70 at most
WHOLE = (
    0.62  # this much of the question must be in the words of one thing. Without the model this is all there is to go by
)
ALIKE = 0.6  # two things that share this much code are versions of each other
# Code whose functions it cannot tell apart. It says so, as “nothing here does this” would not be true then.
STRANGE = {
    ".ex",
    ".exs",
    ".erl",
    ".hs",
    ".lua",
    ".clj",
    ".cljs",
    ".zig",
    ".nim",
    ".ml",
    ".fs",
    ".vb",
    ".m",
    ".mm",
    ".pl",
    ".pm",
    ".r",
    ".jl",
    ".groovy",
    ".sol",
    ".fish",
    ".sql",
    ".astro",
    ".cr",
    ".elm",
    ".pas",
    ".gd",
    ".f90",
    ".vala",
    ".hx",
    ".coffee",
}
_SCRIPT = re.compile(r"<script\b([^>]*)>([\s\S]*?)</script>", re.I)
_NAMES = {
    "main",
    "default",
    "build",
    "dispose",
    "initState",
    "toString",
}  # so many have one of these that it says nothing
_NOTE = re.compile(r"^\s*(?:///?|\*|#|/\*\*?)\s?")
_LINES = re.compile(r"^\s*(?://|\*|#|/\*|@|\*/)")
_TITLED = re.compile(
    r"\b(?:it|test|describe|group|testWidgets)\s*(?:\.\w+)*\(\s*['\"`]|^[ \t]*(?:async )?def test_", re.M
)


# ---- what there is ----


def _above(lines: list[str], line: int) -> str:
    """The comment that stands right above this line, and marks such as @override in between do not matter."""
    some: list[str] = []
    for at in range(line - 2, max(-1, line - 40), -1):
        if not _LINES.match(lines[at]):
            break
        if not lines[at].lstrip().startswith("@"):
            some.append(_NOTE.sub("", lines[at]).replace("*/", "").strip())
    words = [x for x in reversed(some) if not re.fullmatch(r"[-=*─━═/#\s]*", x)]
    cut = next((i for i, x in enumerate(words) if x.startswith("@")), len(words))
    said = " ".join(words[:cut]).strip()
    return "" if re.match(r"(?:eslint|ts-|prettier|noqa|ignore|coverage|c8|istanbul)", said) else said


def _inside(text: str) -> dict[tuple[int, int], str]:
    """Of Python: what stands between three quotes under the first line of each function and class, by its first and last line. The first line can be that of a mark above it."""
    out: dict[tuple[int, int], str] = {}
    for x in ast.walk(shape.tree(text) or ast.Module([], [])):
        if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            said = re.sub(r"\s+", " ", ast.get_docstring(x) or "").strip()
            for line in (x.lineno, *(d.lineno for d in x.decorator_list)):
                out.setdefault((line, x.end_lineno), said)
    return out


def _one(said: str) -> str:
    m = re.match(r"(.{15,}?[.!?])(?=\s+[A-Z“\"(`]|$)", said)
    one = (m[1] if m else said).strip()
    return one[:197] + "…" if len(one) > 198 else one


def _thing(
    path: str,
    lines: list[str],
    line: int,
    end: int,
    name: str,
    kind: str,
    open_: bool,
    role: str,
    of: str = "",
    parts: str = "",
    inside: str = "",
) -> dict:
    said = inside or _above(lines, line)
    return {
        "path": path,
        "line": line,
        "end": end,
        "name": f"{of}.{name}" if of else name,
        "kind": kind,
        "open": open_,
        "role": role,
        "does": tools.hush(_one(said)),
        "by": [],
        "n": 0,
        "at": -1,
        "words": {
            "name": f"{of} {name}" if of else name,
            "does": tools.hush(said[:700]),
            "folder": " ".join(path.rsplit(".", 1)[0].split("/")[-2:]),
            "parts": parts,
        },
    }


# What a file gives away in a line of its own: export { a, b }; export default a; module.exports = { a }; exports.a = a
_GIVEN = re.compile(
    r"^[ \t]*(?:export\s*\{([^}]*)\}(?!\s*from)|export\s+default\s+([\w$]+)\s*;?\s*$|(?:module\.)?exports(?:\.\w+)?\s*=\s*(\{[^}]*\}|[\w$]+))",
    re.M,
)


def _things(f: unused.File, text: str, helper: bool) -> list[dict]:
    """The functions and classes of one file that somebody else could want."""
    lines, out, role = text.split("\n"), [], "helper" if helper else f.role
    inside = _inside(text) if f.ext == ".py" else {}
    given = (
        {x for m in _GIVEN.finditer(text) for x in re.findall(r"[\w$]+", m[1] or m[2] or m[3] or "")}
        if f.ext not in (".py", ".dart")
        else set()
    )
    for k, p in enumerate(f.pieces):
        if (
            p.kind not in ("function", "class", "method", "extension")
            or p.name in _NAMES
            or p.kind == "method"
            and (p.name.startswith("_") or p.end - p.line < 3)
        ):
            continue
        of = f.pieces[p.of] if p.of >= 0 else None
        out.append(
            _thing(
                f.path,
                lines,
                p.line,
                p.end,
                p.name,
                p.kind,
                (of or p).offered or (of or p).name in given or f.ext == ".py",
                role,
                of.name if of else "",
                " ".join(sorted(x for x in p.names | p.parts if len(x) > 3)[:60]),
                inside.get((p.line, p.end), ""),
            )
            | {"at": k}
        )
    # The methods of a class that builds on another one belong to the class there. Here each is a thing of its own.
    whole = [
        p
        for k, p in enumerate(f.pieces)
        if p.kind == "class" and p.end - p.line > 3 and not any(q.of == k for q in f.pieces)
    ]
    if whole:
        for name, a, b in _outer(text, f.ext):
            of = next((p for p in whole if p.line <= a and b <= p.end), None)
            if of and name not in _NAMES and not name.startswith("_") and b - a >= 3:
                out.append(
                    _thing(
                        f.path,
                        lines,
                        a,
                        b,
                        name,
                        "method",
                        of.offered or of.name in given or f.ext == ".py",
                        role,
                        of.name,
                        inside=inside.get((a, b), ""),
                    )
                )
    return out


def _outer(text: str, ext: str) -> list[tuple[str, int, int]]:
    """(name, first line, last line) of each function that is not inside another one."""
    out: list[tuple[str, int, int]] = []
    for name, a, b, _ in sorted(work.functions(text, ext, *work.tokens(text, ext)), key=lambda x: (x[1], -x[2])):
        if not out or b > out[-1][2]:
            out.append((name, a, b))
    return out


def _others(path: str, ext: str, text: str, helper: bool) -> list[dict]:
    """The functions of a language whose imports it cannot follow, and of the code in a page. Who uses them is not known."""
    if ext in (".vue", ".svelte"):
        code, ext = list(re.sub(r"[^\n]", " ", text)), ".ts"
        for m in _SCRIPT.finditer(text):
            code[m.start(2) : m.end(2)] = m[2]
        text = "".join(code)
    lines = text.split("\n")
    return [
        _thing(path, lines, a, b, name, "function", ext != ".ts", "helper" if helper else work.role(path))
        for name, a, b in _outer(text, ext)
        if name not in _NAMES
    ]


def _put_away(path: str) -> bool:
    """Does it lie aside only as somebody put it into an archive? A build, or code of others, is no user: dist/beds.js would stand in the way of src/beds.ts."""
    *above, name = path.split("/")
    return not tools._aside("/".join([*(x for x in above if x.lower() not in ARCHIVES), name]))


def _read(path: str, ext: str, text: str) -> dict:
    """What one file has in it. It hangs on nothing but this file, so it is kept until the file changes."""
    out: dict = {"file": None, "names": [], "items": [], "tool": None, "strange": False}
    if "\0" in text[:4000]:
        return out
    # What lies aside, such as in a folder named archives, is not offered to anybody. What it uses is in use all the same.
    made = tools._aside(path) or bool(tools._GENERATED.search(text[:600]))
    helper = work.role(path) == "test" and not _TITLED.search(text)
    wanted = not made and (work.role(path) != "test" or helper)
    if ext in unused.READS:
        r = unused.Repo()
        out["names"], out["file"] = r.add(path, text, ext, made), unused.pack(r.files[0])
        if wanted:
            out["items"] = _things(r.files[0], text, helper)
        out["strange"] = ext == ".py" and not shape.tree(text)
    elif wanted and (ext in work.CODE or ext in (".vue", ".svelte")):
        out["items"] = _others(path, ext, text, helper)
    if ext in tools.SCRIPTS and not made and tools._kind(path, ext, text) in ("tool", "hook"):
        one, whole = (tools.hush(x) for x in tools.says(path, text, ext))
        stem = posixpath.basename(path).split(".")[0]
        out["tool"] = {
            "path": path,
            "line": 0,
            "end": 0,
            "name": posixpath.basename(path),
            "kind": tools._kind(path, ext, text),
            "open": True,
            "role": "tool",
            "does": one,
            "by": [],
            "n": 0,
            "words": {
                "name": stem
                if stem.lower() not in tools.PLAIN
                else f"{stem} {posixpath.basename(posixpath.dirname(path))}",
                "does": one,
                "more": whole[len(one) :][:1500],
                "folder": " ".join(path.split("/")[-3:-1]),
                "parts": " ".join(sorted(set(tools._FLAG.findall(text)))[:40]),
            },
        }
    return out


def _plain_text(raw: bytes) -> str:
    return raw.decode("utf-8", "replace").replace("\r\n", "\n")


def _read_some(repo: str, some: list[tuple[str, str, str, bytes | None]]) -> list[dict]:
    """(path, id, ending, what is in it when git does not have it) of a few files, and what each has in it. This can run in another process."""
    out, had = [], git.read(repo, [b for _, b, _, raw in some if raw is None])
    for path, blob, ext, raw in some:
        text = _plain_text(next(had) if raw is None else raw)
        out.append(_read(path, ext, text) | {"blob": blob})
        if ext not in unused.READS | unused.PAGES | unused.SETTINGS | {".ipynb"} and "\0" not in text[:4000]:
            out[-1]["names"] = sorted(set(unused._CODE_FILE.findall(text)))
    return out


def home_of(repo: str) -> str:
    """Under which name its notes are kept: the same for all worktrees of it."""
    there = (git.ask(repo, "rev-parse", "--git-common-dir") or ".git").strip()
    return os.path.normcase(os.path.abspath(os.path.join(repo, there)))


def look(
    repo: str,
    version: str = "HEAD",
    progress: Progress = lambda **_: None,
    cancelled: Callable[[], bool] = lambda: False,
    slot: str = "",
) -> dict:
    """Everything in this repository that can be used again. Kept. After a commit only the files that changed are read again, and who uses what is worked out anew.
    slot: kept under a name of its own, for whoever asks for two versions by turns."""
    commit = git.commit(repo, version)
    if not commit:
        raise ValueError(f"{repo} cannot be read with git at {version}.")
    home = home_of(repo) + slot
    kept = work.load("before " + home)
    kept = (
        kept
        if kept and kept["order"] == ORDER and kept.get("model") == (meaning.MODEL if meaning.ready() else None)
        else None
    )
    if kept and kept["commit"] == commit:
        return kept | {"repo": repo}
    began = time.time()
    every = [(p, b, os.path.splitext(p)[1].lower(), size) for p, b, size in git.files(repo, commit) if p != keep.FILE]
    want = [
        (p, b, ext)
        for p, b, ext, size in every
        if size < tools._most(ext)
        and ext in unused.READS | unused.PAGES | unused.SETTINGS | tools.SCRIPTS | {".ipynb"}
        and (not tools._aside(p) or ext in unused.READS and _put_away(p))
        and ext != ".md"
    ]
    there, had = {p for p, *_ in every}, {}
    for other in (home_of(repo), home_of(repo) + " before", home):  # the other version has most of the same files
        if (some := work.load("before-files " + other) or {}).get("order") == ORDER:
            had |= some["files"]
    files = {p: had[p] for p, b, _ in want if p in had and had[p]["blob"] == b}
    settings = (
        unused.PAGES | unused.SETTINGS | {".ipynb"}
    )  # these say things about other files, so they are read each time
    known, defined, texts = unused.Repo(), [], {}
    todo, sizes, done = [w for w in want if w[0] not in files], {p: size for p, _, _, size in every}, 0
    jobs = [(*w, git.held(w[1])) for w in todo]
    for some in crew.share(_read_some, repo, jobs, sum(sizes[w[0]] for w in todo), cancelled):
        for (path, *_), one in zip(todo[done:], some):
            files[path] = one
        done += len(some)
        progress(stage="Reading what there is", done=done, total=len(todo), at=todo[done - 1][0])
    told = [w for w in want if w[2] in settings]
    for (path, *_), raw in zip(told, git.read(repo, [w[1] for w in told])):
        if "\0" not in (text := _plain_text(raw))[:4000]:
            texts[path] = text
    items, scripts = [], {}
    for path, _, ext in want:  # in one order, whatever was read just now
        f = files[path]
        if f["file"]:
            known.put(unused.unpack(f["file"]), f["names"])
        elif ext in settings:
            if path in texts:
                known.other(path, texts[path], ext)
                defined += [
                    (path, *c, tools._call(path, c[0], texts[path], there))
                    for c in tools.commands(path, texts[path])
                    if work._user(path, "") != "ci"
                ]
        else:
            known._name(path, set(f["names"]))
        items += [e | {"words": dict(e["words"])} for e in f["items"]]
        if f["tool"]:
            scripts[path] = f["tool"] | {"calls": [], "words": f["tool"]["words"] | {"call": ""}}
    by_name: dict[str, list[str]] = defaultdict(list)
    for path in scripts:
        by_name[posixpath.basename(path)].append(path)
    for path, name, runs, said, call in defined:
        starts = tools._runs(runs, by_name, path)
        for p in starts:
            if call not in scripts[p]["calls"]:
                scripts[p]["calls"].append(call)
                scripts[p]["words"]["call"] = " ".join(scripts[p]["calls"][:6])
        if len(starts) != 1:
            items.append(
                {
                    "path": path,
                    "line": 0,
                    "end": 0,
                    "name": name,
                    "kind": "command",
                    "open": True,
                    "role": "tool",
                    "does": tools.hush(said.split("\n")[0] or re.sub(r"\s+", " ", runs))[:198],
                    "by": [],
                    "n": 0,
                    "calls": [call],
                    "words": {"name": name, "does": tools.hush(said[:700]), "more": tools.hush(runs[:600])},
                }
            )
    items += scripts.values()
    progress(stage="Looking who uses what")
    users, idle, rows = known.users(), {}, known.look()
    for x in rows:
        for path, line, *_ in [(x["path"], x["line"]), *x["with"]]:
            idle[path, line] = x["by"]
    for e in items:
        if (at := e.pop("at", None)) is not None:
            some = users.get((e["path"], at), [])
            e["n"], e["by"], e["idle"], e["followed"] = (
                len(some),
                some[:40],
                (idle.get((e["path"], e["line"])) or idle.get((e["path"], 0), "")) if at >= 0 else "",
                at >= 0,
            )
    unread = Counter(
        ext
        for p, _, ext, size in every
        if (ext in STRANGE or size >= tools._most(ext) and ext in work.CODE) and not work.aside(p)
    ) + Counter(ext for p, _, ext in want if files[p]["strange"])
    result = {
        "order": ORDER,
        "repo": repo,
        "commit": commit,
        "at": time.time(),
        "took": round(time.time() - began, 1),
        "items": items,
        "idle": _told(rows),
        "unasked": _told(known.unasked),
        "has": {  # every thing by its name, also those that are no function
            f.path: [p.name if p.of < 0 else f"{f.pieces[p.of].name}.{p.name}" for p in f.pieces] for f in known.files
        },
        "loads": _loads(known, texts, {p for p, *_ in every}),
        "unread": dict(unread.most_common()),
        "files": len(want),
        "model": None,
    }
    _mean(result, kept, progress, cancelled)
    work.save("before-files " + home, {"order": ORDER, "files": files})
    work.save("before " + home, result)
    return result


def _told(rows: list[dict]) -> list[dict]:
    """What nobody uses, as it is kept."""
    return [
        {k: x[k] for k in ("path", "line", "name", "kind", "by", "lines", "all")} | {"with": [w[:4] for w in x["with"]]}
        for x in rows
    ]


_BRINGS = re.compile(
    r"""\b(?:from|import)\s*(?:\(\s*)?["']([^"'\s]{1,200})["']|<(?:script|link)\b[^>]{0,200}?\b(?:src|href)=["']([^"'\s]{1,200})["']"""
)
_ENDS = ("", ".ts", ".js", ".tsx", ".jsx", ".vue", ".svelte", "/index.ts", "/index.js")


def _is_own(where: str, found: str, path: str, there: set[str], needs: set[str]) -> bool:
    """Is this the file that a Python import means? `import logging` in a test is not app/core/logging.py."""
    if where.startswith("."):
        return True
    parts = where.split(".")
    root = found.removesuffix(".py").removesuffix("/__init__").removesuffix("/".join(parts)).rstrip("/")
    if not root:
        return True
    if f"{root}/__init__.py" in there or parts[0] in sys.stdlib_module_names or len(parts) == 1 and parts[0] in needs:
        return False
    if len(parts) == 1:  # a script takes what stands next to it, and little else
        return f"{path}/".startswith(root + "/")
    around = posixpath.dirname(root)  # src/shop/till.py is shop.till for all that stands beside src
    return not around or path.startswith(around + "/")


def _loads(known: unused.Repo, texts: dict[str, str], there: set[str]) -> dict[str, list[str]]:
    """Which file loads which. The code in a page, such as Beds.vue, was read as Beds.vue.ts, and what loads a page is found here."""

    def real(path: str) -> str:
        page = path.removesuffix(".ts")
        return page if posixpath.splitext(page)[1] in unused.PAGES and page in there else path

    needs = {x.lower().replace("-", "_") for x in known.needs}
    out: dict[str, set[str]] = defaultdict(set)
    for i, f in enumerate(known.files):
        if f.ext == ".py":
            out[f.path] |= {
                path
                for where in f.takes
                for j in known.means(f, where)
                if _is_own(where, path := known.files[j].path, f.path, there, needs)
            }
        else:
            out[real(f.path)] |= {real(known.files[j].path) for j in known.loads(i)}
    asks = [
        (real(f.path), where) for f in known.files for where in f.takes if posixpath.splitext(where)[1] in unused.PAGES
    ]
    asks += [
        (path, m[1] or m[2])
        for path, text in texts.items()
        if posixpath.splitext(path)[1] in unused.PAGES
        for m in _BRINGS.finditer(text)
    ]
    by_name: dict[str, list[str]] = defaultdict(list)
    for p in there:
        by_name[posixpath.basename(p)].append(p)
    for path, where in asks:
        where, here = where.split("?")[0], posixpath.dirname(path)
        if where[:1] == "." or posixpath.splitext(path)[1] in (".html", ".htm"):
            # "/src/main.ts" in a page begins at the folder of the page, or at the top
            roots = [posixpath.join(here, where.lstrip("/"))] + [where.lstrip("/")] * (where[:1] == "/")
            some = [p for r in roots for e in _ENDS if (p := posixpath.normpath(r) + e) in there]
        else:  # @/parts/Bed.vue: the file that ends so, of several the one that stands closest
            tail = where.lstrip("@~$/")
            near = [p for e in _ENDS[:7] for p in by_name.get(posixpath.basename(tail) + e, ())[:300]]
            some = [
                p
                for p in near
                if f"/{p}".removesuffix(posixpath.splitext(p)[1]).endswith("/" + posixpath.splitext(tail)[0])
            ]
            some = (
                sorted(some, key=lambda p: (-len(posixpath.commonprefix([p, path])), p))
                if "/" in tail
                else some[:1] * (len(some) == 1)
            )
        if some:
            out[path].add(some[0])
    return {k: sorted(v - {k}) for k, v in out.items() if v - {k}}


def _mean(result: dict, before: dict | None, progress: Progress, cancelled: Callable[[], bool]) -> None:
    """What each one means, in numbers. What was read the last time is not read again."""
    if not meaning.ready():
        return
    note = meaning.noted(
        [_text(e) for e in result["items"]],
        before,
        lambda done, total: progress(stage="Reading what it all means", done=done, total=total),
        cancelled,
    )
    if note is None:
        raise Cancelled
    result.update(note)


# ---- the question ----


def _text(e: dict) -> str:
    def plain(s: str) -> str:
        return " ".join(re.sub(r"[-_.]+", " ", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", s)).split())

    name, file = plain(e["words"]["name"]), plain(posixpath.basename(e["path"]).split(".")[0])
    return (f"{name}. {e['does']}" if e["does"] else f"{name} ({file})" if e["line"] else name)[:300]


def ways(question: str) -> list[str]:
    """One question in several wordings: “split a list in groups / chunks of n items”."""
    return list(dict.fromkeys(x for w in re.split(r"\s+/\s+|\n", question) if (x := w.strip()))) or [question]


def _asked(question: str) -> list[str]:
    """The wordings that can be looked for: those with a word in them that says something, and no more than eight."""
    return [w for w in ways(question) if tools.terms(w)][:8] or [question]


def rank(found: dict, question: str, index: tools.Index | None = None) -> list[dict]:
    """What comes nearest to any of its wordings."""
    best: dict[int, dict] = {}
    index = index or tools.Index(found["items"])
    for way in _asked(question):
        for at, e in enumerate(
            sorted(_rank(found, way, index), key=lambda e: (-e["fit"], not e["open"], e["path"], e["line"]))
        ):
            had = best.get(e["id"])
            best[e["id"]] = (e if not had or e["fit"] > had["fit"] else had) | {
                "place": min(at, had["place"]) if had else at
            }  # the best of one wording counts, however low its score
    return sorted(best.values(), key=lambda e: (-e["fit"], not e["open"], e["path"], e["line"]))


def _rank(found: dict, question: str, index: tools.Index) -> list[dict]:
    """What comes nearest: each with how much of the question is in it (has), which words are not (lacks), and how near it is in what it means (means)."""
    items, asked = found["items"], list(dict.fromkeys(tools.terms(question)))
    if not asked:
        raise ValueError("Say in a few words what it should do.")
    said_as = {
        t: w for w in reversed(re.findall(r"[^\W_]+", question)) for t in tools.terms(w)
    }  # “inside”, not “insid”
    got = {i: s for s, i, _ in index.ask(question, NEAR)}
    near: dict[int, float] = {}
    if found.get("rows") and meaning.ready() and (said := meaning.question(question)) is not None:
        all_ = (meaning.unpack(found["rows"]) @ said / 127).tolist()
        near = {i: all_[i] for i in {*got, *sorted(range(len(items)), key=lambda i: -all_[i])[:NEAR]}}
    weight = {w: index.rare(w) if w in index.where else 2.0 for w in asked}
    out = []
    for i in {*got, *near}:
        words = {
            w for f in ("name", "does", "more", "folder", "call") for w in tools.terms(items[i]["words"].get(f, ""))
        }
        about = {v for w in words for n in tools._FAMILY.get(w, ()) for v in tools._MEMBERS[n]}
        has = sum(weight[w] * (1 if w in words else 0.6 if w in about else 0) for w in asked) / (
            sum(weight.values()) or 1
        )
        means = near.get(i, 0)
        out.append(
            items[i]
            | {
                "id": i,
                "has": round(has, 3),
                "means": round(means, 3),
                "lacks": [said_as.get(w, w) for w in asked if w not in words and w not in about],
                "fit": round((means + BOTH * has if near else got.get(i, 0) + 0.5 * has) + 0.01 * items[i]["open"], 4),
            }
        )
    return out


def _body(repo: str, commit: str, some: list[dict]) -> list[list[str]]:
    """The code of each of these, without the names that somebody made up."""
    ids = {p: b for p, b, _ in git.files(repo, commit)}
    paths = sorted({e["path"] for e in some})
    text = {
        p: raw.decode("utf-8", "replace").replace("\r\n", "\n").split("\n")
        for p, raw in zip(paths, git.read(repo, [ids[p] for p in paths]))
    }
    out = []
    for e in some:
        lines = text[e["path"]][e["line"] - 1 : e["end"]] if e["line"] else text[e["path"]]
        out.append(work.tokens("\n".join(lines), posixpath.splitext(e["path"])[1].lower())[0])
    return out


def _versions(repo: str, commit: str, first: dict, others: list[dict]) -> list[tuple[dict, list[str], list[str]]]:
    """Which of these are the same thing written again, with the names each one uses and the other does not."""
    some = [
        first,
        *(
            e
            for e in others
            if e["kind"] != "command"
            and first["kind"] != "command"
            and not (e["path"] == first["path"] and e["line"] <= first["end"] and first["line"] <= e["end"])
        ),
    ]  # a class and its method are no two
    if len(some) < 2:
        return []
    words = _body(repo, commit, some)
    pool = work.Pool(8)
    for w in words:
        pool.add(work.nameless(w), find=False)
    names = [{w for w in ws if len(w) > 3 and re.fullmatch(r"[A-Za-z_]\w*", w) and w not in work._KEEP} for ws in words]
    title = [set(tools.terms(e["words"]["name"])) for e in some]
    out = []
    for k in range(1, len(some)):
        small, big = sorted((0, k), key=lambda i: len(words[i]))
        # Two next to each other in one file are most often a pair that somebody made on purpose, such as toWhole and toFraction.
        same = (
            min(len(words[0]), len(words[k])) >= work.SMALL
            and pool.share(small, big) >= (0.9 if some[k]["path"] == first["path"] else ALIKE)
            and len(words[small]) >= 0.35 * len(words[big])
        )
        if (
            same
            or some[k]["path"] != first["path"]
            and some[k]["name"] == first["name"]
            and (len(title[0]) == 1 or len(names[0] & names[k]) >= 0.4 * min(len(names[0]), len(names[k])))
        ):
            out.append((some[k], sorted(names[k] - names[0])[:12], sorted(names[0] - names[k])[:12]))
    return out


def _worth(e: dict) -> tuple:
    """The one to keep: open to others, used by more, with words about itself."""
    return (
        e["open"] and not e.get("idle"),
        e["role"] != "helper",
        e["n"] + len(e.get("calls", ())),
        bool(e["does"]),
        -len(e["path"]),
    )


def _where(some: list[dict]) -> dict:
    """Where things like it live, by the ones that came nearest."""
    count: Counter = Counter()
    for k, e in enumerate(some[:12]):
        count[posixpath.dirname(e["path"])] += 1 / (3 + k)
    if not count:
        return {}
    folder = count.most_common(1)[0][0]
    return {
        "folder": folder,
        "like": list(dict.fromkeys(e["path"] for e in some[:12] if posixpath.dirname(e["path"]) == folder))[:3],
    }


def _short(e: dict) -> dict:
    return {k: v for k, v in e.items() if k not in ("words", "fit", "id", "place")}


def ask(
    repo: str,
    question: str,
    version: str = "HEAD",
    progress: Progress = lambda **_: None,
    cancelled: Callable[[], bool] = lambda: False,
) -> dict:
    """The one answer: use, extend, merge or new."""
    found = look(repo, version, progress, cancelled)
    some = rank(found, question)
    out = {
        "question": question,
        "repo": found["repo"],
        "commit": found["commit"],
        "meant": meaning.ready(),
        "answer": "new",
        "keep": None,
        "others": [],
        "lacks": [],
        "near": [_short(e) for e in sorted(some, key=lambda e: e["place"])[:20]],
        "ways": len(_asked(question)),
        "unread": found["unread"],
        "files": found["files"],
        "where": _where(some),
    }

    def fits(e: dict) -> int:
        """2: the same job. 1: close to it. 0: something else."""
        if not found.get("rows") or not out["meant"]:
            return 2 if e["has"] >= 0.9 else e["has"] >= WHOLE
        return 2 if e["means"] >= SAME or e["means"] >= JOB and e["has"] >= WHOLE else e["means"] >= CLOSE

    first = next((e for e in some[:5] if fits(e)), None)
    if not first:
        return out
    again = _versions(repo, found["commit"], first, [e for e in some[:40] if e["id"] != first["id"] and fits(e)])
    if again:
        family = sorted([first, *(e for e, _, _ in again)], key=_worth, reverse=True)
        keep = family[0]
        # What the others can do is told from the one to keep, and that may be another one than the first.
        told = {e["id"]: (more, less) for e, more, less in _versions(repo, found["commit"], keep, family[1:])}
        out |= {
            "answer": "merge",
            "keep": _short(keep),
            "others": [
                _short(e) | {"more": told.get(e["id"], ([], []))[0], "less": told.get(e["id"], ([], []))[1]}
                for e in family[1:]
            ],
            "lacks": keep["lacks"],
        }
        return out
    out |= {
        "answer": "use" if fits(first) == 2 and first["open"] else "extend",
        "keep": _short(first),
        "lacks": first["lacks"],
    }
    return out
