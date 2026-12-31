"""Before and after: is the code of a repository really cleaner now, and what does somebody who reads it for the first time have to read?

The same counts for two versions of one repository, by the same rules. It reads what was committed and runs nothing. There is no mark out of ten, as that would
hide which of them moved. Fewer lines alone are no win: the tests of the project have to say that it still does what it did.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable

from . import added, debt, done, drop, git, unused, work
from .scan import Progress

ROWS = {  # what is counted, in words, and when more of it is no worse
    "files": "files of code",
    "lines": "lines of code",
    "tests": "of them in tests",
    "read": "to read all of it, in tokens",
    "open": "to read one function, in tokens: its whole file",
    "unused": "lines that nobody uses",
    "copied": "lines that are there more than once",
    "twice": "jobs that may be done twice, in other code",
    "silent": "errors that nobody hears of",
    "tangle": "functions that are hard to follow",
    "off": "tests that are switched off",
    "hush": "times a check was told to be quiet",
}
_SAYS_NOTHING = ("files", "tests")
# More code has more of these, so they are told for each 1,000 lines too.
RATES = ("unused", "copied", "twice", "silent", "tangle", "off", "hush")
_NOT_IN_TESTS = ("unused", "twice", "silent", "tangle")
_GREW = 1.1  # from here on it is another size of program, and the bare counts say only that
_PER_TOKEN = 4  # letters. Every model counts in its own way, so this is near, and the same for both


def _counts(v: drop.Version, seen: dict, progress: Progress, cancelled: Callable[[], bool]) -> dict:
    texts = {
        p: t
        for p, _, t in v.every(lambda p, e: e in work.CODE and not work.aside(p))
        if not work.SAYS_MADE.search(t[:600])
    }
    facts = {p: debt.facts(p, t, done._ext(p)) for p, t in texts.items()}
    uses = v.uses(progress, cancelled, seen)
    idle = uses.look()
    long = sorted(
        len(texts[f.path]) // _PER_TOKEN
        for f in uses.files
        if f.path in texts and f.role != "test"
        for p in f.pieces
        if p.kind in ("function", "method")
    )
    found = work.find([{"path": v.repo, "version": v.commit}], True, progress, cancelled, remember=False)
    return {
        "files": len(texts),
        "lines": sum(x["lines"] for x in facts.values()),
        "tests": sum(x["lines"] for p, x in facts.items() if work.role(p) == "test"),
        "read": sum(map(len, texts.values())) // _PER_TOKEN,
        "open": long[len(long) // 2] if long else 0,
        "unused": sum(x["all"] for x in idle),
        "copied": sum(max(0, s["do"]["before"] - s["do"]["after"]) for s in found["same"]) + found["again"],
        "twice": found["all"]["twice"],
    } | {k: sum(done._count(x, k) for x in facts.values()) for k in ("silent", "tangle", "off", "hush")}


def look(
    repo: str,
    before: str = "",
    after: str = "HEAD",
    progress: Progress = lambda **_: None,
    cancelled: Callable[[], bool] = lambda: False,
) -> dict:
    """{"before": {…}, "after": {…}}. Without before: where this version left the main line."""
    began = time.time()
    if not git.commit(repo, after):
        raise ValueError(f"There is no version {after} in {repo}.")
    if not before:
        if not (main := git.main_line(repo)):
            raise ValueError("There is no main line to compare with. Say which version: gmst compare --from VERSION")
        try:
            before = added.base(repo, main, after)
        except ValueError as e:
            raise ValueError(f"{e} Or say which version: gmst compare --from VERSION") from None
    ids = []
    for said in (before, after):
        ids.append(git.commit(repo, said))
        if not ids[-1]:
            raise ValueError(f"There is no version {said} in {repo}.")
    if ids[0] == ids[1]:
        raise ValueError(
            "These two are the same version. Say an older one with --from VERSION, such as a tag or the commit before the clean-up."
            + (
                " Only the last part of the history is here, so an older one may have to be fetched first."
                if git.shallow(repo)
                else ""
            )
        )
    seen: dict = {}
    was, now = (_counts(drop.Version(repo, x), seen, progress, cancelled) for x in ids)
    return {
        "repo": repo,
        "name": os.path.basename(repo.rstrip("/\\")),
        "from": ids[0],
        "to": ids[1],
        "before": was,
        "after": now,
        "rates": {"before": rates(was), "after": rates(now)},
        "reads": sorted(unused.READS),
        "took": round(time.time() - began, 1),
    }


def rates(counts: dict) -> dict:
    """The same counts for each 1,000 lines of code. What is never counted in a test is weighed against the code outside them, so that more tests do not
    make the rest look better."""
    per = {k: counts["lines"] - (counts["tests"] if k in _NOT_IN_TESTS else 0) for k in RATES}
    return {k: None if counts[k] is None else round(1000 * counts[k] / per[k], 1) if per[k] else 0.0 for k in RATES}


def grew(got: dict) -> bool:
    return got["after"]["lines"] > _GREW * got["before"]["lines"] > 0


def _change(was: float, now: float) -> str:
    if was == now:
        return "the same"
    if not was:
        return f"{now:,} more"
    part = 100 * (now - was) / was
    return f"{part:+.0f}%" if abs(part) >= 1 else f"{part:+.1f}%"


def rows(got: dict) -> list[tuple[str, str, str, str]]:
    """(what, before, after, how it changed)"""
    return [
        (says, f"{was:,}", f"{now:,}", _change(was, now))
        for k, says in ROWS.items()
        if (was := got["before"][k]) is not None and (now := got["after"][k]) is not None
    ]


def verdict(got: dict) -> str:
    """One line: what became better, and what became worse. Of code that grew: for each 1,000 lines, as more code is not worse code."""
    was, now, more = got["before"], got["after"], grew(got)
    if more:
        was, now = ({"open": x["open"]} | rates(x) for x in (was, now))
    moved = {
        k: now[k] - was[k] for k in ROWS if k not in _SAYS_NOTHING and was.get(k) is not None and now.get(k) is not None
    }
    size = (
        f"It grew by {_change(got['before']['lines'], got['after']['lines'])[1:]}, so this is for each 1,000 lines. "
        if more
        else ""
    )
    better, worse = ([ROWS[k] for k, d in moved.items() if d * way > 0] for way in (-1, 1))
    if not better and not worse:
        return f"{size}Nothing that is counted here changed."
    return size + " ".join(
        [f"Better in {len(better)} of {len(moved)}."]
        + ([f"Worse: {'; '.join(worse)}."] if worse else ["Worse in none."])
    )


def text(got: dict, md: bool = False) -> str:
    some = [("", got["from"][:9], got["to"][:9], ""), *rows(got)]
    if grew(got):
        was, now = rates(got["before"]), rates(got["after"])
        some += [
            (f"{ROWS[k]}, for each 1,000 lines", f"{was[k]:,}", f"{now[k]:,}", _change(was[k], now[k]))
            for k in RATES
            if was[k] is not None and now[k] is not None and (was[k] or now[k])
        ]
    if md:
        lines = [f"| {' | '.join(r)} |" for r in some]
        table = [lines[0], "|---|---:|---:|---:|", *lines[1:]]
    else:
        wide = [max(len(r[i]) for r in some) for i in range(4)]
        table = [f"  {r[0]:<{wide[0]}}  {r[1]:>{wide[1]}}  {r[2]:>{wide[2]}}  {r[3]:>{wide[3]}}".rstrip() for r in some]
    name = done.code(got["name"]) if md else got["name"]  # the name of a folder can hold what a page takes for a link
    more = [work.NOT_ASKED] if None in (got["before"]["twice"], got["after"]["twice"]) else []
    return "\n".join(
        [
            f"{name}, before and after",
            "",
            *table,
            "",
            verdict(got),
            *more,
            "It counts what was committed, and runs nothing: the tests of the project have to say that it still works.",
            "",
        ]
    )
