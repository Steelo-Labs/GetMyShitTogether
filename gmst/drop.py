"""A draft that takes unused code out: the pieces themselves, what is left over of them, and where else their names are written.

It makes a patch, and applies nothing. A person or an agent does that with “git apply”, on a branch, and runs the tests. What it is not sure of
stays out of the patch, with the reason. The other half is what saves the most time: every place that names the thing, and what kind of place that is,
so that nobody has to search for it again.
"""

from __future__ import annotations

import ast
import difflib
import os
import posixpath
import re
import textwrap
from collections import Counter, defaultdict
from collections.abc import Callable

from . import ends, fix, git, shape, tools, unused, work
from .scan import Cancelled, Progress

DOCS = {".md", ".mdx", ".txt", ".rst"}
MOST = 2_000_000  # bytes. A bigger file is not searched, and that is said
WORDS = 60  # a name that is in more places than this says nothing any more
_REMARK = re.compile(r"^\s*(?://|/?\*|#(?!!)|<!--)")


class Version:
    """What one commit has, read when it is asked for."""

    def __init__(self, repo: str, commit: str):
        self.repo, self.commit = repo, commit
        self.files = {p: (b, size) for p, b, size in git.files(repo, commit)}
        self._raw: dict[str, bytes] = {}
        self._uses: unused.Repo | None = None

    def raw(self, path: str) -> bytes:
        if path not in self._raw:
            self._raw[path] = next(git.read(self.repo, [self.files[path][0]])) if path in self.files else b""
        return self._raw[path]

    def text(self, path: str) -> str:
        return self.raw(path).decode("utf-8", "replace").replace("\r\n", "\n")

    def every(self, wanted=lambda path, ext: True):
        """(path, ending, text) of each file that is text and not too big."""
        some = [(p, os.path.splitext(p)[1].lower(), b) for p, (b, size) in self.files.items() if size <= MOST]
        some = [x for x in some if wanted(x[0], x[1])]
        for (path, ext, _), raw in zip(some, git.read(self.repo, [x[2] for x in some])):
            if b"\0" not in raw[:4000]:
                yield path, ext, raw.decode("utf-8", "replace").replace("\r\n", "\n")

    def uses(
        self,
        progress: Progress = lambda **_: None,
        cancelled: Callable[[], bool] = lambda: False,
        seen: dict | None = None,
    ) -> unused.Repo:
        """Who brings in and names what. seen: files that were read for another version, so that no file is read twice."""
        if self._uses is None:
            out, seen = unused.Repo(), {} if seen is None else seen
            for path, (blob, size) in self.files.items():  # too long to be read word for word
                if MOST < size <= tools.LONGEST and (ext := os.path.splitext(path)[1].lower()) in unused.READS:
                    out.big(path, next(git.read(self.repo, [blob])).decode("utf-8", "replace"), ext)
            for n, (path, ext, text) in enumerate(self.every(lambda p, e: e not in tools._NOT_READ)):
                if n % 300 == 0:
                    if cancelled():
                        raise Cancelled
                    progress(stage="Looking for code that nobody uses", done=n, total=len(self.files))
                key = path, self.files[path][0]
                if key in seen:
                    out.put(*seen[key])
                    continue
                many = len(out.files)
                tools.learn(out, path, text, ext)
                if ext in unused.READS and len(out.files) > many:
                    seen[key] = out.files[-1], out.tells[path]
            self._uses = out
        return self._uses


def _means(by: str, where: str, path: str) -> bool:
    """Does “from where”, written in the file by, mean the file path? Only what can be told from the names."""
    stem = re.sub(r"\.(?:d\.)?\w+$", "", path)
    stems = {path, stem, posixpath.dirname(path) if posixpath.basename(stem) == "index" else stem}
    if where.startswith("."):
        full = posixpath.normpath(posixpath.join(posixpath.dirname(by), where))
        return full in stems or re.sub(r"\.[cm]?[jt]sx?$", "", full) in stems
    if path.endswith(".dart"):
        inside = re.sub(r"^package:\w+/", "", where)
        return (
            path.endswith(f"/lib/{inside}") or path == f"lib/{inside}"
            if where.startswith("package:")
            else posixpath.normpath(posixpath.join(posixpath.dirname(by), where)) == path
        )
    tail = re.sub(r"\.[cm]?[jt]sx?$", "", re.sub(r"^[@~#][\w-]*/", "", where))
    return "/" in tail and any(
        x == tail or x.endswith(f"/{tail}") for x in stems
    )  # a short name such as @/beds/old, which a setting explains


# ---- where else it is named ----


def named(v: Version, items: list[dict]) -> tuple[list[list[dict]], int]:
    """For each item: every place that writes its name, [{path, line, text, what}]. And how many files were too big to search.

    what: document, comment, test, setting, brings (it is brought in there, and not used), other (that file does not bring this one in, so it means something else), look."""
    looks = []
    for x in items:
        stem = posixpath.basename(x["path"]).split(".")[0]
        if x["kind"] == "file":
            folder = posixpath.basename(posixpath.dirname(x["path"]))
            word = f"{folder}/{stem}" if stem.lower() in work.EVERYWHERE or len(stem) < 4 else stem
            looks.append((x, word, re.compile(rf"(?<![\w$-]){re.escape(word)}(?![\w$-])")))
        else:
            own = x["name"].rsplit(".", 1)[-1]
            looks.append((x, own, re.compile(rf"(?<![\w$]){re.escape(own)}(?![\w$])")))
    goes: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for x in items:
        for path, line, _, lines in ([x["path"], x["line"], x["name"], x["lines"]], *x.get("with", ())):
            goes[path].append((line, line + lines - 1) if line else (0, 1 << 30))
    out: list[list[dict]] = [[] for _ in items]
    for path, ext, text in v.every():
        some = [(i, x, r) for i, (x, word, r) in enumerate(looks) if word in text]
        lines = text.split("\n") if some else []
        for i, x, r in some:
            for m in r.finditer(text):
                n = text.count("\n", 0, m.start()) + 1
                if (
                    any(a <= n <= b for a, b in goes.get(path, ()))
                    or out[i]
                    and (out[i][-1]["path"], out[i][-1]["line"]) == (path, n)
                ):
                    continue
                out[i].append(
                    {
                        "path": path,
                        "line": n,
                        "text": lines[n - 1].strip()[:160],
                        "what": _what(v, x, path, ext, text, lines[n - 1], m),
                    }
                )
                if len(out[i]) > 5000:
                    break
    return out, sum(size > MOST for _, size in v.files.values())


def _what(v: Version, x: dict, path: str, ext: str, text: str, line: str, m: re.Match) -> str:
    if ext in DOCS:
        return "document"
    if _REMARK.match(line):
        return "comment"
    if work.role(path) == "test":
        return "test"
    if ext not in work.CODE:
        return "setting"
    if path == x["path"]:
        return "other" if "." in x["name"] else "look"
    if (
        ext in shape.JS
        and any(a.start() <= m.start() < a.end() and _means(path, a[3], x["path"]) for a in ends._FROM.finditer(text))
        or ext == ".dart"
        and any(a.start() <= m.start() < a.end() for a in ends._DART.finditer(text))
    ):
        return "brings"
    stem = re.escape(posixpath.basename(x["path"]).rsplit(".", 1)[0])
    near = (
        re.search(rf"^\s*(?:from|import)\b[^\n]*\b{stem}\b", text, re.M)
        if ext == ".py"
        else re.search(rf"['\"][^'\"\n]*\b{stem}(?:\.\w+)?['\"]", text)
    )
    return "look" if near or x["kind"] == "file" else "other"


# ---- the patch ----


class _Out(Exception):
    """This one is not in the draft. Says why."""


def draft(v: Version, items: list[dict], more: Callable[[dict[str, str | None]], None] | None = None) -> dict:
    """{"patch": bytes, "in": numbers of the items that it takes out, "out": [(number, why)], "files": how many it changes, "calls": those that a call makes when the file is loaded}. more: what else to take out of the texts"""
    left: list[tuple[int, str]] = []
    done: list[int] = []
    calls: list[int] = []
    texts: dict[str, str | None] = {}  # None: the file goes
    every = [[[x["path"], x["line"], x["name"]], *(w[:3] for w in x.get("with", ()))] for x in items]
    gone = ends.Gone(v.uses())
    todo, again = [*range(len(items))], True
    while todo and again:  # what is only brought in by another one of these can go once that one is out
        left, before = [], len(todo)
        for i in todo:
            x = items[i]
            now, then = dict(texts), gone.copy()
            try:
                if x.get("also", 0) > len(x.get("with", ())):
                    raise _Out("too much goes with it for one draft")
                uses: dict[str, set[str]] = defaultdict(set)
                for path, line, name in every[i]:
                    then.add(path, name if line else "")
                    uses[path] |= _take(v, now, path, line, name)
                mine = [(path, name if line else "") for path, line, name in every[i]]
                for path in uses:
                    own = [n for p, n in mine if p == path and n and "." not in n]
                    along = _orphans(v, now, path, uses[path])
                    _tidy(v.text(path), now, path, uses[path], own + along)
                    for name in along:
                        then.add(path, name)
                    mine += [(path, name) for name in along]
                    if _is_bare(now[path], path) and then.holders(path, "") <= then.files and not _tests(then, path):
                        now[path] = None  # nothing is left in it but what it brought in
                        then.add(path, "")
                        mine.append((path, ""))
                if x.get("by") == "nobody" and (by := next((t for p, n in mine if not n for t in _tests(then, p)), "")):
                    raise _Out(f"{by} loads it")
                _loose(v, now, then, mine)
            except _Out as e:
                left.append((i, str(e)))
                continue
            texts, gone = now, then
            if any(
                p.kind == "value"
                and p.of < 0
                and p.name == name
                and _called("\n".join(v.text(path).split("\n")[p.line - 1 : p.end]), f.ext)
                for path, line, name in every[i]
                if line
                for f in [v.uses().files[v.uses().at[path]]]
                for p in f.pieces
            ):
                calls.append(i)
            done.append(i)
        todo = [i for i, _ in left]
        again = len(todo) < before
    _unsaid(v, texts)
    if more:
        more(texts)
    patch = b"".join(_diff(v, p, t) for p, t in sorted(texts.items()) if t is None or t != v.text(p))
    return {
        "patch": patch,
        "in": sorted(done),
        "out": left,
        "files": sum(t is None or t != v.text(p) for p, t in texts.items()),
        "calls": calls,
    }


def _loose(v: Version, texts: dict[str, str | None], gone: ends.Gone, some: list[tuple[str, str]]) -> None:
    """Cut the loose ends in the other files, and make sure that none is left."""
    files = gone.uses.files
    changed = {path for path, _ in some if texts.get(path) is not None}
    for i in sorted({i for path, name in some for i in gone.holders(path, name)} - gone.files):
        f = files[i]
        if f.path not in v.files:  # the code in a page
            raise _Out(f"{f.path.rsplit('.', 1)[0]} may still bring it in")
        text = _now(v, texts, f.path)
        if text is None:
            continue
        after, names = gone.without(f, text)
        if f.ext == ".py" and shape.tree(after) is None:
            raise _Out(f"{f.path} would not be right without it")
        g = unused.read(f.path, after, f.ext)
        if names & g.top.names.union(*(p.names for p in g.pieces)):
            raise _Out(f"{f.path} brings it in, and may use it")
        if gone.still(g):
            raise _Out(f"{f.path} may still bring it in")
        if after != text:
            texts[f.path] = after
            changed.add(f.path)
    for path in sorted(changed):
        g = unused.read(path, texts[path], os.path.splitext(path)[1].lower())
        if gone.still(g):
            raise _Out(f"{path} may still name it")
        if acts := gone.quiet(g):
            raise _Out(f"{acts} does something when it is loaded, and then nothing in {path} would load it")


def _now(v: Version, texts: dict[str, str | None], path: str) -> str | None:
    if path in texts:
        return texts[path]
    raw = v.raw(path)
    if path not in v.files or re.search(r"[\"\\\x00-\x1f]", path):
        raise _Out(f"{path} cannot be put in a patch")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise _Out(f"{path} is not UTF-8") from None
    if text.count("\r") not in (0, text.count("\r\n")) or "\r" in text and text.count("\r\n") != text.count("\n"):
        raise _Out(f"{path} ends its lines in two ways")
    return text.replace("\r\n", "\n")


def _pieces(f: unused.File) -> Counter:
    return Counter((p.kind, p.name, f.pieces[p.of].name if p.of >= 0 else "") for p in f.pieces)


def _take(v: Version, texts: dict[str, str | None], path: str, line: int, name: str) -> set[str]:
    """Take one thing out of the texts, and say which names it used. It is found by its name, as its line is another one when something above it has gone."""
    text = _now(v, texts, path)
    if text is None:
        return set()  # its whole file went already
    if not line:
        texts[path] = None
        return set()
    ext = os.path.splitext(path)[1].lower()
    f = unused.read(path, text, ext)
    of, _, own = name.rpartition(".")
    some = [p for p in f.pieces if p.name == own and (f.pieces[p.of].name if p.of >= 0 else "") == of]
    if len(some) != 1:
        raise _Out(f"{name} is there {len(some)} times in {path}" if some else f"{name} could not be found in {path}")
    p, lines = some[0], text.split("\n")
    if any(
        q is not p
        and q.line <= p.end
        and p.line <= q.end
        and not (q.of >= 0 and f.pieces[q.of] is p)
        and not (p.of >= 0 and f.pieces[p.of] is q)
        for q in f.pieces
    ):
        raise _Out(f"{name} shares a line with something else in {path}")
    if not _alone("\n".join(lines[p.line - 1 : p.end]), ext):
        raise _Out(f"{name} shares a line with something else in {path}")
    code = fix.Code(path, text) if ext != ".dart" else None
    a = p.line - 1
    if a and (fix._PY_NOTE if ext == ".py" else fix._JS_NOTE).match(lines[a - 1]):
        note = fix._above(code or _Lines(lines), p.line)
        if not note:
            raise _Out(f"the comment above {name} may be for more than that alone")
        a -= len(note)
    b = p.end
    while b < len(lines) and not lines[b].strip() and (a == 0 or not lines[a - 1].strip()):
        b += 1
    rest = [*lines[:a], *lines[b:]]
    if b == len(lines):
        while rest and not rest[-1].strip():
            rest.pop()
        rest.append("")
    after = "\n".join(rest)
    if p.of < 0 and ext in shape.JS:
        after = _handed(after, own)
    if ext == ".py" and shape.tree(after) is None:
        raise _Out(f"{path} would not be right without {name}")
    g = unused.read(path, after, ext)
    if _pieces(f) - _pieces(g) != Counter(
        (q.kind, q.name, f.pieces[q.of].name if q.of >= 0 else "")
        for q in f.pieces
        if q is p or q.of >= 0 and f.pieces[q.of] is p
    ) or _pieces(g) - _pieces(f):
        raise _Out(f"{path} would not be right without {name}")
    texts[path] = after
    return set().union(p.names, p.parts, *(q.names | q.parts for q in f.pieces if q.of >= 0 and f.pieces[q.of] is p))


def _orphans(v: Version, texts: dict[str, str | None], path: str, uses: set[str]) -> list[str]:
    """What only that used, in the same file, and nobody else can ask for: its type, its styles. They go too, and uses gets what they used."""
    ext, out = os.path.splitext(path)[1].lower(), []
    while (text := texts[path]) is not None:
        f, lines = unused.read(path, text, ext), text.split("\n")
        handed = {n for where, names in f.gives if not where for n in names or ()} if ext in shape.JS else set()

        def idle(p: unused.Piece) -> bool:
            if p.of >= 0 or p.name not in uses or p.marked or p.offered or p.name in handed:  # noqa: B023
                return False
            if ext not in shape.JS and (not p.name.startswith("_") or p.name.startswith("__")):
                return False
            rest = "\n".join([*lines[: p.line - 1], *lines[p.end :]])  # noqa: B023
            return not re.search(rf"(?<![\w$]){re.escape(p.name)}(?![\w$])", rest)

        for p in (p for p in f.pieces if idle(p)):
            try:
                uses |= _take(v, texts, path, p.line, p.name)
            except _Out:
                continue
            out.append(p.name)
            break
        else:
            break
    return out


def _tests(gone: ends.Gone, path: str) -> list[str]:
    """The tests that stay and load this file."""
    uses, i = gone.uses, gone.uses.at[path]
    return [
        f.path
        for j, f in enumerate(uses.files)
        if f.role == "test"
        and j not in gone.files
        and any(i in uses.means(f, where) for where in {*f.takes, *f.later, *f.whole})
    ]


_KEY = re.compile(r"(['\"])([\w-]{1,60}(?:\.[\w:-]{1,60}){1,12})\1")
_ENTRY = r"^[ \t]*(['\"]){}\1[ \t]*:[ \t]*(?:\n[ \t]*)?(?:'(?:[^'\\\n]|\\.)*'|\"(?:[^\"\\\n]|\\.)*\"|`(?:[^`\\$]|\\.)*`)[ \t]*(,?)[ \t]*(?:\n|$)"


def _unsaid(v: Version, texts: dict[str, str | None]) -> None:
    """A text for people that only this code showed: 'beds.mow.title': 'Mow the lawn'. Its line goes in every language, when its key stands nowhere else and nothing puts such a key together."""
    said: set[str] = set()
    for path, now in texts.items():
        if os.path.splitext(path)[1].lower() in shape.JS:
            said |= {m[2] for m in _KEY.finditer(v.text(path))} - {m[2] for m in _KEY.finditer(now or "")}
    if not said:
        return
    word = re.compile("|".join(re.escape(x) for x in sorted(said, key=len, reverse=True)))
    part = re.compile(r"([\w-]+(?:\.[\w:-]+)*\.)(?:\$\{|['\"`]\s{0,9}\+|%s|\{)")  # t(`beds.${what}.title`)
    at: dict[str, dict[str, str]] = {}  # the key: in which files, with their texts
    begins: set[str] = set()
    for path, ext, text in v.every():
        text = texts.get(path, text)
        if text is None:
            continue
        begins.update(m[1] for m in part.finditer(text))
        for key in {m[0] for m in word.finditer(text)}:
            at.setdefault(key, {})[path] = text
    for key, them in at.items():
        if any(key.startswith(x) for x in begins) or any(key != x and key in x for x in at):
            continue
        entry, out = re.compile(_ENTRY.format(re.escape(key)), re.M), {}
        for path, text in them.items():
            text = texts.get(path, text)
            m = entry.search(text)
            after = text[: m.start()] + text[m.end() :] if m else text
            if not m or key in after:
                break
            if not m[2]:  # the last one: the one before it may not end with a comma in JSON
                if path.endswith(".json"):
                    after = re.sub(r",([ \t]*\n)\Z", r"\1", after[: m.start()]) + after[m.start() :]
            try:
                _now(v, texts, path)
            except _Out:
                break
            out[path] = after
        else:
            texts.update(out)


def _is_bare(text: str | None, path: str) -> bool:
    """A script with no more in it than names that it brings in."""
    return (
        text is not None
        and os.path.splitext(path)[1].lower() in shape.JS
        and not ends._FROM.sub(lambda m: "" if m[0].startswith("import") else "x", text).strip()
    )


def _alone(text: str, ext: str) -> bool:
    """Is there one statement in these lines, and no more?"""
    if ext == ".py":
        top = shape.tree(textwrap.dedent(text))
        return top is None or len(top.body) == 1
    w = shape.Words(text, ext)
    return len([1 for a, b in unused._statements(w, 0, len(w.words), ext == ".dart") if w.words[a:b] != [";"]]) == 1


def _called(text: str, ext: str) -> bool:
    """Is this value made by a call?"""
    if ext == ".py":
        top = shape.tree(text)
        return bool(top) and any(isinstance(x, ast.Call) for x in ast.walk(top))
    w = shape.Words(text, ext)
    return ext != ".dart" and any(w.words[k] == ")" for k in unused._level(w, 0, len(w.words)))


def _tidy(was: str, texts: dict[str, str | None], path: str, uses: set[str], names: list[str]) -> None:
    """When all of it is out: the imports that only it needed, and whether something still names it."""
    text, ext = texts[path], os.path.splitext(path)[1].lower()
    if text is None:
        return
    if ext != ".dart":
        code = fix.Code(path, text)
        some = sorted(uses & code.takes.keys())
        if code.py:

            def idle(x, a) -> bool:
                here = a.asname or a.name
                return (
                    here in some
                    and isinstance(x, ast.ImportFrom)
                    and x.col_offset == 0
                    and not any("#" in y for y in lines[x.lineno - 1 : x.end_lineno])
                    and not re.search(
                        rf"\b{re.escape(here)}\b", "\n".join([*lines[: x.lineno - 1], *lines[x.end_lineno :]])
                    )
                )

            lines = text.split("\n")
            text = ends.python(text, idle)[0]
        text = texts[path] = (fix._py_tidy if code.py else fix._js_tidy)(text, some)
    if not was.startswith("\n"):
        text = texts[path] = text.lstrip("\n")
    f = unused.read(path, text, ext)
    if left := set(names) & f.top.names.union(*(p.names for p in f.pieces)):
        raise _Out(f"{path} still names {sorted(left)[0]} in another place")


class _Lines:
    """What fix._above asks of a file, for a language that fix does not read."""

    py = False

    def __init__(self, lines: list[str]):
        self.lines = lines


def _handed(text: str, name: str) -> str:
    """Without the name in an “export { … }” of its own file."""

    def one(m: re.Match) -> str:
        some = ends._entries(m[2])
        dead = [x for x in some if x[0] == name]
        left = ends._left(m[2], dead) if dead and len(dead) < len(some) else None
        return "" if dead and len(dead) == len(some) else m[0] if left is None else f"{m[1]}{{{left}}}{m[3]}"

    return re.sub(r"^(export[ \t]+(?:type[ \t]+)?)\{([^{}]*)\}([ \t]*;?[ \t]*\n?)(?![ \t]*from)", one, text, flags=re.M)


def _diff(v: Version, path: str, text: str | None) -> bytes:
    """One file of a patch, as git writes it. Its lines end the way they do in the version."""
    raw = v.raw(path)
    was = raw.decode("utf-8", "surrogateescape").split("\n")
    now = [] if text is None else (text.replace("\n", "\r\n") if b"\r\n" in raw else text).split("\n")
    a, b = ([f"{x}\n" for x in some[:-1]] + ([some[-1]] if some[-1:] not in ([], [""]) else []) for some in (was, now))
    end = "\t" if " " in path else ""
    out = [f"diff --git a/{path} b/{path}\n"]
    if text is None:
        out.append(f"deleted file mode {_mode(v, path)}\n")
        if not a:
            return "".join(out).encode("utf-8", "surrogateescape")
    for n, line in enumerate(difflib.unified_diff(a, b, n=3)):
        if n < 2:
            line = f"--- a/{path}{end}\n" if n == 0 else "+++ /dev/null\n" if text is None else f"+++ b/{path}{end}\n"
        out.append(line if line.endswith("\n") else f"{line}\n\\ No newline at end of file\n")
    return "".join(out).encode("utf-8", "surrogateescape")


def _mode(v: Version, path: str) -> str:
    got = git.ask(v.repo, "ls-tree", "--full-tree", v.commit, "--", path) or ""
    return got.split(" ")[0] or "100644"


_ONLY = (
    (re.compile(r"\b(it|test|describe|suite)((?:\.concurrent)?)\.only\b"), r"\1\2"),
    (re.compile(r"\bf(it|describe)(?=\s*\()"), r"\1"),
)


def let_run(v: Version, items: list[dict]) -> dict:
    """The same for tests: without the “only” that keeps the others of the file from running."""
    texts, done, left = {}, [], []
    for i, x in enumerate(items):
        try:
            lines = (_now(v, texts, x["path"]) or "").split("\n")
        except _Out as e:
            left.append((i, str(e)))
            continue
        for line, what, _ in x["at"]:
            if what == "only" and line <= len(lines):
                lines[line - 1] = next(
                    (
                        x[: m.start()] + m.expand(by) + x[m.end() :]
                        for x in [lines[line - 1]]
                        for r, by in _ONLY
                        for m in r.finditer(x)
                        if not any(x[: m.start()].count(q) % 2 for q in "'\"`")
                    ),
                    lines[line - 1],
                )
        if (after := "\n".join(lines)) != v.text(x["path"]):
            texts[x["path"]] = after
            done.append(i)
        else:
            left.append((i, "there is no “only” in it that this can take out"))
    return {
        "patch": b"".join(_diff(v, p, t) for p, t in sorted(texts.items())),
        "in": sorted(done),
        "out": left,
        "files": len(texts),
    }
