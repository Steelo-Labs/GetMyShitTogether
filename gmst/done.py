"""Is the job done, and what was won? This looks at a branch after the work, and compares it with where the work began.

It says for each finding whether it is gone, whether the change left something hanging or wrote something twice, and counts what is different: lines of code,
errors that nobody hears of, functions that are hard to follow, and tests. It reads what is committed and runs nothing, so the tests of the project are still needed.
"""

from __future__ import annotations

import os
import re
from collections import Counter
from collections.abc import Callable

from . import added, branch, debt, drop, git, steps, tools, unused, work
from .job import _some, code, of_files
from .scan import Cancelled, Progress

COUNTED = ("silent", "tangle", "loose", "off", "later", "hush")


def _ext(path: str) -> str:
    return os.path.splitext(path)[1].lower()


def idle(v: drop.Version, progress: Progress = lambda **_: None, cancelled: Callable[[], bool] = lambda: False, seen: dict | None = None) -> set[tuple[str, str]]:
    """What nobody uses, or only tests, in one version of one repository: (path, name). seen: files that were read for another version, so that no file is read twice."""
    seen = {} if seen is None else seen
    uses = unused.Repo()
    for n, (path, ext, text) in enumerate(v.every(lambda p, e: e not in tools._NOT_READ)):
        if n % 300 == 0:
            if cancelled():
                raise Cancelled
            progress(stage="Looking for code that nobody uses", done=n, total=len(v.files))
        key = path, v.files[path][0]
        if key in seen:
            uses.put(*seen[key])
            continue
        many = len(uses.files)
        tools.learn(uses, path, text, ext)
        if ext in unused.READS and len(uses.files) > many:
            seen[key] = uses.files[-1], uses.tells[path]
    return {(p, n) for x in uses.look() for p, n in ((x["path"], x["name"]), *((w[0], w[2]) for w in x["with"]))}


def _begin(repo: str, commit: str, head: str) -> str:
    """Where the work began: the commit of the job, or where the branch left the main line when that was later."""
    first, main = added.base(repo, commit, head), git.main_line(repo)
    if main and (last := added.base(repo, main, head)) != head and added.base(repo, first, last) == first:
        return last
    return first


def check(job: dict, folder: str, progress: Progress = lambda **_: None, cancelled: Callable[[], bool] = lambda: False) -> dict:
    """{"points": [[ok, what it says]], "won": {…}} for what is committed in this folder. ok is None when a person has to look."""
    top = git.top(folder)
    if not top:
        raise ValueError(f"{folder} is in no git repository.")
    repo = next((r for r in [job["repo"], *job.get("repos", [])] if r.get("commit") and git.commit(top, r["commit"])), None)
    if not repo:
        raise ValueError(f"{top} does not have the version that this job is about. Go to the folder with your branch of {job['repo']['name']}.")
    head = git.commit(top, "HEAD")
    begin = _begin(top, repo["commit"], head)
    was, now = drop.Version(top, begin), drop.Version(top, head)
    changed = sorted(p for p in was.files.keys() | now.files.keys() if was.files.get(p) != now.files.get(p))
    if not changed:
        raise ValueError("Nothing is committed here since the work began. Commit first: only what is committed is read.")
    kind, items = job["kind"], job["items"]
    if kind in ("unused", "tested"):
        points = _idle(items, was, now, progress, cancelled)
    elif kind in debt.KINDS:
        points = [_owed(kind, x["path"], was, now) for x in items]
    else:
        points = [_twice(job, x, repo, was, now) for x in items]
    progress(stage="Counting what was won")
    won, lost = _won(changed, was, now)
    points += [[False, f"{steps.LISTS[k]}: {b - a:,} more than before in the files that changed"] for k, (a, b) in won["quality"].items() if k in ("silent", "tangle", "off") and b > a]
    twice = added.look(top, begin, head, progress, cancelled)["found"]
    points.append([not twice, "It adds no function that is here already" if not twice else "It adds functions that are here already: "
                   + _some([f"{code(x['name'])} in {code(x['path'] + ':' + str(x['line']))}, like {code(x['also'][0]['path'] + ':' + str(x['also'][0]['line']))}" for x in twice], 5)])
    if lost:
        points.append([None, f"{steps.many(len(lost), 'test is', 'tests are')} not there any more. Is that right? {_some([*map(code, lost)], 8)}"])
    return {"id": job["id"], "from": begin, "to": head, "points": points, "won": won | {"repeats": len(twice)}, "run": [o for o in branch.offers(top, head) if o["on"]][:4]}


def _won(changed: list[str], was: drop.Version, now: drop.Version) -> tuple[dict, list[str]]:
    """What is different in the files that changed, and the tests that are not there any more."""
    lines: Counter = Counter()
    owed, tests = (Counter(), Counter()), (Counter(), Counter())
    for path in changed:
        ext, role = _ext(path), work.role(path)
        if ext not in work.CODE or work.aside(path):
            continue
        for i, v in enumerate((was, now)):
            if path not in v.files or v.files[path][1] > work.MOST:
                continue
            text = v.text(path)
            facts = debt.facts(path, text, ext)
            lines[role] += facts["lines"] * (-1 if i else 1)
            owed[i].update({k: _count(facts, k) for k in COUNTED})
            if role == "test":
                tests[i].update([m[1] for m in work._PY_TITLES.finditer(text) if m[1]] if ext == ".py" else [m[2] for m in work._TITLES.finditer(text)])
    return {"lines": sum(lines.values()), "by": dict(lines), "files": len(changed), "gone": sum(p not in now.files for p in changed), "tests": [sum(t.values()) for t in tests],
            "quality": {k: [owed[0][k], owed[1][k]] for k in COUNTED if owed[0][k] != owed[1][k]}}, sorted((tests[0] - tests[1]).elements())


def _count(facts: dict, kind: str) -> int:
    return (facts[kind][0] if kind == "hush" else len(facts[kind])) if kind in facts else 0


# ---- is it gone? ----

def _idle(items: list[dict], was: drop.Version, now: drop.Version, progress: Progress, cancelled: Callable[[], bool]) -> list[list]:
    seen: dict = {}
    before, after = idle(was, progress, cancelled, seen), idle(now, progress, cancelled, seen)
    left, used, gone = [], [], []
    for x in items:
        there = x["path"] in now.files and (x["kind"] == "file" or _has(now, x["path"], x["name"]))
        (gone if not there else left if (x["path"], x["name"]) in after else used).append(x)

    def say(some) -> str:
        return _some([code(p + (f":{n}" if n else "")) for p, n in some], 8)
    points = [[not left, f"{len(gone) + len(used)} of {len(items)} are done" + (f", {len(used)} of them by being used now" if used else "") + (f". Left: {say((x['path'], x['name']) for x in left)}" if left else "")]]
    fresh = sorted(after - before)
    points.append([not fresh, f"{steps.many(len(fresh), 'more thing is', 'more things are')} unused since, and can go too: {say(fresh)}" if fresh else "Nothing else became unused by it"])
    if not gone:
        return points
    named, _ = drop.named(now, [x | {"line": 1 << 30, "with": []} for x in gone])
    hangs, others = [], []
    for x, some in zip(gone, named):  # another file with the same name for something of its own: then it most likely means that one
        (others if any(" has its own " in b for b in x.get("but", ())) else hangs).extend(m for m in some if m["what"] in ("look", "brings"))
    told = [m for x, some in zip(gone, named) for m in some if m["what"] in ("document", "setting", "comment") and (x["kind"] == "file" or re.search(r"_|[a-z][A-Z]", x["name"]))]  # a plain word in a document means something else
    for some, ok, says in ((hangs, False, "Still named in code"), (others, None, "The same name in code that most likely means another one"), (told, None, "Still named in documents, settings or comments")):
        if some:
            points.append([ok, f"{says}: {_some([code(m['path'] + ':' + str(m['line'])) for m in some], 8)}"])
    return points


def _has(v: drop.Version, path: str, name: str) -> bool:
    of, _, own = name.rpartition(".")
    f = unused.read(path, v.text(path), _ext(path))
    return any(p.name == own and (f.pieces[p.of].name if p.of >= 0 else "") == of for p in f.pieces)


def _owed(kind: str, path: str, was: drop.Version, now: drop.Version) -> list:
    if path not in now.files:
        return [True, f"{code(path)} is not there any more"]
    if kind == "done":
        return [False, f"{code(path)} is still there"]
    facts = [debt.facts(path, v.text(path), _ext(path)) for v in (was, now)]
    if kind == "busy":
        a, b = (f["lines"] for f in facts)
        return [True if b < .8 * a else None if b < a else False, f"{code(path)} had {a:,} lines of code, and has {b:,} now"]
    a, b = (_count(f, kind) for f in facts)
    return [True if not b else None if b < a else False, f"{code(path)}: {a:,} before, {b:,} left"]


def _functions(v: drop.Version, path: str) -> list[tuple[str, int, int, list[str]]]:
    text = v.text(path)
    return work.functions(text, _ext(path), *work.tokens(text, _ext(path)))


def _twice(job: dict, x: dict, repo: dict, was: drop.Version, now: drop.Version) -> list:
    kind = job["kind"]
    paths = list(dict.fromkeys(f["path"] for f in (job["files"][str(i)] for i in of_files(kind, x)) if job["repos"][f["repo"]]["path"] == repo["path"]))
    if kind == "alike":
        there = [p for p in paths if p in now.files]
        return [None, f"Both are still there: {' and '.join(map(code, there))}. Say in the pull request how they differ"] if len(there) == len(paths) else [True, "One of the two is not there any more"]
    if kind == "same":
        a, b = (sum(debt.facts(p, v.text(p), _ext(p))["lines"] for p in paths if p in v.files) for v in (was, now))
        hoped = x["do"]["before"] - x["do"]["after"]
        return [True if a - b >= hoped / 2 else None if b < a else False, f"These {len(paths)} files had {a:,} lines of code, and have {b:,} now. The estimate was {hoped:,} fewer"]
    file, called, line, *_ = x["places"][0]
    f = job["files"][str(file)]
    r = job["repos"][f["repo"]]
    words = next((w for n, a, _, w in _functions(drop.Version(r["path"], r.get("commit") or r["version"]), f["path"]) if (n, a) == (called, line)), None)
    if words is None:
        return [None, f"{code(x['name'])} could not be compared"]
    kin = [p for p in now.files if p not in was.files and _ext(p) in work.CODE and work.family(_ext(p)) == work.family(f["ext"])]  # the helper may have a file of its own now
    a, b = (sum(added._near(words, w) for p in some if p in v.files for *_, w in _functions(v, p)) for v, some in ((was, paths), (now, [*paths, *kin])))
    return [True if b <= 1 else None if b < a else False, f"{code(x['name'])}: {steps.many(a, 'copy', 'copies')} before, {b:,} now"]


# ---- the text ----

def text(got: dict) -> str:
    """The same in Markdown, for the pull request."""
    won = got["won"]
    called = {"product": "the product", "test": "tests", "tool": "scripts"}
    parts = [f"{abs(n):,} {'fewer' if n > 0 else 'more'} in {called[k]}" for k, n in sorted(won["by"].items(), key=lambda x: -abs(x[1])) if n]
    gone = f". {steps.many(won['gone'], 'file is', 'files are')} gone" if won["gone"] else ""
    out = [f"### Checked with gmst: {got['id']}", "", *(f"- [{'x' if ok else ' '}] {'To look at: ' if ok is None else ''}{says}." for ok, says in got["points"]), "",
           f"**{abs(won['lines']):,} lines of code {'fewer' if won['lines'] >= 0 else 'more'}**" + (f": {', '.join(parts)}" if len(parts) > 1 else "") + f", in {steps.many(won['files'], 'file')}{gone}.",
           *(f"- {steps.LISTS[k]}, in the files that changed: {a:,} before, {b:,} now." for k, (a, b) in won["quality"].items())]
    if won["tests"][0] != won["tests"][1]:
        out.append(f"- Tests in the files that changed: {won['tests'][0]:,} before, {won['tests'][1]:,} now.")
    run = ", ".join(code(o["say"]) + (f" in {code(o['folder'])}" if o["folder"] else "") for o in got["run"])
    return "\n".join([*out, "", f"gmst ran no tests. {f'Those of the project: {run}.' if run else 'Run those of the project.'}"]) + "\n"


def ready(got: dict) -> bool:
    """No open point. What a person has to look at is none."""
    return all(ok is not False for ok, _ in got["points"])
