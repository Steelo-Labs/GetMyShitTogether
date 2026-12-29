"""Before you change it: where does the change go? The files that it will most likely touch, the best first, each with why.

An agent, or a person who is new here, spends the first part of each job on finding the place. This says it at once, from four sides:

  words    what stands in each file, in its name, and in the names of what it makes
  meaning  the small language model, on what each function says it does
  before   which files changed when somebody made a change that was described like this one
  together which files most often change along with those, such as the test of it

It reads what was committed, and changes nothing. It can be wrong, so it always says why.
"""

from __future__ import annotations

import math
import os
import posixpath
import re
import time
from collections import Counter, defaultdict
from collections.abc import Callable
from functools import lru_cache

from . import before, git, meaning, tools, unused, work
from .scan import Progress

KINDS = work.CODE | unused.PAGES - {".mdx"}
PAST = 6000  # so many changes back
WIDE = 30  # a change of more files than this says little about each of them
YEAR = 365 * 86_400
_TAIL = re.compile(
    r"(?im)^\s*(?:co-authored-by|signed-off-by|reviewed-by|change-id|fixes|closes|refs?)\b[ :#].*$|https?://\S+|<!--.*?-->|\(#\d+\)|#\d+"
)
_KIND = re.compile(r"^(?:feat|fix|refactor|perf|chore|style|test|docs|build|ci|revert)(\([^)]*\))?!?:\s*", re.I)


def said(text: str) -> str:
    """What a change says about itself, without who helped, links and numbers."""
    text = _TAIL.sub(" ", text)
    m = _KIND.match(text)
    return (f"{(m[1] or '').strip('()')} {text[m.end() :]}" if m else text).strip()


def past(repo: str, version: str) -> list[tuple[int, str, list[str]]]:
    """Each change, the newest first: when, what was said, and which files, by the names that they have now."""
    out: list[tuple[int, str, list[str]]] = []
    called: dict[str, str] = {}
    got = git.ask(
        repo,
        "log",
        f"-{PAST}",
        "--no-merges",
        "--format=%x01%ct %B%x02",
        "--name-status",
        "-M",
        "-z",
        git._named(version),
        "--",
    )
    for one in (got or "").split("\x01")[1:]:
        head, _, tail = one.partition("\x02")
        when, _, text = head.partition(" ")
        parts, paths, at = [x.strip("\n") for x in tail.split("\0")], [], 0
        while at < len(parts):
            how = parts[at]
            if not re.fullmatch(r"[ACDMRTUX]\d*", how) or at + 1 >= len(parts):
                at += 1
                continue
            if how[0] in "RC" and at + 2 < len(parts):
                now = called.get(parts[at + 2], parts[at + 2])
                if how[0] == "R":
                    called[parts[at + 1]] = now
                at += 3
            else:
                now = called.get(parts[at + 1], parts[at + 1])
                at += 2
            paths.append(now)
        out.append((int(when or 0), text.strip()[:3000], paths))
    return out


def _top(scores: dict, most: float | None = None) -> dict:
    """The same, so that the best has 1."""
    most = most or max(scores.values(), default=0)
    return {k: v / most for k, v in scores.items()} if most > 0 else {}


@lru_cache(200_000)
def _stem(word: str) -> str:
    return (tools.terms(word) or [""])[0]


def _words(text: str) -> Counter:
    """The words in a file, with those that a name is put together from: bookmarkList is about a bookmark and a list."""
    out: Counter = Counter()
    for w, n in Counter(re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[^\W\d_a-zA-Z]+", text)).items():
        if len(w) > 1 and (one := _stem(w)):
            out[one] += n
    return out


class Place:
    """What is known of one repository, for as many questions as there are."""

    def __init__(
        self,
        repo: str,
        version: str = "HEAD",
        progress: Progress = lambda **_: None,
        cancelled: Callable[[], bool] = lambda: False,
    ):
        self.found = before.look(repo, version, progress, cancelled)
        self.commit = self.found["commit"]
        some = [
            (p, b)
            for p, b, size in git.files(repo, self.commit)
            if os.path.splitext(p)[1].lower() in KINDS
            and size < tools._most(os.path.splitext(p)[1].lower())
            and not work.aside(p)
        ]
        self.files = [p for p, _ in some]
        self.at = {p: i for i, p in enumerate(self.files)}
        self.long, self.terms = [], defaultdict(dict)  # of each word: how often it is in which file
        for i, raw in enumerate(git.read(repo, [b for _, b in some])):
            words = _words(raw.decode("utf-8", "replace"))
            self.long.append(sum(words.values()))
            for w, n in words.items():
                self.terms[w][i] = n
        self.title = [Counter(tools.terms(p)) for p in self.files]
        self.usual = sum(self.long) / (len(self.long) or 1) or 1
        self.kin = defaultdict(list)
        for i, p in enumerate(self.files):
            self.kin[posixpath.dirname(p)].append(i)
        self.index = tools.Index(self.found["items"])
        self.past = [
            (when, said(text), files)
            for when, text, paths in past(repo, self.commit)
            if (files := [self.at[p] for p in dict.fromkeys(paths) if p in self.at])
        ]
        self.now = max((w for w, *_ in self.past), default=time.time())
        self.words = [Counter(tools.terms(t)) for _, t, _ in self.past]
        self.often: Counter = Counter(w for c in self.words for w in c)
        self.busy, self.last, self.all = Counter(), {}, Counter()
        self.pairs: dict[int, Counter] = defaultdict(Counter)
        for when, _, files in self.past:
            for i in files:
                self.last.setdefault(i, when)
            if len(files) > WIDE:
                continue
            for i in files:
                self.all[i] += 1
                self.busy[i] += 0.5 ** ((self.now - when) / (YEAR / 2))
                for j in files:
                    if j != i:
                        self.pairs[i][j] += 1 / math.sqrt(len(files))
        self.rows = None
        if meaning.ready() and self.past:
            self.rows = (
                meaning.small(meaning.read([t.split("\n")[0][:300] for _, t, _ in self.past])).astype("f4") / 127
            )

    def sides(self, question: str) -> dict[str, dict[int, float]]:
        """For each side: how much it says for each file, 0 to 1."""
        asked = list(dict.fromkeys(tools.terms(question)))
        out: dict[str, dict[int, float]] = {}
        first = set(tools.terms(question.split("\n")[0]))
        rare = lambda w, some, n: math.log(1 + (n - len(some) + 0.5) / (len(some) + 0.5)) * (1 if w in first else 0.4)  # noqa: E731
        text, name = Counter(), Counter()
        for w in asked:
            weight = rare(w, some := self.terms.get(w, {}), len(self.files))
            for i, n in some.items():
                text[i] += weight * n * 2.2 / (n + 1.2 * (0.4 + 0.6 * self.long[i] / self.usual))
        for w in asked:
            some = [i for i, c in enumerate(self.title) if w in c]
            for i in some:
                name[i] += rare(w, some, len(self.files))
        out["text"], out["name"] = _top(text), _top(name)
        out["folder"] = _top(
            {
                i: s
                for some in self.kin.values()
                if (s := sum(sorted((out["text"].get(i, 0) + out["name"].get(i, 0) for i in some), reverse=True)[:3]))
                for i in some
            }
        )
        # what it makes
        items = self.found["items"]
        makes: Counter = Counter()
        for s, k, _ in self.index.ask(question, 400) if asked else ():
            if (i := self.at.get(items[k]["path"])) is not None:
                makes[i] = max(makes[i], s)
        out["makes"] = _top(makes)
        one = meaning.question(question[:600]) if meaning.ready() else None
        if one is not None and self.found.get("rows"):
            near = meaning.unpack(self.found["rows"]) @ one / 127
            best: dict[int, list[float]] = defaultdict(list)
            for k in near.argsort()[::-1][:1500].tolist():
                if (i := self.at.get(items[k]["path"])) is not None and len(best[i]) < 3:
                    best[i].append(float(near[k]))
            out["means"] = {i: v[0] for i, v in best.items()}
            out["means3"] = {i: sum(v) / 3 for i, v in best.items()}
        # what was changed for it before
        for side, scores in (("before", self._like(asked, first)), ("before_means", self._near(question))):
            votes, late = Counter(), Counter()
            for k, s in scores[:40]:
                files = self.past[k][2]
                for i in files if len(files) <= WIDE else ():
                    votes[i] += s / math.sqrt(len(files))
                    late[i] += s / math.sqrt(len(files)) * 0.5 ** ((self.now - self.past[k][0]) / YEAR)
            out[side], out[side + "_late"] = _top(votes), _top(late)
            out[side + "_best"] = {}
            for k, s in scores[:40]:
                for i in self.past[k][2]:
                    out[side + "_best"].setdefault(i, s)
        out["busy"] = _top({i: math.log1p(v) for i, v in self.busy.items()})
        out["all"] = _top({i: math.log1p(v) for i, v in self.all.items()})
        out["fresh"] = {i: 0.5 ** ((self.now - w) / (YEAR / 4)) for i, w in self.last.items()}
        return out

    def _like(self, asked: list[str], first: set[str]) -> list[tuple[int, float]]:
        n = len(self.past)
        weight = {
            w: math.log(1 + (n - self.often[w] + 0.5) / (self.often[w] + 0.5)) * (1 if w in first else 0.4)
            for w in asked
        }
        full, those = sum(weight.values()) or 1, set(asked)
        got = [
            (k, sum(weight[w] for w in those & c.keys()) / full / (1 + 0.02 * len(c))) for k, c in enumerate(self.words)
        ]
        return sorted((x for x in got if x[1] > 0), key=lambda x: -x[1])

    def _near(self, question: str) -> list[tuple[int, float]]:
        if self.rows is None or (one := meaning.question(question.split("\n")[0][:300])) is None:
            return []
        near = self.rows @ one
        order = near.argsort()[::-1][:40].tolist()
        return [(k, max(0.0, float(near[k]) - 0.4)) for k in order]

    def together(self, some: dict[int, float]) -> dict[int, float]:
        """Files that change along with these."""
        out: Counter = Counter()
        for i, s in some.items():
            for j, n in self.pairs[i].items():
                out[j] += s * n / (3 + self.all[i])
        return _top(out)
