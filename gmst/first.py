"""Where to begin: a first glance at a computer, and what to do first about the code of a person.

glance() only asks what is quick to know: how full the drives are, how much lies around in Downloads and on the Desktop, which
repositories were used lately, and what an earlier look found. It opens no file and lists no whole drive. code() takes what the
long looks found, and puts the few things on top that matter the most, each with the place and the command to go on with.
"""

from __future__ import annotations

import os
import shutil
import time
from collections.abc import Callable
from pathlib import Path

from . import git, reports, steps, tools, work
from . import paths as P

FULL = 0.9  # a drive needs room to work
ROOM = 100e9  # but this much is enough for any
MESSY = 40  # loose files in Downloads or on the Desktop
LONG = 1.5  # seconds to look for repositories
MONTH = 30 * 86_400
_NOT_CODE = {
    "windows",
    "program files",
    "program files (x86)",
    "programdata",
    "appdata",
    "library",
    "applications",
    "node_modules",
    "$recycle.bin",
    "system volume information",
    "perflogs",
    "recovery",
    "msocache",
    "onedrivetemp",
}


def _folders(path: str) -> list[str]:
    try:
        with os.scandir(path) as it:
            return sorted(
                (
                    e.path
                    for e in it
                    if e.name.lower() not in _NOT_CODE
                    and not e.name.startswith((".", "$"))
                    and e.is_dir(follow_symlinks=False)
                    and not P.is_door(e)
                    and not P.is_synced(e.path)
                ),
                key=str.lower,
            )
    except OSError:
        return []


def near(places: list[str] | None = None, long: float = LONG) -> list[dict]:
    """Repositories where people keep them: in the user folder and on the drive of the system, at most three folders deep. The last used first."""
    if places is None:
        home = str(Path.home())
        places = [home, os.path.splitdrive(home)[0] + os.sep] if P.WINDOWS else [home]
    until, found, seen = time.monotonic() + long, {}, set()
    todo = [(p, 0) for p in places]
    for path, deep in todo:  # it grows, so those nearest to the top come first
        if time.monotonic() > until:
            break
        if (key := os.path.normcase(path)) in seen:
            continue
        seen.add(key)
        dot = os.path.join(path, ".git")
        if os.path.isdir(dot) and not P.is_link(dot) and not git.refused(path):
            last = 0.0
            for name in ("logs/HEAD", "HEAD"):
                try:
                    last = max(last, os.stat(os.path.join(dot, name)).st_mtime)
                except OSError:
                    continue
            found[key] = {"path": path, "name": os.path.basename(path.rstrip("/\\")) or path, "last": last}
        if deep < 3:
            todo += [(p, deep + 1) for p in _folders(path)]
    return sorted(found.values(), key=lambda r: -r["last"])


def _loose(folder: Path) -> tuple[int, int]:
    n = size = 0
    try:
        with os.scandir(folder) as it:
            for e in it:
                if n > 50_000:
                    break
                if e.is_file(follow_symlinks=False) and not e.name.startswith(".") and e.name.lower() != "desktop.ini":
                    n, size = n + 1, size + e.stat(follow_symlinks=False).st_size
    except OSError:
        pass
    return n, size


def _size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def _names(some: list[str]) -> str:
    return " and ".join(some) if len(some) < 3 else ", ".join(some[:2]) + f" and {len(some) - 2:,} more"


def glance(places: list[str] | None = None) -> list[dict]:
    """What there is to say about this computer without a scan, what needs somebody the most first."""
    out = []

    def say(level: int, number: str, title: str, says: str, button: str, **go: str) -> None:
        out.append({"level": level, "number": number, "title": title, "says": says, "button": button, "go": go})

    known, health = code(), work.load("health") or {}
    if known["cards"]:
        top, more = known["cards"][0], len(known["cards"]) - 1
        say(
            1,
            top["number"],
            top["title"],
            f"In {_names([r['name'] for r in known['repos']])}"
            + (f", and {steps.many(more, 'more thing')} to look at." if more else "."),
            "Go on with my code",
            to="code",
        )
    elif found := near(places):
        lately = sum(time.time() - r["last"] < MONTH for r in found)
        say(
            1,
            f"{len(found):,}",
            "code repository is here" if len(found) == 1 else "code repositories are here",
            (f"{lately:,} used this month. " if lately else "")
            + "See what was written twice, what nobody uses and what can hide a mistake.",
            "Look through my code",
            to="code",
        )
    drives = []
    for d in P.drives():
        try:
            drives.append((shutil.disk_usage(d), d))
        except OSError:
            continue
    for u, d in sorted(drives, key=lambda x: x[0].free):
        if u.total > 8e9 and u.used / u.total >= FULL and u.total - u.used < ROOM:
            say(
                0 if u.used / u.total >= 0.97 else 2,
                f"{100 * u.used // u.total}%",
                f"of {d} is full",
                f"{_size(u.total - u.used)} left. See what takes the room, and what is there twice.",
                "See what fills it",
                to="place",
                path=d,
            )
    for name in ("Downloads", "Desktop"):
        folder = Path.home() / name
        n, size = _loose(folder) if folder.is_dir() and not P.is_synced(str(folder)) else (0, 0)
        if n >= MESSY:
            say(
                3,
                f"{n:,}",
                f"loose files {'in' if name == 'Downloads' else 'on'} your {name}",
                f"{_size(size)} in all. Get a plan for where each one could go.",
                "Sort them",
                to="place",
                path=str(folder),
            )
    now = [x for x in health.get("found") or [] if x["level"] == "act"]
    if now and time.time() - health["at"] < 86_400:
        say(
            0,
            f"{len(now):,}",
            "thing needs you on this computer" if len(now) == 1 else "things need you on this computer",
            now[0]["title"] + ".",
            "Show me",
            to="pc",
        )
    elif not health:
        say(
            4,
            "?",
            "Is this computer all right?",
            "Its drives, its memory, and what starts with it. It takes about a minute.",
            "Check it",
            to="pc",
        )
    return sorted(out, key=lambda x: x["level"])[:7]


def everything(
    repos: list[dict],
    products: bool,
    progress: Callable = lambda **_: None,
    cancelled: Callable[[], bool] = lambda: False,
) -> dict:
    """One look for all of work mode: what was written twice, the tools, and the code debt."""
    work.find(repos, products, progress, cancelled)
    tools.look(repos, progress, cancelled)
    return {"cards": len(code()["cards"])}


def code() -> dict:
    """What to do first about the code that was looked at last."""
    same, debt, cards = work.load("found"), work.load("debt"), []
    if same and any("do" not in s for s in same["same"]):
        same = None  # an older version saw it, and could not say what to do
    if (
        same
        and debt
        and len(
            {
                frozenset(
                    (
                        os.path.normcase(r["path"]),
                        r["version"].removeprefix("refs/remotes/").removeprefix("refs/heads/"),
                    )
                    for r in x["repos"]
                )
                for x in (same, debt)
            }
        )
        > 1
    ):  # two looks at other code: the last one counts
        same, debt = (same, None) if same["at"] > debt["at"] else (None, debt)
    repos = (same or debt or {"repos": []})["repos"]

    def add(kind: str, number: int, one: str, more: str, why: str, go: list[str], run: str) -> None:
        cards.append(
            {
                "kind": kind,
                "number": f"{number:,}",
                "title": one if number == 1 else more,
                "why": why,
                "go": go,
                "run": run,
            }
        )

    count: dict[str, int] = {}
    if debt:
        reports.shown(debt)  # what another check found may allow some of it
        count = (
            {k: len(debt.get(k, [])) for k in ("unused", "tested")}
            | {"only": sum(x[1] == "only" for f in debt["off"] for x in f["at"])}
            | {k: sum(len(f["at"]) for f in debt.get(k, []) if not f.get("script")) for k in ("silent", "tangle")}
        )
    if n := count.get("only"):
        add(
            "off",
            n,
            "“only” was left in a test",
            "times “only” was left in a test",
            "While it is there, the other tests of that file never run, and nothing says so.",
            ["debt", "off"],
            "gmst job off",
        )
    if n := count.get("silent"):
        add(
            "silent",
            n,
            "place where an error goes unheard",
            "places where an error goes unheard",
            "Something can go wrong there, and nobody is told. The ones that matter the most are on top.",
            ["debt", "silent"],
            "gmst job silent",
        )
    if same and (less := sum(s["do"]["before"] - s["do"]["after"] for s in same["same"])) > 0:
        stay = sum(s["do"].get("tests", 0) - len(s["do"].get("twice", [])) for s in same["same"])
        add(
            "same",
            less,
            "line or so is a copy and could go",
            "lines or so are copies and could go",
            f"{steps.many(len(same['same']), 'set')} of files that share code."
            + (f" {stay:,} tests in them stay." if stay else ""),
            ["code", "same"],
            "gmst job same",
        )
    if n := count.get("unused"):
        add(
            "unused",
            n,
            "thing that nobody uses",
            "things that nobody uses",
            f"{steps.many(sum(x['all'] for x in debt['unused']), 'line')} in all. Remove one, run the tests, and go on with the next.",
            ["debt", "unused"],
            "gmst job unused",
        )
    if same and same["helpers"]:
        add(
            "helpers",
            same["all"]["helpers"],
            "function was written again",
            "functions were written again",
            "One of each could serve all. When they are the same word for word, it can make the change on a branch.",
            ["code", "helpers"],
            "gmst job helpers",
        )
    if same and same.get("twice"):
        add(
            "twice",
            same["all"]["twice"],
            "job may be done twice",
            "jobs may be done twice",
            "In other code, by somebody who did not know of the first one. Read both, and keep the best.",
            ["code", "twice"],
            "gmst job twice",
        )
    if n := count.get("tested"):
        add(
            "tested",
            n,
            "thing that only tests use",
            "things that only tests use",
            "The product does not run them: something was never connected, or they can go with their tests.",
            ["debt", "tested"],
            "gmst job tested",
        )
    if n := count.get("tangle"):
        add(
            "tangle",
            n,
            "function that is hard to follow",
            "functions that are hard to follow",
            "Many turns inside each other. Take one apart when you have to be there anyway.",
            ["debt", "tangle"],
            "gmst job tangle",
        )
    return {
        "repos": [{"path": r["path"], "name": r["name"]} for r in repos],
        "at": max((x["at"] for x in (same, debt) if x), default=0),
        "cards": cards,
        "missing": [k for k, x in (("same", same), ("debt", debt)) if not x],
        "files": sum(same["counts"].values()) if same else 0,
    }
