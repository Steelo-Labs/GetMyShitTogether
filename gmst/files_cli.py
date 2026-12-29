"""The commands about files and this computer."""

from __future__ import annotations

import sys
from pathlib import Path

from . import alike, byhand, clear, dupes, free, health, mess, mover, plan, recipe, table, tools, where, work
from . import scan as scanner
from .options import PARTS
from .say import as_data, clean, size, sure
from .store import Store


def _pc(a, line) -> int:
    got = health.look(line)
    line.end()
    if a.json:
        as_data(got)
        return 0
    for level, title in (
        ("act", "DO THIS NOW"),
        ("look", "WORTH A LOOK"),
        ("good", "FINE"),
        ("unknown", "COULD NOT BE TOLD"),
    ):
        some = [x for x in got["found"] if x["level"] == level]
        if some:
            print(f"\n{title}")
        for x in some:
            print(f"  {x['title']}" + (f": {x['says']}" if x["says"] else ""))
            if x["todo"]:
                print(f"    {x['todo']}")
            for m in x["more"] if level in ("act", "look") else []:
                print("      " + "".join(c if c.isprintable() else "\ufffd" for c in m))
    return 0


def _found(rows: list[dict], as_json: bool) -> int:
    if as_json:
        as_data(rows)
    for r in rows if not as_json else []:
        gone = "" if r.get("exists", True) else "   (not there any more)"
        n = f"{r['files']:,} files, " if (r.get("files") or 1) > 1 else ""
        print(f"{r['path']}{gone}")
        about = (
            n
            + (f"last changed {r['changed'][:10]}" if r.get("changed") else "")
            + (f", was {r['was']}" if r.get("was") else "")
        )
        print(f"    {about.strip(' ,')}")
    if not rows and not as_json:
        print("Nothing found. It may be on a drive that was not scanned.")
    return 0 if rows else 1


def _mess(r: dict, as_json: bool, line) -> int:
    line.end()
    if as_json:
        as_data(r)
        return 0
    for g in r["groups"]:
        print(f"\n{g['title']}: {size(g['bytes'])}\n{g['about']}")
        for x in g["items"]:
            print(f"  {'' if x['whole'] else 'at least '}{size(x['size'])}  {x['name']}  {x['path']}")
            if x["folders"]:
                print(f"      {x['folders']:,} folders in there whose name begins with “garbage-”. Leave the others.")
            for note in (
                x["about"],
                x["when"],
                x["moved"] and f"Your settings point to {x['moved']} now.",
                x["command"] and f"To clear it: {x['command']}",
            ):
                if note:
                    print(f"      {note}")
    if r["left"]:
        print("\nLeft out:")
        for x in r["left"]:
            print(f"  {'' if x['whole'] else 'at least '}{size(x['size'])}  {x['name']}  {x['path']}\n      {x['why']}")
    print(
        f"\n{size(r['bytes'])} of known developer leftovers. Nothing was changed: clearing them is up to you."
        if r["n"]
        else "\nNothing to suggest."
    )
    return 0


def _free(a, line) -> int:
    """What developer tools can make again: show it, set it aside, or put it back."""
    if a.back:
        there = free.waiting() if a.back == "all" else free.last()
        r: dict = {"folders": 0, "skipped": []}
        for w in there:
            one = free.back(w["root"], w["run"], line)
            r = {"folders": r["folders"] + one["folders"], "skipped": r["skipped"] + one["skipped"]}
        line.end()
        print(
            f"Put back {r['folders']:,} {'folder' if r['folders'] == 1 else 'folders'}."
            if there
            else "Nothing to put back."
        )
        for s in r["skipped"]:
            print(f"  left alone: {s['path']} ({s['why']})")
        if r["skipped"] and a.back != "all":
            print("To put back what earlier moves set aside too: gmst free --back all")
        return 1 if r["skipped"] else 0
    if a.picked:
        found = work.load("free") or {"items": []}
        by = {x["no"]: x for x in found["items"]}
        try:
            picked = (
                found["items"]
                if a.picked == ["all"]
                else [by[int(k)] for part in a.picked for k in part.split(",") if k]
            )
        except (ValueError, KeyError):
            print("There is no such number on the list. Look again with: gmst free", file=sys.stderr)
            return 2
        picked = list({x["key"]: x for x in picked}.values())
        if not picked:
            print("There is nothing on the list. Look first with: gmst free <folder>", file=sys.stderr)
            return 2
        told = a.folders
        if told is None:
            for x in picked:
                print(f"  {size(x['frees']):>9}  {x['path']}")
            try:
                what = "this folder" if len(picked) == 1 else f"these {len(picked)} folders"
                told = int(input(f"Type {len(picked)} to move {what} to _SetAside: "))
            except (ValueError, EOFError):
                told = -1
        if told != len(picked):
            print("Nothing was moved: that is not the number of folders.", file=sys.stderr)
            return 2
        r = free.set_aside([x["key"] for x in picked], line)
        line.end()
        for p in r["places"]:
            print(
                f"Moved {p['folders']:,} {'folder' if p['folders'] == 1 else 'folders'} to {p['to']}. That frees no space yet: at least {size(p['frees'])} comes back when you empty it."
            )
        for s in r["skipped"]:
            print(f"  left alone: {s['path']} ({s['why']})")
        if r["folders"]:
            print("To put the last ones back: gmst free --back")
        return 1 if r["skipped"] else 0
    folders = [str(scanner.real(p)) for p in a.path] or free.discover(line)
    found = free.find(folders, line)
    line.end()
    if a.json:
        as_data(found)
        return 0
    sums = free.summary(found)
    for g in sums["groups"]:
        some = [x for x in found["items"] if x["group"] == g["id"]]
        print(f"\n{g['title']}: {size(g['frees'])}\n{g['about']}")
        for x in some[: a.most]:
            print(
                f"  {x['no']:>4}  {size(x['frees']):>9}  {x['path']}"
                + (f"  (not touched for {x['days']:,} days)" if x["days"] else "")
            )
        if len(some) > a.most:
            print(f"        and {len(some) - a.most:,} more. --most {len(some)} shows them all.")
    if found["left"]:
        print(f"\nLeft out: {len(found['left']):,}")
        for x in found["left"][: a.most]:
            print(f"        {size(x['size']):>9}  {x['path']}\n                   {x['why']}")
    if found["small"][0]:
        print(f"\n{found['small'][0]:,} smaller ones, {size(found['small'][1])} together, are not on the list.")
    if not found["all"]:
        print("\nIt ran out of time before it had seen every folder. Give it fewer folders to see the rest.")
    print(
        f"\n{size(sums['frees'])} in {len(found['items']):,} folders. Nothing was changed.\nTo set some aside: gmst free --move 1,2 (or: --move all). You can put them back."
        if found["items"]
        else "\nNothing to suggest."
    )
    return 0


def _again(a) -> str:
    return f"Nothing has moved. See what it changes: gmst plan {tools.quoted(a.path)}"


def _show(a, store: Store, line) -> int:
    d = byhand.show(store, a.folder, a.after)
    if a.json:
        return as_data(d)
    print(
        clean(
            f"{d['folder'] or store.root}{', after the plan' if a.after else ''}: {d['files']:,} files, {size(d['bytes'])}"
        )
        + "\n"
    )
    for r in d["in_it"][: a.most]:
        print(clean(f"  {size(r['bytes']):>8}  {r['files']:>9,}  {r['name']}  (mostly {r['most']})"))
    if len(d["in_it"]) > a.most:
        print(f"  … and {len(d['in_it']) - a.most:,} more. --most {len(d['in_it'])} shows them all.")
    return 0


def _dupes(a, store: Store, line) -> int:
    if a.back:
        if left := byhand.keep_in_back(store):
            print(
                f"{left:,} {'set stays' if left == 1 else 'sets stay'} as now, because you chose something for {'it' if left == 1 else 'them'} since.",
                file=sys.stderr,
            )
    if a.keep:
        byhand.keep(store, a.keep)
    if a.keep_in:
        n = byhand.keep_in(store, a.keep_in)
        if not a.json:
            print(f"In {n:,} sets the copy in that folder stays now. To take that back: --back")
    d = byhand.copies(store, a.find)
    if a.json:
        return as_data(d)
    if a.back or a.keep or a.keep_in:
        print(f"{d['copies_set_aside']:,} copies would go to _Duplicates, {size(d['bytes_set_aside'])}. {_again(a)}")
        return 0
    for g in d["sets"][: a.most]:
        print("\n" + clean(f"{size(g['size'])}  stays: {g['keep']}"))
        for p in g["stay_too"]:
            print(clean(f"        stays too: {p}"))
        for p in g["set_aside"]:
            print(clean(f"        set aside: {p}"))
    if len(d["sets"]) > a.most:
        print(f"\n… and {len(d['sets']) - a.most:,} more sets. --most {len(d['sets'])} shows them all.")
    print(
        f"\n{len(d['sets']):,} sets{' with that in a path' if a.find else ''}. {d['copies_set_aside']:,} copies would go to _Duplicates, {size(d['bytes_set_aside'])}."
    )
    if d["sets"]:
        print("To keep another copy: --keep FILE. To keep what is in one folder, everywhere: --keep-in FOLDER")
        if d["folders"]:
            print(clean(f"  With the most copies: {', '.join(x['folder'] for x in d['folders'][:5])}"))
    return 0


def _place(a, store: Store, line) -> int:
    if a.unlearn:
        byhand.unlearn(store, a.unlearn)
    if a.file:
        if bool(a.to) + a.stay + a.back != 1:
            raise ValueError(
                "Say where it goes: --in FOLDER, --stay to leave it where it is, or --back to let the plan decide."
            )
        n = byhand.place(store, a.file, a.to or (byhand.STAY if a.stay else None))
        if a.json:
            return as_data({"files": n})
        print(f"{n:,} {'file' if n == 1 else 'files'}. {_again(a)}")
        return 0
    if a.to or a.stay or a.back:
        raise ValueError("Say which file: gmst place PATH FILE --in FOLDER")
    d = byhand.chosen(store)
    if a.json:
        return as_data(d)
    for x in d["files"]:
        print(clean(f"  {x['path']}  ->  {x['folder']}"))
    if d["from_other_drives"]:
        print("\nLearned from your other drives:")
        for x in d["from_other_drives"]:
            print(clean(f"  {x['drive']}: {x['path']}  ->  {x['place']}"))
        print("To learn nothing more from one: --unlearn FILE")
    if not d["files"]:
        print("You did not choose a place for any file here yet.")
    return 0


def _folders(a, store: Store, line) -> int:
    for pair in a.name:
        byhand.name(store, pair)
    for on, keys in ((True, a.flat), (False, a.back)):
        for key in keys:
            byhand.flat(store, key, on)
    d = byhand.folders(store)
    if a.json:
        return as_data(d)
    for f in (f for f in d["folders"] if f["files"]):
        print(clean(f"{f['files']:>8,}  {size(f['bytes']):>8}  {f['path']}  [{f['id']}]"))
        for g in f["groups"]:
            print(clean(f"{g['n']:>12,}      {g['name']}  [{g['key']}]"))
    if empty := [f["path"] for f in d["folders"] if not f["files"]]:
        print("\n" + clean(f"Nothing goes here yet: {', '.join(empty)}"))
    print(
        "\n"
        + clean(
            f"These are of the recipe {d['recipe']}. Others: {', '.join(r['id'] for r in d['recipes'])}. To use one: gmst plan {tools.quoted(a.path)} --recipe NAME"
        )
    )
    if a.name or a.flat or a.back:
        print(_again(a))
    return 0


def _settings(a, store: Store, line) -> int:
    d = byhand.settings(store, a.set)
    if a.json:
        return as_data(d)
    for k, v in d.items():
        print(clean(f"  {k + '=' + ({True: 'on', False: 'off'}.get(v, v) or '(none)'):<22}  {byhand.ABOUT[k]}"))
    if a.set:
        print(_again(a))
    return 0


def _report(result: dict, verb: str) -> int:
    print(f"{verb} {result['moved']:,} files. Skipped {len(result['skipped']):,}.")
    for s in result["skipped"][:20]:
        print(f"  left alone: {s['path']} ({s['why']})")
    if len(result["skipped"]) > 20:
        print(f"  … and {len(result['skipped']) - 20:,} more")
    return 1 if result["skipped"] else 0


def _scan(a, store: Store, line) -> int:
    store.set("plan", None)
    r = scanner.scan(store, line, quick=a.quick)
    dupes.find(store, line)
    line.end()
    g = dupes.groups(store)
    if a.json:
        return as_data(r | {"copies": sum(len(x["extra"]) for x in g), "copies_bytes": sum(x["waste"] for x in g)})
    print(f"{r['files']:,} files, {size(r['bytes'])}. {r['units']:,} projects and apps stay whole.")
    print(f"{sum(len(x['extra']) for x in g):,} extra copies take {size(sum(x['waste'] for x in g))}.")
    if a.quick and not r["quick"]:
        print("The drive's own list could not be read, so every folder was opened instead.")
    elif not a.quick and store.root.parent == store.root and table.can(store.root):
        print("Next time, --quick lists a whole drive much faster. Windows asks for your permission.")
    if r["unreadable"]:
        print(f"{r['unreadable']:,} places could not be read.")
    return 0


def _plan(a, store: Store, line) -> int:
    if a.recipe:
        store.set("recipe", recipe.load(a.recipe))
    opts = plan.settings(store)
    opts |= {
        k: v
        for k, v in (
            ("scans", a.scans),
            ("model_url", a.model_url),
            ("model", a.model),
            ("scope", "loose" if a.loose_only else None),
        )
        if v is not None
    }
    store.set("settings", opts)
    r = plan.make(store, line)
    line.end()
    p = plan.summary(store)
    if a.json:
        return as_data(
            p
            | (
                {
                    "every_move": [
                        dict(m) for m in store.rows("SELECT src,dst,job,conf,why,size,n FROM moves ORDER BY dst")
                    ]
                }
                if a.full
                else {}
            )
        )
    print(f"{p['moves']:,} of {p['files']:,} files would move.\n")
    for f in p["folders"]:
        if f["n"]:
            print(f"  {f['n']:>7,}  {size(f['bytes']):>8}  {f['path']}")
    print(f"  {p['dupes']['n']:>7,}  {size(p['dupes']['bytes']):>8}  _Duplicates")
    print(f"  {p['review']['n']:>7,}  {size(p['review']['bytes']):>8}  _Review")
    print(f"  {p['clear']['n']:>7,}  {size(p['clear']['bytes']):>8}  _SetAside")
    offers = clear.offers(store)
    if left := sum(g["bytes"] for g in offers["groups"]) - offers["discard"]["bytes"] - offers["keep"]["bytes"]:
        print(f"\nYou may not need another {size(left)}. To see it: gmst clear {tools.quoted(a.path)}")
    if a.full:
        for m in store.rows("SELECT src,dst,why FROM moves ORDER BY dst"):
            print(f"{m['src']}  →  {m['dst']}  ({m['why']})")
    if r["problem"]:
        print(r["problem"], file=sys.stderr)
    if r["moves"]:
        print(f"\nPlan {r['id']}. Nothing has moved yet.")
    return 0


def _apply(a, store: Store, line) -> int:
    if store.get("plan") is None or plan.is_stale(store):
        raise ValueError("There is no plan, or it is out of date because something changed. Run gmst plan first.")
    parts = tuple(PARTS[x] for x in a.only) if a.only else mover.PARTS
    n = sum(m["n"] for m in mover.planned(store, parts))
    if not n:
        raise ValueError("There is no plan with moves in it. Make one with gmst plan.")
    if a.dry_run:
        r = mover.rehearse(store, line, parts=parts)
        line.end()
        if a.json:
            as_data({"ready": r["ready"], "skipped": r["skipped"]})
            return 1 if r["skipped"] else 0
        return _report({"moved": r["ready"], "skipped": r["skipped"]}, "Nothing was moved. Ready to move")
    if a.plan and a.plan != store.get("plan").get("id"):
        raise ValueError("That is the id of another plan. Run gmst plan and read it first.")
    if a.json and not a.plan:
        raise ValueError("--json needs the plan that you read: --plan ID, as gmst plan printed it.")
    if not a.plan and not sure(
        f"Move {n:,} files in {store.root}?", n, f"To say yes without a terminal, add: --plan {store.get('plan')['id']}"
    ):
        return 0
    r = mover.apply(store, line, parts=parts)
    line.end()
    store.set("plan", None)
    if a.json:
        scanner.follow(store, r["went"], [f["path"] for f in r["skipped"]])
        as_data({k: v for k, v in r.items() if k != "went"} | {"journal": str(r["journal"])})
        return 1 if r["skipped"] else 0
    code = _report(r, "Moved")
    print(f"To put them back: gmst undo {tools.quoted(a.path)} {r['run']}\nJournal: {r['journal']}")
    if r["empty"]:
        print(f"{len(r['empty']):,} folders are empty now. They were left in place.")
    scanner.follow(store, r["went"], [f["path"] for f in r["skipped"]])
    return code


def _leave(a, store: Store, line) -> int:
    for f in a.folder:
        plan.leave_alone(store, f, not a.forget)
        store.set("stale", True)
    if a.json:
        return as_data({"left_alone": plan.alone(store)})
    print(
        "\n".join(["Left alone:", *(f"  {'all of this folder' if f == '.' else f}" for f in plan.alone(store))])
        if plan.alone(store)
        else "No folder is on the list."
    )
    return 0


def _clear(a, store: Store, line) -> int:
    if a.choice:
        clear.choose(store, a.item, None if a.choice == "forget" else a.choice)
        store.set("stale", True)
    o = clear.offers(store, 10**9 if a.json else a.most)
    if a.json:
        return as_data(o)
    for g in o["groups"]:
        print(f"\n{g['title']}: {g['n']:,}, {size(g['bytes'])}\n{g['about']}")
        for x in g["items"]:
            print(f"  {size(x['size']):>8}  {(x['choice'] or '?'):<8} {x['path']}  ({x['why']})")
    print(
        f"\nSet aside so far: {o['discard']['n']:,}, {size(o['discard']['bytes'])}. They go to _SetAside when you run gmst plan and gmst apply."
        if o["groups"]
        else "Nothing to suggest. Make a plan first with gmst plan."
    )
    return 0


def _picked(a, store: Store) -> None:
    """What was chosen on the command line, of the photos that look the same."""
    for f, stays in [*((f, True) for f in a.keep), *((f, False) for f in a.back)]:
        sets, f = alike.groups(store), byhand.inside(store, f)
        if not (g := next((g for g in sets if any(i["path"] == f for i in g["items"])), None)):
            raise ValueError(f"{f} is in no set of photos that look the same.")
        its = [i["path"] for i in g["items"]]
        mine = {byhand.inside(store, x) for x in a.keep}
        alike.choose(store, its, [p for p in its if p in mine] if stays else None)
        store.set("stale", True)


def _alike(a, store: Store, line) -> int:
    _picked(a, store)
    r = store.get("alike") if a.keep or a.back else alike.find(store, line, films=a.films)
    line.end()
    sets = alike.groups(store)
    if a.json:
        return as_data(sets)
    if a.keep or a.back:
        gone = [i for g in sets for i in g["items"] if i["choice"] == "discard"]
        print(f"{len(gone):,} photos would go to _SetAside, {size(sum(i['size'] for i in gone))}. {_again(a)}")
        return 0
    for g in sets[: a.most]:
        print(
            f"\n{'One moment' if g['moment'] else 'Look the same'}, {len(g['items'])} {'films' if g['film'] else 'photos'}"
        )
        for i in g["items"]:
            print(f"  {i['w']:>5} × {i['h']:<5} {size(i['size']):>8}  {i['path']}")
    if len(sets) > a.most:
        print(f"\n… and {len(sets) - a.most:,} more sets. --most {len(sets)} shows them all.")
    print(
        f"\n{r['photos']:,} photos, {len(sets):,} sets that look the same. Nothing moves until you choose: --keep FILE, or look at them: gmst ui {tools.quoted(a.path)}"
    )
    return 0


def _runs(a, store: Store, line) -> int:
    if a.json:
        return as_data(mover.runs(store))
    for r in mover.runs(store):
        print(
            f"{r['run']}  moved {r['moved']:,}  can be put back: {r['undoable']:,}"
            + ("" if r["finished"] else "  (was interrupted)")
        )
    return 0


def _undo(a, store: Store, line) -> int:
    run = Path(a.journal) if a.journal else a.run or next((r["run"] for r in mover.runs(store) if r["undoable"]), None)
    if not run:
        raise ValueError("There is nothing to put back.")
    n = sum(f[3] for f in mover.to_undo(store, run))
    if a.json and not a.run and not a.journal:
        raise ValueError(f"--json needs the run, so that nothing goes back by accident. The last one: {run}")
    if (
        not a.run
        and not a.journal
        and not sure(
            f"Put {n:,} files of the run {run} back?", n, f"To say yes without a terminal, name the run: {run}"
        )
    ):
        return 0
    r = mover.undo(store, run, line)
    line.end()
    scanner.follow(store, r["went"], [f["path"] for f in r["skipped"]])
    clear.forget(store, [back for _, back, _ in r["went"]])
    store.set("plan", None)
    if a.json:
        as_data({k: v for k, v in r.items() if k != "went"})
        return 1 if r["skipped"] else 0
    return _report(r, "Put back")


# Those that look at one drive or folder, and those that need no such place.
COMMANDS = {
    "scan": _scan,
    "plan": _plan,
    "apply": _apply,
    "runs": _runs,
    "undo": _undo,
    "show": _show,
    "dupes": _dupes,
    "place": _place,
    "folders": _folders,
    "settings": _settings,
    "leave": _leave,
    "clear": _clear,
    "alike": _alike,
}
ANYWHERE = {
    "where": lambda a, line: _found(where.find(" ".join(a.what)), a.json),
    "recent": lambda a, line: _found(where.recent(scanner.check_root(a.path) if a.path else None), a.json),
    "mess": lambda a, line: _mess(
        mess.weigh(scanner.real(a.path) if a.path else None, line), a.json, line
    ),  # it only weighs known places, so it may look where nothing is ever sorted
    "free": _free,
    "pc": _pc,
}
