"""Before and after: is the code of a repository really cleaner now, and what does somebody who reads it for the first time have to read?

The same counts for two versions of one repository, by the same rules. It reads what was committed and runs nothing. There is no mark out of ten, as that would
hide which of them moved. Fewer lines alone are no win: the tests of the project have to say that it still does what it did.
"""

from __future__ import annotations

import json
import os
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path

from . import added, debt, done, drop, git, shape, unused, work
from .scan import Progress

ROWS = {  # what is counted, in words, and when more of it is no worse
    "files": "files of code",
    "lines": "lines of code",
    "tests": "of them in tests",
    "read": "to read all of it, in tokens",
    "open": "to read one function, in tokens: its whole file",
    "unused": "lines that nobody uses",
    "tested": "lines that only tests use",
    "copied": "lines that are there more than once",
    "twice": "jobs that may be done twice, in other code",
    "silent": "errors that nobody hears of",
    "tangle": "functions that are hard to follow",
    "off": "tests that are switched off",
    "hush": "times a check was told to be quiet",
}
_SAYS_NOTHING = ("files", "tests")
# More code has more of these. So where the code that they are counted in grew, they are weighed for each 1,000 lines of that code: which part of it, and
# in which languages. Code that is not read for a count is left out of its lines too, as it would make the rest look better than it is.
_COUNTED_IN = {
    "unused": ("product", unused.READS),
    "tested": ("product", unused.READS),
    "copied": ("all", work.CODE),
    "twice": ("product", work.CODE),
    "silent": ("product", shape.SILENT_IN),
    "tangle": ("product", shape.TANGLE_IN),
    "off": ("tests", debt.OFF_IN),
    "hush": ("all", work.CODE),
}
_GREW = 1.1  # from here on it is another size of program, and the bare count says little more than that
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
    size: dict = {"product": Counter(), "tests": Counter()}  # lines, for each language
    for p, x in facts.items():
        size["tests" if work.role(p) == "test" else "product"][done._ext(p)] += x["lines"]
    size["all"] = size["product"] + size["tests"]
    found = work.find([{"path": v.repo, "version": v.commit}], True, progress, cancelled, remember=False)
    return {
        "files": len(texts),
        "lines": size["all"].total(),
        "tests": size["tests"].total(),
        "read": sum(map(len, texts.values())) // _PER_TOKEN,
        "open": long[len(long) // 2] if long else 0,
        "unused": sum(x["all"] for x in idle if x["by"] == "nobody"),
        "tested": sum(x["all"] for x in idle if x["by"] == "tests"),
        "copied": sum(max(0, s["do"]["before"] - s["do"]["after"]) for s in found["same"]) + found["again"],
        "twice": found["all"]["twice"],
        "in": {k: sum(n for e, n in size[part].items() if e in reads) for k, (part, reads) in _COUNTED_IN.items()},
        "product": dict(size["product"].most_common()),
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
    """The same counts for each 1,000 lines of the code that they are counted in. None where there is no such code, or it was not counted."""
    return {
        k: 1000 * counts[k] / lines if counts[k] is not None and (lines := counts["in"][k]) else None
        for k in _COUNTED_IN
    }


def by_rate(got: dict) -> dict:
    """{what: (before, after)} for each 1,000 lines, only of what is counted in code that grew."""
    was, now = rates(got["before"]), rates(got["after"])
    return {
        k: (was[k], now[k])
        for k in _COUNTED_IN
        if was[k] is not None and now[k] is not None and got["after"]["in"][k] > _GREW * got["before"]["in"][k]
    }


def _change(was: float, now: float) -> str:
    if was == now:
        return "the same"
    if not was:
        return f"{now:,} more" if isinstance(now, int) else "new"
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
    """What became better, and what became worse. More code is not worse code, so what is counted in code that grew goes by each 1,000 lines of it."""
    was, now, rated = got["before"], got["after"], by_rate(got)
    more = now["lines"] > _GREW * was["lines"]
    moved = {
        k: rated[k][1] - rated[k][0] if k in rated else now[k] - was[k]
        for k in ROWS
        if k not in _SAYS_NOTHING
        and not (more and k in ("lines", "read"))
        and was[k] is not None
        and now[k] is not None
    }
    heard = "; ".join(ROWS[k] for k, pair in rated.items() if any(pair))
    note = f" There is more code, so this goes by each 1,000 lines: {heard}." if heard else ""
    better, worse = ([ROWS[k] for k, d in moved.items() if d * way > 0] for way in (-1, 1))
    if not better and not worse:
        return f"Nothing that is counted here changed.{note}"
    return (
        " ".join(
            [f"Better in {len(better)} of {len(moved)}."]
            + ([f"Worse: {'; '.join(worse)}."] if worse else ["Worse in none."])
        )
        + note
    )


def text(got: dict, md: bool = False) -> str:
    some = [("", got["from"][:9], got["to"][:9], ""), *rows(got)]
    some += [
        (f"{ROWS[k]}, for each 1,000 lines", f"{was:,.2f}", f"{now:,.2f}", _change(was, now))
        for k, (was, now) in by_rate(got).items()
        if was or now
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


BESIDE = ("copied", "unused", "tested", "silent", "tangle", "hush", "open")  # less is better in each of them
_SMALL = 2_000  # lines that a count was made in. Below this one more or less moves it past half of the others
_MUCH = 0.01  # of the code outside of tests. What is not read is named from here on


def _others() -> dict:
    with open(Path(__file__).parent / "public.json", encoding="utf8") as f:
        return json.load(f)


def _unread(counts: dict) -> list[dict]:
    """[{"in": languages, "part": of the code outside of tests, "what": the counts that say nothing about them}]"""
    out: dict = {}
    for ext, n in counts["product"].items():
        what = [k for k in BESIDE if ext not in (unused.READS if k == "open" else _COUNTED_IN[k][1])]
        if what:
            some = out.setdefault(tuple(what), {"in": [], "part": 0, "what": what})
            some["in"].append(ext)
            some["part"] += n / sum(counts["product"].values())
    return [x for x in out.values() if x["part"] >= _MUCH]


def beside(
    repo: str,
    version: str = "HEAD",
    progress: Progress = lambda **_: None,
    cancelled: Callable[[], bool] = lambda: False,
) -> dict:
    """How one version stands beside public projects, one measure at a time: {"rows": [{what, mine, better, same, of, middle}], …}. There is no mark for
    all of it together, as that would hide which one is weak."""
    if not (commit := git.commit(repo, version)):
        raise ValueError(f"There is no version {version} in {repo}.")
    counts = _counts(drop.Version(repo, commit), {}, progress, cancelled)
    if not counts["lines"]:
        raise ValueError(f"There is no code in {repo} that gmst can read.")
    mine, public = rates(counts) | {"open": counts["open"] or None}, _others()
    rows = []
    for k in BESIDE:
        if mine[k] is None:  # there is no code that it could be counted in
            continue
        others = sorted(public["rates"][k])
        me = round(mine[k], 3)  # as they are kept
        rows.append(
            {
                "what": k,
                "mine": me,
                "better": sum(x > me for x in others),
                "same": sum(x == me for x in others),
                "of": len(others),
                "middle": others[len(others) // 2],
                "small": counts["in"]["unused" if k == "open" else k] < _SMALL,
            }
        )
    return {
        "repo": repo,
        "name": os.path.basename(repo.rstrip("/\\")),
        "commit": commit,
        "counts": counts,
        "rows": rows,
        "counted": public["at"],
        "unread": _unread(counts),
    }


def beside_text(got: dict, md: bool = False) -> str:
    def said(k: str, x: float) -> str:
        return f"{x:,.0f}" if k == "open" else f"{x:,.2f}"

    some = [("", "better than", "here", "the middle one")] + [
        (
            ROWS[x["what"]] + ("" if x["what"] == "open" else ", for each 1,000 lines"),
            f"{x['better']} of {x['of']}" + (f", level with {x['same']}" if x["same"] else ""),
            said(x["what"], x["mine"]),
            said(x["what"], x["middle"]),
        )
        for x in got["rows"]
    ]
    weak = [ROWS[x["what"]] for x in got["rows"] if x["better"] + x["same"] < x["of"] / 4]
    if md:
        lines = [f"| {' | '.join(r)} |" for r in some]
        table = [lines[0], "|---|---:|---:|---:|", *lines[1:]]
    else:
        wide = [max(len(r[i]) for r in some) for i in range(4)]
        table = [f"  {r[0]:<{wide[0]}}  {r[1]:>{wide[1]}}  {r[2]:>{wide[2]}}  {r[3]:>{wide[3]}}".rstrip() for r in some]
    name = done.code(got["name"]) if md else got["name"]
    small = [ROWS[x["what"]] for x in got["rows"] if x["small"]]
    notes = [
        f"Not in it: {', '.join(x['in'])}, {max(1, round(100 * x['part']))}% of the code outside of tests. gmst does not read that for: {'; '.join(ROWS[k] for k in x['what'])}."
        for x in got["unread"]
    ]
    if small:
        where = (
            "It is small"
            if len(small) == len(some) - 1
            else f"There is little code to count these in: {'; '.join(small)}"
        )
        notes.append(f"{where}, so one more or less moves it a long way.")
    return "\n".join(
        [
            f"{name}, beside {got['rows'][0]['of']} public projects",
            "",
            *table,
            "",
            f"Begin with: {'; '.join(weak)}." if weak else "It is in the last quarter in none of them.",
            *notes,
            f"The others were counted in the same way, on {got['counted']}. They are apps and tools, mostly in TypeScript, Python and Dart, and not the best code there is.",
            "To be better than others is no aim in itself: it shows where to look first.",
            "",
        ]
    )
