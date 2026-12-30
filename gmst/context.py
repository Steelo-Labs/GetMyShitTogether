"""Before you change it: where does the change go? The files that it will most likely touch, the best first, each with why.

An agent, or a person who is new here, spends the first part of each job on finding the place. This says it at once, from five sides:

  words    what stands in each file, in its name, and in the names of what it makes
  history  which files changed when somebody made a change that was described like this one, in words or in meaning
  recent   what was worked on last is more likely to change again
  together which files most often change along with those
  next to  what those use, who uses them, and their tests

It reads what was committed, and changes nothing. It can be wrong, so it always says why.
"""

from __future__ import annotations

import math
import os
import re
from collections import Counter, defaultdict
from collections.abc import Callable
from functools import lru_cache

from . import before, git, meaning, tools, unused, work
from .scan import Cancelled, Progress

ORDER = 1  # goes up when what is kept has another shape
KINDS = work.CODE | unused.PAGES - {".mdx"}
PAST = 6000  # so many changes back
WIDE = 30  # a change of more files than this says little about each of them
YEAR = 365 * 86_400
LIKE = 40  # so many changes that are most like this one have a say
# Agents that got a list of files alone stopped too soon, or opened each of them. So it shows the code, and says what it did not look at.
GOES_ON = (
    "This has searched all the code and its history for you, so do not search again for what is here: judge from it. "
    "Most often what changes is among these files, but not always, and not all of them change. "
    "Open a file only at the lines that you need."
)
# They took the first two or three and left out one that they had seen. So this comes last, when the files have been read.
LAST = (
    "Go once through all the files above, not only the first ones: without which of them would the change be half done?",
    "Look under each one that changes: its test, who uses it, and what it uses, such as its types, checks and settings, may have to change with it.",
    "If the first one does already what is asked, look whether it is meant for another one that is like it.",
    "If a text, a link or a name is replaced everywhere, search once for all the places where it stands, in scripts and pages too.",
)
NOTHING = "Nothing in the code here speaks of this. Say it in other words, or in those that the code uses. Settings and texts, such as JSON and Markdown, were not looked at."
MOST = 25  # files in an answer
ALSO = 20  # and so many after them, by their names alone
BODY = 0.4  # a word that is only in the longer description counts for so much of one in the first line
# How much each side counts. Learned from what really changed in public projects, with one project left out at a time.
WEIGHT = {
    "text": 3.4,
    "name": 1.55,
    "called": 0.85,
    "folder": 0.35,
    "makes": 0.65,
    "before": 0.7,
    "before_best": 0.95,
    "means": 0.9,
    "means_best": 1.5,
    "fresh": 0.4,
    "size": 0.05,
    "together": 0.6,
    "tests": 0.75,
    "uses": 0.65,
    "used": 0.75,
}
MUCH = 0.35  # a change that is less like this one is not worth a look
STEP = 40  # lines of a block at most: a function, or a part of a long one
# Which block of a file changes, learned in the same way.
BLOCK = {"terms": 1.05, "dense": 0.75, "rare": 1.0, "name": 1.4, "long": 0.85, "takes": -1.4, "first": -0.5}
BLOCK_MEANS = 1.4
NEAR = 3  # lines that are read together with this one
GAP = 2.5  # a block that is so much less likely than the best one of its file is left out
CLOSER = 6  # blocks of a file whose meaning is looked at
# Of the likeliest files the code is shown, with who uses it and its test: how many places in each, and how many lines for a place. Of the others one line
SHOWN = ((4, 5),) * 2 + ((3, 4),) * 2 + ((1, 4),) * 6
WIDTH = 110  # of a line
_TAIL = re.compile(
    r"^\s*(?:co-authored-by|signed-off-by|reviewed-by|change-id):.*$|\b(?:fix(?:es|ed)?|closes?d?|resolves?d?|refs?)\b:?[ \t]+(?=#\d|https?://)|https?://\S+|<!--.*?-->|\(#\d+\)|#\d+",
    re.I | re.M,
)
_KIND = re.compile(r"^(?:feat|fix|refactor|perf|chore|style|test|docs|build|ci|revert)(\([^)]*\))?!?:\s*", re.I)
_PART = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[^\W\d_a-zA-Z]+")
_PIECE = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+|[^\W\d_a-zA-Z]+")
_TAKES = re.compile(
    r"\s*(?:import\b|from\s+\S+\s+import\b|export\s.*\sfrom\s|\}\s*from\s|[\w$]+,$|#|//|/?\*|\"{3}|'{3})"
)  # these name things, and do nothing
_WORD = re.compile(r"[A-Za-z0-9]+")
_MAKES = re.compile(
    r"\s*(?:(?:export|default|async|public|private|protected|static|final|override|abstract|pub|suspend)\s+)*(?:def|class|function|func|fun|fn|const|let|var|interface|enum|impl|struct|mixin|extension)\b"
    r"|\s*(?!if|for|while|switch|catch|else|return|with|try|elif)[\w<>?,\[\] ]*\w\s*\(.*\)[^;]*\{\s*$"
)
_JOINED = re.compile(r"(?<=[a-z])(?=[A-Z])")
_HOW = re.compile(r"[ACDMRTUX]\d*")


def said(text: str) -> str:
    """What a change says about itself, without who helped, links and numbers."""
    text = _TAIL.sub(" ", text)
    m = _KIND.match(text)
    return (f"{(m[1] or '').strip('()')} {text[m.end() :]}" if m else text).strip()


def past(repo: str, version: str) -> list[tuple[str, int, str, list[str]]]:
    """Each change, the newest first: its id, when, what was said, and which files, by the names that they have now."""
    out: list[tuple[str, int, str, list[str]]] = []
    called: dict[str, str] = {}
    got = git.ask(
        repo,
        "log",
        f"-{PAST}",
        "--no-merges",
        "--format=%x01%h %ct %B%x02",
        "--name-status",
        "-M",
        "-z",
        git._named(version),
        "--",
    )
    for one in (got or "").split("\x01")[1:]:
        head, _, tail = one.partition("\x02")
        id_, when, text = (head.split(" ", 2) + ["", ""])[:3]
        parts, paths, at = [x.strip("\n") for x in tail.split("\0")], [], 0
        while at + 1 < len(parts):
            if not _HOW.fullmatch(how := parts[at]):
                at += 1
                continue
            two = how[0] in "RC" and at + 2 < len(parts)  # the old name, and the new one
            path = parts[at + 1 + two]
            now = called.get(path, path)
            if two and how[0] == "R":
                called[parts[at + 1]] = now
            at += 2 + two
            paths.append(now)
        out.append((id_, int(when) if when.isdigit() else 0, text.strip()[:3000], paths))
    return out


def _top(scores: dict[int, float]) -> dict[int, float]:
    """The same, so that the best has 1."""
    most = max(scores.values(), default=0)
    return {k: v / most for k, v in scores.items()} if most > 0 else {}


@lru_cache(1 << 17)
def _stem(word: str) -> str:
    return (tools.terms(word) or [""])[0]


def _words(text: str) -> dict[str, int]:
    """The words in a file, with those that a name is put together from: bookmarkList is about a bookmark and a list."""
    out: Counter = Counter()
    for w, n in Counter(_PART.findall(text)).items():
        if len(w) > 1 and (one := _stem(w)):
            out[one] += n
    return dict(out)


def _called(path: str) -> frozenset[str]:
    """The words of its own name, without what makes it a test."""
    name = os.path.basename(path).split(".")[0]
    return frozenset(tools.terms(re.sub(r"^tests?[-_]|[-_.]?(?:tests?|spec)$", "", name)))


def _parts(path: str) -> tuple[str, ...]:
    """The words of the name of a file in their order, without what makes it a test: test_llm_prompts.py is about llm, prompts."""
    name = os.path.basename(path).split(".")[0]
    some = tuple(x.lower() for x in _PIECE.findall(name)) or (name,)
    while len(some) > 1 and some[0] in ("test", "tests"):
        some = some[1:]
    while len(some) > 1 and some[-1] in ("test", "tests", "spec"):
        some = some[:-1]
    return some


def _after(test: tuple[str, ...], file: tuple[str, ...], path: str) -> int:
    """Is this test called after this file? 3: just as it, 2: with its folder too (test_llm_prompts for llm/prompts), 1: it says more, 0: no."""
    if test == file:
        return 3
    n = len(file)
    if not n or test[:n] != file and test[-n:] != file:
        return 0
    rest = test[n:] if test[:n] == file else test[:-n]
    if set(rest) <= {x.lower() for p in path.split("/")[:-1] for x in _PIECE.findall(p)}:
        return 2
    return int(n > 1)


class Place:
    """What is known of one repository, for as many questions as there are."""

    def __init__(
        self,
        repo: str,
        version: str = "HEAD",
        progress: Progress = lambda **_: None,
        cancelled: Callable[[], bool] = lambda: False,
    ):
        self.repo, self.found = repo, before.look(repo, version, progress, cancelled)
        self.commit = self.found["commit"]
        some = [
            (p, b)
            for p, b, size in git.files(repo, self.commit)
            if (ext := os.path.splitext(p)[1].lower()) in KINDS and size < tools._most(ext) and not work.aside(p)
        ]
        self.files = [p for p, _ in some]
        self.blobs = [b for _, b in some]
        self.at = {p: i for i, p in enumerate(self.files)}
        self.of: dict[str, list[dict]] = defaultdict(list)  # of each file what it makes, with its lines
        for e in self.found["items"]:
            if e["line"]:
                self.of[e["path"]].append(e)
        self.uses: dict[int, Counter] = defaultdict(Counter)
        for e in self.found["items"]:
            if (i := self.at.get(e["path"])) is not None:
                self.uses[i].update(j for x in e["by"] if (j := self.at.get(x)) is not None and j != i)
        self.loads: dict[int, list[int]] = {}  # which file loads which
        self.loaded: dict[int, list[int]] = defaultdict(list)
        for p, brings in self.found["loads"].items():
            if (i := self.at.get(p)) is not None:
                self.loads[i] = [j for x in brings if (j := self.at.get(x)) is not None]
                for j in self.loads[i]:
                    self.loaded[j].append(i)
        self.checks = [i for i, p in enumerate(self.files) if work.role(p) == "test"]
        self.about = [_parts(p) for p in self.files]
        self.called_so = Counter(self.about)
        self.tested: dict[int, dict[int, float]] = {}
        self.past = [
            (id_, when, said(text), files)
            for id_, when, text, paths in past(repo, self.commit)
            if (files := [self.at[p] for p in dict.fromkeys(paths) if p in self.at])
        ]
        self._read(some, progress, cancelled)
        self.usual = sum(self.long) / (len(self.long) or 1) or 1
        self.title = [set(tools.terms(p)) for p in self.files]
        self.called = [_called(p) for p in self.files]
        self.alike = Counter(self.called)
        self.folder = [frozenset(tools.terms(os.path.basename(os.path.dirname(p)))) for p in self.files]
        self.index = tools.Index(self.found["items"])
        self.now = max((x[1] for x in self.past), default=0)
        self.words = [set(tools.terms(x[2])) for x in self.past]
        self.often = Counter(w for some in self.words for w in some)
        self.last: dict[int, int] = {}
        self.all: Counter = Counter()
        self.pairs: dict[int, Counter] = defaultdict(Counter)
        for _, when, _, files in self.past:
            for i in files:
                self.last.setdefault(i, when)
                self.all[i] += len(files) <= WIDE
            for i in files if 1 < len(files) <= WIDE else ():
                for j in files:
                    if j != i:
                        self.pairs[i][j] += 1 / math.sqrt(len(files))

    def _read(self, some: list[tuple[str, str]], progress: Progress, cancelled: Callable[[], bool]) -> None:
        """The words of each file, and what each change means. Kept: after a commit only what is new is read."""
        home = "context " + before.home_of(self.repo)
        had = work.load(home) or {}
        had = had if had.get("order") == ORDER else {}
        known = had.get("words", {})
        todo = [b for _, b in some if b not in known]
        new = {}
        for n, (b, raw) in enumerate(zip(todo, git.read(self.repo, todo))):
            if n % 200 == 0:
                if cancelled():
                    raise Cancelled
                progress(stage="Reading what stands in each file", done=n, total=len(todo))
            new[b] = _words(raw.decode("utf-8", "replace"))
        words = {b: known.get(b) or new.get(b, {}) for _, b in some}
        self.long: list[int] = []
        self.terms: dict[str, dict[int, int]] = defaultdict(dict)  # of each word: how often it is in which file
        for i, (_, b) in enumerate(some):
            self.long.append(sum(words[b].values()))
            for w, n in words[b].items():
                self.terms[w][i] = n
        note, self.rows = None, None
        if meaning.ready() and self.past:
            note = meaning.noted(
                [x[2].split("\n")[0][:300] for x in self.past],
                had.get("past"),
                lambda done, total: progress(stage="Reading what was changed before", done=done, total=total),
                cancelled,
            )
            if note is None:
                raise Cancelled
            self.rows = meaning.unpack(note["rows"]) / 127
        if new or (note or {}).get("sums") != (had.get("past") or {}).get("sums"):
            work.save(home, {"order": ORDER, "words": words, "past": note})

    def sides(self, question: str) -> dict[str, dict[int, float]]:
        """For each side: how much it says for each file, 0 to 1."""
        asked = list(dict.fromkeys(tools.terms(question)))
        first = set(tools.terms(question.split("\n")[0]))

        def rare(w: str, k: int, n: int) -> float:
            return math.log(1 + (n - k + 0.5) / (k + 0.5)) * (1 if w in first else BODY)

        self.asked = {w: rare(w, len(self.terms.get(w, ())), len(self.files)) for w in asked}
        here = lambda w: w in self.terms or w in self.often or any(w in words for words in self.title)  # noqa: E731
        spelled = {t: w for w in reversed(re.findall(r"[^\W_]+", question)) for t in tools.terms(w)}
        self.parts = {
            w: some for w in asked if w in first and not here(w) and (some := self._within(spelled.get(w, w)))
        }
        self.strange = [w for w in asked if w in first and not here(w) and w not in self.parts]
        self.known = len(self.strange) < len(first) or any(map(here, asked))

        text, name, makes = Counter(), Counter(), Counter()
        for w in asked:
            some = self.terms.get(w, {})
            weight = rare(w, len(some), len(self.files))
            for i, n in some.items():
                text[i] += weight * n * 2.2 / (n + 1.2 * (0.4 + 0.6 * self.long[i] / self.usual))
            some = [i for i, words in enumerate(self.title) if w in words]
            for i in some:
                name[i] += rare(w, len(some), len(self.files))
        for w, some in self.parts.items():
            for i in some:
                name[i] += rare(w, len(some), len(self.files))
        items, self.hit = self.found["items"], {}
        for s, k, _ in self.index.ask(question, 400) if asked else ():
            if (i := self.at.get(items[k]["path"])) is not None:
                if s > makes[i]:
                    makes[i], self.hit[i] = s, k
        out = {"text": _top(text), "name": _top(name), "makes": _top(makes)}
        # A file that is called after the very thing, and a folder that is. An index.ts in each folder says little.
        out["called"] = {i: self.alike[n] ** -0.5 for i, n in enumerate(self.called) if n and n <= set(asked)}
        out["folder"] = {i: 1.0 for i, n in enumerate(self.folder) if n and n <= first}
        weight = {w: rare(w, self.often[w], len(self.past)) for w in asked}
        self.like: dict[int, float] = {}
        for side, scores in (("before", self._like(weight)), ("means", self._near(question))):
            votes, best = Counter(), {}
            for k, s in scores:
                self.like[k] = self.like.get(k, 0) + s
                files = self.past[k][3]
                for i in files:
                    best.setdefault(i, s)
                    votes[i] += s / math.sqrt(len(files)) if len(files) <= WIDE else 0
            out[side], out[side + "_best"] = _top(votes), best
        out["fresh"] = {i: 0.5 ** ((self.now - when) / (YEAR / 4)) for i, when in self.last.items()}
        out["size"] = {i: math.log1p(n) / 12 for i, n in enumerate(self.long)}
        return out

    def _within(self, word: str) -> set[int]:
        """The files with a name that has this in it, written together with others or in two parts: paypal is in PayPalClient."""
        word = word.lower()
        some = {self.at.get(e["path"], -1) for e in self.found["items"] if word in e["name"].lower()}
        return (some | {i for i, p in enumerate(self.files) if word in p.lower()}) - {-1}

    def _like(self, weight: dict[str, float]) -> list[tuple[int, float]]:
        """The changes that were described in the same words."""
        full, asked = sum(weight.values()) or 1, set(weight)
        got = [
            (k, sum(weight[w] for w in both) / full / (1 + 0.02 * len(words)))
            for k, words in enumerate(self.words)
            if (both := asked & words)
        ]
        return sorted(got, key=lambda x: -x[1])[:LIKE]

    def _near(self, question: str) -> list[tuple[int, float]]:
        """The changes that mean much the same."""
        if self.rows is None or (one := meaning.question(question.split("\n")[0][:300])) is None:
            return []
        near = self.rows @ one
        return [(k, float(near[k]) - 0.4) for k in near.argsort()[::-1][:LIKE].tolist() if near[k] > 0.4]

    def together(self, some: dict[int, float]) -> dict[int, float]:
        """Files that change along with these."""
        out: Counter = Counter()
        for i, s in some.items():
            for j, n in self.pairs[i].items() if i in self.pairs else ():
                out[j] += s * n / (3 + self.all[i])
        return _top(out)

    def passages(self, some: list[int]) -> dict[int, dict]:
        """Where in these files the question is spoken of: the lines, and the blocks of code that will most likely change, the best first."""
        starts = "|".join(re.escape(w[:-1] if len(w) > 3 else w) for w in self.asked)
        out, find, full = {}, re.compile(starts, re.I), sum(self.asked.values()) or 1
        for i, raw in zip(some, git.read(self.repo, [self.blobs[i] for i in some])):
            lines = raw.decode("utf-8", "replace").replace("\r\n", "\n").split("\n")
            hits = {
                n: words
                for n, line in enumerate(lines, 1)
                if find.search(line) and (words := {w for w in _words(line[:600]) if w in self.asked})
            }
            often = Counter(w for words in hits.values() for w in words)  # what each line says tells none from another
            count = {w: self.asked[w] / (1 + math.log(k)) for w, k in often.items()}
            weigh = lambda words: sum(count[w] for w in words)  # noqa: E731
            worth = {n: weigh(words) * (0.2 if _TAKES.match(lines[n - 1]) else 1) for n, words in hits.items()}
            blocks = []
            for a, b, e in _blocks(lines, self.of[self.files[i]]):
                near = [n for n in range(a, b + 1) if n in hits]
                here = set().union(*(hits[n] for n in near))
                title = set(tools.terms(e["name"])) if e else set()
                known = sum(self.asked[w] for w in title & self.asked.keys())
                sides = {
                    "terms": weigh(here),
                    "dense": max((weigh(hits[n]) for n in near), default=0),
                    "rare": sum(self.asked[w] for w in here) / full,
                    "name": known / (known + 3 * len(title - self.asked.keys()) + 1),
                    "long": math.log1p(b - a + 1),
                    "takes": sum(bool(_TAKES.match(x)) for x in lines[a - 1 : b]) / (b - a + 1),
                    "first": float(a == 1),
                }
                blocks.append((sides, a, b, e))
            for side in ("terms", "dense"):
                most = max((x[0][side] for x in blocks), default=0) or 1
                for x in blocks:
                    x[0][side] /= most
            blocks = [(sum(BLOCK[k] * v for k, v in x[0].items()), *x[1:]) for x in blocks]
            out[i] = {
                "lines": lines,
                "worth": worth,
                "blocks": sorted(blocks, key=lambda x: (-x[0], x[1])),
                "best": min(worth, key=lambda n: (-worth[n], n), default=0),
            }
        return out

    def meant(self, some: list[dict], question: str) -> None:
        """Of the best blocks in these files, those first that mean what is asked."""
        near = [(x, k) for x in some for k in range(min(CLOSER, len(x["blocks"])))]
        if not near or (one := meaning.question(question.split("\n")[0][:300])) is None:
            return
        texts = []
        for x, k in near:
            _, a, b, e = x["blocks"][k]
            text = " ".join(_WORD.findall(_JOINED.sub(" ", " ".join(x["lines"][a - 1 : b]))))
            texts.append((f"{e['name']}. " if e else "") + text[:700])
        rows = meaning.read(texts)
        for (x, k), row in zip(near, rows if rows is not None else ()):
            x["blocks"][k] = (x["blocks"][k][0] + BLOCK_MEANS * float(row @ one), *x["blocks"][k][1:])
        for x in some:
            x["blocks"] = sorted(x["blocks"][:CLOSER], key=lambda b: (-b[0], b[1])) + x["blocks"][CLOSER:]

    def users(self, i: int) -> list[int]:
        """Who uses what is in this file, those that use the most of it first."""
        return [j for j, _ in self.uses[i].most_common()] if i in self.uses else []

    def tests(self, i: int) -> dict[int, float]:
        """The tests of this file, each with how often it changed along with the file in public projects: those that load it, and those that are called after it."""
        if i not in self.tested:
            near, path = set(self.loaded.get(i, ())), self.files[i]
            usual = self.called_so[self.about[i]] > 3  # each folder has an index.ts, and its name alone says nothing
            alone = (
                0.16 if len(near) < 4 else 0.07 if len(near) < 9 else 0.02
            )  # that it loads the file says less when many do
            some = {}
            for j in self.checks:
                k = _after(self.about[j], self.about[i], path) if j != i else 0
                if j in near or k and not usual:
                    some[j] = (0.4 + 0.05 * k if k else alone) if j in near else 0.1
            self.tested[i] = dict(sorted(some.items(), key=lambda x: (-x[1], x[0])))
        return self.tested[i]

    def rank(self, question: str, sides: dict[str, dict[int, float]] | None = None) -> list[tuple[int, float]]:
        """All files that anything speaks for, the best first. That one is new, or long, is no reason by itself."""
        sides = sides if sides is not None else self.sides(question)

        def score() -> Counter:
            out: Counter = Counter()
            for side, some in sides.items():
                for i, s in some.items():
                    out[i] += WEIGHT[side] * s
            return out

        if not any(s > 0 for side, some in sides.items() if side not in ("fresh", "size") for s in some.values()):
            return []
        if not self.known:  # something always means nearly the same as anything, and that alone is no reason
            return []
        best = score().most_common(8)
        high = best[0][1] if best else 0
        near = {i: math.exp(s - high) for i, s in best}
        sides["together"] = self.together(near)
        sides["tests"], sides["uses"], sides["used"] = Counter(), Counter(), Counter()
        for i, s in near.items():
            for j, n in self.tests(i).items():
                sides["tests"][j] += s * n
            for j in self.loads.get(i, ()):
                sides["uses"][j] += s / math.log2(2 + len(self.loaded[j]))
            for j in (by := self.loaded.get(i, ())):
                sides["used"][j] += s / math.log2(2 + len(by)) / math.log2(2 + len(self.loads[j]))
        for side in ("tests", "uses", "used"):
            sides[side] = _top(sides[side])
        speaks = {i for side, some in sides.items() if side not in ("fresh", "size") for i, s in some.items() if s > 0}
        return sorted(((i, s) for i, s in score().items() if i in speaks), key=lambda x: (-x[1], self.files[x[0]]))


def _line(text: str) -> str:
    text = tools.hush(text.rstrip().expandtabs(2))  # a tab is no sign that may go to a terminal as it is
    return text[:WIDTH] + "…" if len(text) > WIDTH else text


def _blocks(lines: list[str], items: list[dict]) -> list[tuple[int, int, dict | None]]:
    """The file in pieces: each function, a long one in parts, and what stands between them."""
    of: list[dict | None] = [None] * (len(lines) + 2)
    for e in sorted((e for e in items if e["kind"] != "class"), key=lambda e: e["line"] - e["end"]):  # the inner last
        for n in range(e["line"], min(e["end"], len(lines)) + 1):
            of[n] = e
    out, a = [], 1
    while a <= len(lines):
        b = a
        while b < len(lines) and of[b + 1] is of[a] and b - a < STEP - 1:
            b += 1
        out.append((a, b, of[a]))
        a = b + 1
    return out


def _outer(lines: list[str], at: int) -> int:
    """The line above that says what this one is a part of, such as the method, or 0."""
    deep = lambda text: len(text) - len(text.lstrip())  # noqa: E731
    now = next((deep(x) for x in lines[at - 1 : at + 5] if x.strip()), 0)
    for n in range(at - 1, max(0, at - 300), -1):
        if (text := lines[n - 1]).strip() and deep(text) < now:
            if _MAKES.match(text[:300]):
                return n
            now = deep(text)
            if not now:
                break
    return 0


def _telling(at: dict, a: int, b: int, much: int) -> list[int]:
    """Of a long block the lines that say the most, not two that stand together while another part says nothing yet."""
    worth, out = at["worth"], []
    left = {n for n in range(a, b + 1) if worth.get(n)}
    while left and len(out) < much:
        n = max(left, key=lambda n: (worth[n] * (0.4 if any(abs(n - m) < NEAR for m in out) else 1), -n))
        out.append(n)
        left.discard(n)
    at_best = out[0] if out else a
    return out + [n for n in range(at_best, b + 1) if n not in out][: much - len(out)]


def _places(at: dict, spots: int, much: int) -> list[dict]:
    """The code that will most likely change: the best blocks, and of a long one the part that says the most."""
    out: dict[int, dict] = {}
    for score, a, b, of in at["blocks"][:spots]:
        if score < at["blocks"][0][0] - GAP:
            break
        some = _telling(at, a, b, much) if b - a >= much else range(a, b + 1)
        first = of["line"] if of else _outer(at["lines"], a)
        one = out.setdefault(first, {"in": of and of["name"], "line": first, "end": of and of["end"], "lines": {}})
        one["lines"].update(
            (n, _line(text)) for n in [*([first] if first else []), *some] if (text := at["lines"][n - 1]).strip()
        )
    said: set[int] = set()  # a line that two of them have is said once
    for e in out.values():
        e["lines"] = {n: text for n, text in e["lines"].items() if n not in said}
        said |= e["lines"].keys()
    some = [e | {"lines": [list(x) for x in sorted(e["lines"].items())]} for e in out.values()]
    return sorted((e for e in some if e["lines"]), key=lambda e: e["lines"][0][0])


def ask(
    repo: str,
    question: str,
    version: str = "HEAD",
    most: int = MOST,
    progress: Progress = lambda **_: None,
    cancelled: Callable[[], bool] = lambda: False,
) -> dict:
    """The files that this change will most likely touch, each with why."""
    if not tools.terms(question):
        raise ValueError("Say in a few words what you want to change.")
    return answer(Place(repo, version, progress, cancelled), question, most)


def answer(place: Place, question: str, most: int = MOST) -> dict:
    best = place.rank(question)
    first = tools.terms(question.split("\n")[0])
    asked = {t: w for w in reversed(re.findall(r"[^\W_]+", question)) for t in tools.terms(w)}
    rare = sorted(asked, key=lambda w: len(place.terms.get(w, ())))
    fits, shows = defaultdict(list), ("name", "line", "end", "kind", "does")
    for e in before.rank(place.found, question[:600], place.index):
        if e["line"] and len(fits[e["path"]]) < 3:
            fits[e["path"]].append({k: e[k] for k in shows})
    for k in place.hit.values():
        e = place.found["items"][k]
        if e["line"] and e["path"] not in fits:
            fits[e["path"]] = [{k: e[k] for k in shows}]
    like = sorted(place.like, key=lambda k: -place.like[k])[:LIKE]
    top, likely = [i for i, _ in best[:3]], dict(best)
    files, shown, also = [], [], []
    for i, _ in best:
        if len(also) == ALSO:
            break
        path = place.files[i]
        spoken = [
            asked[w] for w in rare if i in place.terms.get(w, ()) or w in place.title[i] or i in place.parts.get(w, ())
        ][:6]
        changes = [
            {"commit": place.past[k][0], "said": place.past[k][2].split("\n")[0][:120]}
            for k in like
            if i in place.past[k][3]
        ][:2]
        least = 1 if spoken or changes or path in fits else 0.01  # else that is the reason
        along = [j for j in top if j != i and place.pairs[i][j] >= least]
        if not (spoken or changes or along or path in fits):
            continue
        if len(files) == most:
            also.append(path)
            continue
        files.append(
            {
                "path": path,
                "role": work.role(path),
                "words": spoken,
                "makes": fits.get(path, []),
                "changes": changes,
                "along": [place.files[j] for j in along],
            }
        )
    seen = place.passages([place.at[f["path"]] for f in files])
    for here, (i, at) in zip(files, seen.items()):
        here["best"] = [at["best"], _line(at["lines"][at["best"] - 1])] if at["best"] else None
        if len(shown) < len(SHOWN):
            shown.append((at, here))
            here["users"] = [place.files[j] for j in place.users(i)]
            here["tests"] = [place.files[j] for j, n in place.tests(i).items() if n > 0.05]
            here["uses"] = [place.files[j] for j in sorted(place.loads.get(i, ()), key=lambda j: -likely.get(j, 0))]
    place.meant([at for at, _ in shown], question)
    for (at, here), (spots, much) in zip(shown, SHOWN):
        here["code"] = _places(at, spots, much)
    return {
        "question": question,
        "next": " ".join([GOES_ON, *LAST]) if files else NOTHING,
        "repo": place.repo,
        "commit": place.commit,
        "files": files,
        "also": also,
        "strange": [asked[w] for w in place.strange] if 2 * len(place.strange) > len(set(first)) else [],
        "like": [
            {
                "commit": place.past[k][0],
                "said": place.past[k][2].split("\n")[0][:120],
                "files": [place.files[i] for i in place.past[k][3]],
            }
            for k in [k for k in like if len(place.past[k][3]) <= WIDE and place.like[k] >= MUCH][:3]
        ],
        "of": len(place.files),
        "past": len(place.past),
        "shallow": git.shallow(place.repo),
        "meant": meaning.ready(),
        "unread": place.found["unread"],
    }
