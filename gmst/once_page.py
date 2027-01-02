"""What once.py does for Python, for the pages of Django: lines that stand in them more than once become a page of their own, which all of them include.

Only what stands between the { } may differ, and only names: {{ hit.count }} here and {{ session.count }} there. Words, classes and addresses have to be
the same. A part that says a name for what comes after it, or that counts how often it was there, stays where it is.
"""

from __future__ import annotations

import posixpath
import re
from collections import defaultdict
from collections.abc import Callable

LEAST = 6  # lines that it has to save, with the new page counted in
LETTERS = 100  # a part with less in it is found as fast as its include
HOLES = 3
LONGEST = 60  # lines
MOST = 20
_TAG = re.compile(
    r"\{%-?\s*(\w+)((?:[^%\"']|\"[^\"\n]*\"|'[^'\n]*'|%(?!\}))*)%\}|\{\{((?:[^}\"']|\"[^\"\n]*\"|'[^'\n]*')*)\}\}|\{#.*?#\}"
)
_MARK = re.compile(r"<!--[\s\S]*?-->|<(script|style|pre|textarea)\b[\s\S]*?</\1\s*>|<(/?)([A-Za-z][\w:-]*)([^<>]*)>")
_NAME = re.compile(r"\"[^\"]*\"|'[^']*'|\|\s*\w+|\w+=|(?<![\w.])([A-Za-z_]\w*(?:\.\w+)*)")
_ALONE = set("area base br col embed hr img input link meta source track wbr".split())
_PAIRS = set(
    "if for with block autoescape filter spaceless verbatim comment cache blocktrans blocktranslate ifchanged language localize localtime timezone".split()
)
_BETWEEN = {
    "else": ("if", "for", "ifchanged"),
    "elif": ("if",),
    "empty": ("for",),
    "plural": ("blocktrans", "blocktranslate"),
}
_NEVER = {
    "block",
    "extends",
    "load",
    "cycle",
    "resetcycle",
    "ifchanged",
    "verbatim",
    "comment",
    "blocktrans",
    "blocktranslate",
    "regroup",
}
_NEVER |= {
    "get_current_language",
    "get_available_languages",
    "partialdef",
    "partial",
    "debug",
    "csrf_token",
    "querystring",
}
_WORDS = set(
    "in not and or is as by with only True False None count forloop block reversed silent asvar noop trimmed context".split()
)
# The tags that read a name as what it stands for, where a name that is not there does the same as an empty text
_READS = {"for", "if", "elif", "with", "include", "url", "static", "firstof"}
_AT_ONCE = {
    "with",
    "autoescape",
    "spaceless",
    "filter",
    "localize",
    "language",
    "timezone",
    "localtime",
}  # what stands in these is always drawn
# What Django brings along, as far as that says which {% load %} a part needs
KNOWN = {
    "static": {"static", "get_static_prefix", "get_media_prefix"},
    "i18n": set(
        "trans translate language language_name language_name_local language_name_translated language_bidi get_language_info get_language_info_list".split()
    ),
    "l10n": {"localize", "unlocalize"},
    "tz": {"localtime", "timezone", "utc", "get_current_timezone"},
    "humanize": set("apnumber intcomma intword naturalday naturaltime ordinal".split()),
    "cache": {"cache"},
}


def _free(tag: str, text: str) -> bool:
    """Can another name stand here? Not in {% cache 500 beds %} or {% autoescape off %}, which mean the word, nor in {% if bed is None %}."""
    if tag not in ("if", "elif"):
        return not tag or tag in _READS
    text = re.sub(r"\"[^\"]+\"|'[^']+'", "1", text)
    if re.search(r"\b(?:is|in|None|True|False)\b|[\"']|\|(?!\s*length\b)", text):
        return False
    return all(a[0].isdigit() or b[0].isdigit() for a, b in re.findall(r"(\S+)\s+[=!<>]=\s+(?=(\S+))", text))


class _Page:
    """One page, line by line."""

    def __init__(self, path: str, text: str):
        self.path, self.text, self.lines = path, text, text.split("\n")
        starts, at = [], 0
        for x in self.lines:
            starts.append(at)
            at += len(x) + 1
        self.loads = {w for m in re.finditer(r"\{%-?\s*load\s+([^%]+?)\s*-?%\}", text) for w in m[1].split()}
        self.odd = bool(re.search(r"\{%-?\s*load\s[^%]*\sfrom\s", text))
        self.names: list[list[tuple[int, int, str]]] = [[] for _ in self.lines]  # in each line: from, to, the name
        # For each of those: whether another name can stand there, and the line of the {% if %} or so without which nobody reads it
        self.about: list[list[tuple[bool, int]]] = [[] for _ in self.lines]
        open_: list[tuple[str, int]] = []
        self.does: list[list[tuple[str, str]]] = [
            [] for _ in self.lines
        ]  # in each line: what begins, ends or stands there
        self.joined: set[int] = set()  # lines that go on in the next one in the middle of something
        found: list[tuple[int, int, str, str]] = []
        plain = text
        for m in _TAG.finditer(text):
            n = self._on(starts, m.start())
            if "\n" in m[0]:
                self.joined.update(range(n, n + m[0].count("\n")))
            plain = plain[: m.start()] + re.sub(r"[^\n]", "~", m[0]) + plain[m.end() :]
            if m[1]:
                found.append((m.start(), n, self._kind(m[1]), m[1]))
                if re.search(r"\sas\s+\w+\s*-?$", m[2]) and m[1] not in ("for", "with", "include"):
                    found.append((m.start(), n, "sets", re.search(r"(\w+)\s*-?$", m[2])[1]))
            group = 2 if m[1] else 3
            if (m[1] or "").startswith("end"):
                while open_ and open_.pop()[0] != m[1][3:]:
                    pass
            if m[group] and "\n" not in m[0]:
                free, asked = _free(m[1] or "", m[group]), max((at for _, at in open_), default=-1)
                for x in _NAME.finditer(m[group]):
                    if x[1] and x[1].split(".")[0] not in _WORDS:
                        a = m.start(group) + x.start(1) - starts[n]
                        self.names[n].append((a, a + len(x[1]), x[1]))
                        self.about[n].append((free, asked))
                        if m[1] in ("if", "elif", "firstof"):
                            asked = n  # {% if bed.photo and bed.photo.url %}
            if m[1] and m[1] not in _AT_ONCE and self._kind(m[1]) == "begins":
                open_.append((m[1], n))
        for m in _MARK.finditer(plain):
            n = self._on(starts, m.start())
            self.joined.update(range(n, n + m[0].count("\n")))
            if m[1]:
                found.append((m.start(), n, "never", m[1]))
            elif m[3] and m[3].lower() not in _ALONE and not m[4].endswith("/"):
                found.append((m.start(), n, "ends" if m[2] else "begins", f"<{m[3].lower()}"))
        for _, n, kind, name in sorted(found, key=lambda x: x[0]):
            self.does[n].append((kind, name))
        self.looks = [self._look(n) for n in range(len(self.lines))]

    def _on(self, starts: list[int], at: int) -> int:
        return self.text.count("\n", 0, at)

    def _kind(self, name: str) -> str:
        if name in _NEVER:
            return "never"
        if name in _BETWEEN:
            return "between"
        if name.startswith("end"):
            return "ends"
        if name in _PAIRS or re.search(rf"\{{%-?\s*end{name}\b", self.text):
            return "begins"
        return "stands"

    def _look(self, n: int) -> str:
        line = self.lines[n]
        for a, b, _ in reversed(self.names[n]):
            line = line[:a] + "\0" + line[b:]
        return line.strip()

    def parts(self):
        """(from, to) of each run of lines in which all that begins ends too."""
        for a, line in enumerate(self.looks):
            if not line or a and a - 1 in self.joined:
                continue
            open_: list[str] = []
            for b in range(a, min(len(self.lines), a + LONGEST)):
                if not self._goes_on(b, open_):
                    break
                if not open_ and b > a and b not in self.joined and self.looks[b]:
                    yield a, b

    def _goes_on(self, n: int, open_: list[str]) -> bool:
        for kind, name in self.does[n]:
            if kind == "never":
                return False
            if kind == "begins":
                open_.append(name)
            elif kind == "ends":
                if not open_ or open_.pop() != (name if name[0] == "<" else name.removeprefix("end")):
                    return False
            elif kind == "between" and (not open_ or open_[-1] not in _BETWEEN[name]):
                return False
        return True


class _Part:
    def __init__(self, page: _Page, a: int, b: int):
        self.page, self.a, self.b = page, a, b
        self.names = [x for n in range(a, b + 1) for x in page.names[n]]
        self.about = [(free, asked >= a) for n in range(a, b + 1) for free, asked in page.about[n]]
        text = "\n".join(page.lines[a : b + 1])
        self.binds = {
            w for m in re.finditer(r"\{%-?\s*for\s+([\w\s,]+?)\s+in\s", text) for w in re.split(r"[\s,]+", m[1])
        }
        for m in re.finditer(r"\{%-?\s*with\s([^%]*)", text):
            self.binds |= {*re.findall(r"(\w+)=", m[1]), *re.findall(r"\bas\s+(\w+)", m[1])}
        self.sets = {x for n in range(a, b + 1) for kind, x in page.does[n] if kind == "sets"}

    def can_move(self) -> bool:
        text = "\n".join(self.page.lines[self.a : self.b + 1])
        rest = "\n".join([*self.page.lines[: self.a], *self.page.lines[self.b + 1 :]])
        if "block.super" in text or re.search(r"include\s+['\"]\.", text):
            return False
        if self.sets and re.search(r"\{%-?\s*include\b", rest):
            return False  # that page can read it too
        return not any(re.search(rf"\b{x}\b", rest) for x in self.sets)


def _name(row: tuple[str, ...], after: str, taken: set[str]) -> str:
    last = {x.split(".")[-1] for x in row}
    name = last.pop() if len(last) == 1 else "items" if after.rstrip().endswith(" in") else "value"
    name = "value" if name.isdigit() else name
    n, one = 1, name
    while one in taken or one in ("in", "not", "and", "or", "is", "as", "with", "only"):
        n += 1
        one = f"{name}_{n}"
    return one


class _Plan:
    """Some parts that look the same, and the one page for them."""

    def __init__(self, some: list[_Part]):
        self.parts, self.saves, p = some, 0, some[0]
        self.give: dict[tuple, str] = {}
        where: list[tuple[int, int, int, str]] = []
        taken = {x[2].split(".")[0] for q in some for x in q.names} | {x for q in some for x in q.binds | q.sets}
        spots = [(n, a, b) for n in range(p.a, p.b + 1) for a, b, _ in p.page.names[n]]
        bound: dict[str, tuple] = {}
        rows_ = [*zip(*([x[2] for x in q.names] for q in some))]
        whole = self._whole(rows_)
        if whole is None:
            return
        for (n, a, b), row, (free, _) in zip(spots, rows_, p.about):
            first, rest = tuple(x.split(".")[0] for x in row), {x.partition(".")[2] for x in row}
            if len(set(row)) > 1 and not free:
                return
            own = [x in q.binds | q.sets for x, q in zip(first, some)]
            if any(own):  # a name that the part makes itself: each place can call it as it likes
                if not all(own) or len(rest) > 1 or bound.setdefault(first[0], first) != first:
                    return
                continue
            if len(set(row)) == 1:
                continue
            key, more = (first, "".join(f".{x}" for x in rest if x)) if first in whole and len(rest) == 1 else (row, "")
            if key not in self.give:
                names_ = taken | {*self.give.values()}
                self.give[key] = _name(("item",) if key in whole else key, p.page.lines[n][:a], names_)
            where.append((n, a, b, self.give[key] + more))
        if len(self.give) > HOLES:
            return
        rows = {n: p.page.lines[n] for n in range(p.a, p.b + 1)}
        for n, a, b, to in sorted(where, reverse=True):
            rows[n] = rows[n][:a] + to + rows[n][b:]
        inset = re.match(r"\s*", rows[p.a])[0]
        self.rows = [x.removeprefix(inset) for x in rows.values()]
        self.saves = sum(q.b - q.a for q in some) - len(self.rows)

    def _whole(self, rows: list[tuple[str, ...]]) -> set[tuple] | None:
        """What is handed over whole, as bed and not as bed.photo.url: that may be an error for a bed without a photo, and who includes a page reads all
        that it hands over. None when that is not possible."""
        out = set()
        for row, (_, asked) in zip(rows, self.parts[0].about):
            if not asked or len(set(row)) == 1 or not any("." in x for x in row):
                continue
            first = tuple(x.split(".")[0] for x in row)
            if all(x in q.binds | q.sets for x, q in zip(first, self.parts)):
                continue
            if len({x.partition(".")[2] for x in row}) > 1:
                return None
            out.add(first)
        return out


def _root(path: str) -> str:
    """The folder that Django looks in for pages, as the last one of this name on the way."""
    at = f"/{path}".rfind("/templates/")
    return path[: at + len("templates/")] if at >= 0 else ""


def merge(
    texts: dict[str, str], tags: dict[str, str], stays: Callable[[str], bool] = lambda path: False
) -> tuple[dict[str, str], list[dict]]:
    """The pages that changed or are new, and what was done: [{"name", "at": [[path, line]], "saves"}]. texts: all pages. tags: what each library of
    the project is called, and its text."""
    now = {p: t for p, t in texts.items() if "{%" in t and "\r" not in t and _root(p)}
    was = {p: [*range(1, t.count("\n") + 2)] for p, t in now.items()}
    pages = {p: _Page(p, t) for p, t in now.items() if not stays(p)}
    done: list[dict] = []
    made: set[str] = set()
    while len(done) < MOST:
        groups: dict[tuple, list[_Part]] = defaultdict(list)
        common: dict[str, int] = defaultdict(int)
        for page in pages.values():
            for x in page.looks:
                common[x] += 1
        for page in pages.values():
            if page.odd or page.path in made:
                continue
            for a, b in page.parts():
                if b - a >= 2 and common[page.looks[a]] > 1 and common[page.looks[b]] > 1:
                    groups[tuple(page.looks[a : b + 1])].append(_Part(page, a, b))
        best: _Plan | None = None
        for look, some in groups.items():
            if (
                len(some) < 2
                or sum(map(len, look)) < LETTERS
                or best
                and (len(look) - 1) * (len(some) - 1) <= best.saves
            ):
                continue
            apart: list[_Part] = []
            for p in some:
                if (not apart or apart[-1].page is not p.page or p.a > apart[-1].b) and p.can_move():
                    apart.append(p)
            if len(apart) > 1 and (plan := _Plan(apart)).saves >= LEAST and (best is None or plan.saves > best.saves):
                best = plan
        if best is None:
            break
        first = best.parts[0].page
        root, loads = _root(first.path), _needed(best, tags)
        path = _place(first.path, root, best, now.keys() | texts.keys())
        if best.saves - bool(loads) < LEAST:
            break
        now[path] = "\n".join([f"{{% load {' '.join(loads)} %}}"] * bool(loads) + best.rows) + "\n"
        made.add(path)
        done.append(
            {
                "name": path,
                "at": [[p.page.path, was[p.page.path][p.a]] for p in best.parts],
                "saves": best.saves - bool(loads),
            }
        )
        for n, p in reversed([*enumerate(best.parts)]):
            lines = now[p.page.path].split("\n")
            given = "".join(f" {name}={row[n]}" for row, name in best.give.items())
            inset = re.match(r"\s*", lines[p.a])[0]
            lines[p.a : p.b + 1] = [f"{inset}{{% include '{path[len(root) :]}'{' with' if given else ''}{given} %}}"]
            now[p.page.path] = "\n".join(lines)
            was[p.page.path][p.a : p.b + 1] = [was[p.page.path][p.a]]
        for p in {p.page.path for p in best.parts}:
            pages[p] = _Page(p, now[p])
    return {p: t for p, t in now.items() if texts.get(p) != t}, done


def _needed(plan: _Plan, tags: dict[str, str]) -> list[str]:
    """The libraries that the new page has to load, as it gets nothing of the kind from the one that includes it."""
    text = "\n".join(plan.rows)
    used = {*re.findall(r"\{%-?\s*(\w+)", text), *re.findall(r"\|\s*(\w+)", text)}
    out = []
    for x in sorted(set.intersection(*(p.page.loads for p in plan.parts))):
        if x in KNOWN and not KNOWN[x] & used or x in tags and not any(re.search(rf"\b{w}\b", tags[x]) for w in used):
            continue
        out.append(x)
    return out


def _place(path: str, root: str, plan: _Plan, taken) -> str:
    """Where the new page goes: to the others of its kind, when there is a folder for them."""
    folder, beside = posixpath.dirname(path), ("includes", "partials", "components", "snippets", "_includes")
    if posixpath.basename(folder) not in beside:
        up = folder
        while len(up) + 1 >= len(root):
            if near := sorted(
                {posixpath.dirname(x) for x in taken if posixpath.dirname(x) in {f"{up}/{b}" for b in beside}}
            ):
                folder = near[0]
                break
            up = posixpath.dirname(up)
    stem = posixpath.splitext(posixpath.basename(path))[0]
    name = "_".join([stem, *dict.fromkeys(x.split("_")[0] for x in plan.give.values())][:3])
    n, one = 1, f"{folder}/{name}_part.html"
    while one in taken:
        n += 1
        one = f"{folder}/{name}_part_{n}.html"
    return one
