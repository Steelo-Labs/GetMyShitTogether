"""A draft that takes unused code out: the pieces themselves, what is left over of them, and where else their names are written.

It makes a patch, and applies nothing. A person or an agent does that with “git apply”, on a branch, and runs the tests. What it is not sure of
stays out of the patch, with the reason. The other half is what saves the most time: every place that names the thing, and what kind of place that is,
so that nobody has to search for it again.
"""

from __future__ import annotations

import ast
import difflib
import json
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
Stays = Callable[[str, str], bool]  # (path, name): did somebody say that it has to stay?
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

    def ready(self, ext: str | tuple[str, ...]) -> None:
        """Read all files of this kind, or these, at once. One by one, git begins again for each."""
        some = [
            p for p, (_, size) in self.files.items() if p.lower().endswith(ext) and size <= MOST and p not in self._raw
        ]
        self._raw.update(zip(some, git.read(self.repo, [self.files[p][0] for p in some])))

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


def draft(
    v: Version,
    items: list[dict],
    more: Callable[[dict[str, str | None], ends.Gone], None] | None = None,
    stays: Stays = lambda path, name: False,
) -> dict:
    """{"patch": bytes, "in": numbers of the items that it takes out, "out": [(number, why)], "files": how many it changes, "calls": those that a call makes when the file is loaded, "along": [[path, name]] of what only those used, "texts": [[key, in how many files]] of what only those showed}. more: what else to take out of the texts"""
    left: list[tuple[int, str]] = []
    done: list[int] = []
    calls: list[int] = []
    along: list[list[str]] = []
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
                    alone = _orphans(v, now, path, uses[path], stays)
                    _tidy(v.text(path), now, path, uses[path], own + alone)
                    for name in alone:
                        then.add(path, name)
                    mine += [(path, name) for name in alone]
                    if (
                        _is_bare(now[path], path)
                        and not stays(path, "")
                        and then.holders(path, "") <= then.files
                        and not _tests(then, path)
                    ):
                        now[path] = None  # nothing is left in it but what it brought in
                        then.add(path, "")
                        mine.append((path, ""))
                if x.get("by") == "nobody" and (by := next((t for p, n in mine if not n for t in _tests(then, p)), "")):
                    raise _Out(f"{by} loads it")
                _loose(v, now, then, mine, stays)
            except _Out as e:
                left.append((i, str(e)))
                continue
            texts, gone = now, then
            asked = {(path, name if line else "") for path, line, name in every[i]}
            along += [[path, name] for path, name in mine if (path, name) not in asked]
            if any(
                p.kind == "value" and p.of < 0 and p.name == name and _called(lines_of(v.text(path), p), f.ext)
                for path, line, name in every[i]
                if line
                for f in [v.uses().files[v.uses().at[path]]]
                for p in f.pieces
            ):
                calls.append(i)
            done.append(i)
        todo = [i for i, _ in left]
        again = len(todo) < before
    shown = _unsaid(v, texts, stays)
    if more:
        more(texts, gone)
    patch = b"".join(_diff(v, p, t) for p, t in sorted(texts.items()) if t is None or t != v.text(p))
    return {
        "patch": patch,
        "in": sorted(done),
        "out": left,
        "files": sum(t is None or t != v.text(p) for p, t in texts.items()),
        "calls": calls,
        "along": along,
        "texts": shown,
    }


def _loose(
    v: Version, texts: dict[str, str | None], gone: ends.Gone, some: list[tuple[str, str]], stays: Stays
) -> None:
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
            if stays(f.path, ""):
                raise _Out(f"{f.path} brings it in, and has to stay as it is")
            if (
                f.ext == ".py"
                and not f.path.endswith("__init__.py")
                and not gone.holders(f.path, "")
                and hands_on(shape.tree(text))
            ):
                raise _Out(f"{f.path} hands it on, and that is all that file is for")
            texts[f.path] = after
            changed.add(f.path)
    for path in sorted(changed):
        g = unused.read(path, texts[path], os.path.splitext(path)[1].lower())
        if gone.still(g):
            raise _Out(f"{path} may still name it")
        if acts := gone.quiet(g):
            raise _Out(f"{acts} does something when it is loaded, and then nothing in {path} would load it")


def hands_on(top: ast.Module | None) -> bool:
    """Is there nothing in this file but what it brings in? Then that is what it is for."""
    return bool(top) and all(
        isinstance(x, (ast.Import, ast.ImportFrom)) or isinstance(x, ast.Expr) and isinstance(x.value, ast.Constant)
        for x in top.body
    )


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


def _orphans(v: Version, texts: dict[str, str | None], path: str, uses: set[str], stays: Stays) -> list[str]:
    """What only that used, in the same file, and nobody else can ask for: its type, its styles. They go too, and uses gets what they used."""
    ext, out = os.path.splitext(path)[1].lower(), []
    while (text := texts[path]) is not None:
        f, lines = unused.read(path, text, ext), text.split("\n")

        def idle(p: unused.Piece) -> bool:
            if p.of >= 0 or p.name not in uses or p.marked or p.offered or stays(path, p.name):
                return False
            if ext not in shape.JS and (not p.name.startswith("_") or p.name.startswith("__")):
                return False
            if p.kind == "value" and (p.does or ext != ".py" and not is_only_made(lines_of(text, p), ext)):
                return False
            rest = "\n".join([*lines[: p.line - 1], *lines[p.end :]])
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


# t('beds.mow.title'), $t("…"), translate('…'): a word of a program that shows a text for people.
_SHOWS = r"(?<![\w$])(?:\$?tr?|translate|formatMessage|gettext)\(\s{0,99}"
_KEY = re.compile(_SHOWS + r"(['\"`])([\w-]{1,60}(?:\.[\w:-]{1,60}){1,12})\1")
_ENTRY = r"^[ \t]*(['\"]){}\1[ \t]*:[ \t]*(?:\n[ \t]*)?(?:'(?:[^'\\\n]|\\.)*'|\"(?:[^\"\\\n]|\\.)*\"|`(?:[^`\\$]|\\.)*`)[ \t]*(,?)[ \t]*(?:\n|$)"
_WORDS = re.compile(
    r"(?:^|[/._-])(?:locales?|i18n|l10n|langs?|languages?|translations?|dictionar(?:y|ies))(?:[/._-]|$)"
    r"|(?:^|/)[a-z]{2}(?:[-_][a-z]{2,4})?\.(?:json|ya?ml|[cm]?[jt]s)$",
    re.I,
)
_MANY = re.compile(r"[._](?:zero|one|two|few|many|other|plural|male|female)$")  # the program picks these by itself
_HOLED = re.compile(rf"({_SHOWS})?(?:`([^`\n]{{1,200}})`|'([^'\n]{{1,200}})'|\"([^\"\n]{{1,200}})\")")
_HOLE = re.compile(r"\$?\{[^{}]{0,99}\}|%[sd]|%\(\w{1,60}\)s")
_GLUED = re.compile(r"(['\"`])([^'\"`\n]{1,200})\1\s{0,9}\+|\+\s{0,9}(['\"`])([^'\"`\n]{1,200})\3")


def holes(text: str) -> set[tuple[str, str]]:
    """How the texts begin and end that are put together here: `beds.${what}.title` is ("beds.", ".title")."""
    out = {("", m[4]) if m[3] else (m[2], "") for m in _GLUED.finditer(text)}
    for m in _HOLED.finditer(text):
        parts = _HOLE.split(m[2] or m[3] or m[4])
        if len(parts) > 1 and (m[1] or parts[0] or parts[-1]):
            out.add((parts[0], parts[-1]))
    return out


def _unsaid(v: Version, texts: dict[str, str | None], stays: Stays) -> list[list]:
    """A text for people that only this code showed: 'beds.mow.title': 'Mow the lawn'. Its line goes in every language, when its key stands nowhere else and nothing puts such a key together. [[key, in how many files]]"""
    said: set[str] = set()
    for path, now in texts.items():
        if os.path.splitext(path)[1].lower() in shape.JS:
            said |= {m[2] for m in _KEY.finditer(v.text(path))} - {m[2] for m in _KEY.finditer(now or "")}
    said = {x for x in said if not _MANY.search(x)}
    if not said:
        return []
    word = re.compile("|".join(re.escape(x) for x in sorted(said, key=len, reverse=True)))
    at: dict[str, list[str]] = {}  # the key: in which files
    made: set[tuple[str, str]] = set()
    for path, _, text in v.every():
        text = texts.get(path, text)
        if text is None:
            continue
        if os.path.splitext(path)[1].lower() in shape.JS | unused.PAGES:
            made |= holes(text)
        for key in {m[0] for m in word.finditer(text)}:
            at.setdefault(key, []).append(path)
    out = []
    for key, them in sorted(at.items(), key=lambda x: (-len(x[0]), x[0])):  # a.b.c goes before a.b
        if any(key.startswith(a) and key.endswith(b) for a, b in made):
            continue
        after = {p: _unlined(texts.get(p) or v.text(p), key, p) for p in them if _WORDS.search(p) and not stays(p, "")}
        if len(after) < len(them) or None in after.values():
            continue
        try:
            for path in after:
                _now(v, texts, path)
        except _Out:
            continue
        texts.update(after)
        out.append([key, len(after)])
    return out


def _unlined(text: str, key: str, path: str) -> str | None:
    """A list of texts without this one. None: it is there in another way, or the list would not be right."""
    m = re.search(_ENTRY.format(re.escape(key)), text, re.M)
    if not m or key in text[: m.start()] + text[m.end() :]:
        return None
    above, below = text[: m.start()], text[m.end() :]
    if not path.endswith(".json"):
        return above + below
    if not m[2]:  # it was the last one, and JSON takes no comma at the end
        bare = above.rstrip()
        above = bare.removesuffix(",") + above[len(bare) :]
    try:
        was, now = json.loads(text), json.loads(above + below)
    except ValueError:
        return None
    return above + below if now == {k: x for k, x in was.items() if k != key} else None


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


def lines_of(text: str, p: unused.Piece) -> str:
    return "\n".join(text.split("\n")[p.line - 1 : p.end])


# JavaScript: calls that give a value and do nothing else. Of any other one nobody can say: with off = bus.on(…), somebody listens from then on.
_ONLY_GIVES = re.compile(
    r"(?:StyleSheet\.create|(?:React\.)?(?:createContext|createRef|memo|forwardRef|lazy)|cva|tv|css|keyframes|clsx|cn|gql|styled(?:\.\w+)?"
    r"|(?:Object(?!\.(?:assign|define|set))|Math|Number|String|Array|JSON|Symbol|Date|BigInt|Boolean|Intl|URL)(?:\.\w+)*"
    r"|(?:RegExp|Map|Set|WeakMap|WeakSet|Error|TextEncoder|TextDecoder|URLSearchParams)"
    r"|(?:z|v|yup)\.\w+|path\.(?:join|resolve|dirname|basename|extname)|parseInt|parseFloat|process\.cwd|fileURLToPath)"
)
_ALSO_GIVES = set(
    "map filter flatMap reduce find some every includes join split slice concat flat keys values entries trim replace replaceAll toLowerCase toUpperCase toString padStart padEnd startsWith endsWith repeat optional nullable nullish default min max email url uuid regex extend pick omit partial merge strict refine transform int positive nonnegative".split()
)  # asked of something that is there already, such as [1, 2].map(…)
_NO_CALL = set("if for while switch return typeof await function async catch in of new void delete throw case".split())


def is_only_made(text: str, ext: str) -> bool:
    """Is this value there without anything else happening? Then every call in it that runs at once is a known one."""
    if ext not in shape.JS:
        return ext != ".py"
    w = shape.Words(text, ext)
    words, mate = w.words, w.mate

    def over(i: int, b: int) -> int:
        """Behind the body of the function whose => or { is here."""
        k = i + (words[i] == "=>")
        if k < b and words[k] == "{":
            return mate.get(k, b) + 1
        while k < b and words[k] not in (",", ";", ")", "]", "}"):
            k = mate.get(k, k) + 1 if words[k] in ("(", "[", "{") else k + 1
        return k

    def quiet(a: int, b: int, later: bool) -> bool:
        """later: what a function in here does is not done now"""
        k = a
        while k < b:
            x = words[k]
            if x in ("await", "delete", "++", "--") or x == "import" and words[k + 1 : k + 2] == ["("]:
                return False
            if later and (x == "=>" or x == "{" and words[k - 1 : k] == [")"]):
                k = over(k, b)
                continue
            if x != "(" and not (
                x in ('"', "`") and k and (words[k - 1].isidentifier() and w.at[k - 1] + len(words[k - 1]) == w.at[k])
            ):
                k += 1
                continue
            end, i = mate.get(k, b) if x == "(" else k, k - 1
            if i >= a and words[i] == ">":  # new Map<string, number>()
                deep = 0
                while i >= a:
                    deep += (words[i] == ">") - (words[i] == "<")
                    i -= 1
                    if not deep:
                        break
            if x == "(" and (
                i < a
                or words[i] in _NO_CALL
                or words[end + 1 : end + 2] in (["=>"], ["{"])
                or not (re.fullmatch(r"[\w$]+", words[i]) or words[i] in (")", "]", "?."))
            ):
                k += 1  # only brackets, or what a function is given
                continue
            head = [words[i]]
            while i - 2 >= a and words[i - 1] in (".", "?.") and re.fullmatch(r"[\w$]+", words[i - 2]):
                head.insert(0, words[i - 2])
                i -= 2
            known = _ONLY_GIVES.fullmatch(".".join(head))
            if words[i - 1 : i] in (["."], ["?."]) or not known:
                known = None
                if head[-1] not in _ALSO_GIVES or len(head) == 1 and words[i - 1 : i] not in (["."], ["?."]):
                    return False
            if not quiet(k + 1, end, bool(known)):
                return False
            k = end + 1
        return True

    return quiet(0, len(words), True)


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
    if path not in v.files:
        a = []
        out.append("new file mode 100644\n")
    if text is None:
        out.append(f"deleted file mode {_mode(v, path)}\n")
        if not a:
            return "".join(out).encode("utf-8", "surrogateescape")
    for n, line in enumerate(difflib.unified_diff(a, b, n=3)):
        if n < 2:
            line = (
                ("--- /dev/null\n" if path not in v.files else f"--- a/{path}{end}\n")
                if n == 0
                else "+++ /dev/null\n"
                if text is None
                else f"+++ b/{path}{end}\n"
            )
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
