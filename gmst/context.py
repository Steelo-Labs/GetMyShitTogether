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
# Agents that got a list of files alone stopped too soon, or opened each of them. So it shows the code, and says what it did not look at.
GOES_ON = (
    "This has searched all the code and its history for you, so do not do that again: judge from what is here. "
    "Most often what changes is among these files, but not always, and not all of them change. "
    "Open a file only at the lines that you need. Search on only for a name that you saw here and that has no place in the list."
)
NOTHING = "Nothing here speaks of this. Say it in other words, or in those that the code uses."
MOST = 25  # files in an answer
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
}
MUCH = 0.35  # a change that is less like this one is not worth a look
SPAN = 30  # lines that stand together
# Of the likeliest files the code is shown, with who uses it and its test: how many places in each, and how many lines for a place. Of the others one line
SHOWN = ((3, 14), (3, 14), (2, 14), (2, 14), (1, 14), (1, 14))
WIDTH = 160  # of a line
_TAIL = re.compile(
    r"^\s*(?:co-authored-by|signed-off-by|reviewed-by|change-id):.*$|\b(?:fix(?:es|ed)?|closes?d?|resolves?d?|refs?)\b:?[ \t]+(?=#\d|https?://)|https?://\S+|<!--.*?-->|\(#\d+\)|#\d+",
    re.I | re.M,
)
_KIND = re.compile(r"^(?:feat|fix|refactor|perf|chore|style|test|docs|build|ci|revert)(\([^)]*\))?!?:\s*", re.I)
_PART = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[^\W\d_a-zA-Z]+")
_TAKES = re.compile(
    r"\s*(?:import\b|from\s+\S+\s+import\b|export\s.*\sfrom\s|\}\s*from\s|[\w$]+,$|#|//|/?\*|\"{3}|'{3})"
)  # these name things, and do nothing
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
        self.uses: dict[int, Counter] = defaultdict(Counter)
        for e in self.found["items"]:
            if (i := self.at.get(e["path"])) is not None:
                self.uses[i].update(j for x in e["by"] if (j := self.at.get(x)) is not None and j != i)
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

    def passages(self, some: list[int]) -> dict[int, dict]:
        """Where in these files the question is spoken of: the lines, and the places where the most of it stands close together."""
        starts = "|".join(re.escape(w[:-1] if len(w) > 3 else w) for w in self.asked)
        out, find = {}, re.compile(starts, re.I)
        for i, raw in zip(some, git.read(self.repo, [self.blobs[i] for i in some])):
            lines = raw.decode("utf-8", "replace").replace("\r\n", "\n").split("\n")
            hits = {
                n: words
                for n, line in enumerate(lines, 1)
                if find.search(line) and (words := {w for w in _words(line[:600]) if w in self.asked})
            }
            often = Counter(
                w for words in hits.values() for w in words
            )  # what each line says tells no line from another
            count = {w: self.asked[w] / (1 + math.log(k)) for w, k in often.items()}
            weigh = lambda words: sum(count[w] for w in words)  # noqa: E731
            worth = {n: weigh(words) * (0.2 if _TAKES.match(lines[n - 1]) else 1) for n, words in hits.items()}
            spots = []
            for n in hits:
                near = [m for m in range(n, n + SPAN) if m in hits]
                best_of: dict[str, float] = {}
                for m in near:
                    for w in hits[m]:
                        best_of[w] = max(best_of.get(w, 0), count[w] * (worth[m] / weigh(hits[m])))
                spots.append((sum(best_of.values()) + 0.1 * max(worth[m] for m in near), n, near[-1]))
            best: list[tuple[float, int, int]] = []
            for spot in sorted(spots, key=lambda x: (-x[0], x[1])):
                if all(spot[2] < b[1] or b[2] < spot[1] for b in best):
                    best.append(spot)
                if len(best) == 3:
                    break
            out[i] = {
                "lines": lines,
                "worth": worth,
                "spots": [(a, b) for s, a, b in best if s >= best[0][0] * 0.5],
                "best": min(worth, key=lambda n: (-worth[n], n), default=0),
            }
        return out

    def users(self, i: int) -> list[int]:
        """Who uses what is in this file, those that use the most of it first."""
        return [j for j, _ in self.uses[i].most_common()] if i in self.uses else []

    def twins(self, i: int) -> list[int]:
        """The tests that are called after this file."""
        same = self.stems[_bare(self.files[i])]
        return [j for j in same if j != i and work.role(self.files[j]) == "test"] if len(same) <= 12 else []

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
        best = score().most_common(8)
        high = best[0][1] if best else 0
        sides["together"] = self.together({i: math.exp(s - high) for i, s in best})
        speaks = {i for side, some in sides.items() if side not in ("fresh", "size") for i, s in some.items() if s > 0}
        return sorted(((i, s) for i, s in score().items() if i in speaks), key=lambda x: (-x[1], self.files[x[0]]))


def _line(text: str) -> str:
    text = tools.hush(text.rstrip())
    return text[:WIDTH] + "…" if len(text) > WIDTH else text


def _places(at: dict, items: list[dict], much: int) -> list[dict]:
    """The code that the question speaks of: the whole function if it is a short one, else the lines that say it."""
    out: dict[int, dict] = {}
    for a, b in at["spots"]:
        most = max((n for n in range(a, b + 1) if n in at["worth"]), key=lambda n: at["worth"][n])
        of = min(
            (e for e in items if e["line"] <= most <= e["end"] and e["kind"] != "class"),
            key=lambda e: e["end"] - e["line"],
            default=None,
        )
        if of and of["end"] - of["line"] < much:
            a, b = of["line"], max(of["end"], min(b, of["line"] + much - 1))
        lines = range(a, b + 1)
        if len(lines) > much:
            lines = sorted((n for n in lines if n in at["worth"]), key=lambda n: -at["worth"][n])[: much - 1]
        first = of["line"] if of else 0
        one = out.setdefault(first, {"in": of and of["name"], "line": first, "end": of and of["end"], "lines": {}})
        one["lines"].update((n, _line(text)) for n in [first or a, *lines] if (text := at["lines"][n - 1]).strip())
    return [e | {"lines": [list(x) for x in sorted(e["lines"].items())]} for _, e in sorted(out.items())]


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
    seen = place.passages([i for i, _ in best[: most + 10]])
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
        at, here = seen[i], files[-1]
        here["best"] = [at["best"], _line(at["lines"][at["best"] - 1])] if at["best"] else None
        if len(files) <= len(SHOWN):
            spots, much = SHOWN[len(files) - 1]
            at["spots"] = at["spots"][:spots]
            here["code"] = _places(at, [e for e in place.found["items"] if e["path"] == path and e["line"]], much)
            here["users"] = [place.files[j] for j in place.users(i)]
            here["tests"] = [place.files[j] for j in place.twins(i)]
    return {
        "question": question,
        "next": GOES_ON if files else NOTHING,
        "repo": place.repo,
        "commit": place.commit,
        "files": files,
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
