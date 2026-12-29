"""What to do first about code debt: a plan of a few steps for each repository, made from the long lists of debt.py and reports.py.

The steps come in an order that makes sense to do them in. First what can hide a mistake. Then what can go, as nobody has to improve
what is not there any more. Then what makes the work slow. Each step says what, why, where to begin and how to do it. It decides nothing.
"""

from __future__ import annotations

import html
import re
import time

from . import debt, work

YEAR = 365 * 86_400
STAGES = ("What can hide a mistake", "What may be able to go", "What makes the work slow")
_WEIGHTY = re.compile(
    r"pay(?!load)|bill|charge|refund|invoice|payout|checkout|subscri|auth|login|passw|token|secur|permission|delet|migrat|privacy|consent",
    re.I,
)
_HOW = {
    "empty": "nothing is done about it",
    "log": "only a log hears of it",
    "default": "it goes on as if all went well",
}


def many(x: int, one: str, more: str = "") -> str:
    return f"{x:,} {one if x == 1 else more or one + 's'}"


def long(x: dict) -> str:
    """How long an unused thing is itself, and what would go with it."""
    return many(x["lines"], "line") + (
        f", and {x['all'] - x['lines']:,} more that can go with it"
        + (
            f" ({', '.join(w[2] or w[0] for w in x['with'][:4])}{' …' if len(x['with']) > 4 else ''})"
            if x.get("with")
            else ""
        )
        if x["all"] > x["lines"]
        else ""
    )


def make(d: dict, given: dict) -> list[dict]:
    """For each repository: {"repo", "steps"}. d: what debt.py found. given: what reports.shown() says."""
    return [
        {
            "repo": i,
            "steps": _steps(
                {k: [x for x in d.get(k, []) if x["repo"] == i] for k in debt.KINDS},
                [x for x in given["here"] if x["repo"] == i],
                d["at"],
            ),
        }
        for i in range(len(d["repos"]))
    ]


def _steps(of: dict[str, list[dict]], given: list[dict], now: float) -> list[dict]:
    out: list[dict] = []

    def step(stage: int, kind: str, title: str, why: str, how: str, where: list, more: int = 0) -> None:
        out.append(
            {"stage": stage, "kind": kind, "title": title, "why": why, "how": how, "where": where, "more": max(0, more)}
        )

    _hides(of, given, step)
    _goes(of, step)
    _slows(of, now, step)
    return out


def _hides(of: dict[str, list[dict]], given: list[dict], step) -> None:
    if only := [[f["path"], line, name] for f in of["off"] for line, what, name in f["at"] if what == "only"]:
        step(
            0,
            "off",
            f"Take the “only” out of {many(len({x[0] for x in only}), 'test file')}",
            "While it is there, the other tests of that file never run, and nothing says so.",
            "Remove the “.only”, then run that file: some of its other tests may fail by now.",
            only[:5],
            len(only) - 5,
        )
    for r in given:
        if errors := r["count"].get("error", 0):
            top = [x for x in r["rules"] if x["level"] == "error"]
            step(
                0,
                "reports",
                f"Look at the {many(errors, 'error')} that {r['tool']} found",
                f"The most common one: {top[0]['says'] or top[0]['rule']}"
                + (" The report is older than the newest change, so make a new one first." if r["old"] else ""),
                "One rule at a time: a whole rule is often fixed the same way everywhere.",
                [[*x["where"][0], f"{x['rule']}, {many(x['n'], 'time')}"] for x in top[:5]],
                len(top) - 5,
            )
        elif (
            r["tool"] == "Stryker"
            and r.get("score") is not None
            and r["score"] < 80
            and (top := [x for x in r["rules"] if x["level"] == "warning"])
        ):
            step(
                0,
                "reports",
                f"Make tests notice more: they miss {100 - r['score']}% of the changes that Stryker tried",
                "Many of those lines are run by a test, and still nobody checks what they do.",
                "Begin with the files that have the most of them, and add the check that is missing.",
                [[*x["where"][0], f"{x['rule']}, {many(x['n'], 'time')}"] for x in top[:5]],
                len(top) - 5,
            )
    if quiet := sorted(
        (f for f in of["silent"] if not f["script"]),
        key=lambda f: -debt.weight(f) * (2 if _WEIGHTY.search(f["path"]) else 1),
    ):
        bare = sum(x[1] != "log" for f in quiet for x in f["at"])
        step(
            0,
            "silent",
            f"Let errors be heard in {many(min(5, len(quiet)), 'file')}" + (" first" if len(quiet) > 5 else ""),
            f"In {many(len(quiet), 'file')} something can go wrong and nobody hears of it, {many(bare, 'time')} without even a line in a log. "
            "The first ones have the most of it, are worked on the most, or have a name that speaks of money, accounts or removing.",
            "Report the error, or pass it on. When it is right to leave it, say why in a comment: then it is off this list.",
            [[f["path"], f["at"][0][0], f"{many(len(f['at']), 'place')}: {_HOW[f['at'][0][1]]}"] for f in quiet[:5]],
            len(quiet) - 5,
        )


def _goes(of: dict[str, list[dict]], step) -> None:
    if files := [x for x in of["unused"] if x["kind"] == "file"]:
        them = "it" if len(files) == 1 else "them"
        step(
            1,
            "unused",
            f"Remove {many(len(files), 'file')} that nobody uses",
            f"{many(sum(x['all'] for x in files), 'line')}, with what can go with {them}. No other code uses anything in {them}, and nothing starts {them}.",
            "Remove one, and the line that names it if there is one. Then build and run the tests. Git keeps it, should you want it back.",
            [[x["path"], 0, long(x)] for x in files[:5]],
            len(files) - 5,
        )
    if parts := sorted((x for x in of["unused"] if x["kind"] != "file"), key=lambda x: -x["all"]):
        step(
            1,
            "unused",
            f"Remove {many(len(parts), 'function, class or type', 'functions, classes and types')} that nobody uses",
            f"{many(sum(x['all'] for x in parts), 'line')}, with what can go with {'it. It is in a file that is' if len(parts) == 1 else 'them. They are in files that are'} in use.",
            "Begin with the longest ones. What only they used is listed with them, and can go in the same change.",
            [[x["path"], x["line"], f"{x['name']}, {long(x)}"] for x in parts[:5]],
            len(parts) - 5,
        )
    if kept := sorted(of["tested"], key=lambda x: -x["all"]):
        step(
            1,
            "tested",
            f"Decide about {many(len(kept), 'thing')} that only tests use",
            f"{many(sum(x['all'] for x in kept), 'line')}, with what can go with {'it' if len(kept) == 1 else 'them'}, and then the tests. The product does not run this code.",
            "Was it meant to be used? Then something is missing. If not, it can go together with its tests. Functions that are marked or named as made for tests are left out.",
            [[x["path"], x["line"], f"{x['name'] or 'the whole file'}, {long(x)}"] for x in kept[:5]],
            len(kept) - 5,
        )
    if maybe := sorted(of["offered"], key=lambda x: -x["all"]):
        step(
            1,
            "offered",
            f"Decide about {many(len(maybe), 'thing')} that only somebody outside could use",
            f"{many(sum(x['all'] for x in maybe), 'line')}, with what can go with {'it' if len(maybe) == 1 else 'them'}. Nothing in your repositories uses {'it' if len(maybe) == 1 else 'them'}, and the package does not name {'it' if len(maybe) == 1 else 'them'} as what it offers.",
            "Is the package not published, or does no document speak of it? Then it can go. If not, say in the change log what is gone.",
            [[x["path"], x["line"], f"{x['name'] or 'the whole file'}, {long(x)}"] for x in maybe[:5]],
            len(maybe) - 5,
        )
    if carried := of.get("carried"):
        big = sum(x["size"] for x in carried)
        step(
            1,
            "carried",
            f"Take {many(len(carried), 'thing')} out of the app that nothing in it uses",
            "Pictures and other files that no code names, styles that nothing wears, and packages that nothing brings in."
            + (f" The files alone are {_size(big)}." if big >= 100_000 else ""),
            "Take it out, then build the app for each phone and look at it. A package can be there for the system alone: look what it is for first.",
            [[x["path"], x["line"], carries(x)] for x in carried[:5]],
            len(carried) - 5,
        )
    if done := of["done"]:
        step(
            1,
            "done",
            f"Go through {many(len(done), 'script')} that may have done {'its' if len(done) == 1 else 'their'} one job",
            "Nothing in your repositories starts them. The oldest come first.",
            "Ask who ran it last. Nobody can see here whether somebody starts it by hand.",
            [[x["path"], 0, x["why"]] for x in done[:5]],
            len(done) - 5,
        )
    if off := [[f["path"], line, name] for f in of["off"] for line, what, name in f["at"] if what == "off"]:
        step(
            1,
            "off",
            f"Switch on or remove {many(len(off), 'test')}",
            "A test that never runs looks like safety, and is none.",
            "Switch it on. If it fails, repair it or remove it.",
            off[:5],
            len(off) - 5,
        )


def _slows(of: dict[str, list[dict]], now: float, step) -> None:
    if hard := [f for f in of["tangle"] if not f["script"]]:
        step(
            2,
            "tangle",
            f"Take apart {many(min(5, len(hard)), 'function')} that {'is' if len(hard) == 1 else 'are'} hard to follow",
            "They take the most turns, in files where people work the most.",
            "Give each part a name and a function of its own, and leave early instead of going deeper. Make sure a test covers it first.",
            [
                [
                    f["path"],
                    f["at"][0][0],
                    f"{f['at'][0][1] or 'without a name'}, {many(f['at'][0][2], 'line')}, {f['at'][0][3]} points",
                ]
                for f in hard[:5]
            ],
            len(hard) - 5,
        )
    if busy := sorted(of["busy"], key=lambda x: work.role(x["path"]) != "product"):
        step(
            2,
            "busy",
            f"Split {many(min(3, len(busy)), 'big file')} that {'changes' if len(busy) == 1 else 'change'} all the time",
            "Long, and changed the most in the last year. Two people who work there get in each other's way.",
            "Split it by what its parts are for, one part at a time.",
            [
                [x["path"], 0, f"{many(x['lines'], 'line')}, changed {many(x['year'], 'time')} in a year"]
                for x in busy[:3]
            ],
            len(busy) - 3,
        )
    if free := sorted(of["loose"], key=lambda f: -len(f["at"]) * (2 + f["year"]) ** 0.5):
        step(
            2,
            "loose",
            f"Give things a type in {many(min(5, len(free)), 'file')}" + (" first" if len(free) > 5 else ""),
            f"{many(sum(len(f['at']) for f in free), 'place')} in all {'switches' if sum(len(f['at']) for f in free) == 1 else 'switch'} the type off. There, no check notices a wrong name or a missing value.",
            "Say what it really is. For what comes from outside, check it once where it comes in.",
            [[f["path"], f["at"][0], many(len(f["at"]), "place")] for f in free[:5]],
            len(free) - 5,
        )
    if old := [
        [f["path"], line, f"{word} {says}".strip()]
        for f in of["later"]
        for line, word, says in f["at"]
        if now - f["last"] > YEAR or word != "TODO"
    ]:
        step(
            2,
            "later",
            f"Do or drop {many(len(old), 'old note')}",
            "FIXME and HACK, and notes in files that nobody touched for a year.",
            "If nobody would open an issue for it today, remove the note.",
            old[:5],
            len(old) - 5,
        )


# ---- to keep, or to give to somebody ----


def _place(x: list) -> str:
    return f"{x[0]}:{x[1]}" if x[1] else x[0]


def _by(at: float) -> str:
    return f"Made by GetMyShitTogether on {time.strftime('%Y-%m-%d', time.localtime(at))}. It read the code and ran nothing, so check each one before you change it."


def _plain(s: str) -> str:
    """A name in the repository cannot begin a line of its own, or end the marks around it."""
    return "".join(c if c.isprintable() and c != "`" else "\ufffd" for c in s)


def _tame(s: str) -> str:
    """Words with the name of a rule or a tool in them, out of a report that somebody made: no link, picture or tag."""
    return re.sub(r"([\\<>\[\]@*_|])", r"\\\1", "".join(c if c.isprintable() else " " for c in s))


def text(d: dict, plans: list[dict]) -> str:
    """The plan as a to-do list in Markdown."""
    out = ["# Code debt: what to do first", "", _by(d["at"])]
    for p in plans:
        out += ["", f"## {d['repos'][p['repo']]['name']}"]
        for i, stage in enumerate(STAGES):
            if some := [s for s in p["steps"] if s["stage"] == i]:
                out += ["", f"### {stage}", ""]
                for s in some:
                    out += [
                        f"- [ ] **{_tame(s['title'])}.** {_tame(s['why'])} {s['how']}",
                        *(f"  - `{_plain(_place(x))}`{f': `{_plain(x[2])}`' if x[2] else ''}" for x in s["where"]),
                        *([f"  - and {s['more']:,} more"] if s["more"] else []),
                    ]
        if not p["steps"]:
            out += ["", "Nothing to do here."]
    return "\n".join(out) + "\n"


LISTS = {
    "silent": "Errors that nobody hears of",
    "unused": "Code that nobody uses",
    "tested": "Code that only tests use",
    "offered": "Code that only others could use",
    "carried": "What the app carries and nothing uses",
    "tangle": "Functions that are hard to follow",
    "busy": "Big files that change all the time",
    "loose": "Types that are switched off",
    "done": "Scripts that may have done their one job",
    "off": "Tests that are switched off",
    "later": "Notes for later",
    "hush": "Checks that were told to be quiet",
}


def carries(x: dict) -> str:
    """One thing that an app carries for nothing."""
    if x["what"] == "style":
        return f"{x['name']}, a style of {many(x['lines'], 'line')}"
    return f"{x['name']}, a package" if x["what"] == "package" else f"{x['what']}, {_size(x['size'])}"


def _size(n: int) -> str:
    return f"{n / 1e6:.1f} MB" if n >= 1e6 else f"{max(1, round(n / 1000))} KB"


def rows(kind: str, x: dict) -> list[tuple[int, str]]:
    """What there is to say about one entry of a list: (line, text)."""
    if kind in debt.IDLE:
        return [
            (
                x["line"],
                f"{'the whole file' if x['kind'] == 'file' else x['name']}, {long(x)}"
                + "".join(f". Not a use: {but}" for but in x.get("but", ())),
            )
        ]
    if kind == "carried":
        return [(x["line"], carries(x))]
    if kind == "silent":
        return [(line, _HOW[what]) for line, what in x["at"]]
    if kind == "tangle":
        return [
            (line, f"{name or 'without a name'}, {many(lines, 'line')}, {points} points")
            for line, name, lines, points in x["at"]
        ]
    if kind == "loose":
        return [
            (
                0,
                f"{many(len(x['at']), 'place')}, line {', '.join(map(str, x['at'][:8]))}{' …' if len(x['at']) > 8 else ''}",
            )
        ]
    if kind == "busy":
        return [(0, f"changed {many(x['year'], 'time')} in the last year, {many(x['lines'], 'line')}")]
    if kind == "done":
        return [(0, f"{x['why']}, changed {time.strftime('%Y-%m-%d', time.localtime(x['last']))}")]
    if kind == "hush":
        return [(0, many(x["n"], "time") + (", and one is for the whole file" if x["whole"] else ""))]
    return [
        (line, f"{'only this one runs: ' if word == 'only' else '' if word == 'off' else word + ' '}{says}".strip())
        for line, word, says in x["at"]
    ]


def said(r: dict) -> str:
    """One line about a report."""
    c = r["count"]
    found = ", ".join(many(c[k], k) for k in ("error", "warning", "note") if c.get(k)) or "nothing found"
    fine = f", {r['allowed']:,} allowed in the code" if r.get("allowed") else ""
    score = f", tests notice {r['score']}% of changes" if r.get("score") is not None else ""
    part = ", but it could not look at everything" if r.get("partial") else ""
    return f"{found}{fine}{score}{part}, {time.strftime('%Y-%m-%d', time.localtime(r['at']))}{', older than the newest change' if r['old'] else ''}"


_STYLE = """:root{--ink:#10201a;--soft:#3c4b44;--line:#cbd6ce;--sheet:#fbfcfa;--well:#e6ede8;--act:#0d4a38}
@media(prefers-color-scheme:dark){:root{--ink:#edf4ef;--soft:#bac8c0;--line:#33453c;--sheet:#121d18;--well:#1b2823;--act:#7fd0ab}}
*{box-sizing:border-box}body{margin:0;background:var(--sheet);color:var(--ink);font:17px/1.5 "Segoe UI",system-ui,sans-serif}main{max-width:860px;margin:auto;padding:28px 18px 80px}
h1{font-size:32px;line-height:1.15;margin:0 0 8px}h2{font-size:25px;margin:44px 0 4px}h3{font-size:18px;margin:26px 0 8px;color:var(--act)}p{margin:4px 0}.soft,small{color:var(--soft)}
ol{padding:0;list-style:none;margin:0}ol>li{border-top:1px solid var(--line);padding:12px 0}ul{margin:8px 0 0;padding:0;list-style:none}ul li{padding:3px 0;overflow-wrap:anywhere}
code{background:var(--well);border-radius:3px;padding:1px 5px;font-size:14px;overflow-wrap:anywhere}details{border-top:1px solid var(--line);padding:9px 0}
summary{cursor:pointer;font-weight:600;overflow-wrap:anywhere}summary span{font-weight:400;color:var(--soft)}nav a{color:var(--act);margin-right:16px}"""


def page(d: dict, plans: list[dict], given: dict) -> str:
    """All of it as one web page, that needs nothing else and loads nothing."""
    e = html.escape
    out = [
        "<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>Code debt</title>",
        f"<style>{_STYLE}</style><main><h1>What to do first about code debt</h1><p class=soft>{_by(d['at'])}</p>",
    ]
    if len(plans) > 1:
        out.append(
            "<nav>"
            + "".join(f"<a href='#r{p['repo']}'>{e(d['repos'][p['repo']]['name'])}</a>" for p in plans)
            + "</nav>"
        )

    def item(x) -> str:
        return f"<li><code>{e(_place(x))}</code> <small>{e(str(x[2]))}</small></li>"

    for p in plans:
        i = p["repo"]
        out.append(f"<h2 id=r{i}>{e(d['repos'][i]['name'])}</h2>")
        for at, stage in enumerate(STAGES):
            if some := [s for s in p["steps"] if s["stage"] == at]:
                out.append(f"<h3>{stage}</h3><ol>")
                for s in some:
                    out.append(
                        f"<li><b>{e(s['title'])}</b><p>{e(s['why'])}</p><p class=soft>{e(s['how'])}</p><ul>{''.join(map(item, s['where']))}</ul>"
                        + (f"<small>and {s['more']:,} more</small>" if s["more"] else "")
                        + "</li>"
                    )
                out.append("</ol>")
        if not p["steps"]:
            out.append("<p>Nothing to do here.</p>")
        checks, absent = ([x for x in given[k] if x["repo"] == i] for k in ("here", "missing"))
        if checks or absent:
            out.append("<h3>Your other checks</h3>")
        for r in checks:
            some = "".join(
                f"<li><b>{e(x['rule'])}</b> <small>{x['level']}, {many(x['n'], 'time')}: {e(x['says'])}</small></li>"
                for x in r["rules"][:40]
            )
            out.append(f"<details><summary>{e(r['tool'])} <span>{e(said(r))}</span></summary><ul>{some}</ul></details>")
        for c in absent:
            out.append(
                f"<p><b>{e(c['tool'])}</b> <small>is set up{' in ' + e(c['folder']) if c['folder'] else ''}. No report of it was added, so nothing is known of what it finds.</small></p>"
            )
        out.append("<h3>The whole lists</h3>")
        for kind, title in LISTS.items():
            if lines := [
                (x["path"], line, says) for x in d.get(kind, []) if x["repo"] == i for line, says in rows(kind, x)
            ]:
                out.append(
                    f"<details><summary>{title} <span>{len(lines):,}</span></summary><ul>{''.join(map(item, lines[:500]))}</ul>"
                    + (f"<small>and {len(lines) - 500:,} more, in the app</small>" if len(lines) > 500 else "")
                    + "</details>"
                )
    return "\n".join(out) + "</main></html>\n"
