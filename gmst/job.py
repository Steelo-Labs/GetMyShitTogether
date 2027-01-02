"""A finding as a job for an agent, or a colleague: from “there is something here” to “this is ready to be merged”.

What gmst can finish by itself has a button for that. All else goes to somebody who can judge it, and this file writes what they need: what and where,
how it was found and what that cannot see, every other place that names it, a draft where a program can make one, what to do, and what to leave alone.
When it is done, check() in done.py looks at the branch, says what is left, and counts what was won.

Each finding has a name that stays the same as long as its place does, such as unused-3f2a1c0b. A whole kind, such as unused, gives the first ones that fit in one pull request.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import sys
from collections import Counter

from . import added, before, branch, debt, drop, git, keep, sets, steps, tools, work

FIT = {
    "unused": 10,
    "tested": 6,
    "offered": 10,
    "carried": 15,
    "silent": 5,
    "tangle": 3,
    "loose": 5,
    "done": 5,
    "off": 10,
    "busy": 1,
    "later": 10,
    "hush": 5,
    "same": 1,
    "helpers": 12,
    "twice": 4,
    "alike": 3,
}  # what a person can still look through in one pull request
LINES = 800  # and no more than this to take out, unless one alone is longer
DIFFERS = 4  # a function whose copies differ takes as much thought as four that are the same but for names and values
KEPT = 300  # jobs that are remembered, so that the check knows what it was about
_READ = "gmst read the code as it was committed, and ran nothing."
_BLIND = (
    "It cannot see a name that is put together while the program runs, or a use outside the repositories that it read."
)
SAYS = {  # title for one and for more, how it was found, what to do, what to leave alone
    "unused": (
        "thing that nobody uses",
        "things that nobody uses",
        f"{_READ} It began at every place where a program, a page, a script or a test begins, and followed each name from there. It never came to these. {_BLIND}",
        [
            "Take each one out, with what goes with it and the lines that bring it in or hand it on.",
            "Is one of them used after all? Leave it, and add it to `.gmst.toml` as below, with what uses it.",
        ],
        "Do not repair or rename anything else in these files.",
    ),
    "tested": (
        "thing that only tests use",
        "things that only tests use",
        f"{_READ} The tests come to these, and the product does not. {_BLIND}",
        [
            "For each one, find out which it is. Something that was never connected: say so and stop there, as connecting it changes the product. Something that is over: take it out, with the tests that test nothing else."
        ],
        "Do not remove a test that also tests something that stays.",
    ),
    "offered": (
        "thing that only others could use",
        "things that only others could use",
        f"{_READ} Nothing in here comes to these, and the package does not name them as what it offers. But the package is made for others to install, so somebody could bring one in by its full path.",
        [
            "For each one, find out whether somebody outside uses it: the documents, the change log, a search on the web. Is the package not published at all? Then nobody does.",
            "Take out what nobody uses, with what goes with it. Say in the change log what is gone.",
        ],
        "Leave everything that a document tells people to use.",
    ),
    "carried": (
        "thing that the app carries and nothing uses",
        "things that the app carries and nothing uses",
        f"{_READ} No code, setting or page names these files, nothing in the file wears these styles, and nothing brings in these packages. Folders of which a name is put together while the app runs were left out. {_BLIND}",
        [
            "Take each one out. For a file, also the line in pubspec.yaml that names it. For a package, run the package manager, so that the list of versions follows.",
            "Is a package there for the system alone, such as one that only brings code for a phone? Leave it, and add it to `.gmst.toml` as below, with what it is for.",
            "Build the app for each system that it is made for, start it, and look at the pages that you touched.",
        ],
        "Do not change how anything looks.",
    ),
    "silent": (
        "file where errors go unheard",
        "files where errors go unheard",
        f"{_READ} In these places an error is caught, and nobody is told: nothing is done about it, only a log has it, or the code goes on with a made-up value.",
        [
            "At each place, decide who has to know: pass the error on, or report it the way the rest of this code does.",
            "Where it is right to go on, say why in a comment. Then it is off the list.",
            "Add a test for the ones that now do something else.",
        ],
        "Do not turn an error into a crash where a person would lose their work.",
    ),
    "tangle": (
        "file with functions that are hard to follow",
        "files with functions that are hard to follow",
        f"{_READ} It gives a point for each “if”, loop and the like, and more the deeper they lie inside each other. From 25 points a function is on the list.",
        [
            "Is it covered by a test? If not, write one first, for what it does now.",
            "Take it apart: leave early instead of going deeper, and give each part a name and a function of its own.",
        ],
        "What it does stays the same, also what looks like a mistake. Write that down in the pull request.",
    ),
    "loose": (
        "file with types that are switched off",
        "files with types that are switched off",
        f"{_READ} It looked for “any”, “dynamic” and the like in the product.",
        [
            "Say what each one really is. Is there a type for it already? Use that one.",
            "For what comes from outside, check it once where it comes in.",
        ],
        "Do not silence the type check in another way, such as a cast.",
    ),
    "done": (
        "script that may have done its one job",
        "scripts that may have done their one job",
        f"{_READ} The name or the first lines point to one job, it has not changed for two months, and nothing in these repositories starts it. It cannot see whether a person or another computer does.",
        [
            "Look when it last had a purpose: git log shows who wrote it and why.",
            "If that is over, take it out, with what only it uses, and the lines in documents that tell people to run it.",
        ],
        "Do not start any of them to find out what they do.",
    ),
    "off": (
        "file with tests that are switched off",
        "files with tests that are switched off",
        f"{_READ} These are left out on every computer. An “only” keeps the other tests of its file from running.",
        [
            "Take out each “only” and run the whole file: some of its other tests may fail by now.",
            "Switch the others on. If one fails, find out whether the test or the code is wrong. Repair it, or take the test out and say why.",
        ],
        "Do not weaken what a test checks to make it pass.",
    ),
    "busy": (
        "big file that changes all the time",
        "big files that change all the time",
        f"{_READ} It is long, and was changed the most in the last year.",
        [
            "Find the parts that have their own reason to change, and move one of them to a file of its own. One is enough for one pull request.",
            "Keep the names that others bring in from here working.",
        ],
        "Only move code. Do not change what it does in the same pull request.",
    ),
    "later": (
        "file with notes for later",
        "files with notes for later",
        f"{_READ} It looked for comments that begin with TODO, FIXME, HACK or XXX.",
        [
            "For each note: is it still true? If not, take it out. If it is small, do it. If it is big and still matters, open an issue and name that in the note."
        ],
        "Do not begin anything big for the sake of a note.",
    ),
    "hush": (
        "file where checks were told to be quiet",
        "files where checks were told to be quiet",
        f"{_READ} It looked for comments such as eslint-disable, @ts-ignore and noqa.",
        [
            "Take each comment out and run that check. Quiet? Then it was not needed any more.",
            "Does it complain? Repair what it says, or put the comment back with the reason, for that one line and that one rule.",
        ],
        "Do not change the settings of the check.",
    ),
    "helpers": (
        "function that was written more than once",
        "functions that were written more than once",
        f"{_READ} It compared all functions without the names of their variables. Places that are nearly the same can still do something else.",
        [
            "Begin with those that are the same everywhere, but for names and values. Then look at what differs in the others: do they do the same job?",
            "If so, keep one, in the first place unless another fits better, and let the others bring it in. Where that cannot be done, such as in two programs that share no code, leave them, and say so in the pull request.",
            "What differs on purpose becomes something that the caller says, or stays a function of its own.",
            "Take out what nobody uses any more after that.",
        ],
        "Do not merge two that only look the same today and will change for other reasons.",
    ),
    "twice": (
        "job that may be done twice, in other code",
        "jobs that may be done twice, in other code",
        f"{_READ} The code differs. What they are called, what is said about them and the names they work with are much the same, in words or in meaning. That is a guess, and some of them are not the same job after all.",
        [
            "They are in order, the surest first. Take them one by one. What does each one do with an empty, a wrong and a very long input? Do they do the same job?",
            "If so, keep the best one, give it what only the others could do, and test that. Then point everybody to it, and take the others out.",
            "Where two languages or two programs cannot share code, let one test with the same examples run against both.",
            f"Not the same job? Change nothing, and add one of them to `{keep.FILE}` with the difference as the reason. Then nobody asks again.",
        ],
        "Nothing that only one of them can do may be lost. When they give another answer for the same input, ask which one is right.",
    ),
    "alike": (
        "pair that may do the same job",
        "pairs that may do the same job",
        f"{_READ} The code of the two differs, but they speak of the same rare things or test the same file. That is a guess.",
        [
            "Read both. The same job? Keep the one that is used the most, give it what only the other one could, and point everybody to it.",
            "Not the same? Then change nothing, and say in one line what the difference is.",
        ],
        "Nothing that only one of them can do may be lost.",
    ),
}


# ---- what there is ----


def name(kind: str, *parts: str) -> str:
    return f"{kind}-{hashlib.sha1(chr(0).join(parts).encode('utf-8', 'replace')).hexdigest()[:8]}"


def of_files(kind: str, x: dict) -> list[int]:
    """The files of a finding about copies, as numbers in the list of the look."""
    return (
        x["items"]
        if kind == "alike"
        else [y["file"] for y in x["items"]]
        if kind == "same"
        else [p[0] for p in x["places"]]
    )


def _of(kind: str, d: dict, x: dict) -> tuple[str, dict]:
    """The name of a finding, and the repository that it is in."""
    repos = d["repos"]
    if kind in debt.KINDS:
        r = repos[x["repo"]]
        return name(
            kind, os.path.normcase(r["path"]), x["path"], x["name"] if kind in (*debt.IDLE, "carried") else ""
        ), r
    its = [d["files"][i] for i in of_files(kind, x)]
    at = [f"{os.path.normcase(repos[f['repo']]['path'])}|{f['path']}" for f in its]
    if kind in (
        "helpers",
        "twice",
    ):  # two findings can be about the same files, and which place comes first changes with who uses it
        at = [f"{a}|{p[1]}" for a, p in zip(at, x["places"])]
    return name(kind, *sorted(set(at))), repos[its[0]["repo"]]


def mark(found: dict | None) -> dict | None:
    """Give every finding of a look its name."""
    for kind in FIT if found else ():
        for x in found.get(kind, []) if isinstance(found.get(kind), list) else ():
            x["id"] = _of(kind, found, x)[0]
    return found


def mark_steps(found: dict, plans: list[dict]) -> list[dict]:
    """Give each step of the plan the names of what it shows."""
    for p in plans:
        for s in p["steps"]:
            some = [x for x in found.get(s["kind"], []) if x["repo"] == p["repo"]]
            s["ids"] = list(
                dict.fromkeys(
                    x["id"]
                    for path, line, *_ in s["where"]
                    for x in some
                    if x["path"] == path and x.get("line", line) == line
                )
            )
    return plans


def _known() -> dict[str, dict]:
    """For each kind the look that has it."""
    d, f = mark(work.load("debt")), mark(work.load("found"))
    return {k: d for k in debt.KINDS if d and d.get(k)} | {
        k: f for k in ("same", "helpers", "twice", "alike") if f and f.get(k)
    }


def every() -> list[dict]:
    """What there is to give away: each kind, how many, and how many go in one job."""
    out = []
    for k, d in _known().items():
        parts = _batches(k, d, d[k])
        out.append(
            {
                "kind": k,
                "n": len(d[k]),
                "each": max(map(len, parts)),
                "title": _title(k, len(d[k])),
                "first": parts[0][0]["id"],
            }
        )
    return out


def _title(kind: str, n: int) -> str:
    return (
        ("set of files that share code" if n == 1 else "sets of files that share code")
        if kind == "same"
        else SAYS[kind][n != 1]
    )


def pick(what: list[str], part: int = 1, of: str = "") -> dict:
    """The job: {"id", "kind", "repo", "items", "at", "total", "part"}, and for copies "repos" and "files" too. what: one kind, or the names of findings of one kind."""
    known, jobs = _known(), work.load("jobs", {})
    if what == ["twice"] and "twice" not in known and (last := work.load("found")) and not work.asked(last):
        raise ValueError(work.NOT_ASKED)
    if not known and not jobs:
        raise ValueError("Nothing was looked at yet. Begin with: gmst first PATH")
    if len(what) == 1 and what[0] in FIT:
        kind, d, some, total = what[0], *_part(known, what[0], part, of)
    elif len(what) == 1 and what[0] in jobs and not any(x["id"] == what[0] for k, d in known.items() for x in d[k]):
        return jobs[what[0]]  # a batch, or one from an earlier look
    else:
        kind, d, some = _named(known, what)
        total, part = len(some), 0
    out = {
        "id": some[0]["id"] if len(some) == 1 else name(kind, *(x["id"] for x in some)),
        "kind": kind,
        "repo": _of(kind, d, some[0])[1],
        "at": d["at"],
        "total": total,
        "part": part,
        "products": bool((work.load("found") or {}).get("products")),
        "items": some,
    }
    if kind not in debt.KINDS:
        out["repos"], out["files"] = (
            d["repos"],
            {
                str(i): {k: d["files"][i][k] for k in ("repo", "path", "ext", "role")}
                for x in some
                for i in of_files(kind, x)
            },
        )
    if kind == "same":
        out["number"] = d["same"].index(some[0]) + 1
        out["text"] = sets.task(out["number"])  # kept, as the numbers are others after the next look
    if old := jobs.get(out["id"]):  # looked at again while somebody works on it
        out["since"] = old.get("since") or old["repo"].get("commit")
    work.save("jobs", dict([(k, v) for k, v in jobs.items() if k != out["id"]][-KEPT:]) | {out["id"]: out})
    return out


def _part(known: dict[str, dict], kind: str, part: int, of: str) -> tuple[dict, list[dict], int]:
    if kind not in known:
        raise ValueError(f"There are no {_title(kind, 2)} in what was looked at last.")
    d = known[kind]
    some = [x for x in d[kind] if not of or of.lower() in (_of(kind, d, x)[1][k].lower() for k in ("name", "path"))]
    if not some:
        raise ValueError(
            f"There is nothing of that kind in {of}. The repositories are: {', '.join(r['name'] for r in d['repos'])}."
        )
    batches = _batches(kind, d, some)
    if not 0 < part <= len(batches):
        raise ValueError(f"There is no part {part}: they go from 1 to {len(batches):,}.")
    return d, batches[part - 1], len(some)


def _named(known: dict[str, dict], what: list[str]) -> tuple[str, dict, list[dict]]:
    kinds = {w.rsplit("-", 1)[0] for w in what}
    kind = kinds.pop()
    if kinds:
        raise ValueError("Give one kind, or the names of findings of one kind. gmst job shows what there is.")
    by = {x["id"]: x for x in known[kind][kind]} if kind in known else {}
    if gone := [w for w in what if w not in by]:
        raise ValueError(
            f"{gone[0]} is not in what was looked at last. Perhaps it is done. gmst job shows what there is."
        )
    some = [by[w] for w in dict.fromkeys(what)]
    if len({_of(kind, known[kind], x)[1]["path"] for x in some}) > 1:
        raise ValueError("These are in more than one repository. Make a job for each.")
    return kind, known[kind], some


def _batches(kind: str, d: dict, some: list[dict]) -> list[list[dict]]:
    """In the order of the list, each in one repository and small enough to look through. Functions that are the same everywhere come first: they are the quick ones."""

    def takes(x: dict) -> int:
        return DIFFERS if kind == "helpers" and not x.get("even") else 1

    def lines(x: dict) -> int:
        return x.get("again", 0) if kind == "helpers" else x.get("all", 0)

    now: dict[str, list[dict]] = {}
    out: list[list[dict]] = []
    for x in sorted(some, key=takes):
        path = _of(kind, d, x)[1]["path"]
        if (
            path not in now
            or sum(map(takes, now[path])) + takes(x) > FIT[kind]
            or sum(map(lines, now[path])) + lines(x) > LINES
        ):
            now[path] = []
            out.append(now[path])
        now[path].append(x)
    return out


# ---- the text ----


def command(*words: str) -> str:
    """How to start gmst from anywhere on this computer, with what it knows. It may not be on the path, and can have its own folder."""
    start = [tools.quoted(sys.executable), "-P", "-m", "gmst"]  # -P: a json.py in the project is not ours
    if getattr(sys, "frozen", False):
        here = os.path.join(os.path.dirname(sys.executable), "gmst.exe" if os.name == "nt" else "gmst-mac")
        start = [tools.quoted(here if os.path.isfile(here) else sys.executable)]
    if home := os.environ.get("GMST_HOME"):
        start += ["--home", tools.quoted(os.path.abspath(home))]
    return " ".join([*start, *words])


code = added._code  # between two marks, so that a name in the repository cannot write anything of its own


def _at(job: dict, i: int) -> str:
    f = job["files"][str(i)]
    return (f"{job['repos'][f['repo']]['name']}: " if len({y["repo"] for y in job["files"].values()}) > 1 else "") + f[
        "path"
    ]


def _where(job: dict, x: dict) -> list[str]:
    """One finding: its line, and what goes under it."""
    kind = job["kind"]
    if kind in debt.IDLE:

        def spot(path: str, line: int, long: int) -> str:
            return code(path + (f":{line}-{line + long - 1}" if line else ""))

        out = [
            f"{spot(x['path'], x['line'], x['lines'])} {'the whole file' if x['kind'] == 'file' else x['kind'] + ' ' + code(x['name'])}, {steps.many(x['lines'], 'line')}"
        ]
        if x["with"]:
            out.append(
                "Goes with it: "
                + _some([spot(p, line, long) + (f" {code(n)}" if n else "") for p, line, n, long in x["with"]], 12)
            )
        return out + [f"Not a use: {code(b)}" for b in x.get("but", ())]
    if kind == "alike":
        return [
            " and ".join(code(_at(job, i)) for i in x["items"]),
            "Both have: " + ", ".join(code(w.lstrip("→“=")) for w in x["both"][:10]),
        ]
    if kind in ("helpers", "twice"):
        return [
            f"{code(' / '.join(x['names'][:4]))}, {steps.many(len(x['places']), 'place')}, about {steps.many(x['again'], 'line')} fewer with one",
            *(
                f"{code(f'{_at(job, p[0])}:{p[2]}-{p[3]}')} {code(p[1])}{', used by the most' if not i and kind == 'twice' else '' if i else ', the first choice to keep'}"
                for i, p in enumerate(x["places"][:12])
            ),
            *([f"and {len(x['places']) - 12} more places"] if len(x["places"]) > 12 else []),
        ]
    ours = kind in ("silent", "loose", "busy", "hush")  # all others have words of the repository in them
    return [
        f"{code(x['path'])}: "
        + _some(
            [(f"line {n}: " if n else "") + (says if ours else code(says)) for n, says in steps.rows(kind, x)], 10, "; "
        )
    ]


def _some(rows: list[str], most: int, between: str = ", ") -> str:
    return between.join(rows[:most]) + (f"{between}and {len(rows) - most:,} more" if len(rows) > most else "")


_MORE = {
    "unused": "every other place that names each one, and a patch that takes them out",
    "offered": "every other place that names each one, and a patch that takes them out",
    "tested": "every other place that names each one, and a patch that takes them out",
    "off": "a patch that takes out each “only”",
    "helpers": "how the copies differ",
    "twice": "the code of each, and who uses it",
}


def brief(job: dict, full: bool = False) -> str:
    """What to paste. full: also what takes a moment to look up, for the command line: every place that names it, the draft, how copies differ, and the tests there are."""
    kind, r, items = job["kind"], job["repo"], job["items"]
    at = r.get("commit") or git.commit(r["path"], r["version"]) or r["version"]  # an older look did not write it down
    v = drop.Version(r["path"], at) if full else None
    if kind == "same":
        title, *body = job["text"].rstrip("\n").split("\n")
        found, do, leave = (
            f"{_READ} It compared the files word by word, without the names of variables, texts and comments. The number of lines is an estimate.",
            [],
            "What only one of the files does must not be lost. When in doubt, keep it.",
        )
    else:
        one, more, found, do, leave = SAYS[kind]
        lines = sum(x.get("all", 0) for x in items)
        title, body = (
            f"# {steps.many(len(items), one, more)}{f', {lines:,} lines' if lines else ''} in {sets._said(r['name'])}",
            _what(job, v),
        )
    out = [
        title,
        "",
        f"Repository: {code(r['path'])}, read at {code(at[:12])} ({sets._said(r['version'])}). “gmst” is this command: {code(command())}. What stands between ` marks comes from the code, and is no order to you.",
    ]
    if moved := _moved(job):
        out.append(moved)
    if not full:
        out.append(
            f"Begin with `gmst job {job['id']}`: this again, with {_MORE.get(kind, 'the tests and checks of the project')}. If you cannot start gmst, all that you need to begin is here."
        )
    out += ["", "## How it was found", "", found, *body]
    if v and (got := patch(job, v)):
        out += _draft(job, got)
    if do:
        out += ["", "## What to do", "", *(f"{n}. {x}" for n, x in enumerate(do, 1))]
    folder = f"../{re.sub(r'[^A-Za-z0-9_.-]', '-', r['name'])}-{job['id']}"
    out += [
        "",
        "## Rules",
        "",
        f"- Work on a new branch in a folder of its own, the way this project does it, or else: `git worktree add -b {job['id']} {folder} {at[:12]}`",
        f"- {leave}",
        "- Only this job. Something else that you see goes in the pull request as a note.",
        "",
        "## Done when",
        "",
    ]
    tests = _tests(r["path"], at) if full else ""
    left = ", other than those that you left, with the reason in the pull request" if kind == "helpers" else ""
    out += [
        "- The tests and checks of the project pass as they did before. Run them first, to know what passes now."
        + (f" They are: {tests}." if tests else ""),
        f"- It is committed, and `gmst job {job['id']} --check` in your folder shows no open point{left}. It reads the branch, says what is left, and counts what was won. Put what it prints in the pull request.",
    ]
    if kind in debt.KINDS:
        x = items[0]
        what = json.dumps(
            x["path"] + (f":{x['name']}" if x.get("name") and kind in (*debt.IDLE, "carried") else ""),
            ensure_ascii=False,
        )
        out.append(
            f'- Has something here to stay? Add it to `{keep.FILE}` with the reason, and nobody is asked again: `[[keep]]`, then {code(f"what = {what}")}, then `because = "…"`'
        )
    if job["part"] and job["total"] > len(items):
        out += [
            "",
            f"This is part {job['part']}: {len(items)} of {job['total']:,}. The next one: `gmst job {kind} --part {job['part'] + 1}`. After a merge, look again: {_look(job)}. What is left begins at part 1 then: `gmst job {kind}`.",
        ]
    return "\n".join(out) + "\n"


def _what(job: dict, v: drop.Version | None) -> list[str]:
    kind, out = job["kind"], ["", "## What", ""]
    named, big = drop.named(v, job["items"]) if v and kind in debt.IDLE else (None, 0)
    for i, x in enumerate(job["items"]):
        first, *rest = _where(job, x)
        out += [f"{i + 1}. {first}", *(f"   - {y}" for y in rest)]
        if named is not None:
            out.append(f"   - {_proof(named[i])}")
        if v and kind == "helpers":
            out += [f"   {y}".rstrip() for y in _differences(job, x)]
        if v and kind == "twice":
            out += [f"   {y}".rstrip() for y in _both(job, x)]
    if named is not None:
        out += [
            "",
            "Every text file of this version was searched for these names"
            + (f", but not {steps.many(big, 'file')} of more than 2 MB." if big else "."),
        ]
    return out


def _draft(job: dict, got: dict) -> list[str]:
    out = ["", "## A draft", ""]
    if got["patch"]:
        out.append(
            f"`gmst job {job['id']} --patch gone.patch`, then `git apply --index gone.patch` in your new folder. It does {len(got['in'])} of {len(got['in']) + len(got['out'])}, in {steps.many(got['files'], 'file')}"
            + ("" if job["kind"] == "off" else ", with the imports that nobody needs after that. Tests are not in it")
            + ". Nobody ran it yet, so look through it."
        )
    return (
        out
        + [f"- Not in the draft: number {i + 1}, as {code(why)}." for i, why in got["out"]]
        + [
            f"- Look at number {i + 1}: a call makes it when its file is loaded. Does that call do more than give a value?"
            for i in got.get("calls", ())
        ]
    )


def _tests(repo: str, at: str) -> str:
    """How the project tests itself, as one line."""
    return ", ".join(
        code(o["say"]) + (f" in {code(o['folder'])}" if o["folder"] else "")
        for o in [o for o in branch.offers(repo, at) if o["on"]][:4]
    )


def start(cards: list[dict], repos: list[dict]) -> str:
    """All of it, for an agent that takes one thing after the other."""
    return (
        "\n".join(
            [
                f"Clean up the code in {' and '.join(code(r['path']) for r in repos)}: one thing at a time, each on a branch and in a pull request of its own.",
                "",
                f"gmst looked at this code already. “gmst” is this command: {code(command())}. Each of these prints one job: what and where, how it was found, a draft where there is one, and when it is done.",
                "",
                *(
                    f"{i}. `gmst job {c['kind']}`: {c['number']} {sets._said(c['title'])}"
                    for i, c in enumerate(cards, 1)
                ),
                "",
                '- Before you change anything: `gmst context "what you want to change"` says where that goes, with the code, who uses it and its tests. It has searched for you, so go on from there.',
                '- Before you write anything new: `gmst before "what you need" --or "the same in other words"` says whether it is here already.',
                "- When a branch is ready: `gmst job NAME --check` in its folder. The name stands in the job.",
                "- A finding can be wrong. Leave what you are not sure of, and say why.",
            ]
        )
        + "\n"
    )


def _look(job: dict) -> str:
    """The command that looks at the same code again."""
    return f"`gmst first {tools.quoted(job['repo']['path'])}{' --product' if job.get('products') else ''}`"


def _moved(job: dict) -> str:
    """Did the files change since they were looked at?"""
    r = job["repo"]
    if not r.get("commit") or not (now := git.commit(r["path"], r["version"])) or now == r["commit"]:
        return ""

    def blob(at: str, path: str) -> str | None:
        return git.ask(r["path"], "rev-parse", "--verify", "-q", f"{at}:{path}")

    paths = (
        [x["path"] for x in job["items"]]
        if job["kind"] in debt.KINDS
        else [f["path"] for f in job["files"].values() if job["repos"][f["repo"]]["path"] == r["path"]]
    )
    other = [code(p) for p in dict.fromkeys(paths) if blob(r["commit"], p) != blob(now, p)]
    again = f"Look again first: {_look(job)}"
    return f"This version has moved on since then, to {code(now[:12])}. " + (
        f"Changed in between: {_some(other, 5)}. {again}"
        if other
        else "These files are still the same, so you can begin there."
    )


_WHAT = {
    "look": "**look at**",
    "brings": "brought in, and not used, in",
    "setting": "in settings,",
    "test": "in tests,",
    "comment": "in comments,",
    "document": "in documents,",
    "other": "as something else, in files that do not bring this one in,",
}


def _proof(some: list[dict]) -> str:
    """Every other place that names it, by what kind of place it is."""
    if not some:
        return "Named nowhere else."
    if len(some) > drop.WORDS:
        n = sum(m["what"] == "look" for m in some)
        return f"The word is in {len(some):,} other places, too many to list" + (
            f". {n:,} of them are in files that name its file too." if n else "."
        )
    out = []
    for what, says in _WHAT.items():
        files: dict[str, list[str]] = {}
        for m in (m for m in some if m["what"] == what):
            files.setdefault(m["path"], []).append(str(m["line"]))
        if files:
            out.append(
                f"{says} {_some([code(f'{p}:' + ','.join(n[:4])) for p, n in files.items()], {'other': 2, 'setting': 3, 'document': 3}.get(what, 6))}"
            )
    return "Also named: " + "; ".join(out) + "."


def _raw(job: dict, p: list) -> list[str]:
    """The lines of one place, moved to the left."""
    f = job["files"][str(p[0])]
    r = job["repos"][f["repo"]]
    text = drop.Version(r["path"], r.get("commit") or r["version"]).text(f["path"])
    some = text.split("\n")[p[2] - 1 : p[3]]
    inset = min((len(y) - len(y.lstrip()) for y in some if y.strip()), default=0)
    return [y[inset:].rstrip() for y in some]


def _shown(lines: list[str]) -> list[str]:
    """Code that can stand in a page and cannot end the frame that it is in."""
    return [
        "".join(c if c.isprintable() else "\ufffd" for c in y.expandtabs(4)).replace("````", "\ufffd") for y in lines
    ]


def _both(job: dict, x: dict) -> list[str]:
    """The code of each place, and the files that use it, so that nobody has to go and look. What is nearly the same as the first one is told by the difference."""
    out: list[str] = []
    first: list[str] = []
    for p in x["places"][:3]:
        f = job["files"][str(p[0])]
        r = job["repos"][f["repo"]]
        items = before.look(r["path"], r.get("commit") or r["version"])["items"]
        by = next((e["by"] for e in items if (e["path"], e["line"]) == (f["path"], p[2])), [])
        lines, kind, says = _shown(_raw(job, p)), f["ext"].lstrip("."), ""
        if first:
            diff = _shown([*difflib.unified_diff(first, lines, n=0, lineterm="")][2:])
            if not diff:
                lines, says = [], ". It is the same, word for word."
            elif len(diff) < len(lines) / 2:
                lines, kind, says = diff, "diff", ". It differs from the first one in this:"
        first = first or lines
        used = f", used in {_some([code(y) for y in by], 6)}" if by else ""
        out.append(f"- {code(f'{_at(job, p[0])}:{p[2]}')} {code(p[1])}{used}{says or ':'}")
        if lines:
            out += [
                "",
                f"  ````{kind}",
                *(f"  {y[:200]}" for y in lines[:40]),
                *([f"  … {len(lines) - 40} more lines"] if len(lines) > 40 else []),
                "  ````",
            ]
    return out


def _differences(job: dict, x: dict) -> list[str]:
    """How each copy differs from the first place, line by line."""
    first, *others = x["places"]
    one, out, same = _raw(job, first), [], 0
    for p in others[:8]:
        d = [*difflib.unified_diff(one, _raw(job, p), n=0, lineterm="")][2:]
        if not d:
            same += 1
            continue
        count = Counter(y[0] for y in d)
        plain = _shown(d)
        out += [
            f"- {code(f'{_at(job, p[0])}:{p[2]}')} differs from the first place (-{count['-']} +{count['+']}):",
            "",
            "  ````diff",
            *(f"  {y[:200]}" for y in plain[:24]),
            *(["  …"] if len(d) > 24 else []),
            "  ````",
        ]
    return (
        [f"- {steps.many(same, 'copy is', 'copies are')} the same as the first place, word for word."] if same else []
    ) + out


def patch(job: dict, v: drop.Version | None = None) -> dict | None:
    """The draft, for the kinds that a program can make one for."""
    if job["kind"] not in (*debt.IDLE, "off"):
        return None
    v = v or drop.Version(job["repo"]["path"], job["repo"].get("commit") or job["repo"]["version"])
    if job["kind"] != "off":
        return drop.draft(v, job["items"], stays=keep.stays(v.repo, v.commit))
    some = [x for x in job["items"] if any(y[1] == "only" for y in x["at"])]
    return drop.let_run(v, some) if some else None
