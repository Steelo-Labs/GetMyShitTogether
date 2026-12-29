"""The command line. With no command it opens the app."""

from __future__ import annotations

import argparse
import contextlib
import difflib
import hashlib
import json
import os
import re
import sys
import time
from collections.abc import Callable
from pathlib import Path

from . import (
    __version__,
    added,
    alike,
    before,
    branch,
    byhand,
    clear,
    compare,
    done,
    dupes,
    first,
    fix,
    free,
    front,
    health,
    job,
    keep,
    meaning,
    mess,
    mover,
    plan,
    recipe,
    reports,
    sets,
    steps,
    table,
    tidy,
    tools,
    untangle,
    where,
    work,
)
from . import git as repo
from . import scan as scanner
from .store import Store


def size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {unit}" if unit == "B" or n >= 100 else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.2f} TB"


PARTS = {"copies": "dupe", "folders": "tidy", "unclear": "review", "discards": "clear"}


def _sure(question: str, n: int, other: str = "Run it in a terminal.") -> bool:
    """Typing the number takes a person who read it. A key pressed by accident does not do it."""
    try:
        if not sys.stdin or not sys.stdin.isatty():
            raise EOFError
        answer = input(f"{question} Type {n} to go ahead: ")
    except EOFError:  # Windows calls an empty input a terminal too
        raise ValueError(f"Nobody is here to say yes, so nothing was moved. {other}") from None
    if answer.strip().replace(",", "") == str(n):
        return True
    print("Nothing was moved.")
    return False


def _found(rows: list[dict], as_json: bool) -> int:
    if as_json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
    for r in rows if not as_json else []:
        gone = "" if r.get("exists", True) else "   (not there any more)"
        n = f"{r['files']:,} files, " if (r.get("files") or 1) > 1 else ""
        print(f"{r['path']}{gone}")
        about = n + (f"last changed {r['changed'][:10]}" if r.get("changed") else "") + (f", was {r['was']}" if r.get("was") else "")
        print(f"    {about.strip(' ,')}")
    if not rows and not as_json:
        print("Nothing found. It may be on a drive that was not scanned.")
    return 0 if rows else 1


def _first(a, line) -> int:
    """Where to begin: on this computer, and in the code that was looked at."""
    if a.path:
        repos = [{"path": p, "version": repo.versions(p)[-1 if a.shared else 0]} for d in a.path for p in work.repositories(str(scanner.real(d))) if repo.versions(p)]
        if not repos:
            raise ValueError("There is no git repository in there.")
        first.everything(repos, a.product, line)
        line.end()
    d = first.code()
    here = [] if a.path else first.glance()
    near = first.near()[:20] if not a.path and not d["at"] else []
    run = {"code": "gmst first PATH", "pc": "gmst pc"}
    if a.json:
        print(json.dumps(d | {"computer": [x | {"run": run.get(x["go"]["to"]) or f'gmst scan "{x["go"]["path"]}"'} for x in here], "near": near}, ensure_ascii=False, indent=1))
        return 0
    if here := [x for x in here if x["go"]["to"] != "code" or not d["cards"]]:
        print("THIS COMPUTER")
        for x in here:
            print(clean(f"  {x['number']} {x['title']}. {x['says']}".replace("  ? ", "  ").replace("?.", "?")) + "\n" + clean(f"      {run.get(x['go']['to']) or 'gmst scan ' + chr(34) + x['go']['path'] + chr(34)}"))
        print()
    if near:
        print("REPOSITORIES THAT ARE HERE, the last used first")
        for r in near:
            print(clean(f"  {r['path']}"))
        print("\nLook through some of them: gmst first PATH PATH")
    if d["at"]:
        print(clean(f"YOUR CODE: {', '.join(r['name'] for r in d['repos'])}, seen {time.strftime('%Y-%m-%d', time.localtime(d['at']))}"))
        for n, c in enumerate(d["cards"], 1):
            print(f"\n  {n}. " + "\n     ".join(clean(x) for x in (f"{c['number']} {c['title']}", c["why"], c["run"])))
        if not d["cards"]:
            print("  Nothing to point out.")
        if d["missing"]:
            print("\nNot all of it was looked for yet: gmst first PATH")
    print("\nNothing was changed.")
    return 0


def _code(a, line) -> int:
    if a.path:
        repos = [{"path": p, "version": repo.versions(p)[-1 if a.shared else 0]} for d in a.path for p in work.repositories(str(scanner.real(d))) if repo.versions(p)]
        if not repos:
            raise ValueError("There is no git repository in there.")
        work.find(repos, a.product, line)
        line.end()
    r = work.load("found")
    if not r or any("do" not in s for s in r["same"]):
        raise ValueError("Nothing was looked at yet. Say which repository: gmst code PATH")
    repos = r["repos"]
    if a.set is not None:
        sets._set(a.set)  # is there one with that number?
        text = job.brief(job.pick([job.mark(r)["same"][a.set - 1]["id"]]), full=True)
        print(json.dumps({"set": r["same"][a.set - 1], "task": text}, ensure_ascii=False, indent=1) if a.json else "\n".join(map(clean, text.split("\n"))))
        return 0
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=1))
        return 0
    many = len(repos) > 1

    def name(i: int) -> str:
        f = r["files"][i]
        return "".join(c if c.isprintable() else "\ufffd" for c in (r["repos"][f["repo"]]["name"] + ": " if many else "") + f["path"])
    print(f"{r['counts'].get('test', 0):,} tests and {r['counts'].get('tool', 0):,} scripts and tools" + (f", and {r['counts'].get('product', 0):,} files of the product" if a.product else "") + ".")
    print(f"\nFILES THAT SHARE CODE: {len(r['same']):,} sets, about {sum(s['do']['before'] - s['do']['after'] for s in r['same']):,} lines too many")
    for at, s in enumerate(r["same"][:20], 1):
        d = s["do"]
        print(f"\n  {at}. {clean(d['say'])}. {d['before'] - d['after']:,} lines fewer\n    {name(s['items'][0]['file'])}")
        for i in s["items"][1:6]:
            print(f"    {i['in']:>4.0%} of {name(i['file'])} is in it")
    print(f"\nFUNCTIONS WRITTEN MORE THAN ONCE: {len(r['helpers']):,}")
    for h in r["helpers"][:20]:
        print(f"\n  {' / '.join(h['names'][:3])}, {len(h['places'])} times, {h['again']:,} lines too many")
        for p in h["places"][:5]:
            print(f"    {name(p[0])}:{p[2]}")
    print(f"\nTHE SAME JOB, PERHAPS, IN OTHER CODE: {len(r.get('twice', [])):,}" + ("" if meaning.ready() else ". This needs the language model, which is a part of the downloads"))
    for h in r.get("twice", [])[:20]:
        print(f"\n  {' / '.join(h['names'][:3])}")
        for p in h["places"][:5]:
            print(f"    {name(p[0])}:{p[2]}-{p[3]}")
    print(f"\nMAY BE ABOUT THE SAME THING: {len(r['alike']):,} pairs")
    for p in r["alike"][:20]:
        print(f"\n  {name(p['items'][0])}\n  {name(p['items'][1])}\n    both: {', '.join(w.lstrip('→“=') for w in p['both'])}")
    if trees := r["trees"]:
        print(f"\nOTHER FOLDERS OF THESE REPOSITORIES (WORKTREES): {len(trees):,}")
        for state, text in work.STATES.items():
            some = [t for t in trees if t["state"] == state]
            if some:
                print(f"\n  {text}: {len(some):,}")
            for t in some[:10]:
                when = time.strftime("%Y-%m-%d", time.localtime(t["last"])) if t["last"] else "at an unknown time"
                print(f"    {t['path']}  {t['branch'] or 'no branch'}, last used {when}" + (", locked" if t["locked"] else "") + (", in the middle of a rebase or merge" if t["busy"] else ""))
            if len(some) > 10:
                print(f"    … and {len(some) - 10:,} more. --json has them all.")
        print(f"\n  {work.CARE}")
    if r["silent"]:
        print(f"\nGit did not say which other folders these have: {', '.join(r['silent'])}")
    if r["same"]:
        print("\nTo get one of these done: gmst code --set 1 (which files, which lines, what to do, and when it is done).")
    print("\nNothing was changed. To see them side by side: gmst ui, then Work.")
    return 0


def _pc(a, line) -> int:
    got = health.look(line)
    line.end()
    if a.json:
        print(json.dumps(got, ensure_ascii=False, indent=1))
        return 0
    for level, title in (("act", "DO THIS NOW"), ("look", "WORTH A LOOK"), ("good", "FINE"), ("unknown", "COULD NOT BE TOLD")):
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


def _read(folders: list[str], shared: bool, line, how: str) -> bool:
    """Read the repositories in these folders, or else those that were added on the page."""
    repos = [{"path": p, "version": (repo.main_line(p) if shared else "") or "HEAD"} for f in folders for p in work.repositories(str(scanner.real(f)))] if folders \
        else [{"path": r["path"], "version": r["version"]} for r in work.load("repos", []) if r["on"]]
    if not repos:
        print("There is no git repository in there." if folders else f"There is no list yet. Make one first: {how}", file=sys.stderr)
        return False
    tools.look(repos, line)
    line.end()
    if not work.load("repos"):  # the first look: then the app shows the same ones
        work.save("repos", [{"path": r["path"], "versions": some, "version": own if (own := r["version"].removeprefix("refs/remotes/")) in some else some[0], "on": True} for r in repos if (some := repo.versions(r["path"]))])
    return True


def clean(text: str) -> str:
    return "".join(c if c.isprintable() else "\ufffd" for c in text)


VERDICTS = {"ready": "READY TO LOOK AT", "broke": "DO NOT USE THIS BRANCH", "unsure": "CANNOT TELL", "untested": "NOT TESTED"}


def _commands(a, d: dict) -> tuple[list[dict], list[str]] | None:
    """What --try would run for this plan: the picked ones, and every command as a line to read, with what sets up the folder first."""
    runs = branch.offers(d["repo"], d["commit"])
    picked = [r for r in runs if (r["say"] in a.run or r["id"] in a.run if a.run else r["on"] and not a.no_run)]
    if a.run and (bad := [x for x in a.run if not any(x in (r["say"], r["id"]) for r in runs)]):
        print(clean(f"This repository has no {bad[0]}. It has: {', '.join(r['id'].removeprefix(': ') for r in runs) or 'no tests that were found'}"), file=sys.stderr)
        return None
    firsts = dict.fromkeys((r["first"]["say"], r["first"]["folder"]) for r in picked if r["first"] and not a.no_setup)
    return picked, [say + (f" (in {folder})" if folder else "") for say, folder in [*firsts, *((r["say"], r["folder"]) for r in picked)]]


def _told(do: Callable, a, line) -> int:
    """With --json and --try, a program gets what came of it, and nothing else. What a person reads goes to stderr."""
    if not (a.json and a.attempt):
        return do(a, line)
    with contextlib.redirect_stdout(sys.stderr):
        code = do(a, line)
    if code != 2:
        print(json.dumps(getattr(a, "result", None), ensure_ascii=False, indent=1))  # null: nobody said yes, or there was nothing to try
    return code


def _attempt(a, repos: list[dict], d: dict, line, fixes: bool = False, runs: tuple[list[dict], list[str]] | None = None) -> int:
    """The plan on a branch of its own, with the tests before and after."""
    if not (runs := runs or _commands(a, d)):
        return 2
    picked, says = runs
    print("\nA new branch, in a new folder beside the project. The folder you work in is not touched, and nothing is merged or pushed.")
    for x in says or ["no test"]:
        print(clean(f"  runs there, before and with the change: {x}"))
    if a.yes:  # an agent has no terminal. It says yes to the very plan and commands that it was shown
        if a.yes != d["id"]:
            print(clean(f"The plan is {d['id']} now, and not {a.yes}. Look at it again first."), file=sys.stderr)
            return 2
    elif not _sure(f"Make {len(d['fixes']):,} fixes there?" if fixes else f"Move {len(d['moves']):,} there?", len(d["fixes" if fixes else "moves"]), f"To say yes without a terminal, add: --yes {d['id']}"):
        return 0
    got = branch.attempt(repos, d["repo"], [r["id"] for r in picked], not a.no_setup, line, fixes=fixes)
    line.end()
    a.result = got
    print("\n" + clean(f"{VERDICTS[got['verdict']]}: {got['why']}") + "\n" + clean(f"  branch {got['branch']} in {got['folder']}" if got["branch"] else f"  what was tried is in {got['folder']}"))
    if fixes:
        print(f"  {len(got['fixes']):,} {'fix' if len(got['fixes']) == 1 else 'fixes, one commit for each'}, {sum(f['saves'] for f in got['fixes']):,} lines fewer that say the same" if got["fixes"] else "  no fix stayed")
        for f, said in zip(got["out"], got["left"]):
            print(clean(f"  left out: {f['name']}. {f['why']}"))
            for x in said.split("\n")[-6:] if said else []:
                print(clean(f"    | {x}"))
    for s, said in zip(got["steps"], got["said"]):
        print(clean(f"  {s['say']}: {s['before'] or 'did not run'}" + ("" if fixes and s["setup"] else f" before, {s['after'] or 'did not run'} with the change")))
        for x in said.split("\n")[-15:] if said else []:
            print(clean(f"    | {x}"))
    if got["changed"]:
        print(f"While the commands ran, something else changed in your own repository: {', '.join(got['changed'])}. If that was not you, one of the commands did it.")
    if got["show"]:
        print(f"Every changed line: {got['show']}")
    return 0 if got["verdict"] in ("ready", "untested") else 1


def _fix(a, line) -> int:
    """Functions that were written again, and one place for each."""
    if not (own := _one(str(scanner.real(a.path)))):
        return 2
    version = (repo.main_line(own) if a.shared else "") or "HEAD"
    if a.most < 1:
        print("--most takes 1 or more.", file=sys.stderr)
        return 2
    d = fix.look(own, version, a.most, a.product, line)
    line.end()
    if not (runs := _commands(a, d)):
        return 2
    d["runs"] = runs[1]
    d["id"] = hashlib.sha1("\0".join([d["id"], *runs[1]]).encode()).hexdigest()[:8]  # whoever says yes to it says yes to the commands too
    if a.json and not a.attempt:
        print(json.dumps(d, ensure_ascii=False, indent=1))
        return 0
    if d["fixes"]:
        print(f"\nCAN BE ONE: {len(d['fixes']):,} function{'s' * (len(d['fixes']) != 1)}, {sum(f['saves'] for f in d['fixes']):,} lines" + (f". And {d['more']:,} more after these" if d["more"] else ""))
    for f in d["fixes"]:
        print("\n" + clean(f"  {f['name']}: {f['lines']} lines, in {len(f['at'])} files  ->  {f['keep']}{' (a new file)' if f['new'] else ''}"))
        for p, n in f["at"][:None if a.all else 3]:
            print(clean(f"      {p}:{n}"))
        if len(f["at"]) > 3 and not a.all:
            print(f"      … and {len(f['at']) - 3:,} more. --all shows them.")
    if d["edges"]:
        print(f"\nFOR YOU OR YOUR AGENT, AS IT TAKES A CHOICE: {len(d['edges']):,}")
    for e in d["edges"][:None if a.all else 8]:
        print(clean(f"  {e['name']}, {e['lines']} lines in {len(e['at'])} files: it {e['why']}"))
        for p, n in e["at"] if a.all else e["at"][:2]:
            print(clean(f"      {p}:{n}"))
    if len(d["edges"]) > 8 and not a.all:
        print(f"  … and {len(d['edges']) - 8:,} more. --all shows them.")
    if a.attempt and d["fixes"]:
        return _attempt(a, [{"path": own, "version": version}], d, line, True, runs)
    if d["fixes"]:
        print(f"\nThis is a plan, and nothing was changed. Its id is {d['id']}.\nTo make it on a branch of its own, with your tests before and after: --try. Without a terminal: the same command with --try --yes {d['id']}\nThat runs, in a new folder beside the project, before and with the change:")
        for x in d["runs"] or ["no test"]:
            print(clean(f"  {x}"))
    else:
        print("\nThere is nothing that it can make one of for certain. Nothing was changed.")
    return 0


def _front(a, line) -> int:
    """The commands for every day, and a search in all the others."""
    if not (own := _one(str(scanner.real(a.path)))):
        return 2
    d = front.look(own, (repo.main_line(own) if a.shared else "") or "HEAD", a.most, line)
    line.end()
    if a.write:  # only the text, so it can go straight into a file
        print(front.write(d, a.write), end="")
        return 0
    some = front.find(d, a.find, a.most) if a.find else d["items"] if a.all else [e for e in d["items"] if e["every"]]
    if a.json:
        print(json.dumps({k: v for k, v in d.items() if k != "items"} | {"total": len(d["items"]), "items": some}, ensure_ascii=False, indent=1))
        return 0
    title = None
    for e in some:
        if not a.find and e["job"] != title:
            title = e["job"]
            print(f"\n{title.upper()}")
        print(clean(f"  {e['call']}"))
        if about := e["does"] or e["runs"]:
            print(clean(f"      {about if e['does'] else 'runs: ' + about}"[:160]))
        if e["risk"]:
            print(clean(f"      CAREFUL: it {front.warns(e)}"))
        if e["once"]:
            print(clean(f"      perhaps for one job that is done: {e['once']}"))
    if not some:
        print("Nothing here speaks of that." if a.find else "No commands and no scripts were found in this repository.")
    elif not a.find and not a.all:
        bare = sum(e["kind"] == "script" for e in some)
        print(f"\n{len(some):,} of {len(d['items']):,}, by what the documents, the checks and other commands use." + (f" {bare:,} of them are scripts that have no command yet." if bare else ""))
        print("Find another one: --find \"what it does\". All of them: --all. As a file to keep: --write md" + (f", and what to add to your {front.AS[d['fits']]}: --write {d['fits']}" if bare and d["fits"] != "md" else ""))
    if some:
        print("A warning says what was found in a command and in the scripts that it starts. No warning is no promise.")
    return 0


def _untangle(a, line) -> int:
    """Folders that need each other, and the moves that help most."""
    if not (own := _one(str(scanner.real(a.path)))):
        return 2
    d = untangle.look(own, (repo.main_line(own) if a.shared else "") or "HEAD", a.most, line)
    line.end()
    if a.json:
        print(json.dumps(d, ensure_ascii=False, indent=1))
        return 0
    if not d["imports"]:
        print("It found no file here that brings in another one. It can follow JavaScript, TypeScript, Python and Dart.")
        return 0
    for x in d["skipped"]:
        print(clean(f"NOT LOOKED AT: {x['in'] or 'the top folder'} has {x['folders']:,} folders in it that use each other, and that is too many to put in order. The folders inside those were looked at."))
    if not d["circles"] and d["skipped"]:
        print("No circles in the other folders.")
        return 0
    if not d["circles"]:
        print(f"NO CIRCLES. {d['files']:,} files, {d['imports']:,} imports between them, and no two folders that need each other.")
        return 0
    print(f"\nIN A CIRCLE: folders that need each other, in {len(d['circles']):,} {'place' if len(d['circles']) == 1 else 'places'}. {d['wrong']:,} of {d['imports']:,} imports go against the best order.")
    for c in d["circles"][:None if a.all else 4]:
        print("\n" + clean(f"  in {c['in'] or 'the top folder'}: {', '.join(c['folders'][:10])}{' …' if len(c['folders']) > 10 else ''}. {c['wrong']:,} of {c['imports']:,} imports go the wrong way"))
        for e in c["ends"][:None if a.all else 3]:
            print(clean(f"    {e['from']} should not need {e['to']}: {e['n']:,} {'import' if e['n'] == 1 else 'imports'}"))
            for x in e["imports"][:None if a.all else 1]:
                print(clean(f"      {x['path']} takes {', '.join(x['names'][:3]) or 'something'} from {x['takes']}"))
    if len(d["circles"]) > 4 and not a.all:
        print(f"\n  … and {len(d['circles']) - 4:,} more. --all shows them.")
    if d["moves"]:
        print(f"\nMOVES THAT HELP MOST, one after the other. From {d['wrong']:,} imports the wrong way to {d['left']:,}:")
    for n, x in enumerate(d["moves"], 1):
        print(clean(f"  {n}. {x['path']}  ->  {x['to']}/"))
        print(f"       ends {x['ends']:,}, and {x['left']:,} are left. {x['used_by']:,} {'file uses' if x['used_by'] == 1 else 'files use'} it, and it needs {x['needs']:,}")
        if x["part"]:
            print(clean(f"       perhaps only a part of it has to go: {', '.join(x['part'][:6])}"))
        if x["by_hand"]:
            print(clean(f"       to do by hand, as it {x['by_hand']}"))
    if d["moves"]:
        print("\nThis is a plan, and nothing was changed. Whether a file belongs there is for you or your agent to say.")
        if x := next((x for x in d["moves"] if not x["by_hand"]), None):
            print("To see every line that changes with a move, and to try it on a branch with your tests:")
            print(clean(f"  gmst tidy {tools.quoted(d['repo'])} --move {tools.quoted(x['path'] + '=' + x['to'] + '/' + x['path'].rsplit('/', 1)[-1])}{' --shared' if a.shared else ''} --try"))
        else:
            print("gmst tidy cannot make these moves for you, for the reasons above. Move the file with git mv, then correct the imports that your type check or your tests point to.")
    else:
        print("\nNo move of one file makes it better. So these need a split: take out what the other folder uses, and put that where both can reach it. Nothing was changed.")
    return 0


def _tidy(a, line) -> int:
    """Which scripts could go into folders, and every line that would change with them."""
    folder = str(scanner.real(a.path))
    own = work.repositories(folder)
    if len(own) != 1:
        print("Give the folder of one repository." if own else "There is no git repository in there.", file=sys.stderr)
        return 2
    version = (repo.main_line(own[0]) if a.shared else "") or "HEAD"
    others = [r for r in work.load("repos", []) if r["on"] and r["path"] != own[0] and Path(r["path"]).is_dir()]
    moves = None
    if a.wish:
        if bad := [m for m in a.wish if m.count("=") != 1]:
            print(f"Write it as FROM=TO, such as scripts/a.py=scripts/check/a.py. This is not: {bad[0]}", file=sys.stderr)
            return 2
        moves = dict(m.replace("\\", "/").split("=") for m in a.wish)
    repos = [{"path": own[0], "version": version}, *({"path": r["path"], "version": r["version"]} for r in others)]
    tidy.look(repos, own[0], moves, line)
    line.end()
    d = work.load("tidy")
    if not (runs := _commands(a, d)):
        return 2
    d["runs"] = runs[1]
    d["id"] = hashlib.sha1(json.dumps([d["commit"], [(m["from"], m["to"]) for m in d["moves"]], d["edits"], runs[1]]).encode()).hexdigest()[:8]  # a yes to it is a yes to the commands too
    if a.json and not a.attempt:
        print(json.dumps(d, ensure_ascii=False, indent=1))
        return 0
    if d["moves"]:
        print(f"\nCOULD MOVE: {len(d['moves']):,}")
    for m in d["moves"]:
        print(clean(f"  {m['from']}  ->  {m['to']}"))
    if d["edits"]:
        print(f"\nLINES THAT WOULD CHANGE WITH THEM: {sum(len(e['lines']) for e in d['edits']):,}")
    for e in d["edits"]:
        print(clean(f"  {e['path']}"))
        for n, was, new in e["lines"][:None if a.all else 3]:
            print(clean(f"    {n}: - {was.strip()}") + "\n" + clean(f"    {' ' * len(str(n))}  + {new.strip()}"))
        if len(e["lines"]) > 3 and not a.all:
            print(f"    … and {len(e['lines']) - 3:,} more. --all shows them.")
    if d["stays"]:
        print(f"\nSTAY WHERE THEY ARE: {len(d['stays']):,}")
    for x in d["held"]:
        where = f" ({x['by']}{':' + str(x['line']) if x['line'] else ''})" if x["by"] else ""
        if len(x["paths"]) == 1:
            print(clean(f"  {x['paths'][0]}: it {x['why']}{where}"))
            continue
        print(clean(f"  {len(x['paths']):,} scripts. Each {x['why']}{where}"))
        for p in x["paths"][:None if a.all else 3]:
            print(clean(f"    {p}"))
        if len(x["paths"]) > 3 and not a.all:
            print(f"    … and {len(x['paths']) - 3:,} more. --all shows them.")
    if some := [x for x in d.get("frees", ()) if len(x["paths"]) > 1][:None if a.all else 3]:
        print("\nCHANGE THIS FIRST, AND MORE CAN MOVE:")
        for x in some:
            print(f"  {len(x['paths']):,} scripts, when {'this place' if len(x['changes']) == 1 else f'these {len(x['changes']):,} places'} no longer {'holds' if len(x['changes']) == 1 else 'hold'} them back:")
            for c in x["changes"][:None if a.all else 4]:
                print(clean(f"    {c['by']}{':' + str(c['line']) if c['line'] else ''}: each {c['why']}"))
            if len(x["changes"]) > 4 and not a.all:
                print(f"    … and {len(x['changes']) - 4:,} more. --all shows them.")
        print("  Then look again: only then does it read all that would change with them, and that can hold back one more.")
    if d["moves"] and (some := d.get("unread")):
        print("\n" + clean(f"NOT READ, SO LOOK YOURSELF WHETHER THEY NAME ONE OF THESE: {len(some):,}, such as {', '.join(some[:3])}"))
    if a.attempt and d["moves"]:
        return _attempt(a, repos, d, line, runs=runs)
    print(f"\nThis is a plan. Nothing was changed. Its id is {d['id']}.\nTo try it on a branch of its own, with your tests: --try. Without a terminal: the same command with --try --yes {d['id']}\nThat runs, in a new folder beside the project, before and with the change:\n" + "\n".join(clean(f"  {x}") for x in d["runs"] or ["no test"]) if d["moves"] else "\nThis is a plan. Nothing was changed." if d["moves"] or d["stays"] else "\nNo folder here has so many loose scripts that more folders would help. To plan your own move: --move FROM=TO")
    return 0


def _reports(p: Path) -> list[Path]:
    """One report, or those that lie in a folder."""
    if not p.is_dir():
        return [p]
    return sorted(f for f in p.iterdir() if f.is_file() and re.search(r"(?i)\.sarif$|(report|lint|semgrep|mutation|analy[sz]e|tsc|mypy|ruff)[\w.-]*\.(json|txt)$", f.name))


def _debt(a, line) -> int:
    """What to do first about the code, and the lists that it comes from."""
    if (a.path or not work.load("debt")) and not _read(a.path, a.shared, line, "gmst debt C:\\code"):
        return 2
    d = work.load("debt")
    for name in a.report:
        for file in _reports(Path(name)):
            got = reports.add(file.name, file.read_bytes() if file.stat().st_size <= reports.MOST else b"", file.stat().st_mtime, d["repos"], tools.hush, d.get("checks", []), str(scanner.real(a.of)) if a.of else "")
            print(clean(f"{file.name}: {got['tool']} for {next(r['name'] for r in d['repos'] if r['path'] == got['repo'])}, {sum(got['count'].values()):,} findings"), file=sys.stderr)
    given = reports.shown(d)
    plans = steps.make(d, given)
    if a.json:
        print(json.dumps(d | {"plan": plans, "reports": given}, ensure_ascii=False, indent=1))
        return 0
    if a.plan or a.page:
        sys.stdout.write(steps.text(d, plans) if a.plan else steps.page(d, plans, given))
        return 0
    for p in plans if not a.only else ():
        if p["steps"]:
            print("\n" + clean(f"START HERE, {d['repos'][p['repo']]['name']}"))
        for n, s in enumerate(p["steps"], 1):
            print(clean(f"  {n}. {s['title']}") + "\n" + clean(f"      {s['why']}"))
            for x in s["where"][:3]:
                print(clean(f"      {x[0]}{':' + str(x[1]) if x[1] else ''}{'  ' + x[2] if x[2] else ''}"))
    for kind, title in steps.LISTS.items():
        some = d.get(kind, []) if not a.only or kind in a.only else []
        if some:
            print(f"\n{title.upper()}: {d['count'][kind]:,}" + (f" in {len(some):,} files" if len(some) != d["count"][kind] else ""))
        for x in some[:a.most]:
            print(clean(f"  {d['repos'][x['repo']]['name']}: {x['path']}") + "\n" + clean("      " + "; ".join(f"line {n}: {says}" if n else says for n, says in steps.rows(kind, x)[:3])))
        if kind == "unused" and (some := d.get("spared", []) if not a.only or "unused" in a.only else []):
            print(f"\nLOOKS UNUSED TO A SEARCH, BUT IS IN USE: {len(some):,}")
            for x in some[:a.most]:
                print(clean(f"  {d['repos'][x['repo']]['name']}: {x['path']}") + "\n" + clean("      " + (f"line {x['line']}: {x['name']}, " if x["line"] else "the whole file, ") + x["why"] + (f", in {x['by']}" if x["by"] != x["path"] else "")))
    if a.only:
        print("\nNothing was changed. Whether something is used was looked up through the imports, marks above functions, names in texts, and names that are put together, in all of the code and the settings.")
        return 0
    for r in given["here"]:
        print("\n" + clean(f"{r['tool'].upper()}, {d['repos'][r['repo']]['name']}: {steps.said(r)}"))
        for x in r["rules"][:a.most]:
            print(clean(f"  {x['n']:,} × {x['rule']}: {x['says']}"))
    for c in given["missing"]:
        print("\n" + clean(f"{c['tool'].upper()}, {d['repos'][c['repo']]['name']}: not here yet. In {c['folder'] or 'the repository'}, run {c['run']}, and give the file to gmst debt --report"))
    if cut := [r["name"] for r in d["repos"] if r["shallow"]]:
        print("\n" + clean(f"Only a part of the history of {', '.join(cut)} is here. There, things can be older and can have changed more often than it says."))
    if d["skipped"]:
        print("\n" + clean(f"Could not be read: {', '.join(d['skipped'])}"))
    print("\nNothing was changed. Somebody may still start a script by hand, so ask before one goes." if any(d["count"].values()) or any(p["steps"] for p in plans) else "Nothing to point out in these repositories.")
    return 0


def _job(a, line) -> int:
    """A finding as a job for an agent: what and where, the proof, a draft, and when it is done."""
    if not a.what:
        if a.check is not None or a.patch:
            raise ValueError("Which job? gmst job shows what there is, and a job says its name.")
        some = job.every()
        if not some and not a.json:
            raise ValueError("Nothing was looked at yet, or there is nothing to do. Begin with: gmst first PATH")
        if a.json:
            return _json(some)
        print("Each of these prints one job for an agent, as big as fits in one pull request:\n")
        for x in some:
            print(f"  gmst job {x['kind']:<8} {x['n']:,} {x['title']}" + (f", {x['each']} at a time" if x["n"] > x["each"] > 1 else ""))
        print("\nIn a job stands its name. When the work is committed: gmst job NAME --check, in that folder.")
        return 0
    one = job.pick(a.what, a.part, a.of)
    if a.check is not None:
        got = done.check(one, str(Path(a.check).resolve()), line)
        line.end()
        if a.json:
            _json(got)
        else:
            sys.stdout.write("\n".join(map(clean, done.text(got).split("\n"))))
        return 0 if done.ready(got) else 1
    if a.patch:
        got = job.patch(one)
        if not got or not got["patch"]:
            raise ValueError("There is no draft for this job" + (f": {got['out'][0][1]}." if got and got["out"] else "."))
        with open(a.patch, "xb") as f:  # a file that is there is never written over
            f.write(got["patch"])
        print(clean(f"{a.patch}: {len(got['in'])} of {len(got['in']) + len(got['out'])}, in {got['files']:,} files. Now, in the folder of your branch: git apply --index {tools.quoted(a.patch)}"))
        return 0
    text = job.brief(one, full=not a.short)
    if a.json:
        return _json({"job": one, "text": text})
    sys.stdout.write("\n".join(map(clean, text.split("\n"))))
    return 0


def _tools(a, line) -> int:
    """One list of all scripts, tests, hooks and commands, and: do we have this already?"""
    if (a.look or not work.load("tools")) and not _read(a.look, a.shared, line, "gmst tools --look C:\\code"):
        return 2
    if a.question:
        got = tools.ask(" ".join(a.question), a.kind, a.most)
        if a.json:
            print(json.dumps(got, ensure_ascii=False, indent=1))
            return 0
        if got["far"] and got["items"]:
            print("Probably not. These come closest:\n")
        for e in got["items"]:
            print(clean(f"{got['repos'][e['repo']]['name']}: {e['path']}" + (f"  [{e['name']}]" if e["kind"] == "command" else "")))
            print(clean(f"    {tools.BY.get(e.get('by', ''), '')}{e['does'] or 'It does not say what it does.'}"))
            if e["calls"]:
                print(clean(f"    start it with: {e['calls'][0]}"))
        print(f"\nBest first, by what each one says about itself. From {time.strftime('%Y-%m-%d', time.localtime(got['at']))}; --look makes the list again." if got["items"] else "Nothing here says it does that.")
        return 0
    d = tools.page()
    if a.json:
        some = [e for g in tools.listing(a.kind)["groups"] for e in g["items"]]
        print(json.dumps({"repos": d["repos"], "at": d["at"], "counts": d["counts"], "worth": {k: v[:a.most] for k, v in d["worth"].items()}, "items": some[:a.most]}, ensure_ascii=False, indent=1))
        return 0

    def name(e: dict) -> str:
        return clean(f"{d['repos'][e['repo']]['name']}: {e['path']}")
    print(", ".join(f"{d['counts'].get(k, 0):,} {k}s" for k in ("tool", "test", "hook", "command")) + ".")
    if d["left"]:
        print(f"{d['left']:,} files are not in the list, as they say that a program made them.")
    for r in d["skipped"]:
        print(clean(f"{r['path']} could not be read: perhaps nothing was committed in it yet."))
    w = d["worth"]
    for title, some in (("STARTS SOMETHING THAT IS NOT THERE", w["gone"]), ("TWO COMMANDS WITH ONE NAME", w["two"])):
        if some:
            print(f"\n{title}: {len(some):,}")
        for x in some[:a.most]:
            print(f"  {name(x)}, {clean(x['name'])}: {clean(x['text'])}")
    for title, some in (("SAME NAME, OTHER CONTENT", w["drift"]), ("SEEM TO DO THE SAME JOB", w["twins"])):
        if some:
            print(f"\n{title}: {len(some):,}")
        for g in some[:a.most]:
            print("\n" + "\n".join(f"  {name(e)}\n      {clean(e['does'])}" for e in g["items"]))
    if w["alone"]:
        print(f"\nNOTHING STARTS THESE: {len(w['alone']):,}\n" + "\n".join(f"  {name(e)}" for e in w["alone"][:a.most]))
    print('\nNothing was changed. To ask it something: gmst tools "remove old test accounts"')
    return 0


def _one(folder: str) -> str | None:
    """The one repository that this folder is, or is in."""
    if own := repo.top(str(scanner.real(folder))):
        return own
    print(clean(f"{folder} is not in a git repository. Say which one: --in C:\\code\\shop"), file=sys.stderr)
    return None


ANSWERS = {"use": "USE THIS ONE. It seems to be here already.", "extend": "LOOK FIRST. These come close. If one does a part of it, add to that one before you write another.",
           "merge": "MERGE FIRST. It seems to be here {n} times. Keep one, add to it what you need, and let the others go.", "new": "BUILD IT, IT SEEMS. Nothing here clearly does this{ways}."}


def _before(a, line) -> int:
    """Is it here already? One answer, and what it rests on."""
    if not (own := _one(a.repo)):
        return 2
    got = before.ask(own, " / ".join([" ".join(a.question), *a.ways]), (repo.main_line(own) if a.shared else "") or "HEAD", line)
    line.end()
    if a.json:
        print(json.dumps(got, ensure_ascii=False, indent=1))
        return 0

    def show(e: dict, mark: str = "  ") -> None:
        print(clean(f"{mark}{e['path']}{':' + str(e['line']) if e['line'] else ''}  {e['name']}"))
        about = [e["does"], f"start it with: {e['calls'][0]}" if e.get("calls") else "",
                 f"used by {e['n']:,} {'file' if e['n'] == 1 else 'files'}, such as {', '.join(e['by'][:2])}" if e["n"] else "" if e.get("followed", True) else "who uses it is not known",
                 {"nobody": "nobody uses it now, so check that it still works", "tests": "only tests use it now"}.get(e.get("idle", ""), ""), "" if e["open"] else "other files cannot reach it yet: export it, or move it to a shared file"]
        for x in filter(None, about):
            print(clean(f"{' ' * len(mark)}  {x}"))
    print("PERHAPS BUILD IT. Nothing that it could read clearly does this." if got["answer"] == "new" and sum(got["unread"].values()) > got["files"] / 100 else ANSWERS[got["answer"]].format(n=len(got["others"]) + 1, ways=f", in any of your {got['ways']} wordings" if got["ways"] > 1 else ""))
    if got["keep"]:
        print("\nKeep this one:" if got["answer"] == "merge" else "")
        show(got["keep"])
        if got["lacks"]:
            print(clean(f"    not in its name or its description: {', '.join(got['lacks'])}"))
    for e in got["others"]:
        print("\nThe same again:")
        show(e)
        if e["more"]:
            print(clean(f"    it uses, and the one to keep does not: {', '.join(e['more'])}"))
        if e["by"]:
            print(clean(f"    to move: {', '.join(e['by'][:6])}" + (f" and {e['n'] - 6} more" if e["n"] > 6 else "")))
    shown = {(e["path"], e["line"]) for e in [got["keep"] or {"path": "", "line": 0}, *got["others"]]}
    if near := [e for e in got["near"] if (e["path"], e["line"]) not in shown][:a.most or 15]:
        print("\nTHESE COME CLOSEST. One of them can be it under another name, so read them:" if got["answer"] == "new" else "\nALSO CLOSE. One of them can fit better than the first:")
        for e in near:
            print(clean(f"  {e['path']}{':' + str(e['line']) if e['line'] else ''}  {e['name']}" + (f": {e['does']}" if e["does"] else "")))
    if got["answer"] == "new" and got["where"]:
        print("\n" + clean(f"Things like it live in {got['where']['folder'] or 'the top folder'}."))
    if got["ways"] == 1 and got["answer"] in ("new", "extend"):
        print("\nTo be surer, ask it in one or two other ways as well, such as the name that you would give it: --or \"…\" --or \"…\"")
    if got["unread"]:
        print("\n" + clean(f"Functions were not read in: {', '.join(f'{k} ({v:,})' for k, v in got['unread'].items())}. Search those by hand."))
    print(f"\nRead from commit {got['commit'][:9]}, so not from files that are not committed yet." + ("" if got["meant"] else " It went by words alone, as the language model is not here."))
    return 0


def _compare(a, line) -> int:
    """Before and after, by the same counts."""
    if not (own := _one(a.repo)):
        return 2
    got = compare.look(own, a.before, a.after, line)
    line.end()
    if a.json:
        return _json(got)
    sys.stdout.write("\n".join(map(clean, compare.text(got, a.md).split("\n"))))
    return 0


def _new(a, line) -> int:
    """What a branch adds that is here already."""
    if not (own := _one(a.repo)):
        return 2
    got = added.look(own, a.against, a.version, line)
    line.end()
    if a.json:
        print(json.dumps(got, ensure_ascii=False, indent=1))
    elif a.md:
        sys.stdout.write(added.text(got))
    else:
        for x in got["found"]:
            print("\n" + clean(f"{x['path']}:{x['line']}  {x['name']}, {x['lines']} lines, is the {added.nth(x['times'])} one"))
            for y in x["also"][:5]:
                print(clean(f"    {y['path']}:{y['line']}  {y['name']}" + (", the same but for names" if y["same"] else "")))
        for x in got["kept"]:
            print("\n" + clean(f"{x['path']}:{x['line']}  {x['name']} may stay: {x['keep']}"))
        print(f"\n{got['looked']:,} new functions in {got['changed']:,} changed files since {got['base'][:9]}. " + (f"{len(got['found']):,} of them {'is' if len(got['found']) == 1 else 'are'} here already." if got["found"] else "None of them is here already."))
        if got["found"]:
            what = f"{got['found'][0]['path']}:{got['found'][0]['name']}"
            # A name in the repository must not become a command in the terminal of whoever copies this line.
            print(f"Use the one that is there. Or, if one is meant to be: gmst keep {chr(34) + what + chr(34) if re.fullmatch(r'[A-Za-z0-9_@./+:()[\]-]+', what) else 'FILE:NAME'} why")
        if got["unread"]:
            print(clean(f"Not read, as it is too big or this Python does not understand it: {', '.join(got['unread'][:10])}"))
    return 1 if a.check and got["found"] else 0


def _keep(a) -> int:
    path, _, name = a.what.replace("\\", "/").rpartition(":") if ":" in a.what[2:] else (a.what.replace("\\", "/"), "", "")
    print(f"Add this to {keep.FILE}, at the top of the repository, and commit it:\n", file=sys.stderr)
    sys.stdout.write(keep.line(path, name, " ".join(a.because)))
    return 0


def _mess(r: dict, as_json: bool, line) -> int:
    line.end()
    if as_json:
        print(json.dumps(r, ensure_ascii=False, indent=1))
        return 0
    for g in r["groups"]:
        print(f"\n{g['title']}: {size(g['bytes'])}\n{g['about']}")
        for x in g["items"]:
            print(f"  {'' if x['whole'] else 'at least '}{size(x['size'])}  {x['name']}  {x['path']}")
            if x["folders"]:
                print(f"      {x['folders']:,} folders in there whose name begins with “garbage-”. Leave the others.")
            for note in (x["about"], x["when"], x["moved"] and f"Your settings point to {x['moved']} now.", x["command"] and f"To clear it: {x['command']}"):
                if note:
                    print(f"      {note}")
    if r["left"]:
        print("\nLeft out:")
        for x in r["left"]:
            print(f"  {'' if x['whole'] else 'at least '}{size(x['size'])}  {x['name']}  {x['path']}\n      {x['why']}")
    print(f"\n{size(r['bytes'])} of known developer leftovers. Nothing was changed: clearing them is up to you." if r["n"] else "\nNothing to suggest.")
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
        print(f"Put back {r['folders']:,} {'folder' if r['folders'] == 1 else 'folders'}." if there else "Nothing to put back.")
        for s in r["skipped"]:
            print(f"  left alone: {s['path']} ({s['why']})")
        if r["skipped"] and a.back != "all":
            print("To put back what earlier moves set aside too: gmst free --back all")
        return 1 if r["skipped"] else 0
    if a.picked:
        found = work.load("free") or {"items": []}
        by = {x["no"]: x for x in found["items"]}
        try:
            picked = found["items"] if a.picked == ["all"] else [by[int(k)] for part in a.picked for k in part.split(",") if k]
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
            print(f"Moved {p['folders']:,} {'folder' if p['folders'] == 1 else 'folders'} to {p['to']}. That frees no space yet: at least {size(p['frees'])} comes back when you empty it.")
        for s in r["skipped"]:
            print(f"  left alone: {s['path']} ({s['why']})")
        if r["folders"]:
            print("To put the last ones back: gmst free --back")
        return 1 if r["skipped"] else 0
    folders = [str(scanner.real(p)) for p in a.path] or free.discover(line)
    found = free.find(folders, line)
    line.end()
    if a.json:
        print(json.dumps(found, ensure_ascii=False, indent=1))
        return 0
    sums = free.summary(found)
    for g in sums["groups"]:
        some = [x for x in found["items"] if x["group"] == g["id"]]
        print(f"\n{g['title']}: {size(g['frees'])}\n{g['about']}")
        for x in some[:a.most]:
            print(f"  {x['no']:>4}  {size(x['frees']):>9}  {x['path']}" + (f"  (not touched for {x['days']:,} days)" if x["days"] else ""))
        if len(some) > a.most:
            print(f"        and {len(some) - a.most:,} more. --most {len(some)} shows them all.")
    if found["left"]:
        print(f"\nLeft out: {len(found['left']):,}")
        for x in found["left"][:a.most]:
            print(f"        {size(x['size']):>9}  {x['path']}\n                   {x['why']}")
    if found["small"][0]:
        print(f"\n{found['small'][0]:,} smaller ones, {size(found['small'][1])} together, are not on the list.")
    if not found["all"]:
        print("\nIt ran out of time before it had seen every folder. Give it fewer folders to see the rest.")
    print(f"\n{size(sums['frees'])} in {len(found['items']):,} folders. Nothing was changed.\nTo set some aside: gmst free --move 1,2 (or: --move all). You can put them back." if found["items"] else "\nNothing to suggest.")
    return 0


class Line:
    """One line of progress, rewritten in place."""

    def __init__(self) -> None:
        self.last = 0.0
        self.on = sys.stderr.isatty()

    def __call__(self, stage: str = "", done=None, total=None, files=None, **_) -> None:
        if self.on and time.time() - self.last > 0.1:
            self.last = time.time()
            what = f"{100 * (done or 0) // total}%" if total else f"{files:,} files" if files else ""
            print(f"\r{stage} {what}".ljust(60), end="", file=sys.stderr, flush=True)

    def end(self) -> None:
        if self.on:
            print("\r" + " " * 60 + "\r", end="", file=sys.stderr, flush=True)


def _json(data) -> int:
    print(json.dumps(data, ensure_ascii=False, indent=1))
    return 0


def _again(a) -> str:
    return f"Nothing has moved. See what it changes: gmst plan {tools.quoted(a.path)}"


def _show(a, store: Store) -> int:
    d = byhand.show(store, a.folder, a.after)
    if a.json:
        return _json(d)
    print(clean(f"{d['folder'] or store.root}{', after the plan' if a.after else ''}: {d['files']:,} files, {size(d['bytes'])}") + "\n")
    for r in d["in_it"][:a.most]:
        print(clean(f"  {size(r['bytes']):>8}  {r['files']:>9,}  {r['name']}  (mostly {r['most']})"))
    if len(d["in_it"]) > a.most:
        print(f"  … and {len(d['in_it']) - a.most:,} more. --most {len(d['in_it'])} shows them all.")
    return 0


def _dupes(a, store: Store) -> int:
    if a.back:
        if left := byhand.keep_in_back(store):
            print(f"{left:,} {'set stays' if left == 1 else 'sets stay'} as now, because you chose something for {'it' if left == 1 else 'them'} since.", file=sys.stderr)
    if a.keep:
        byhand.keep(store, a.keep)
    if a.keep_in:
        n = byhand.keep_in(store, a.keep_in)
        if not a.json:
            print(f"In {n:,} sets the copy in that folder stays now. To take that back: --back")
    d = byhand.copies(store, a.find)
    if a.json:
        return _json(d)
    if a.back or a.keep or a.keep_in:
        print(f"{d['copies_set_aside']:,} copies would go to _Duplicates, {size(d['bytes_set_aside'])}. {_again(a)}")
        return 0
    for g in d["sets"][:a.most]:
        print("\n" + clean(f"{size(g['size'])}  stays: {g['keep']}"))
        for p in g["stay_too"]:
            print(clean(f"        stays too: {p}"))
        for p in g["set_aside"]:
            print(clean(f"        set aside: {p}"))
    if len(d["sets"]) > a.most:
        print(f"\n… and {len(d['sets']) - a.most:,} more sets. --most {len(d['sets'])} shows them all.")
    print(f"\n{len(d['sets']):,} sets{' with that in a path' if a.find else ''}. {d['copies_set_aside']:,} copies would go to _Duplicates, {size(d['bytes_set_aside'])}.")
    if d["sets"]:
        print("To keep another copy: --keep FILE. To keep what is in one folder, everywhere: --keep-in FOLDER")
        if d["folders"]:
            print(clean(f"  With the most copies: {', '.join(x['folder'] for x in d['folders'][:5])}"))
    return 0


def _place(a, store: Store) -> int:
    if a.unlearn:
        byhand.unlearn(store, a.unlearn)
    if a.file:
        if bool(a.to) + a.stay + a.back != 1:
            raise ValueError("Say where it goes: --in FOLDER, --stay to leave it where it is, or --back to let the plan decide.")
        n = byhand.place(store, a.file, a.to or (byhand.STAY if a.stay else None))
        if a.json:
            return _json({"files": n})
        print(f"{n:,} {'file' if n == 1 else 'files'}. {_again(a)}")
        return 0
    if a.to or a.stay or a.back:
        raise ValueError("Say which file: gmst place PATH FILE --in FOLDER")
    d = byhand.chosen(store)
    if a.json:
        return _json(d)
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


def _folders(a, store: Store) -> int:
    for pair in a.name:
        byhand.name(store, pair)
    for on, keys in ((True, a.flat), (False, a.back)):
        for key in keys:
            byhand.flat(store, key, on)
    d = byhand.folders(store)
    if a.json:
        return _json(d)
    for f in (f for f in d["folders"] if f["files"]):
        print(clean(f"{f['files']:>8,}  {size(f['bytes']):>8}  {f['path']}  [{f['id']}]"))
        for g in f["groups"]:
            print(clean(f"{g['n']:>12,}      {g['name']}  [{g['key']}]"))
    if empty := [f["path"] for f in d["folders"] if not f["files"]]:
        print("\n" + clean(f"Nothing goes here yet: {', '.join(empty)}"))
    print("\n" + clean(f"These are of the recipe {d['recipe']}. Others: {', '.join(r['id'] for r in d['recipes'])}. To use one: gmst plan {tools.quoted(a.path)} --recipe NAME"))
    if a.name or a.flat or a.back:
        print(_again(a))
    return 0


def _settings(a, store: Store) -> int:
    d = byhand.settings(store, a.set)
    if a.json:
        return _json(d)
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


HELP = {
    "Where to begin": {"first": "what stands out on this computer and in your code, and the command to go on with"},
    "Files: tidy a drive or a folder": {
        "scan": "list the files and find what is there twice. Start here", "show": "what is in it, the biggest first", "plan": "propose a place for every file", "folders": "the folders of the plan. Give one another name",
        "place": "say yourself where a file goes", "dupes": "copies of the same file, and which one stays", "alike": "photos that look the same", "clear": "what you may not need: keep it or set it aside", "leave": "leave whole folders alone",
        "settings": "how to sort", "apply": "carry out the plan", "runs": "what was done before", "undo": "put it back"},
    "Find": {"where": "a file, also by the place it had before a move", "recent": "the folders that were worked in last"},
    "This computer": {"pc": "drives, memory, and what starts with it", "free": "room: what developer tools can make again", "mess": "what developer programs left behind"},
    "Code: before you write": {"before": "is it here already? Use it, merge first, or build it", "commands": "the commands for every day, and a search in the others", "tools": "every script, test, hook and command, and a search", "new": "what a branch adds that is here already", "compare": "before and after: what there is to read, and what is unused, repeated or hard to follow"},
    "Code: make it better": {"debt": "what to do first", "code": "what was written twice", "job": "give one of these to an agent, and check the branch when it is done", "fix": "make one of what was written again, on a branch", "tidy": "loose scripts into folders, on a branch", "untangle": "folders that need each other", "keep": "say why something stays"},
    "The app": {"ui": "open it. The same as gmst with nothing after it"},
}
STARTS = """Begin with your files:            Begin with your code, inside a repository:
  gmst scan  E:\\                    gmst first .
  gmst plan  E:\\                    gmst commands
  gmst apply E:\\                    gmst before "retry a call"
"""
AGENTS = """For agents and scripts:
  --json gives the answer for a program, and only that goes to the standard output. gmst plan --json --full has every move in it.
  Only apply, undo, free --move, fix --try and tidy --try change something, and never without a yes. free --back asks nothing, as it
  only puts back what free --move set aside. What you choose before that only changes the plan. Without a terminal, the yes is
  the id of the plan that a person or you have read: gmst apply E:\\ --plan ID, gmst fix --try --yes ID, gmst undo E:\\ RUN,
  gmst free --move 1,2 --folders 2.
  It ends with 0 when all went well, 1 when something was left alone or found by a check, and 2 when it could not do it."""


class Main(argparse.ArgumentParser):
    """gmst --help: all commands by what they are for, each on one line."""

    def format_help(self) -> str:
        out = ["Tidy your files and your code. It never deletes a file.", "", STARTS]
        for title, some in HELP.items():
            out += [f"{title}", *(f"  {name:<10}{about}" for name, about in some.items()), ""]
        return "\n".join([*out, "More about one of them: gmst COMMAND --help", "", AGENTS, ""])

    def error(self, message: str):
        if m := re.search(r"invalid choice: '([^']*)'", message):
            near = difflib.get_close_matches(m[1], [name for some in HELP.values() for name in some], 1, .5)
            message = clean(f"There is no command {m[1]}." + (f" Do you mean {near[0]}?" if near else ""))
        self.exit(2, f"{message}\nAll commands: gmst --help\n")


def main(argv: list[str] | None = None) -> int:
    if (told := sys.argv[1:] if argv is None else argv)[:1] == [table.COMMAND]:  # gmst.exe, started again as administrator
        return table.helper(*told[1:4])
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = Main(prog="gmst")
    ap.add_argument("--version", action="version", version=__version__)
    ap.add_argument("--home", metavar="FOLDER", help="where gmst keeps what it knows, if that is not its usual place")
    sub = ap.add_subparsers(dest="cmd", parser_class=argparse.ArgumentParser)
    s = sub.add_parser("ui", help="open the app (this is the default)")
    s.add_argument("path", nargs="?")
    s.add_argument("--browser", action="store_true", help="in your browser instead of a window of its own")
    s.add_argument("--port", type=int, default=0)
    s.add_argument("--no-browser", action="store_true")
    for name, text in (("scan", "list the files, find duplicates and show what is there"),
                       ("plan", "propose a place for every file; moves nothing"),
                       ("apply", "carry out the plan last made"), ("runs", "list what was done before")):
        s = sub.add_parser(name, help=text)
        s.add_argument("path")
        if name == "scan":
            s.add_argument("--quick", action="store_true", help="read the drive's own list of files; Windows asks for your permission")
        if name == "plan":
            s.add_argument("--recipe", help="a built-in recipe or a .toml file")
            s.add_argument("--loose-only", action="store_true", default=None, help="only Downloads, Desktop and the like")
            s.add_argument("--scans", "--ocr", action=argparse.BooleanOptionalAction, default=None, help="read what is on scans and photos of papers; it does unless you say --no-scans")
            s.add_argument("--model-url", help="a model server on this computer")
            s.add_argument("--model")
            s.add_argument("--full", action="store_true", help="print every move")
        if name == "apply":
            s.add_argument("--plan", metavar="ID", help="the id that gmst plan printed: a yes to that very plan, for when nobody is there to ask")
            s.add_argument("--only", action="append", choices=list(PARTS), help="only this part of the plan; can be given more than once")
            s.add_argument("--dry-run", action="store_true", help="do every check, move nothing")
        s.add_argument("--json", action="store_true", help="for a program" + (". Needs --plan ID, or --dry-run" if name == "apply" else ""))
    s = sub.add_parser("show", help="what is in a drive or a folder, the biggest first; --after shows how it would be with the plan")
    s.add_argument("path", help="the drive or folder that was scanned")
    s.add_argument("folder", nargs="?", default="", help="look in this folder of it")
    s.add_argument("--after", action="store_true", help="as it would be after the plan")
    s.add_argument("--most", type=int, default=20, help="how many to show")
    s.add_argument("--json", action="store_true", help="for a program")
    s = sub.add_parser("dupes", help="the files that are there more than once, and which copy stays. Choose another one, or a folder whose copies stay")
    s.add_argument("path", help="the drive or folder that was scanned")
    s.add_argument("--find", metavar="WORDS", default="", help="only sets with this in a path")
    s.add_argument("--keep", action="append", metavar="FILE", default=[], help="this copy stays, and the others of its set are set aside. Give it more than once to keep more than one")
    s.add_argument("--keep-in", metavar="FOLDER", help="in every set with a copy in this folder, that copy stays")
    s.add_argument("--back", action="store_true", help="take the last --keep-in back")
    s.add_argument("--most", type=int, default=20, help="how many sets to show")
    s.add_argument("--json", action="store_true", help="for a program")
    s = sub.add_parser("place", help="say yourself where a file goes, and files like it follow. Without a file: what you chose so far")
    s.add_argument("path", help="the drive or folder that was scanned")
    s.add_argument("file", nargs="*", help="a file, or a folder for all in it that would move")
    s.add_argument("--in", dest="to", metavar="FOLDER", help="a folder of the plan, as in gmst folders")
    s.add_argument("--stay", action="store_true", help="leave it where it is")
    s.add_argument("--back", action="store_true", help="forget what you chose, so that the plan decides again")
    s.add_argument("--unlearn", metavar="FILE", help="learn nothing more from this file of another drive")
    s.add_argument("--json", action="store_true", help="for a program")
    s = sub.add_parser("folders", help="the folders of the plan and what goes in each, also the ones that it made up itself. Give one of those a better name")
    s.add_argument("path", help="the drive or folder that was scanned")
    s.add_argument("--name", action="append", metavar="KEY=NAME", default=[], help="call a folder that it made up something else")
    s.add_argument("--flat", action="append", metavar="KEY", default=[], help="no folder of its own for these")
    s.add_argument("--back", action="append", metavar="KEY", default=[], help="its own name again")
    s.add_argument("--json", action="store_true", help="for a program")
    s = sub.add_parser("settings", help="how to sort: show it, or change it with NAME=VALUE")
    s.add_argument("path", help="the drive or folder that was scanned")
    s.add_argument("set", nargs="*", metavar="NAME=VALUE", help="such as scope=loose or scans=off")
    s.add_argument("--json", action="store_true", help="for a program")
    s = sub.add_parser("leave", help="leave whole folders alone; with no folder, list them")
    s.add_argument("path")
    s.add_argument("folder", nargs="*")
    s.add_argument("--forget", action="store_true", help="sort these folders again after all")
    s.add_argument("--json", action="store_true", help="for a program")
    s = sub.add_parser("clear", help="what could go; “discard” puts it in the plan, for the folder _SetAside")
    s.add_argument("path")
    s.add_argument("choice", nargs="?", choices=["keep", "discard", "forget"])
    s.add_argument("item", nargs="*", help="as listed")
    s.add_argument("--most", type=int, default=20, help="how many of each kind to show")
    s.add_argument("--json", action="store_true", help="for a program")
    s = sub.add_parser("free", help="room on your drives: what developer tools can make again; --move sets it aside, and --back puts it back")
    s.add_argument("path", nargs="*", help="folders with your projects. Without one it looks for repositories on every drive")
    s.add_argument("--move", dest="picked", nargs="+", metavar="N", help="the numbers from the last look, or: all")
    s.add_argument("--folders", type=int, help="how many folders that is, to go ahead without being asked")
    s.add_argument("--back", nargs="?", const="last", choices=["last", "all"], help="put back what the last move set aside, or: all")
    s.add_argument("--most", type=int, default=15, help="how many to show of each kind")
    s.add_argument("--json", action="store_true", help="for a program")
    s = sub.add_parser("mess", help="what developer programs left behind, and how each thing comes back; changes nothing")
    s.add_argument("path", nargs="?", help="only in this drive or folder. Without it: every known place on this computer")
    s.add_argument("--json", action="store_true", help="for a program")
    s = sub.add_parser("pc", help="how this computer is doing: drives, memory, what starts and what was left running; changes nothing")
    s.add_argument("--json", action="store_true", help="for a program")
    s = sub.add_parser("alike", help="find photos that look the same, such as a smaller or a cropped copy; moves nothing")
    s.add_argument("path")
    s.add_argument("--keep", action="append", metavar="FILE", default=[], help="this one stays, and the others of its set go to _SetAside with the plan. Give it more than once to keep more than one")
    s.add_argument("--back", action="append", metavar="FILE", default=[], help="take back what you chose for the set with this one")
    s.add_argument("--most", type=int, default=50, help="how many sets to show")
    s.add_argument("--films", action="store_true", help="films too: Windows opens those that are as long as another one, to make a picture")
    s.add_argument("--json", action="store_true", help="for a program")
    s = sub.add_parser("first", help="where to begin: what stands out on this computer and in your code, with the command to go on with; changes nothing")
    s.add_argument("path", nargs="*", help="look through these repositories, or a folder with some in it. Without it: a first glance, and what the last look found")
    s.add_argument("--shared", action="store_true", help="read the main version that others share (origin/main), not what is checked out here")
    s.add_argument("--product", action="store_true", help="compare the code of the product too, and not only tests and scripts")
    s.add_argument("--json", action="store_true", help="for a program")
    s = sub.add_parser("code", help="work mode: what was written twice in the scripts, tools and tests of your repositories; changes nothing")
    s.add_argument("path", nargs="*", help="a repository, or a folder with some in it. Without it: what the last look found")
    s.add_argument("--set", type=int, metavar="NUMBER", help="all that is needed to do one of the sets: the files, the lines, the steps, and when it is done")
    s.add_argument("--shared", action="store_true", help="read the main version that others share (origin/main), not what is checked out here")
    s.add_argument("--product", action="store_true", help="the code of the product too")
    s.add_argument("--json", action="store_true", help="for a program")
    s = sub.add_parser("job", help="what was found as a job for an agent: where it is, how it was found, every other place that names it, a draft and when it is done; --check looks at the branch afterwards")
    s.add_argument("what", nargs="*", metavar="JOB", help=f"a kind, for the first ones that fit in one pull request: {', '.join(job.FIT)}. Or the name of a finding, such as unused-3f2a1c0b. Without it: what there is")
    s.add_argument("--part", type=int, default=1, metavar="N", help="of a kind: the next ones")
    s.add_argument("--in", dest="of", default="", metavar="REPOSITORY", help="of a kind: only in this repository")
    s.add_argument("--patch", metavar="FILE", help="write the draft to this new file, for git apply")
    s.add_argument("--check", nargs="?", const=".", metavar="FOLDER", help="is it done, and what was won? Reads what is committed in the folder of the branch, or here")
    s.add_argument("--short", action="store_true", help="what the app copies: without what has to be looked up first")
    s.add_argument("--json", action="store_true", help="for a program")
    s = sub.add_parser("debt", help="what to do first about your code: errors that nobody hears of, code that nobody uses, functions that are hard to follow, tests that are switched off and more; changes nothing")
    s.add_argument("path", nargs="*", help="a repository, or a folder with some in it. Without it: what the last look found")
    s.add_argument("--shared", action="store_true", help="read the main version that others share (origin/main), not what is checked out here")
    s.add_argument("--only", action="append", choices=list(steps.LISTS), metavar="LIST", default=[], help=f"only this list, in full detail: {', '.join(steps.LISTS)}")
    s.add_argument("--most", type=int, default=5, help="how many of each to show")
    s.add_argument("--report", action="append", metavar="FILE", default=[], help="take in what another check found: a report of ESLint, TypeScript, Dart, Semgrep, Stryker, Knip, Ruff or mypy, any SARIF file, or a folder with some")
    s.add_argument("--of", metavar="REPOSITORY", help="with --report: the repository it is about, when the report itself does not say")
    s.add_argument("--plan", action="store_true", help="print only what to do first, as a to-do list in Markdown")
    s.add_argument("--page", action="store_true", help="print all of it as one web page: gmst debt --page > debt.html")
    s.add_argument("--json", action="store_true", help="for a program")
    s = sub.add_parser("tidy", help="which scripts of a repository could go into folders, and every line that would change with them; a plan, and with --try a new branch that has it")
    s.add_argument("path", help="the repository")
    s.add_argument("--move", dest="wish", action="append", metavar="FROM=TO", default=[], help="plan this move instead, such as scripts/a.py=scripts/check/a.py. May be given more than once")
    s.add_argument("--shared", action="store_true", help="read the main version that others share (origin/main), not what is checked out here")
    s.add_argument("--all", action="store_true", help="show every line that would change, and every script that stays")
    s.add_argument("--try", dest="attempt", action="store_true", help="make a new branch with the plan, in a new folder beside the project, and run the project's tests there before and after. The folder you work in is not touched")
    s.add_argument("--yes", metavar="ID", default="", help="with --try, when there is no terminal: yes to the plan with this id")
    s.add_argument("--run", action="append", metavar="COMMAND", default=[], help="with --try: run this command of the project, such as \"npm run lint\", and not the ones it picks itself. May be given more than once")
    s.add_argument("--no-run", action="store_true", help="with --try: only make the branch")
    s.add_argument("--no-setup", action="store_true", help="with --try: do not install the packages of the project first")
    s.add_argument("--json", action="store_true", help="for a program")
    s = sub.add_parser("fix", help="functions that were written again, word for word: makes one of them, and all the others bring it in. A plan, and with --try a new branch that has it, one commit for each")
    s.add_argument("path", nargs="?", default=".", help="the repository. Without it: the one you are in")
    s.add_argument("--product", action="store_true", help="in the code of the product too, and not only in tests and scripts")
    s.add_argument("--most", type=int, default=fix.MOST, help="how many in one go")
    s.add_argument("--shared", action="store_true", help="read the main version that others share (origin/main), not what is checked out here")
    s.add_argument("--all", action="store_true", help="show every file and every one that takes a choice")
    s.add_argument("--try", dest="attempt", action="store_true", help="make a new branch with them, in a new folder beside the project, and run the project's tests there. What does not pass is left out. The folder you work in is not touched")
    s.add_argument("--yes", metavar="ID", default="", help="with --try, when there is no terminal: yes to the plan with this id")
    s.add_argument("--run", action="append", metavar="COMMAND", default=[], help="with --try: run this command of the project, such as \"npm run test\", and not the ones it picks itself. May be given more than once")
    s.add_argument("--no-run", action="store_true", help="with --try: only make the branch")
    s.add_argument("--no-setup", action="store_true", help="with --try: do not install the packages of the project first")
    s.add_argument("--json", action="store_true", help="for a program")
    s = sub.add_parser("commands", help="the few commands of a repository for every day, by the job they do, with a warning where one may change what is live or take something away; changes nothing")
    s.add_argument("path", nargs="?", default=".", help="the repository. Without it: the one you are in")
    s.add_argument("--find", metavar="WORDS", default="", help="look in all commands and scripts for what you need, in your own words")
    s.add_argument("--all", action="store_true", help="every command and script, and not only the ones for every day")
    s.add_argument("--write", choices=list(front.AS), help="print it as a file: md is a page with all of it, the others are what to add so that the scripts without a command get one. For example: --write md > COMMANDS.md")
    s.add_argument("--most", type=int, default=front.MOST, help="how many to show")
    s.add_argument("--shared", action="store_true", help="read the main version that others share (origin/main), not what is checked out here")
    s.add_argument("--json", action="store_true", help="for a program")
    s = sub.add_parser("untangle", help="folders that need each other: which imports go the wrong way, and which moves of one file end the most of them; changes nothing")
    s.add_argument("path", nargs="?", default=".", help="the repository. Without it: the one you are in")
    s.add_argument("--most", type=int, default=untangle.MOVES, help="how many moves to propose")
    s.add_argument("--all", action="store_true", help="show every circle and every import")
    s.add_argument("--shared", action="store_true", help="read the main version that others share (origin/main), not what is checked out here")
    s.add_argument("--json", action="store_true", help="for a program")
    s = sub.add_parser("tools", help="do we have this already? One list of the scripts, tests, hooks and commands in your repositories, and a search in plain words; changes nothing")
    s.add_argument("question", nargs="*", help="what it should do, in your own words. Without it: what is worth a look")
    s.add_argument("--look", action="append", metavar="FOLDER", default=[], help="make the list again, from the repositories in this folder. May be given more than once")
    s.add_argument("--shared", action="store_true", help="with --look: read the main version that others share (origin/main), not what is checked out here")
    s.add_argument("--kind", choices=["tool", "test", "hook", "command"], default="", help="only these. Without it, a question leaves out the tests")
    s.add_argument("--most", type=int, default=10, help="how many to show")
    s.add_argument("--json", action="store_true", help="for a program")
    s = sub.add_parser("before", help="before you write it: is it here already? One answer: use this one, start from this one, merge these first, or build it; changes nothing")
    s.add_argument("question", nargs="+", help="what you are about to write, in your own words, such as: \"retry a call with longer waits\"")
    s.add_argument("--or", dest="ways", action="append", metavar="WORDS", default=[], help="the same in other words, or the name that you would give it. Two or three of these find much more")
    s.add_argument("--in", dest="repo", metavar="REPOSITORY", default=".", help="which repository. Without it: the one you are in")
    s.add_argument("--shared", action="store_true", help="read the main version that others share (origin/main), not what is checked out here")
    s.add_argument("--most", type=int, default=0, help="how many others to show that come close. Without it: 15")
    s.add_argument("--json", action="store_true", help="for a program")
    s = sub.add_parser("new", help="what a branch adds that the repository has already, for a check on pull requests; changes nothing")
    s.add_argument("repo", nargs="?", default=".", help="which repository. Without it: the one you are in")
    s.add_argument("--against", metavar="VERSION", default="", help="compare with this version. Without it: the main line, such as origin/main")
    s.add_argument("--version", metavar="VERSION", default="HEAD", help="the version to look at. Without it: what is checked out here")
    s.add_argument("--check", action="store_true", help="end with 1 when it finds something, so that a check fails")
    s.add_argument("--md", action="store_true", help="print it in Markdown, for a comment on the pull request")
    s.add_argument("--json", action="store_true", help="for a program")
    s = sub.add_parser("compare", help="before and after a clean-up: what there is to read, what nobody uses, what is there twice and what is hard to follow, for two versions; changes nothing")
    s.add_argument("repo", nargs="?", default=".", help="which repository. Without it: the one you are in")
    s.add_argument("--from", dest="before", metavar="VERSION", default="", help="the version before. Without it: where this branch left the main line")
    s.add_argument("--to", dest="after", metavar="VERSION", default="HEAD", help="the version after. Without it: what is committed here")
    s.add_argument("--md", action="store_true", help="print it in Markdown, for a pull request")
    s.add_argument("--json", action="store_true", help="for a program")
    s = sub.add_parser("keep", help="the lines for .gmst.toml that say why something stays, so that nobody asks again; only prints them")
    s.add_argument("what", help="a file, a file and a name (src/a.ts:rows), or a folder with a / at the end")
    s.add_argument("because", nargs="+", help="why it stays")
    s = sub.add_parser("where", help="find a file or folder, also by the place it had before a move")
    s.add_argument("what", nargs="+", help="an old path, or part of a name")
    s.add_argument("--json", action="store_true", help="for a program")
    s = sub.add_parser("recent", help="the folders that were worked in last")
    s.add_argument("path", nargs="?")
    s.add_argument("--json", action="store_true", help="for a program")
    s = sub.add_parser("undo", help="put the files of a run back")
    s.add_argument("path")
    s.add_argument("run", nargs="?", help="default: the last run, after a question")
    s.add_argument("--journal", help="a journal file, for a drive that was sorted on another computer")
    s.add_argument("--json", action="store_true", help="for a program. Needs the run")
    for name, one in sub.choices.items():
        about = next(x.help for x in sub._choices_actions if x.dest == name)
        one.description = about[:1].upper() + about[1:].rstrip(".") + "."
    a = ap.parse_args(argv)
    if a.home:
        os.environ["GMST_HOME"] = a.home
    if a.cmd in ("tidy", "fix") and a.yes and not a.attempt:
        ap.error("--yes ID goes with --try")

    if a.cmd in (None, "ui"):
        from . import window
        from .server import serve
        try:
            if not getattr(a, "browser", False) and not getattr(a, "no_browser", False) and window.can():
                window.run(getattr(a, "path", None))
                return 0
            if sys.stdout is None and window.missing():  # the app without a terminal: a page in a browser could not be closed
                return 1
            serve(getattr(a, "path", None), getattr(a, "port", 0), not getattr(a, "no_browser", False))
        except scanner.RootRefused as e:
            print(e, file=sys.stderr)
            return 2
        return 0

    line = Line()
    store = None
    try:
        if a.cmd == "where":
            return _found(where.find(" ".join(a.what)), a.json)
        if a.cmd == "recent":
            return _found(where.recent(scanner.check_root(a.path) if a.path else None), a.json)
        if a.cmd == "first":
            return _first(a, line)
        if a.cmd == "code":
            return _code(a, line)
        if a.cmd == "free":
            return _free(a, line)
        if a.cmd == "pc":
            return _pc(a, line)
        if a.cmd == "job":
            return _job(a, line)
        if a.cmd == "debt":
            return _debt(a, line)
        if a.cmd == "tidy":
            return _told(_tidy, a, line)
        if a.cmd == "tools":
            return _tools(a, line)
        if a.cmd == "before":
            return _before(a, line)
        if a.cmd == "commands":
            return _front(a, line)
        if a.cmd == "untangle":
            return _untangle(a, line)
        if a.cmd == "fix":
            return _told(_fix, a, line)
        if a.cmd == "new":
            return _new(a, line)
        if a.cmd == "compare":
            return _compare(a, line)
        if a.cmd == "keep":
            return _keep(a)
        if a.cmd == "mess":  # it only weighs known places, so it may look where nothing is ever sorted
            return _mess(mess.weigh(scanner.real(a.path) if a.path else None, line), a.json, line)
        store = Store(scanner.check_root(a.path))
        if a.cmd in ("show", "dupes", "place", "folders", "settings"):
            if a.cmd != "settings" and not store.get("scan"):
                raise ValueError(f"Scan first: gmst scan {tools.quoted(a.path)}")
            if a.cmd in ("place", "folders") and store.get("plan") is None:
                raise ValueError(f"Make a plan first: gmst plan {tools.quoted(a.path)}")
            return {"show": _show, "dupes": _dupes, "place": _place, "folders": _folders, "settings": _settings}[a.cmd](a, store)
        if a.cmd == "scan":
            store.set("plan", None)
            r = scanner.scan(store, line, quick=a.quick)
            dupes.find(store, line)
            line.end()
            g = dupes.groups(store)
            if a.json:
                return _json(r | {"copies": sum(len(x["extra"]) for x in g), "copies_bytes": sum(x["waste"] for x in g)})
            print(f"{r['files']:,} files, {size(r['bytes'])}. {r['units']:,} projects and apps stay whole.")
            print(f"{sum(len(x['extra']) for x in g):,} extra copies take {size(sum(x['waste'] for x in g))}.")
            if a.quick and not r["quick"]:
                print("The drive's own list could not be read, so every folder was opened instead.")
            elif not a.quick and store.root.parent == store.root and table.can(store.root):
                print("Next time, --quick lists a whole drive much faster. Windows asks for your permission.")
            if r["unreadable"]:
                print(f"{r['unreadable']:,} places could not be read.")
        elif a.cmd == "plan":
            if not store.get("scan"):
                raise ValueError(f"Scan first: gmst scan {tools.quoted(a.path)}")
            if a.recipe:
                store.set("recipe", recipe.load(a.recipe))
            opts = plan.settings(store)
            opts |= {k: v for k, v in (("scans", a.scans), ("model_url", a.model_url), ("model", a.model),
                                       ("scope", "loose" if a.loose_only else None)) if v is not None}
            store.set("settings", opts)
            r = plan.make(store, line)
            line.end()
            p = plan.summary(store)
            if a.json:
                return _json(p | ({"every_move": [dict(m) for m in store.rows("SELECT src,dst,job,conf,why,size,n FROM moves ORDER BY dst")]} if a.full else {}))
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
        elif a.cmd == "apply":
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
                    _json({"ready": r["ready"], "skipped": r["skipped"]})
                    return 1 if r["skipped"] else 0
                return _report({"moved": r["ready"], "skipped": r["skipped"]}, "Nothing was moved. Ready to move")
            if a.plan and a.plan != store.get("plan").get("id"):
                raise ValueError("That is the id of another plan. Run gmst plan and read it first.")
            if a.json and not a.plan:
                raise ValueError("--json needs the plan that you read: --plan ID, as gmst plan printed it.")
            if not a.plan and not _sure(f"Move {n:,} files in {store.root}?", n, f"To say yes without a terminal, add: --plan {store.get('plan')['id']}"):
                return 0
            r = mover.apply(store, line, parts=parts)
            line.end()
            store.set("plan", None)
            if a.json:
                scanner.follow(store, r["went"], [f["path"] for f in r["skipped"]])
                _json({k: v for k, v in r.items() if k != "went"} | {"journal": str(r["journal"])})
                return 1 if r["skipped"] else 0
            code = _report(r, "Moved")
            print(f"To put them back: gmst undo {tools.quoted(a.path)} {r['run']}\nJournal: {r['journal']}")
            if r["empty"]:
                print(f"{len(r['empty']):,} folders are empty now. They were left in place.")
            scanner.follow(store, r["went"], [f["path"] for f in r["skipped"]])
            return code
        elif a.cmd == "leave":
            for f in a.folder:
                plan.leave_alone(store, f, not a.forget)
                store.set("stale", True)
            if a.json:
                return _json({"left_alone": plan.alone(store)})
            print("\n".join(["Left alone:", *(f"  {'all of this folder' if f == '.' else f}" for f in plan.alone(store))]) if plan.alone(store)
                  else "No folder is on the list.")
        elif a.cmd == "clear":
            if a.choice:
                clear.choose(store, a.item, None if a.choice == "forget" else a.choice)
                store.set("stale", True)
            o = clear.offers(store, 10**9 if a.json else a.most)
            if a.json:
                return _json(o)
            for g in o["groups"]:
                print(f"\n{g['title']}: {g['n']:,}, {size(g['bytes'])}\n{g['about']}")
                for x in g["items"]:
                    print(f"  {size(x['size']):>8}  {(x['choice'] or '?'):<8} {x['path']}  ({x['why']})")
            print(f"\nSet aside so far: {o['discard']['n']:,}, {size(o['discard']['bytes'])}. They go to _SetAside when you run gmst plan and gmst apply."
                  if o["groups"] else "Nothing to suggest. Make a plan first with gmst plan.")
        elif a.cmd == "alike":
            if not store.get("scan"):
                raise ValueError(f"Scan first: gmst scan {tools.quoted(a.path)}")
            for f, keep_ in [*((f, True) for f in a.keep), *((f, False) for f in a.back)]:
                sets, f = alike.groups(store), byhand.inside(store, f)
                if not (g := next((g for g in sets if any(i["path"] == f for i in g["items"])), None)):
                    raise ValueError(f"{f} is in no set of photos that look the same.")
                its = [i["path"] for i in g["items"]]
                mine = {byhand.inside(store, x) for x in a.keep}
                alike.choose(store, its, [p for p in its if p in mine] if keep_ else None)
                store.set("stale", True)
            r = store.get("alike") if a.keep or a.back else alike.find(store, line, films=a.films)
            line.end()
            sets = alike.groups(store)
            if a.json:
                print(json.dumps(sets, ensure_ascii=False, indent=1))
                return 0
            if a.keep or a.back:
                gone = [i for g in sets for i in g["items"] if i["choice"] == "discard"]
                print(f"{len(gone):,} photos would go to _SetAside, {size(sum(i['size'] for i in gone))}. {_again(a)}")
                return 0
            for g in sets[:a.most]:
                print(f"\n{'One moment' if g['moment'] else 'Look the same'}, {len(g['items'])} {'films' if g['film'] else 'photos'}")
                for i in g["items"]:
                    print(f"  {i['w']:>5} × {i['h']:<5} {size(i['size']):>8}  {i['path']}")
            if len(sets) > a.most:
                print(f"\n… and {len(sets) - a.most:,} more sets. --most {len(sets)} shows them all.")
            print(f"\n{r['photos']:,} photos, {len(sets):,} sets that look the same. Nothing moves until you choose: --keep FILE, or look at them: gmst ui {tools.quoted(a.path)}")
        elif a.cmd == "runs":
            if a.json:
                return _json(mover.runs(store))
            for r in mover.runs(store):
                print(f"{r['run']}  moved {r['moved']:,}  can be put back: {r['undoable']:,}"
                      + ("" if r["finished"] else "  (was interrupted)"))
        elif a.cmd == "undo":
            run = Path(a.journal) if a.journal else a.run or next((r["run"] for r in mover.runs(store) if r["undoable"]), None)
            if not run:
                raise ValueError("There is nothing to put back.")
            n = sum(f[3] for f in mover.to_undo(store, run))
            if a.json and not a.run and not a.journal:
                raise ValueError(f"--json needs the run, so that nothing goes back by accident. The last one: {run}")
            if not a.run and not a.journal and not _sure(f"Put {n:,} files of the run {run} back?", n, f"To say yes without a terminal, name the run: {run}"):
                return 0
            r = mover.undo(store, run, line)
            line.end()
            scanner.follow(store, r["went"], [f["path"] for f in r["skipped"]])
            clear.forget(store, [back for _, back, _ in r["went"]])
            store.set("plan", None)
            if a.json:
                _json({k: v for k, v in r.items() if k != "went"})
                return 1 if r["skipped"] else 0
            return _report(r, "Put back")
    except (ValueError, mover.Refused, OSError) as e:
        line.end()
        print(e, file=sys.stderr)
        return 2
    finally:
        if store:
            store.close()
    return 0
