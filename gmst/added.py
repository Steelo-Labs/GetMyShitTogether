"""What a branch adds that is here already: “this is the fourth one”.

It compares a version with the place where it left the main line, and looks only at what is new since then. A function counts when it does something,
and when the repository has it somewhere else too, under this name or another. What was moved, or was there twice before, is no news.
"""

from __future__ import annotations

import os
import re
import time
from collections import Counter
from collections.abc import Callable
from functools import partial

from . import crew, git, keep, shape, work
from .scan import Progress

ACTS = set("if else for while return await throw try catch switch raise except elif guard rethrow foreach case".split())
ALIKE = 0.8  # of each in the other
BESIDE = 0.95  # and this much in one file: two that stand together and are nearly the same are most often a pair somebody made on purpose
STEPS = re.compile(
    r"(?i)(?:^|/)(?:migrations?|alembic)/(?:.*/)?(?:\w*\d{3}\w*|versions/.+)[^/]*$"
)  # of a database: each stays as it was run, also when two are alike
OWN = {"__getattr__", "__dir__"}  # Python asks each module or class for its own
SHARE = 0.6  # of the names it calls that must be in a file before that file is taken apart


def base(repo: str, against: str, version: str) -> str:
    """Where this version left the other one. What is in the folder now left it where the last commit did."""
    version = "HEAD" if version.startswith("now-") or version == git.NOW else version
    got = [
        x
        for x in (git.ask(repo, "rev-parse", f"{git._named(against)}...{git._named(version)}") or "").split()
        if x.startswith("^")
    ]
    if not got:
        more = (
            " Only the last part of its history is here. In a check on a server, fetch all of it first (actions/checkout: fetch-depth: 0)."
            if git.shallow(repo)
            else ""
        )
        raise ValueError(f"It cannot be told where {version} left {against}.{more}")
    return got[0][1:]


def _calls(words: list[str]) -> set[str]:
    """The names that say what a piece of code does: what it calls and what it asks for."""
    return {
        w
        for i, w in enumerate(words)
        if len(w) > 4
        and w.isidentifier()
        and w not in work._KEEP
        and (words[i + 1 : i + 2] == ["("] or i and words[i - 1] == ".")
    }


def _functions(text: str, ext: str) -> list[tuple[str, int, int, list[str]]]:
    return [
        f
        for f in work.functions(text, ext, *work.tokens(text, ext))
        if len(f[3]) >= work.FUNCTION
        and sum(w in ACTS for w in f[3]) >= 2
        and not f[0].startswith("test_")
        and f[0] not in OWN
    ]


def _beside(
    new: list[tuple], repo: str, some: list[tuple[str, str, bytes | None]]
) -> list[tuple[int, str, int, int, str, bool]]:
    """(which of the new ones, the file, first line, last line, name, word for word the same) of each function in these files that is like one of them. This can run in another process."""
    out, had = [], git.read(repo, [b for _, b, raw in some if raw is None])
    for p, _, raw in some:
        ext = os.path.splitext(p)[1].lower()
        text = (next(had) if raw is None else raw).decode("utf-8", "replace").replace("\r\n", "\n")
        there = set(re.findall(r"[A-Za-z_$][\w$]{4,}", text))
        like = [
            i
            for i, x in enumerate(new)
            if len(x[5] & there) >= SHARE * len(x[5])
            and work.family(ext) == work.family(os.path.splitext(x[0])[1].lower())
        ]
        if not like or work.SAYS_MADE.search(text[:600]) or work.pressed(text):
            continue
        for name, a, b, words in _functions(text, ext):
            for i in like:
                # itself, or one of the two is in the other
                inside = p == new[i][0] and a <= new[i][3] and new[i][2] <= b
                if not inside and _near(new[i][4], words, BESIDE if p == new[i][0] else ALIKE):
                    out.append((i, p, a, b, name, words == new[i][4]))
    return out


def look(
    repo: str,
    against: str = "",
    version: str = "HEAD",
    progress: Progress = lambda **_: None,
    cancelled: Callable[[], bool] = lambda: False,
) -> dict:
    """The functions that are new in this version, and are somewhere else in it too."""
    against = against or git.main_line(repo)
    if not against:
        raise ValueError("There is no main line to compare with. Say which version: --against main")
    began, start = time.time(), base(repo, against, version)
    kept = keep.read(repo, version)

    def code(at: str) -> dict[str, str]:
        return {
            p: b
            for p, b, size in git.files(repo, at)
            if os.path.splitext(p)[1].lower() in work.CODE and not work.aside(p) and size <= work.MOST
        }

    now, was = code(version), code(start)
    sizes = {p: size for p, _, size in git.files(repo, version)}
    big = [
        p
        for p, _, size in git.files(repo, version)
        if size > work.MOST and os.path.splitext(p)[1].lower() in work.CODE and not work.aside(p)
    ]
    fresh = [p for p, b in now.items() if was.get(p) != b]  # one that only moved is told by what is gone, below
    gone = [p for p, b in was.items() if now.get(p) != b]

    def texts(some: list[str], of: dict[str, str]) -> dict[str, str]:
        return {
            p: raw.decode("utf-8", "replace").replace("\r\n", "\n")
            for p, raw in zip(some, git.read(repo, [of[p] for p in some]))
        }

    def ext(p: str) -> str:
        return os.path.splitext(p)[1].lower()

    progress(stage="Reading what changed")
    before: Counter = Counter()  # what the changed files had: one that moved from there is not new
    had: list[tuple[str, str, list[str]]] = []
    for p, text in texts(gone, was).items():
        for name, _, _, words in _functions(text, ext(p)):
            before[tuple(words)] += 1
            had.append((p, name, words))
    new: list[tuple] = []
    unread = [p for p in big if p not in {x for x, _, size in git.files(repo, start) if size > work.MOST}]
    mine = texts(fresh, now)
    for p, text in mine.items():
        if work.SAYS_MADE.search(text[:600]) or work.pressed(text) or STEPS.search(p):
            continue
        if ext(p) == ".py" and not shape.tree(text):
            unread.append(p)
        for name, a, b, words in _functions(text, ext(p)):
            if before[tuple(words)] > 0:
                before[tuple(words)] -= 1
            else:
                new.append((p, name, a, b, words, _calls(words)))
    left = []  # what the changed files had, and have no more. Each of these can be one of the new ones, edited or moved
    for x in had:
        if before[tuple(x[2])] > 0:
            before[tuple(x[2])] -= 1
            left.append(x)
    for near in (
        lambda x, y: x[:2] == y[:2],
        lambda x, y: x[1] == y[1],
        lambda x, y: True,
    ):  # the one at the same place first, then one of the same name
        for x in new[:]:
            if old := next(
                (
                    y
                    for y in left
                    if near(x, y) and work.family(ext(x[0])) == work.family(ext(y[0])) and _near(x[4], y[2])
                ),
                None,
            ):
                left.pop(left.index(old))
                new.pop(new.index(x))
    found = []
    if new:
        kinds = {work.family(ext(x[0])) for x in new}
        others = [p for p in now if work.family(ext(p)) in kinds]
        hits: list[list[dict]] = [[] for _ in new]
        fresh_ones, done = {(x[0], x[2]) for x in new}, 0
        jobs = [(p, now[p], git.held(now[p])) for p in others]
        for some in crew.share(partial(_beside, new), repo, jobs, sum(sizes[p] for p in others), cancelled):
            done += crew.PART
            progress(stage="Looking where else it is", done=min(done, len(others)), total=len(others))
            for i, p, a, b, name, same in some:
                hits[i].append(
                    {
                        "path": p,
                        "line": a,
                        "name": name,
                        "lines": b - a + 1,
                        "same": same,
                        "new": (p, a) in fresh_ones,
                    }
                )
        told: set[tuple[str, int]] = set()
        for x, also in zip(new, hits):
            if not also or (x[0], x[2]) in told:
                continue
            because = keep.why(kept, x[0], x[1])
            if because is None:  # two new ones of the same are said once. One with a reason does not stand for another
                told |= {(y["path"], y["line"]) for y in also if y["new"]}
            also.sort(key=lambda y: (y["new"], work.role(y["path"]) == "test", not y["same"], y["path"]))
            found.append(
                {
                    "path": x[0],
                    "line": x[2],
                    "name": x[1],
                    "lines": x[3] - x[2] + 1,
                    "also": also[:20],
                    "times": len(also) + 1,
                    "keep": because,
                }
            )
    found.sort(key=lambda x: (x["keep"] is not None, work.role(x["path"]) == "test", -x["lines"]))
    return {
        "repo": repo,
        "against": against,
        "base": start,
        "version": version,
        "changed": len(fresh),
        "looked": len(new),
        "unread": sorted(unread),
        "found": [x for x in found if x["keep"] is None],
        "kept": [x for x in found if x["keep"] is not None],
        "took": round(time.time() - began, 1),
    }


def _near(a: list[str], b: list[str], least: float = ALIKE) -> bool:
    """Is most of each in the other one?"""
    if a == b:
        return True
    small, big = sorted((len(a), len(b)))
    if small < ALIKE * big * 0.8:
        return False
    for x, y in ((a, set(b)), (b, set(a))):  # a word that the other one has not got is in no run that both have
        if sum(w in y for w in x) < least * len(x):
            return False
    pool = work.Pool(8)
    pool.add(a, find=False)
    pool.add(b, find=False)
    return pool.share(0, 1) >= least and pool.share(1, 0) >= least


def nth(n: int) -> str:
    return {2: "second", 3: "third", 4: "fourth", 5: "fifth"}.get(
        n, f"{n}th" if n % 100 in (11, 12, 13) or n % 10 not in (1, 2, 3) else f"{n}{('st', 'nd', 'rd')[n % 10 - 1]}"
    )


def _code(s: str) -> str:
    """Between two marks, so that a name in the repository cannot write anything of its own into the comment."""
    return "`" + "".join(c if c.isprintable() and c != "`" else "\ufffd" for c in s) + "`"


def text(got: dict) -> str:
    """For a comment on a pull request, in Markdown."""
    out = (
        [
            f"**This adds {len(got['found']):,} {'function' if len(got['found']) == 1 else 'functions'} that the repository has already.** Use the one that is there, or move it to a place that both can reach.\n"
        ]
        if got["found"]
        else ["Nothing new here is in the repository already.\n"]
    )
    for x in got["found"][:30]:
        out.append(
            f"- {_code(x['name'])} in {_code(x['path'] + ':' + str(x['line']))} ({x['lines']} lines) is the {nth(x['times'])} one. Also: "
            + ", ".join(f"{_code(y['name'])} in {_code(y['path'] + ':' + str(y['line']))}" for y in x["also"][:4])
            + (f" and {len(x['also']) - 4} more" if len(x["also"]) > 4 else "")
        )
    if got["unread"]:
        out.append(
            f"\nNot read, as it is too big or this Python does not understand it: {', '.join(_code(p) for p in got['unread'][:10])}"
        )
    if len(got["found"]) > 30:
        out.append(f"- … and {len(got['found']) - 30:,} more")
    if got["found"]:
        x = got["found"][0]
        out.append(
            f"\nIs one of them meant to be? Then say so in `{keep.FILE}`, at the top of the repository:\n\n```toml\n{keep.line(x['path'], x['name'], 'why it has to be there twice')}```"
        )
    return "\n".join(out) + "\n"
