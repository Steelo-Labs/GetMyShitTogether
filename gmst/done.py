"""Is the job done, and what was won? This looks at a branch after the work, and compares it with where the work began.

It says for each finding whether it is gone, whether the change left something hanging or wrote something twice, and counts what is different: lines of code,
errors that nobody hears of, functions that are hard to follow, and tests. It reads what is committed and runs nothing, so the tests of the project are still needed.
"""

from __future__ import annotations

import os
import re
from collections import Counter
from collections.abc import Callable

from . import added, before, branch, carried, debt, drop, ends, git, keep, steps, tools, unused, work
from .job import _some, code, of_files
from .scan import Progress

COUNTED = ("silent", "tangle", "loose", "off", "later", "hush")


def _ext(path: str) -> str:
    return os.path.splitext(path)[1].lower()


def idle(
    v: drop.Version,
    progress: Progress = lambda **_: None,
    cancelled: Callable[[], bool] = lambda: False,
    seen: dict | None = None,
    offered: bool = False,
) -> set[tuple[str, str]]:
    """What nobody uses, or only tests, in one version of one repository: (path, name). seen: files that were read for another version, so that no file is read twice."""
    uses = v.uses(progress, cancelled, seen)
    return {
        (p, n)
        for x in [*uses.look(), *(uses.offered if offered else ())]
        for p, n in ((x["path"], x["name"]), *((w[0], w[2]) for w in x["with"]))
    }


def _begin(repo: str, commit: str, head: str) -> str:
    """Where the work began: the commit of the job, or where the branch left the main line when that was later."""
    first, main = added.base(repo, commit, head), git.main_line(repo)
    if main and (last := added.base(repo, main, head)) != head and added.base(repo, first, last) == first:
        return last
    return first


def check(
    job: dict, folder: str, progress: Progress = lambda **_: None, cancelled: Callable[[], bool] = lambda: False
) -> dict:
    """{"points": [[ok, what it says]], "won": {…}} for what is committed in this folder. ok is None when a person has to look."""
    top = git.top(folder)
    if not top:
        raise ValueError(f"{folder} is in no git repository.")
    repo = next(
        (
            r
            for r in [
                *([job["repo"] | {"commit": job["since"]}] if job.get("since") else []),
                job["repo"],
                *job.get("repos", []),
            ]
            if r.get("commit") and git.commit(top, r["commit"])
        ),
        None,
    )
    if not repo:
        raise ValueError(
            f"{top} does not have the version that this job is about. Go to the folder with your branch of {job['repo']['name']}."
        )
    head = git.commit(top, "HEAD")
    begin = _begin(top, repo["commit"], head)
    was, now = drop.Version(top, begin), drop.Version(top, head)
    changed = sorted(p for p in was.files.keys() | now.files.keys() if was.files.get(p) != now.files.get(p))
    if not changed:
        raise ValueError(
            "Nothing is committed here since the work began. Commit first: only what is committed is read."
        )
    kind, items = job["kind"], job["items"]
    moved, stays = _renamed(was, now), keep.read(top, head)
    kept = [
        (x, why)
        for x in items
        if kind in debt.KINDS and (why := keep.why(stays, x["path"], x.get("name", ""))) is not None
    ]
    items = [x for x in items if not any(x is y for y, _ in kept)]
    if kind in debt.IDLE:
        points = _idle(kind == "offered", items, was, now, changed, progress, cancelled) if items else []
    elif kind == "carried":
        points = _carries(items, now) if items else []
    elif kind in debt.KINDS:
        points = [_owed(kind, x["path"], was, now, moved) for x in items] + _again(
            kind, {x["path"] for x in items}, changed, was, now
        )
    else:
        points = [_twice(job, x, repo, changed, was, now, moved) for x in items]
    points += [
        [
            None,
            f"{code(x['path'] + (':' + x['name'] if x.get('name') else ''))} stays, as {code(keep.FILE)} says: {code(why)}",
        ]
        for x, why in kept
    ]
    progress(stage="Counting what was won")
    won, lost = _won(changed, was, now)
    won["gone"] -= len(moved)
    points += [
        [False, f"{steps.LISTS[k]}: {b - a:,} more than before in the files that changed"]
        for k, (a, b) in won["quality"].items()
        if k in ("silent", "tangle", "off") and b > a
    ]
    twice = added.look(top, begin, head, progress, cancelled)["found"]
    points.append(
        [
            not twice,
            "It adds no function that is here already"
            if not twice
            else "It adds functions that are here already: "
            + _some(
                [
                    f"{code(x['name'])} in {code(x['path'] + ':' + str(x['line']))}, like {code(x['also'][0]['path'] + ':' + str(x['also'][0]['line']))}"
                    for x in twice
                ],
                5,
            ),
        ]
    )
    if lost:
        points.append(
            [
                None,
                f"{steps.many(len(lost), 'test is', 'tests are')} not there any more. Is that right? {_some([*map(code, lost)], 8)}",
            ]
        )
    return {
        "id": job["id"],
        "from": begin,
        "to": head,
        "points": points,
        "won": won | {"repeats": len(twice)},
        "run": [o for o in branch.offers(top, head) if o["on"]][:4],
    }


def _renamed(was: drop.Version, now: drop.Version) -> dict[str, str]:
    """The files that only have another name or place now: {before: now}."""
    left, out = [p for p in now.files if p not in was.files], {}
    for path in (p for p in was.files if p not in now.files):
        mine = Counter(x for x in was.text(path).split("\n") if x.strip()) if _ext(path) in work.CODE else Counter()
        for new in (p for p in left if _ext(p) == _ext(path) and p not in out.values()):
            if (
                was.files[path] == now.files[new]
                or mine
                and 2 * sum((mine & (its := Counter(x for x in now.text(new).split("\n") if x.strip()))).values())
                > 0.6 * (mine.total() + its.total())
            ):
                out[path] = new
                break
    return out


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
                tests[i].update(
                    [m[1] for m in work._PY_TITLES.finditer(text) if m[1]]
                    if ext == ".py"
                    else [m[2] for m in work._TITLES.finditer(text)]
                )
    return {
        "lines": sum(lines.values()),
        "by": dict(lines),
        "files": len(changed),
        "gone": sum(p not in now.files for p in changed),
        "tests": [sum(t.values()) for t in tests],
        "quality": {k: [owed[0][k], owed[1][k]] for k in COUNTED if owed[0][k] != owed[1][k]},
    }, sorted((tests[0] - tests[1]).elements())


def _count(facts: dict, kind: str) -> int:
    return (facts[kind][0] if kind == "hush" else len(facts[kind])) if kind in facts else 0


# ---- is it gone? ----


def _idle(
    offered: bool,
    items: list[dict],
    was: drop.Version,
    now: drop.Version,
    changed: list[str],
    progress: Progress,
    cancelled: Callable[[], bool],
) -> list[list]:
    seen: dict = {}
    before, after = (idle(v, progress, cancelled, seen, offered) for v in (was, now))
    left, used, gone = [], [], []
    for x in items:
        there = x["path"] in now.files and (x["kind"] == "file" or _has(now, x["path"], x["name"]))
        if (
            there
            and x["kind"] == "file"
            and was.files.get(x["path"]) != now.files[x["path"]]
            and not (f := unused.read(x["path"], now.text(x["path"]), _ext(x["path"]))).pieces
            and not f.gives
            and not f.takes
            and not f.side
        ):
            left.append(x)  # nothing but a comment is left of it, so the file can go too
            continue
        (gone if not there else left if (x["path"], x["name"]) in after else used).append(x)

    def say(some) -> str:
        return _some([code(p + (f":{n}" if n else "")) for p, n in some], 8)

    points = [
        [
            not left,
            f"{len(gone) + len(used)} of {len(items)} are done"
            + (f", {len(used)} of them by being used now" if used else "")
            + (f". Left: {say((x['path'], x['name']) for x in left)}" if left else ""),
        ]
    ]
    fresh = sorted(after - before)
    points.append(
        [
            not fresh,
            f"{steps.many(len(fresh), 'more thing is', 'more things are')} unused since, and can go too: {say(fresh)}"
            if fresh
            else "Nothing else became unused by it",
        ]
    )
    if not gone:
        return points
    out, here = ends.Gone(was.uses()), now.uses()
    here.know()
    for x in gone:
        if x["path"] in out.uses.at:
            out.add(x["path"], x["name"])
    lost = []
    for f in here.files:
        if f.role != "test" and (some := out.still(f)):  # is there something else by that name now?
            lost += [
                f"{code(f.path)} ({code(where + (': ' + there if there else ''))})"
                for where, there in some
                if not (any(here.find(j, there) for j in here.means(f, where)) if there else here.means(f, where))
            ]
    if lost:
        points.append([False, f"Still brought in or handed on, though it is gone: {_some(lost, 8)}"])
    named, _ = drop.named(now, [x | {"line": 1 << 30, "with": []} for x in gone])
    hangs, others = [], []
    for x, some in zip(
        gone, named
    ):  # another file with the same name for something of its own: then it most likely means that one
        (others if any(" has its own " in b for b in x.get("but", ())) else hangs).extend(
            m for m in some if m["what"] in ("look", "brings")
        )
    told = [
        m
        for x, some in zip(gone, named)
        for m in some
        if m["what"] in ("document", "setting", "comment")
        and (x["kind"] == "file" or re.search(r"_|[a-z][A-Z]", x["name"]))
    ]  # a plain word in a document means something else
    for some, ok, says in (
        (hangs, False, "Still named in code"),
        (others, None, "The same name in code that most likely means another one"),
        (told, None, "Still named in documents, settings or comments"),
    ):
        if some:
            points.append([ok, f"{says}: {_some([code(m['path'] + ':' + str(m['line'])) for m in some], 8)}"])
    return points


def _has(v: drop.Version, path: str, name: str) -> bool:
    of, _, own = name.rpartition(".")
    f = unused.read(path, v.text(path), _ext(path))
    return any(p.name == own and (f.pieces[p.of].name if p.of >= 0 else "") == of for p in f.pieces)


def _again(kind: str, paths: set[str], changed: list[str], was: drop.Version, now: drop.Version) -> list[list]:
    """The same thing in another file that changed: then it was moved, and not mended."""
    if kind not in COUNTED:
        return []
    more = {}
    for p in changed:
        if (
            p in now.files
            and p not in paths
            and _ext(p) in work.CODE
            and not work.aside(p)
            and now.files[p][1] <= work.MOST
        ):
            a, b = (_count(debt.facts(p, v.text(p), _ext(p)), kind) if p in v.files else 0 for v in (was, now))
            if b > a:
                more[p] = b - a
    return [[False, f"Moved, or new: {_some([f'{n:,} in {code(p)}' for p, n in more.items()], 8)}"]] if more else []


def _carries(items: list[dict], now: drop.Version) -> list[list]:
    app = carried.App()
    for path, ext, text in now.every(
        lambda p, e: e not in tools._NOT_READ and p.rsplit("/", 1)[-1] not in carried.LOCKS
    ):
        app.put(path, ext, text)
    locks = (p for p, (_, size) in now.files.items() if size < carried.LONGEST_LOCK)
    for path in (p for p in locks if p.rsplit("/", 1)[-1] in carried.LOCKS):
        app.put(path, "", now.text(path))
    left = {(x["path"], x["name"]) for x in app.look([(p, size) for p, (_, size) in now.files.items()])}
    return [
        [False, f"{code(name)} is still there, and nothing uses it"]
        if at in left
        else [True, f"{code(name)} is gone, or in use"]
        for at, name in (((x["path"], x["name"]), f"{x['path']}{':' if x['name'] else ''}{x['name']}") for x in items)
    ]


def _owed(kind: str, path: str, was: drop.Version, now: drop.Version, moved: dict[str, str]) -> list:
    if path in moved and kind in ("done", "busy"):
        return [False, f"{code(path)} is {code(moved[path])} now"]
    if path not in now.files:
        return [True, f"{code(path)} is not there any more"]
    if kind == "done":
        return [False, f"{code(path)} is still there"]
    facts = [debt.facts(path, v.text(path), _ext(path)) for v in (was, now)]
    if kind == "busy":
        a, b = (f["lines"] for f in facts)
        return [
            True if b < 0.8 * a else None if b < a else False,
            f"{code(path)} had {a:,} lines of code, and has {b:,} now",
        ]
    a, b = (_count(f, kind) for f in facts)
    return [True if not b else None if b < a else False, f"{code(path)}: {a:,} before, {b:,} left"]


def _functions(v: drop.Version, path: str) -> list[tuple[str, int, int, list[str]]]:
    text = v.text(path)
    return work.functions(text, _ext(path), *work.tokens(text, _ext(path)))


def _things(v: drop.Version, path: str) -> dict[str, int]:
    """How many lines each function of a file has, by its name with the class it is in: Meter.format_size."""
    if path not in v.files:
        return {}
    text = v.text(path)
    return {
        e["name"]: e["end"] - e["line"] + 1 for e in before._things(unused.read(path, text, _ext(path)), text, False)
    }


def _still(
    places: list[tuple[str, str, int]], changed: list[str], was: drop.Version, now: drop.Version, moved: dict[str, str]
) -> list[str]:
    """Where these functions are now, of (path, name, lines). One that has another name or file is still there, and one that only hands the work on is not."""
    left, gone, taken = [], [], set()
    for path, name, lines in places:
        here = moved.get(path, path)
        if (long := _things(now, here).get(name)) is None:
            gone.append((path, name))
        elif long > lines / 2:
            left.append(f"{here}:{name}")
    for path, name in gone:
        words = next(
            (w for n, *_, w in (_functions(was, path) if path in was.files else ()) if n == name.rpartition(".")[2]),
            None,
        )
        for q in (
            q
            for q in changed
            if words and q in now.files and _ext(q) in work.CODE and work.family(_ext(q)) == work.family(_ext(path))
        ):
            old = {n for n, *_ in _functions(was, q)} if q in was.files else set()
            if new := next(
                (
                    n
                    for n, *_, w in _functions(now, q)
                    if n not in old and (q, n) not in taken and added._near(words, w)
                ),
                None,
            ):
                taken.add((q, new))
                left.append(f"{q}:{new}")
                break
    return left


def _one_is_enough(
    job: dict, x: dict, repo: dict, changed: list[str], was: drop.Version, now: drop.Version, moved: dict[str, str]
) -> list:
    of = [(job["files"][str(p[0])], p) for p in x["places"]]
    here = [(f["path"], p[1], p[3] - p[2] + 1) for f, p in of if job["repos"][f["repo"]]["path"] == repo["path"]]
    left, away = (
        _still(here, changed, was, now, moved),
        sorted({job["repos"][f["repo"]]["name"] for f, _ in of if job["repos"][f["repo"]]["path"] != repo["path"]}),
    )
    says = f"{code(x['name'])}: done in {len(of)} places before"
    if not away:
        return [
            len(left) <= 1,
            f"{says}, and in {max(1, len(left))} now" + (f": {_some([*map(code, left)], 4)}" if len(left) > 1 else ""),
        ]
    if not left:
        return [True, f"{says}. It is gone here, and {' and '.join(away)} has it"]
    return [
        None if len(left) < 2 else False,
        f"{says}. It is still here, in {_some([*map(code, left)], 4)}, and this does not read {' and '.join(away)}. Is one of them gone there?",
    ]


def _twice(
    job: dict, x: dict, repo: dict, changed: list[str], was: drop.Version, now: drop.Version, moved: dict[str, str]
) -> list:
    kind = job["kind"]
    if kind == "twice":
        return _one_is_enough(job, x, repo, changed, was, now, moved)
    paths = list(
        dict.fromkeys(
            f["path"]
            for f in (job["files"][str(i)] for i in of_files(kind, x))
            if job["repos"][f["repo"]]["path"] == repo["path"]
        )
    )
    if kind == "alike":
        there = [p for p in paths if p in now.files]
        return (
            [None, f"Both are still there: {' and '.join(map(code, there))}. Say in the pull request how they differ"]
            if len(there) == len(paths)
            else [True, "One of the two is not there any more"]
        )
    if kind == "same":
        a, b = (sum(debt.facts(p, v.text(p), _ext(p))["lines"] for p in paths if p in v.files) for v in (was, now))
        hoped = x["do"]["before"] - x["do"]["after"]
        return [
            True if a - b >= hoped / 2 else None if b < a else False,
            f"These {len(paths)} files had {a:,} lines of code, and have {b:,} now. The estimate was {hoped:,} fewer",
        ]
    file, called, line, *_ = x["places"][0]
    f = job["files"][str(file)]
    r = job["repos"][f["repo"]]
    words = next(
        (
            w
            for n, a, _, w in _functions(drop.Version(r["path"], r.get("commit") or r["version"]), f["path"])
            if (n, a) == (called, line)
        ),
        None,
    )
    if words is None:
        return [None, f"{code(x['name'])} could not be compared"]
    kin = [
        p for p in changed if p not in paths and _ext(p) in work.CODE and work.family(_ext(p)) == work.family(f["ext"])
    ]  # one may be in another file now
    a, b = (
        sum(added._near(words, w) for p in some if p in v.files for *_, w in _functions(v, p))
        for v, some in ((was, [*paths, *kin]), (now, [*paths, *kin]))
    )
    return [
        True if b <= 1 else None if b < a else False,
        f"{code(x['name'])}: {steps.many(a, 'copy', 'copies')} before, {b:,} now",
    ]


# ---- the text ----


def text(got: dict) -> str:
    """The same in Markdown, for the pull request."""
    won = got["won"]
    called = {"product": "the product", "test": "tests", "tool": "scripts"}
    parts = [
        f"{abs(n):,} {'fewer' if n > 0 else 'more'} in {called[k]}"
        for k, n in sorted(won["by"].items(), key=lambda x: -abs(x[1]))
        if n
    ]
    gone = f". {steps.many(won['gone'], 'file is', 'files are')} gone" if won["gone"] else ""
    out = [
        f"### Checked with gmst: {got['id']}",
        "",
        *(f"- [{'x' if ok else ' '}] {'To look at: ' if ok is None else ''}{says}." for ok, says in got["points"]),
        "",
        f"**{abs(won['lines']):,} lines of code {'fewer' if won['lines'] >= 0 else 'more'}**"
        + (f": {', '.join(parts)}" if len(parts) > 1 else "")
        + f", in {steps.many(won['files'], 'file')}{gone}.",
        *(
            f"- {steps.LISTS[k]}, in the files that changed: {a:,} before, {b:,} now."
            for k, (a, b) in won["quality"].items()
        ),
    ]
    if won["tests"][0] != won["tests"][1]:
        out.append(f"- Tests in the files that changed: {won['tests'][0]:,} before, {won['tests'][1]:,} now.")
    run = ", ".join(code(o["say"]) + (f" in {code(o['folder'])}" if o["folder"] else "") for o in got["run"])
    return (
        "\n".join(
            [*out, "", f"gmst ran no tests. {f'Those of the project: {run}.' if run else 'Run those of the project.'}"]
        )
        + "\n"
    )


def ready(got: dict) -> bool:
    """No open point. What a person has to look at is none."""
    return all(ok is not False for ok, _ in got["points"])
