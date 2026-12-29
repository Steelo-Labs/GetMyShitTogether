"""What a person decides about files, for the command line: which copy stays, where a file goes, what a folder is called and how to sort.

The page has buttons for the same things. Nothing here moves a file: each choice only changes the plan, and gmst plan makes it again.
"""

from __future__ import annotations

import os
import re
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

from . import dupes, learn, plan, recipe
from . import paths as P
from .store import Store

STAY, SET_ASIDE = "stay", "clear"
MANY = 5000  # files in one go


def inside(store: Store, said: str) -> str:
    """A path as the index has it. A person may give the whole path, or one with the slashes of Windows."""
    if os.path.isabs(said):
        try:
            said = str(Path(os.path.abspath(said)).relative_to(store.root))
        except ValueError:
            raise ValueError(f"{said} is not in {store.root}.") from None
    said = said.replace("\\", "/") if os.sep == "\\" else said
    return said.removeprefix("./").strip("/")


def _set(sets: list[dict], path: str) -> dict:
    if not (g := next((g for g in sets if path in (g["keep"], *g["extra"], *g["also"])), None)):
        raise ValueError(f"{path} has no copies that were found. The path is as in the list of gmst dupes.")
    return g


def show(store: Store, folder: str = "", after: bool = False) -> dict:
    """What is right inside a folder, the biggest first, now or as it would be after the plan."""
    at, sums = inside(store, folder), {}
    for t in plan.treemap(store, "after" if after else "now", at, limit=10**9)["tiles"]:
        one = sums.setdefault(t["after" if after else "now"][0], {"files": 0, "bytes": 0, "kinds": Counter()})
        one["files"] += t["n"]
        one["bytes"] += t["bytes"]
        one["kinds"][t["kind"]] += t["bytes"]
    rows = [
        {
            "name": k or "(files right in it)",
            "files": v["files"],
            "bytes": v["bytes"],
            "most": v["kinds"].most_common(1)[0][0],
        }
        for k, v in sums.items()
    ]
    rows.sort(key=lambda r: (-r["bytes"], r["name"]))
    if at and not rows:
        raise ValueError(f"There is no {at} in the last scan, or it is empty.")
    return {
        "folder": at,
        "after": after,
        "files": sum(r["files"] for r in rows),
        "bytes": sum(r["bytes"] for r in rows),
        "in_it": rows,
    }


def copies(store: Store, find: str = "") -> dict:
    """The sets of copies: which one stays, which are set aside, and which stay because somebody named their folder."""
    every = dupes.groups(store)
    stay = {r[0] for r in store.rows("SELECT path FROM overrides WHERE folder=?", [STAY])}
    some = [g for g in every if any(find.lower() in p.lower() for p in (g["keep"], *g["extra"], *g["also"]))]
    gone = [g["size"] for g in every for p in g["extra"] if p not in stay]
    return {
        "sets": [
            {
                "keep": g["keep"],
                "size": g["size"],
                "set_aside": [p for p in g["extra"] if p not in stay],
                "stay_too": [*g["also"], *(p for p in g["extra"] if p in stay)],
            }
            for g in some
        ],
        "total": len(every),
        "copies_set_aside": len(gone),
        "bytes_set_aside": sum(gone),
        "folders": dupes.places(every),
    }


def keep(store: Store, said: list[str]) -> None:
    """These stay, and the other copies of the same file are set aside."""
    sets, by = dupes.groups(store), {}
    for p in (inside(store, s) for s in said):
        g = _set(sets, p)
        by.setdefault(g["keep"], (g, []))[1].append(p)
    for g, mine in by.values():
        dupes.keep(store, [g["keep"], *g["extra"], *g["also"]], list(dict.fromkeys(mine)))
    store.set("stale", True)


def _state(store: Store) -> dict[str, list]:
    """What is chosen for each file that somebody or a rule chose for: is it the one that is kept, its folder, and was that by a rule."""
    kept, went, rule = (
        {r[0] for r in store.rows("SELECT path FROM keepers")},
        dict(tuple(r) for r in store.rows("SELECT path,folder FROM overrides")),
        set(store.get("by_rule") or []),
    )
    return {p: [p in kept, went.get(p), p in rule] for p in kept | set(went) | rule}


def keep_in(store: Store, folder: str) -> int:
    folder, was = inside(store, folder), _state(store)
    sets = [[g["keep"], *g["extra"], *g["also"]] for g in dupes.groups(store)]
    some = [every for every in sets if any(p.startswith(folder + "/") for p in every)]
    if not some:
        raise ValueError(f"No set of copies has one in {folder}.")
    dupes.keep_in(store, folder)
    now = _state(store)
    store.set("keep_in", [{p: [was.get(p), now.get(p)] for p in every} for every in some])
    store.set("stale", True)
    return len(some)


def keep_in_back(store: Store) -> int:
    """Each set as it was before the last --keep-in. A set where somebody chose something since stays as it is now. Says how many of those there are."""
    if not (sets := store.get("keep_in")):
        raise ValueError("There is no --keep-in to take back.")
    now, rule = _state(store), set(store.get("by_rule") or [])
    ours = [s for s in sets if all(now.get(p) == then for p, (_, then) in s.items())]
    with store.db as db:
        for p, (was, _) in (x for s in ours for x in s.items()):
            kept, folder, by_rule = was or [False, None, False]
            db.execute("DELETE FROM keepers WHERE path=?", (p,))
            db.execute("DELETE FROM overrides WHERE path=?", (p,))
            if kept:
                db.execute("INSERT INTO keepers VALUES(?)", (p,))
            if folder:
                db.execute("INSERT INTO overrides VALUES(?,?)", (p, folder))
            rule = rule | {p} if by_rule else rule - {p}
    store.set("by_rule", sorted(rule))
    store.set("keep_in", None)
    store.set("stale", True)
    return len(sets) - len(ours)


def folder_id(store: Store, said: str) -> str:
    """The folder of the recipe that a person means: by its id, its path, or the last part of that when only one ends so."""

    def bare(path: str) -> str:  # “Tax and pay/{year}” is Tax and pay to a person
        return re.sub(r"(/\{[^/]*\})+$", "", path.replace("\\", "/").strip("/").lower())

    every, low = plan.current_recipe(store)["folders"], bare(said)
    for some in (
        [f for f in every if low in (f["id"].lower(), bare(f["path"]))],
        [f for f in every if bare(f["path"]).rsplit("/", 1)[-1] == low],
    ):
        if len(some) == 1:
            return some[0]["id"]
    raise ValueError(f"There is no folder {said} in this plan. It has: {', '.join(f['path'] for f in every)}")


def _files(store: Store, said: Iterable[str]) -> list[str]:
    """The files that are meant. A folder stands for all in it that the plan would move."""
    out: list[str] = []
    for s in said:
        p = inside(store, s)
        if store.rows("SELECT 1 FROM files WHERE path=? UNION SELECT 1 FROM moves WHERE src=? LIMIT 1", [p, p]):
            out.append(p)
        elif some := [
            r[0]
            for r in store.rows(
                "SELECT src FROM moves WHERE src>? AND src<? AND job IN ('tidy','review')", [p + "/", p + "0"]
            )
        ]:
            out += some
        else:
            raise ValueError(f"{p} is not a file of the last scan, and no folder with files that would move.")
    if len(out) > MANY:
        raise ValueError(f"That is {len(out):,} files. At most {MANY:,} in one go.")
    return list(dict.fromkeys(out))


def place(store: Store, said: list[str], folder: str | None) -> int:
    """Put these files in this folder of the plan, leave them where they are, or (None) let the plan decide again. Others like them follow, unless that was switched off."""
    to = folder if folder in (None, STAY, SET_ASIDE) else folder_id(store, folder)
    if to is None:  # a choice can also be taken back when its file is not there any more
        chosen = {r[0] for r in store.rows("SELECT path FROM overrides UNION SELECT path FROM spent")}
        want = [inside(store, s) for s in said]
        paths = sorted(p for p in chosen if any(p == w or p.startswith(w + "/") for w in want))
        if not paths:
            raise ValueError("Nothing was chosen by hand for that.")
    else:
        paths = _files(store, said)
    with store.db as db:
        for table in ("overrides", "spent"):
            db.executemany(f"DELETE FROM {table} WHERE path=?", [(p,) for p in paths])
        if to:
            db.executemany("INSERT INTO overrides VALUES(?,?)", [(p, to) for p in paths])
    learn.taken_back(store, paths)
    store.set("stale", True)
    return len(paths)


def chosen(store: Store) -> dict:
    """What was decided by hand here, and what other drives have to teach."""
    names = {f["id"]: f["path"] for f in plan.current_recipe(store)["folders"]} | {
        STAY: "stays where it is",
        SET_ASIDE: P.CLEAR,
    }
    return {
        "files": [
            {"path": r[0], "folder": names.get(r[1], r[1])}
            for r in store.rows(
                "SELECT path,folder FROM overrides UNION SELECT path,folder FROM spent WHERE path NOT IN (SELECT path FROM overrides) ORDER BY path"
            )
        ],
        "from_other_drives": [{k: x[k] for k in ("root", "path", "drive", "place")} for x in learn.elsewhere(store)],
    }


def unlearn(store: Store, said: str) -> int:
    """Learn nothing more from this file of another drive."""
    some = [
        x
        for x in learn.elsewhere(store)
        if said.replace("\\", "/").strip("/") in (x["path"], f"{x['root']}/{x['path']}".replace("\\", "/").strip("/"))
    ]
    if not some:
        raise ValueError(f'No other drive teaches from {said}. The list: gmst place "{store.root}"')
    for x in some:
        learn.forget(x["root"], x["path"])
    store.set("stale", True)
    return len(some)


def folders(store: Store) -> dict:
    """The folders of the plan, and the folders within them that it made up itself."""
    every = plan.summary(store)
    return {
        "recipe": every["recipe"],
        "recipes": [{k: r[k] for k in ("id", "name", "about")} for r in recipe.built_in()],
        "folders": [
            {
                "id": f["id"],
                "path": f["path"],
                "files": f["n"],
                "bytes": f["bytes"],
                "groups": [{k: g[k] for k in ("key", "folder", "name", "n")} for g in plan.groups(store, f["id"])],
            }
            for f in every["folders"]
        ],
    }


def name(store: Store, pair: str) -> None:
    key, eq, new = pair.rpartition("=")
    if not eq or not key or not new:
        raise ValueError("Write it as KEY=NAME, with the key from gmst folders.")
    plan.name_group(store, key, new)
    store.set("stale", True)


def flat(store: Store, key: str, on: bool) -> None:
    plan.name_group(store, key, None, flat=on)
    store.set("stale", True)


ABOUT = {
    "scope": "all: also whole folders with a name in Downloads and the like. loose: only loose files",
    "dupes": "set extra copies aside",
    "review": "gather files that it cannot place in _Review",
    "scans": "read scans and photos of papers",
    "split": "make folders within folders, by day, client and the like",
    "learn": "a file that you placed is an example for others",
    "share": "examples count on your other drives too",
    "model_url": "a model server on this computer, or empty",
    "model": "which model it has to use",
}


def settings(store: Store, pairs: list[str]) -> dict:
    """Read or change how to sort. on and off, or a word."""
    now, new = plan.settings(store), {}
    for pair in pairs:
        k, eq, v = pair.partition("=")
        if not eq or k not in plan.DEFAULTS:
            raise ValueError(f"Write it as NAME=VALUE. The names are: {', '.join(plan.DEFAULTS)}")
        if isinstance(plan.DEFAULTS[k], bool):
            if v.lower() not in ("on", "off", "true", "false"):
                raise ValueError(f"{k} is on or off.")
            new[k] = v.lower() in ("on", "true")
        elif k == "scope" and v not in ("all", "loose"):
            raise ValueError("scope is all or loose.")
        else:
            new[k] = v
    if new:
        store.set("settings", plan.checked(now | new))
        store.set("stale", True)
    return plan.settings(store)
