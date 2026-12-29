"""Files that share code: which lines go together, and what to do about them.

beside() puts two files next to each other, line by line. verdict() says what a whole set could become, in numbers that
are counted: which set-up is the same, which tests are there twice, and what is in one file only and has to stay.
"""

from __future__ import annotations

import ast
import posixpath
import re
import textwrap
from bisect import bisect_left
from collections import Counter, defaultdict
from collections.abc import Callable
from difflib import SequenceMatcher

from . import git, shape, work

MOST = 6000  # lines of one file that are shown
WHOLE = 0.8  # from here on a file is mostly the other one. Below it, both have a job of their own
FEW = 5  # fewer lines than this are not worth a file of their own
_TEST = {"it", "test", "testWidgets", "specify", "scenario", "fit", "xit", "blocTest", "testGoldens"}
_HOOK = {
    "beforeEach",
    "beforeAll",
    "afterEach",
    "afterAll",
    "setUp",
    "setUpAll",
    "tearDown",
    "tearDownAll",
    "before",
    "after",
}
_GROUP = {"describe", "suite", "context", "group", "fdescribe", "xdescribe"}
_NOTES = re.compile(r"('(?:\\.|[^'\\\n])*'|\"(?:\\.|[^\"\\\n])*\"|`(?:\\.|[^`\\])*`)|//[^\n]*|/\*.*?\*/", re.S)
_DECLARED = re.compile(
    r"^[ \t]*(?:export\s+)?(?:const|let|var|final|late|async function|function|class)\s+(?:[\w<>?]+\s+(?=\w+\s*=))?([\w$]+|\{[^}\n]*\})",
    re.M,
)
_DART_DECLARED = re.compile(
    r"^[ \t]*(?!return\b|await\b|throw\b|else\b|new\b)(?:[\w<>?,]+[ \t]+){1,4}(\w+)(?=\()", re.M
)
_IMPORTED = re.compile(r"^import\s+([^;'\"]{0,4000}?)(?:\s*from\s*)?['\"]([^'\"\n]+)['\"]", re.M)
_NAME = re.compile(r"[A-Za-z_$][\w$]*")
_ENDS = re.compile(r"'(?:\\.|[^'\\\n])*'|\"(?:\\.|[^\"\\\n])*\"|`(?:\\.|[^`\\])*`|//[^\n]*|[()\[\]{}\n]")
_MOCK = re.compile(r"^[ \t]*(?:vi|jest)\.(?:mock|doMock)\(", re.M)


# ---- two files, line by line ----


def _keys(lines: list[str], text: str, ext: str) -> list[tuple[str, ...]]:
    """What a line says without the names and texts in it. Two lines with one key are the same, or nearly."""
    words, at = work.tokens(text, ext)
    said: list[list[str]] = [[] for _ in lines]
    for w, n in zip(work.nameless(words), at):
        if n <= len(lines):
            said[n - 1].append(w)
    return [tuple(s) if s else ("", line.strip()) if line.strip() else () for s, line in zip(said, lines)]


def _match(a: list, b: list, i: int, j: int) -> list[tuple[int, int]]:
    """Which lines belong together, in order. Lines that are there once on both sides are sure, so they go first."""
    if not a or not b:
        return []
    ones, twos = Counter(a), Counter(b)
    where = {k: n for n, k in enumerate(b) if k and twos[k] == 1}
    sure = [(n, where[k]) for n, k in enumerate(a) if k and ones[k] == 1 and k in where]
    ends: list[int] = []  # the longest row of those that go up on both sides
    last: list[int] = []
    back: list[int] = []
    for n, (_, y) in enumerate(sure):
        at = bisect_left(ends, y)
        ends[at : at + 1], last[at : at + 1] = [y], [n]
        back.append(last[at - 1] if at else -1)
    chain, n = [], last[-1] if last else -1
    while n >= 0:
        chain.append(sure[n])
        n = back[n]
    if not chain:
        near = SequenceMatcher(lambda k: not k, a, b, autojunk=len(a) * len(b) > 4_000_000)
        return [(i + m.a + n, j + m.b + n) for m in near.get_matching_blocks() for n in range(m.size)]
    out, x, y = [], 0, 0
    for p, q in [*reversed(chain), (len(a), len(b))]:
        out += _match(a[x:p], b[y:q], i + x, j + y)
        if p < len(a):
            out.append((i + p, j + q))
        x, y = p + 1, q + 1
    return out


def _dull(key: tuple[str, ...]) -> bool:
    """A line that is everywhere, such as a bracket: alone it says nothing."""
    return not any(w and (w[0].isalnum() or w[0] in "_$\"'") for w in key)


def _runs(a: list, b: list) -> list[tuple[int, int]]:
    """The lines that belong together, without brackets that happen to fit in between two things that differ."""
    out, run = [], []
    for p in [*_match(a, b, 0, 0), (-9, -9)]:
        if run and p != (run[-1][0] + 1, run[-1][1] + 1):
            if any(not _dull(a[x]) for x, _ in run) or run[0] == (0, 0) or run[-1] == (len(a) - 1, len(b) - 1):
                out += run
            run = []
        run.append(p)
    return out


def _elsewhere(me: list, you: list, first: int, last: int, there: dict) -> list[int]:
    """For lines that have no place beside them: where the other side has the same three lines or more."""
    out, n = [0] * (last - first), first
    while n < last:
        best = (0, 0)
        if n + 1 < len(me) and not _dull(me[n]):
            for m in there.get((me[n], me[n + 1]), ())[:20]:
                size = 0
                while n + size < last and m + size < len(you) and me[n + size] == you[m + size]:
                    size += 1
                best = max(best, (size, m))
        size, m = best
        if size > 2:
            out[n - first : n - first + size] = range(m + 1, m + size + 1)
        n += size if size > 2 else 1
    return out


def _rows(one: list[str], two: list[str], a: list, b: list) -> list[list]:
    """Every line of both, once and in order: [what, line on the left, line on the right, where else].
    what: = the same, ~ the same but for a name or a value, < only on the left, > only on the right.
    where else: the line of the other side that says the same, in another place."""
    at: list[dict] = []
    for keys in (a, b):
        at.append(defaultdict(list))
        for n in range(len(keys) - 1):
            if not _dull(keys[n]):
                at[-1][keys[n], keys[n + 1]].append(n)
    out, x, y = [], 0, 0
    for p, q in [*_runs(a, b), (len(a), len(b))]:
        out += [["<", x + n + 1, 0, to] for n, to in enumerate(_elsewhere(a, b, x, p, at[1]))]
        out += [[">", 0, y + n + 1, to] for n, to in enumerate(_elsewhere(b, a, y, q, at[0]))]
        if p < len(a):
            out.append(["=" if one[p].strip() == two[q].strip() else "~", p + 1, q + 1, 0])
        x, y = p + 1, q + 1
    return out


def beside(one: str, two: str, ends: tuple[str, str], parts: tuple | None = None) -> dict:
    """Two texts as rows. parts: the first and last line of each, to show only one function."""
    text = [one.split("\n"), two.split("\n")]
    keys = [_keys(t, whole, ext) for t, whole, ext in zip(text, (one, two), ends)]
    spans = parts or [(1, min(len(t), MOST)) for t in text]
    got = _rows(*(t[f - 1 : e] for t, (f, e) in zip(text, spans)), *(k[f - 1 : e] for k, (f, e) in zip(keys, spans)))
    a, b = spans[0][0] - 1, spans[1][0] - 1
    return {
        "rows": [[w, x and x + a, y and y + b, z and z + (b if w == "<" else a)] for w, x, y, z in got],
        "text": [t[:e] for t, (_, e) in zip(text, spans)],
        "more": [0 if parts else max(0, len(t) - MOST) for t in text],
    }


# ---- the tests of a file ----


def _same(text: str) -> str:
    """Word for word and with its layout, which counts in Python. Only how far in all of it starts does not."""
    return textwrap.dedent("\n".join(x.rstrip() for x in text.split("\n") if x.strip()))


def _said(text: str) -> str:
    """On one line and without what a terminal or a list would take for a command: it is shown, and given to an agent."""
    return " ".join("".join(c if c.isprintable() else " " for c in text).split())


def _test(first: int, last: int, title: str, raw: str, plain: list[str], within: list[tuple[int, int]] = ()) -> dict:
    return {
        "title": _said(title),
        "from": first,
        "to": last,
        "raw": _same(raw),
        "plain": tuple(plain),
        "within": tuple(within),
    }


def _py_tests(text: str) -> tuple[list[dict], list[str], Callable[[dict], str]]:
    tree = shape.tree(text)
    if tree is None:
        return [], [], lambda t: ""
    lines, out, hooks, kinds = text.split("\n"), [], [], []

    def go(body: list, within: tuple) -> None:
        for node in body:
            first = min([node.lineno, *(d.lineno for d in getattr(node, "decorator_list", []))])
            if isinstance(node, ast.ClassDef):
                kinds.append((first, node.end_lineno))
                go(node.body, (*within, (first, node.end_lineno)))
            elif isinstance(node, (ast.If, ast.Try, ast.With)):
                go([*node.body, *getattr(node, "orelse", [])], within)
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            raw = "\n".join(lines[first - 1 : node.end_lineno])
            if node.name.startswith("test"):
                body_ = raw.replace(node.name, "", 1)
                deep = [len(x) - len(x.lstrip()) for x in _same(body_).split("\n")]
                out.append(
                    _test(
                        first,
                        node.end_lineno,
                        node.name,
                        body_,
                        [*work.nameless(work.tokens(body_, ".py")[0]), *map(str, deep)],
                        within,
                    )
                )
            elif node.decorator_list and "fixture" in raw[:200] or re.match(r"set_?up|tear_?down", node.name, re.I):
                hooks.append(_same(raw))

    go(tree.body, ())
    # What its names stand for is compared by itself: functions, classes and what is imported by name.
    named = [
        (min([n.lineno, *(d.lineno for d in getattr(n, "decorator_list", []))]), n.end_lineno)
        for n in tree.body
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        or isinstance(n, ast.Import)
        or isinstance(n, ast.ImportFrom)
        and n.names[0].name != "*"
    ]
    return sorted(out, key=lambda t: t["from"]), sorted(hooks), lambda t: _around(lines, t, out, kinds, named)


def _around(
    lines: list[str], t: dict, every: list[dict], groups: list[tuple[int, int]], named: list[tuple[int, int]] = ()
) -> str:
    """All of a file that can count for one of its tests: not the other tests, and not the groups that it does not stand in."""
    out = {
        n
        for a, b in [*((x["from"], x["to"]) for x in every), *(g for g in groups if g not in t["within"]), *named]
        for n in range(a, b + 1)
    }
    return _same("\n".join(x for n, x in enumerate(lines, 1) if n not in out))


def tests(
    text: str, ext: str, words: list[str], at, folder: str = ""
) -> tuple[list[dict], list[str], Callable[[dict], str]]:
    """Each test of a file, what runs before and after each of them, and a question: what else in the file can count for this one?"""
    if ext == ".py":
        return _py_tests(text)
    lines, ends, open_ = text.split("\n"), {}, []
    for i, w in enumerate(words):
        if w in ("(", "{", "["):
            open_.append(i)
        elif w in (")", "}", "]") and open_:
            ends[open_.pop()] = i
    groups = []
    for i, w in enumerate(words):
        if w in _GROUP and words[i - 1 : i] != ["."]:
            j = next((j for j in range(i + 1, min(i + 6, len(words))) if words[j] == "("), -1)
            if j in ends and {"{", "=>"} & set(words[j : ends[j]]):
                groups.append((at[i], at[ends[j]]))
    out, hooks, i = [], [], -1

    def within(a: int, b: int) -> list[tuple[int, int]]:
        return [g for g in groups if g[0] <= a and b <= g[1]]

    while (i := i + 1) < len(words):
        w = words[i]
        if ext == ".go":
            if (
                w == "func"
                and words[i + 1 : i + 2]
                and words[i + 1].startswith("Test")
                and (end := ends.get(ends.get(i + 2, -2) + 1))
            ):
                raw = "\n".join(lines[at[i] - 1 : at[end]])
                out.append(
                    _test(
                        at[i],
                        at[end],
                        words[i + 1],
                        raw.replace(words[i + 1], "", 1),
                        work.nameless(words, i + 2, end + 1),
                    )
                )
                i = end
            continue
        if w not in _TEST and w not in _HOOK or words[i - 1 : i] == ["."]:
            continue
        j = i + 1
        while words[j : j + 1] == ["."]:  # it.only(…), test.each([…])(…)
            j += 2
            if words[j - 1] == "each" if j <= len(words) else False:
                j = ends.get(j, j) + 1
        if words[j : j + 1] != ["("] or j not in ends:
            continue
        end = ends[j]
        raw = "\n".join(lines[at[i] - 1 : at[end]])
        if w in _HOOK:
            hooks.append(_same(raw))
        elif words[j + 1] == '"' and {"{", "=>"} & set(words[j:end]):
            m = work._TITLES.search(raw)
            out.append(
                _test(
                    at[i],
                    at[end],
                    m[2] if m else "",
                    raw[: m.start(1)] + raw[m.end() :] if m else raw,
                    work.nameless(words, i, end + 1),
                    within(at[i], at[end]),
                )
            )
        else:
            continue
        i = end
    bare = _NOTES.sub(lambda m: m[1] or "\n" * m[0].count("\n"), text)  # a comment says nothing about what a test does
    bare = _IMPORTED.sub(lambda m: "\n" * m[0].count("\n") if re.search(r"[\w$*]", m[1]) else m[0], bare)
    bare = re.sub(
        r"""(['"])(\.\.?/[^'"\n]*)\1""", lambda m: f'"{posixpath.normpath(posixpath.join(folder, m[2]))}"', bare
    )
    left = [x.strip() for x in bare.split("\n")]
    for (
        a,
        b,
    ) in groups:  # what a group is called, and how deep it lies, changes nothing for a test. A mark such as .skip does
        if (
            a <= len(left)
            and b <= len(left)
            and re.fullmatch(
                r"""(?:describe|suite|context|group)\(\s*(['"`]).*\1,\s*(?:\(\)(?:\s*=>)?|function\s*\(\))\s*\{""",
                left[a - 1],
            )
            and re.fullmatch(r"\}\);?", left[b - 1])
        ):
            left[a - 1] = left[b - 1] = ""
    return out, sorted(hooks), lambda t: _around(left, t, out, groups)


def _to_end(text: str, at: int) -> int:
    """Where what begins here is over: the end of the line on which no bracket is open any more."""
    deep = 0
    for m in _ENDS.finditer(text, at):
        c = m[0]
        if c in "([{":
            deep += 1
        elif c in ")]}":
            deep -= 1
        elif (
            c == "\n"
            and deep <= 0
            and not re.match(r"\s*(?:[.?:&|+=]|=>)|\s*\{", text[m.end() : m.end() + 200])
            and text[: m.start()].rstrip()[-1:] not in ("=", ">", "|", "&", "+", ":")
        ):
            return m.start()
    return len(text)


def _given(path: str, text: str) -> tuple[dict[str, str], str]:
    """What each name of a file stands for, word for word, and what counts for every test in it: its mocks."""
    out, folder = defaultdict(set), posixpath.dirname(path)
    if path.endswith(".py"):
        if (tree := shape.tree(text)) is None:
            return {}, path  # nothing is sure
        lines = text.split("\n")
        for node in tree.body:
            said = _same(
                "\n".join(
                    lines[
                        min([node.lineno, *(d.lineno for d in getattr(node, "decorator_list", []))])
                        - 1 : node.end_lineno
                    ]
                )
            )
            names = (
                [node.name]
                if hasattr(node, "name")
                else [(a.asname or a.name).split(".")[0] for a in node.names]
                if isinstance(node, (ast.Import, ast.ImportFrom))
                else [n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)]
            )
            for name in names:
                out[name].add(said + (folder if isinstance(node, ast.ImportFrom) and node.level else ""))
        return {k: "\n".join(sorted(v)) for k, v in out.items()}, folder  # a conftest.py counts for its folder
    dart = path.endswith(".dart")
    for m in [*_DECLARED.finditer(text), *(_DART_DECLARED.finditer(text) if dart else ())]:
        said = _same(text[m.start() : _to_end(text, m.end())])
        for name in re.findall(r"[\w$]+", m[1]):
            out[name].add(said)
    for m in _IMPORTED.finditer(text):
        where = posixpath.normpath(posixpath.join(folder, m[2])) if m[2].startswith(".") else m[2]
        for name in re.findall(r"[\w$]+", m[1]) or ["*"]:
            out[name].add(where)
    mocks = sorted(_same(text[m.start() : _to_end(text, m.end() - 1)]) for m in _MOCK.finditer(text))
    for_all = "\n".join(mocks) + (folder if path.endswith(".go") else "")
    if dart:  # there, a name does not say which file it comes from
        for_all += "\n".join(
            sorted(
                posixpath.normpath(posixpath.join(folder, x)) if ":" not in x else x
                for x in re.findall(r"^import\s+['\"]([^'\"\n]+)", text, re.M)
            )
        )

    return {k: "\n".join(sorted(v)) for k, v in out.items()}, for_all


def _stands_for(raw: str, given: dict[str, str]) -> dict[str, str]:
    """All that a test goes by: what its names stand for, and the names in those."""
    out, todo = {}, set(_NAME.findall(raw)) & given.keys()
    while todo:
        name = todo.pop()
        out[name] = given[name]
        todo |= (set(_NAME.findall(given[name])) & given.keys()) - out.keys()
    return out


# ---- what to do about a set ----


def _n(x: int, one: str, more: str = "") -> str:
    return f"{x:,} {one if x == 1 else more or one + 's'}"


def _titles(some: list[dict]) -> str:
    return _list([f"“{t['title'][:90]}”" if t["title"] else "one without a name" for t in some])


def _list(some: list[str], most: int = 3) -> str:
    if len(some) > most:
        return ", ".join(some[:most]) + f" and {len(some) - most:,} more"
    return " and ".join([", ".join(some[:-1]), some[-1]] if len(some) > 1 else some)


def _spans(lines: set[int]) -> list[list[int]]:
    """Lines as from and to. A gap of a line or two, such as a comment, does not end one."""
    out: list[list[int]] = []
    for n in sorted(lines):
        if out and n - out[-1][1] <= 3:
            out[-1][1] = n
        else:
            out.append([n, n])
    return out


def _users(f: dict) -> list[str]:
    u = f.get("used", {})
    return [
        x
        for x in (
            u.get("ci") and "CI",
            u.get("run") and "the project's own commands",
            u.get("code") and _n(u["code"], "other file"),
            u.get("away") and _n(u["away"], "file in another repository", "files in other repositories"),
            u.get("test") and f["role"] != "test" and _n(u["test"], "test"),
        )
        if x
    ]


def verdict(files: list[dict], texts: list[str], names: list[str]) -> dict:
    """What a set could become. files: as in what was found, the biggest first. names: what to call each of them."""
    pool, read = work.Pool(block=work.BLOCK), []
    for f, text in zip(files, texts):
        words, at = work.tokens(text, f["ext"])
        pool.add(work.nameless(words))
        read.append((words, at))

    def shared(i: int, k: int) -> set[int]:
        return {n for n, h in zip(read[i][1], pool.inside(i, k)) if h}

    code = [set(at) for _, at in read]
    d = (_tests if all(f["role"] == "test" for f in files) else _tools)(files, texts, names, read, code, shared)
    before = sum(map(len, code))
    return d | {"before": before, "after": before - d.pop("less")}


def _tests(files, texts, names, read, code, shared) -> dict:
    every = [tests(t, f["ext"], *r, posixpath.dirname(f["path"])) for f, t, r in zip(files, texts, read)]
    # What a name stands for inside another test does not count.
    given = [
        _given(f["path"], "\n".join("" if n in its else x for n, x in enumerate(t.split("\n"), 1)))
        for f, t, its in zip(
            files, texts, [{n for t in some for n in range(t["from"], t["to"] + 1)} for some, *_ in every]
        )
    ]
    lines = [set().union(*(range(t["from"], t["to"] + 1) for t in some)) for some, *_ in every]
    seen, table, twice, look, parts = defaultdict(list), defaultdict(list), [], [], []

    def long(i: int, t: dict) -> int:
        return len(code[i] & set(range(t["from"], t["to"] + 1)))

    for i, (some, hooks, around) in enumerate(every):
        hit = shared(i, 0) if i else set().union(*(shared(0, k) for k in range(1, len(files))))
        spots, gone = _spans((hit & code[i]) - lines[i]), 0
        setup = len((hit & code[i]) - lines[i])
        for t in some:
            if twin := next(((k, o) for k, o in seen[t["raw"]] if k != i), None):
                k, o = twin
                entry = {"title": t["title"], "at": [[k, o["from"], o["to"]], [i, t["from"], t["to"]]]}
                # The same steps are the same test only when all that they go by is the same too.
                if (
                    hooks == every[k][1]
                    and given[i][1] == given[k][1]
                    and _stands_for(t["raw"], given[i][0]) == _stands_for(t["raw"], given[k][0])
                    and around(t) == every[k][2](o)
                ):
                    twice.append(entry)
                    gone += long(i, t)
                else:
                    look.append(entry)
            seen[t["raw"]].append((i, t))
            table[t["plain"]].append((i, t))
        parts.append(
            {
                "setup": setup,
                "twice": gone,
                "only": len(code[i]) - setup - gone,
                "tests": len(some),
                "spots": spots,
                "hit": sorted(hit),
            }
        )
    could = [g for g in table.values() if len({t["raw"] for _, t in g}) > 2]
    # One test with a row for each case, instead of a test for each.
    rows = sum(max(0, (long(*g[0]) - 1) * (len(g) - 1) - 1) for g in could)
    use = [i for i, p in enumerate(parts) if i and p["setup"] >= FEW]
    mocks, rest = min(len(_MOCK.findall(texts[i])) for i in [0, *use]), sum(parts[i]["setup"] for i in use)
    moved = max(0, rest - mocks * len(use))
    total = sum(p["tests"] for p in parts)
    stay, steps = total - len(twice), []
    if use:
        steps.append(
            f"Put the set-up that {names[0]} shares ({_n(parts[0]['setup'], 'line')}) into one file, and let {_list([names[i] for i in use], 5)} use it too. {_n(rest, 'line')} there {'says' if rest == 1 else 'say'} the same, apart from names and values."
        )
        if mocks:
            steps.append(
                f"Leave one line for each mock ({mocks}) in every test file, and let it take what it gives back from that one file. The call itself has to stand in the test file to work in time."
            )
    if twice:
        steps.append(
            f"Remove {_n(len(twice), 'test')} that {'is' if len(twice) == 1 else 'are'} there twice, word for word and with the same set-up: {_titles(twice)}."
        )
    if look:
        steps.append(
            f"Look at {_n(len(look), 'test')} with the same steps, but with something else around {'it' if len(look) == 1 else 'them'}: {_titles(look)}. {'It' if len(look) == 1 else 'They'} may test something else."
        )
    if could:
        steps.append(
            f"{_n(sum(map(len, could)), 'test')} differ only in names and values. {'They' if len(could) == 1 else f'In {len(could):,} groups, they'} could be tables of cases, about {_n(rows, 'line')} fewer."
        )
    if stay:
        steps.append(
            f"Keep {'the other ' if twice else 'all '}{_n(stay, 'test')}: no two are word for word the same with the same set-up."
        )
    say = (
        "One set-up instead of " + str(len(use) + 1)
        if use
        else f"{_n(len(twice), 'test')} fewer"
        if twice
        else "Only look"
    ) + (f". {_n(stay, 'test')} {'stays' if stay == 1 else 'stay'}" if stay else "")
    return {
        "kind": "tests",
        "say": say,
        "steps": steps,
        "parts": parts,
        "tests": total,
        "twice": twice,
        "look": look,
        "keep": 0,
        "less": moved + sum(p["twice"] for p in parts),
        "mocks": mocks if use else 0,
        "table": [[[i, t["from"], t["title"]] for i, t in g] for g in could],
    }


def _differ(one: str, two: str, mine: list[int], there: list[int], indents: bool) -> list[int]:
    """The lines of the one that the other does not have, word for word and in the same order."""

    def plain(text: str, at: list[int]) -> list[str]:
        lines = text.split("\n")
        return [lines[n - 1].rstrip() if indents else " ".join(lines[n - 1].split()) for n in at]

    a, b = plain(one, mine), plain(two, there)
    left = iter(b)
    if all(x in left for x in a):  # all of it, in its order, with perhaps something in between
        return []
    has = Counter(b)
    if out := [n for n, x in zip(mine, a) if x not in has]:
        return out
    same = SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks()
    kept = {n for m in same for n in range(m.a, m.a + m.size)}
    return [n for k, n in enumerate(mine) if k not in kept]


def _tools(files, texts, names, read, code, shared) -> dict:
    def worth(i: int) -> tuple:  # the one to keep is the one in use. Without one, the biggest
        u = files[i].get("used", {})
        return bool(u.get("ci") or u.get("run")), u.get("code", 0) + u.get("away", 0), u.get("test", 0), -i

    keep = max(range(len(files)), key=worth)
    every = [work.functions(t, f["ext"], *r) for f, t, r in zip(files, texts, read)]
    parts, whole, share, less = [], [], [], 0
    for i in range(len(files)):
        hit = shared(i, keep) if i != keep else set().union(*(shared(keep, k) for k in range(len(files)) if k != keep))
        own = []
        for name, a, b, _ in every[i]:
            mine = code[i] & set(range(a, b + 1))
            if i != keep and len(mine & hit) < 0.9 * len(mine):
                own.append([name, a, b])
        parts.append(
            {
                "setup": len(hit),
                "twice": 0,
                "only": len(code[i]) - len(hit),
                "functions": len(every[i]),
                "own": own,
                "differ": [],
                "spots": _spans(hit),
                "hit": sorted(hit),
            }
        )
        if i != keep:
            less += len(hit)
            if len(hit) < WHOLE * len(code[i]):
                share.append(i)
                continue
            whole.append(i)
            own[:] = [
                o for o in own if o[0] not in {x[0] for x in every[keep]}
            ]  # with the same name there: a few lines differ
            parts[-1]["differ"] = _differ(
                texts[i],
                texts[keep],
                sorted(code[i] - {n for _, a, b in own for n in range(a, b + 1)}),
                sorted(code[keep]),
                files[i]["ext"] == ".py",
            )
    by = _users(files[keep])
    steps = []
    if whole:
        why = (
            f"it is used by {_list(by, 9)}"
            if by
            else "it is the biggest. Check first who uses them, as another file puts together a name that fits"
            if any(f.get("used", {}).get("maybe") for f in files)
            else "nobody uses any of them, and it is the biggest"
            if not any(map(_users, files))
            else "it is the biggest"
        )
        steps.append(f"Keep {names[keep]}: {why}.")
        for i in whole:
            own, other, who = parts[i]["own"], parts[i]["differ"], _users(files[i])
            do = [
                *([f"bring over {_list([o[0] for o in own])}"] if own else []),
                *(
                    [
                        f"look at {_n(len(other), 'line')} of it that {names[keep]} does not have like that, such as line {other[0]}, as {'it' if len(other) == 1 else 'they'} may do something else"
                    ]
                    if other
                    else []
                ),
            ]
            steps.append(
                f"{names[i]}: "
                + (", and ".join(do) or "nothing is only in it")
                + (f", change who uses it ({_list(who, 9)})" if who else "")
                + (f". It can go only when {names[keep]} does all that it does." if do else ", then it can go.")
            )
    if share:
        one = len(share) == 1
        steps.append(
            f"{_list([names[i] for i in share], 5)} {'has' if one else 'have'} a job of {'its' if one else 'their'} own too: put the shared part into one helper, let {names[keep]} use it as well, and keep the files."
        )
    differ = sum(len(p["differ"]) + len(p["own"]) for p in parts)
    say = (
        ("One file could do it all" + (", if it takes over what differs" if differ else ""))
        if not share
        else "One helper for the part they share"
        if not whole
        else f"{_n(len(whole), 'file')} could go into {names[keep]}, and the rest share a helper"
    )
    return {"kind": "tools", "say": say, "steps": steps, "parts": parts, "keep": keep, "whole": whole, "less": less}


def _one(found: dict, s: dict, texts: list[str]) -> dict:
    files = [found["files"][i["file"]] for i in s["items"]]
    one = len({f["repo"] for f in files}) == 1
    above = posixpath.commonpath([posixpath.dirname(f["path"]) for f in files]) if one else ""
    names = [
        posixpath.relpath(f["path"], above)
        if above
        else ("" if one else found["repos"][f["repo"]]["name"] + ": ") + f["path"]
        for f in files
    ]
    names = [_said(x) for x in names]
    return verdict(files, texts, names)


def read(found: dict, numbers: list[int]) -> dict[int, str]:
    """What is in these files, by their number."""
    out = {}
    for at, r in enumerate(found["repos"]):
        its = [i for i in numbers if found["files"][i]["repo"] == at]
        for i, raw in zip(its, git.read(r["path"], [found["files"][i]["blob"] for i in its])):
            out[i] = raw.decode("utf-8", "replace").replace("\r\n", "\n")
    return out


def judge(found: dict, cancelled: Callable[[], bool] = lambda: False) -> None:
    """Give each set of what was found its verdict."""
    from .scan import Cancelled

    texts = read(found, sorted({i["file"] for s in found["same"] for i in s["items"]}))
    for s in found["same"]:
        if cancelled():
            raise Cancelled
        s["do"] = _one(found, s, [texts[i["file"]] for i in s["items"]])
        for part in s["do"]["parts"]:  # where exactly is worked out again for the one that somebody opens
            part.pop("spots"), part.pop("hit")


def _set(number: int) -> tuple[dict, dict, list[str]]:
    found = work.load("found")
    if not found or not 0 < number <= len(found["same"]):
        raise ValueError(
            "There is no set with that number. Look again first."
            if not found or not found["same"]
            else f"There is no set with that number: they go from 1 to {len(found['same']):,}."
        )
    s = found["same"][number - 1]
    texts = read(found, [i["file"] for i in s["items"]])
    return found, s, [texts[i["file"]] for i in s["items"]]


def shapes(number: int, rows: int = 64) -> list[list[list]]:
    """Each file of a set as small as a stamp: for each row how far in it starts, how long it is and what it is.
    s = set-up that others have too, t = steps in a test that others have too, w = a test that is there twice."""
    found, s, texts = _set(number)
    d, out = _one(found, s, texts), []
    for i, text in enumerate(texts):
        lines, hit = text.split("\n"), set(d["parts"][i]["hit"])
        setup = {n for a, b in d["parts"][i]["spots"] for n in range(a, b + 1)}
        gone = {n for t in d.get("twice", []) for k, a, b in t["at"][1:] if k == i for n in range(a, b + 1)}
        each, some = max(1.0, len(lines) / rows), []
        for r in range(min(rows, len(lines))):
            part = range(int(r * each), max(int(r * each) + 1, int((r + 1) * each)))
            line = next((lines[n] for n in part if n < len(lines) and lines[n].strip()), "")
            kinds = Counter(
                "w" if n + 1 in gone else "s" if n + 1 in setup else "t" if n + 1 in hit else ""
                for n in part
                if n < len(lines) and lines[n].strip()
            )
            some.append(
                [min(60, len(line) - len(line.lstrip())), min(90, len(line.strip())), max(kinds, key=kinds.get)]
                if line
                else [0, 0, ""]
            )
        out.append(some)
    return out


def task(number: int) -> str:
    """All that somebody needs to do it, a colleague or an agent: which files, which lines, and when it is done."""
    found, s, texts = _set(number)
    d, files = _one(found, s, texts), [found["files"][i["file"]] for i in s["items"]]
    repos, tested = [found["repos"][f["repo"]] for f in files], d["kind"] == "tests"
    at = [
        _said((f"{r['name']}: " if len({x["path"] for x in repos}) > 1 else "") + f["path"])
        for f, r in zip(files, repos)
    ]
    out = [
        f"# {d['say']}",
        "",
        f"About {d['before'] - d['after']:,} of {d['before']:,} lines of code fewer. In {', '.join(dict.fromkeys(_said(r['path']) + ' (' + r['version'] + ')' for r in repos))}.",
        "",
        "## The files",
        "",
    ]
    for i, p in enumerate(d["parts"]):
        spots = ", ".join(
            f"{a}-{b}" if b > a else str(a) for a, b in sorted(sorted(p["spots"], key=lambda x: x[0] - x[1])[:12])
        )
        out.append(
            f"{i + 1}. `{at[i]}`: "
            + (_n(p["tests"], "test") if tested else "to keep" if i == d["keep"] else _n(p["functions"], "function"))
            + (
                f". {'Set-up' if tested else 'Code'} that the others have too: lines {spots}"
                + (" and shorter ones" if len(p["spots"]) > 12 else "")
                if spots
                else ""
            )
        )
    out += ["", "## What to do", ""] + [f"{n}. {x}" for n, x in enumerate(d["steps"], 1)]
    if tested:
        if d["twice"]:
            out += ["", "## There twice: remove the second one", ""] + [
                f"- “{t['title']}”: {at[t['at'][0][0]]}:{t['at'][0][1]} and {at[t['at'][1][0]]}:{t['at'][1][1]}"
                for t in d["twice"]
            ]
        if d["look"]:
            out += [
                "",
                "## The same steps, with something else around them: look, and keep what tests something else",
                "",
            ] + [
                f"- “{t['title']}”: {at[t['at'][0][0]]}:{t['at'][0][1]} and {at[t['at'][1][0]]}:{t['at'][1][1]}"
                for t in d["look"]
            ]
        if d["table"]:
            out += ["", "## Could be one table of cases", ""] + [
                "- "
                + ", ".join(
                    f"{at[g[0][0]]}:{'/'.join(str(x[1]) for x in g if x[0] == g[0][0])}"
                    for g in [[y for y in g if y[0] == k] for k in dict.fromkeys(x[0] for x in g)]
                )
                for g in d["table"]
            ]
        out += [
            "",
            "## Done when",
            "",
            f"- The same tests pass as before, {d['tests']:,} in all{f', without the {len(d["twice"])} that were there twice' if d['twice'] else ''}. Run them first, to know what passes now.",
            "- No test checks less than it did, and what the tests test is not changed.",
            "- What the files share stands in one place, with a name that says what it is.",
        ]
    else:
        own = [(i, o) for i, p in enumerate(d["parts"]) for o in p["own"]]
        if own:
            out += ["", "## Only in one of them", ""] + [f"- `{o[0]}`: {at[i]}:{o[1]}-{o[2]}" for i, o in own]
        if any(p["differ"] for p in d["parts"]):
            out += ["", f"## Not like that in {at[d['keep']]}: do these do something else?", ""] + [
                f"- {at[i]}: lines {', '.join(f'{a}-{b}' if b > a else str(a) for a, b in _spans(set(p['differ'])))}"
                for i, p in enumerate(d["parts"])
                if p["differ"]
            ]
        out += [
            "",
            "## Done when",
            "",
            "- Everything that called one of these files or its functions still works, and the tests pass as before.",
            "- Nothing that only one of them could do is lost.",
            "- What they share stands in one place.",
        ]
    return "\n".join(out) + "\n"
