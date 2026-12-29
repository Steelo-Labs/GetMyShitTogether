"""Before you change it: where does the change go? The files that it will most likely touch, the best first, each with why.

An agent, or a person who is new here, spends the first part of each job on finding the place. This says it at once, from four sides:

  words    what stands in each file, in its name, and in the names of what it makes
  history  which files changed when somebody made a change that was described like this one, in words or in meaning
  recent   what was worked on last is more likely to change again
  together which files most often change along with those, such as the test of it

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
# Agents that got the list alone were a third quicker, and stopped too soon: they found fewer of the files. So it says this.
GOES_ON = (
    "START HERE, DO NOT STOP HERE: this list does not have all the files that change. "
    "Open the first few, then search the code for the words and names of the request yourself, "
    "and for who uses what you will change and its tests."
)
NOTHING = "Nothing here speaks of this. Say it in other words, or in those that the code uses."
MOST = 10  # files in an answer
BODY = 0.4  # a word that is only in the longer description counts for so much of one in the first line
# How much each side counts. Learned from what really changed in public projects, with one project left out at a time.
WEIGHT = {
    "text": 3.1,
    "name": 1.7,
    "makes": 0.9,
    "before": 0.75,
    "before_best": 1.0,
    "means": 0.95,
    "means_best": 1.7,
    "fresh": 0.5,
    "size": 0.35,
    "together": 0.45,
    "close": 1.0,
    "line": 0.5,
    "linked": 0.4,
    "twin": 0.4,
}
READ = 60  # the best so many files are read once more, line by line
SPAN = 30  # lines that stand together
QUIET = ("fresh", "size")  # these say nothing by themselves
_TAIL = re.compile(
    r"^\s*(?:co-authored-by|signed-off-by|reviewed-by|change-id):.*$|\b(?:fix(?:es|ed)?|closes?d?|resolves?d?|refs?)\b:?[ \t]+(?=#\d|https?://)|https?://\S+|<!--.*?-->|\(#\d+\)|#\d+",
    re.I | re.M,
)
_KIND = re.compile(r"^(?:feat|fix|refactor|perf|chore|style|test|docs|build|ci|revert)(\([^)]*\))?!?:\s*", re.I)
_PART = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[^\W\d_a-zA-Z]+")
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


def _bare(path: str) -> str:
    """The name of a file without what makes it a test: test_user.py, user.spec.ts and User.tsx are about the same."""
    name = os.path.basename(path).split(".")[0].lower()
    return re.sub(r"[-_]", "", re.sub(r"^tests?[-_]|[-_]?(?:tests?|spec)$", "", name) or name)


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
        self.links: dict[int, Counter] = defaultdict(Counter)  # who uses what is in this file, and the other way round
        for e in self.found["items"]:
            i, by = self.at.get(e["path"]), [j for x in e["by"] if (j := self.at.get(x)) is not None]
            for j in by if i is not None else ():
                self.links[i][j] = max(self.links[i][j], 1 / math.sqrt(len(by)))
                self.links[j][i] = max(self.links[j][i], 1 / math.sqrt(len(by)))
        self.stems: dict[str, list[int]] = defaultdict(list)
        for i, p in enumerate(self.files):
            self.stems[_bare(p)].append(i)
        self.past = [
            (id_, when, said(text), files)
            for id_, when, text, paths in past(repo, self.commit)
            if (files := [self.at[p] for p in dict.fromkeys(paths) if p in self.at])
        ]
        self._read(some, progress, cancelled)
        self.usual = sum(self.long) / (len(self.long) or 1) or 1
        self.title = [set(tools.terms(p)) for p in self.files]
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
        self.spots: dict[int, list[tuple[float, int, int]]] = {}

        text, name, makes = Counter(), Counter(), Counter()
        for w in asked:
            some = self.terms.get(w, {})
            weight = rare(w, len(some), len(self.files))
            for i, n in some.items():
                text[i] += weight * n * 2.2 / (n + 1.2 * (0.4 + 0.6 * self.long[i] / self.usual))
            some = [i for i, words in enumerate(self.title) if w in words]
            for i in some:
                name[i] += rare(w, len(some), len(self.files))
        items, self.hit = self.found["items"], {}
        for s, k, _ in self.index.ask(question, 400) if asked else ():
            if (i := self.at.get(items[k]["path"])) is not None:
                if s > makes[i]:
                    makes[i], self.hit[i] = s, k
        out = {"text": _top(text), "name": _top(name), "makes": _top(makes)}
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

    def passages(self, some: list[int]) -> tuple[dict[int, float], dict[int, float]]:
        """How much of the question stands close together in each of these files, and how much in one line of it. Keeps where."""
        full = sum(self.asked.values()) or 1
        starts = "|".join(re.escape(w[:-1] if len(w) > 3 else w) for w in self.asked)
        near, one, find = {}, {}, re.compile(starts, re.I) if starts else None
        for i, raw in zip(some, git.read(self.repo, [self.blobs[i] for i in some])) if find else ():
            hits = []
            for n, line in enumerate(raw.decode("utf-8", "replace").split("\n"), 1):
                if find.search(line) and (words := {w for w in _words(line[:600]) if w in self.asked}):
                    hits.append((n, words))
            if not hits:
                continue
            one[i] = max(sum(self.asked[w] for w in words) for _, words in hits) / full
            spots = []
            for k, (n, _) in enumerate(hits):
                together, last, times = set(), n, 0
                for m, words in hits[k:]:
                    if m >= n + SPAN:
                        break
                    together, last, times = together | words, m, times + 1
                spots.append((sum(self.asked[w] for w in together) / full * (1 + 0.02 * min(times, 10)), n, last))
            best: list[tuple[float, int, int]] = []
            for spot in sorted(spots, key=lambda x: (-x[0], x[1])):
                if all(spot[2] < b[1] or b[2] < spot[1] for b in best):
                    best.append(spot)
                if len(best) == 4:
                    break
            near[i], self.spots[i] = best[0][0], best
        return near, one

    def linked(self, some: dict[int, float]) -> dict[int, float]:
        """Files that use what is in these, or that these use."""
        out: Counter = Counter()
        for i, s in some.items():
            for j, n in self.links[i].items() if i in self.links else ():
                out[j] += s * n
        return _top(out)

    def twins(self, some: dict[int, float]) -> dict[int, float]:
        """The test of these, and other files that are called the same."""
        out: Counter = Counter()
        for i, s in some.items():
            same = self.stems[_bare(self.files[i])]
            for j in same if len(same) <= 12 else ():
                if j != i:
                    out[j] += s / math.sqrt(len(same) - 1)
        return _top(out)

    def rank(self, question: str, sides: dict[str, dict[int, float]] | None = None) -> list[tuple[int, float]]:
        """All files that anything speaks for, the best first. That one is new, or long, is no reason by itself."""
        sides = sides if sides is not None else self.sides(question)

        def score() -> Counter:
            out: Counter = Counter()
            for side, some in sides.items():
                for i, s in some.items():
                    out[i] += WEIGHT[side] * s
            return out

        if not any(s > 0 for side, some in sides.items() if side not in QUIET for s in some.values()):
            return []
        sides["close"], sides["line"] = self.passages([i for i, _ in score().most_common(READ)])
        best = score().most_common(8)
        high = best[0][1] if best else 0
        top = {i: math.exp(s - high) for i, s in best}
        sides["together"], sides["linked"], sides["twin"] = self.together(top), self.linked(top), self.twins(top)
        speaks = {i for side, some in sides.items() if side not in QUIET for i, s in some.items() if s > 0}
        return sorted(((i, s) for i, s in score().items() if i in speaks), key=lambda x: (-x[1], self.files[x[0]]))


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
    place = Place(repo, version, progress, cancelled)
    best = place.rank(question)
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
    top = [i for i, _ in best[:3]]
    files = []
    for i, _ in best:
        if len(files) == most:
            break
        path = place.files[i]
        spoken = [asked[w] for w in rare if i in place.terms.get(w, ()) or w in place.title[i]][:6]
        changes = [
            {"commit": place.past[k][0], "said": place.past[k][2].split("\n")[0][:120]}
            for k in like
            if i in place.past[k][3]
        ][:2]
        least = 1 if spoken or changes or path in fits else 0.01  # else that is the reason
        along = [j for j in top if j != i and place.pairs[i][j] >= least]
        if not (spoken or changes or along or path in fits):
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
    return {
        "question": question,
        "next": GOES_ON if files else NOTHING,
        "repo": repo,
        "commit": place.commit,
        "files": files,
        "of": len(place.files),
        "past": len(place.past),
        "shallow": git.shallow(repo),
        "meant": meaning.ready(),
        "unread": place.found["unread"],
    }
