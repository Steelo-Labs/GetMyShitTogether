"""The command line. With no command it opens the page."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from . import __version__, dupes, mover, plan, recipe
from . import scan as scanner
from .store import Store


def size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {unit}" if unit == "B" or n >= 100 else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.2f} TB"


class Line:
    """One line of progress, rewritten in place."""

    def __init__(self) -> None:
        self.last = 0.0
        self.on = sys.stderr.isatty()

    def __call__(self, stage: str = "", done=None, total=None, files=None, **_) -> None:
        if self.on and time.time() - self.last > 0.1:
            self.last = time.time()
            what = f"{files:,} files" if files else f"{100 * (done or 0) // total}%" if total else ""
            print(f"\r{stage} {what}".ljust(60), end="", file=sys.stderr, flush=True)

    def end(self) -> None:
        if self.on:
            print("\r" + " " * 60 + "\r", end="", file=sys.stderr, flush=True)


def _report(result: dict, verb: str) -> int:
    print(f"{verb} {result['moved']:,} files. Skipped {len(result['skipped']):,}.")
    for s in result["skipped"][:20]:
        print(f"  left alone: {s['path']} ({s['why']})")
    if len(result["skipped"]) > 20:
        print(f"  … and {len(result['skipped']) - 20:,} more")
    return 1 if result["skipped"] else 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="gmst", description="Tidy a whole drive. Delete nothing.")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd")
    s = sub.add_parser("ui", help="open the page (this is the default)")
    s.add_argument("path", nargs="?")
    s.add_argument("--port", type=int, default=0)
    s.add_argument("--no-browser", action="store_true")
    for name, text in (("scan", "list the files, find duplicates and show what is there"),
                       ("plan", "propose a place for every file; moves nothing"),
                       ("apply", "carry out the plan last made"), ("runs", "list what was done before")):
        s = sub.add_parser(name, help=text)
        s.add_argument("path")
        if name == "plan":
            s.add_argument("--recipe", help="a built-in recipe or a .toml file")
            s.add_argument("--loose-only", action="store_true", default=None, help="only Downloads, Desktop and the like")
            s.add_argument("--ocr", action="store_true", default=None, help="read text in scans and pictures (slow)")
            s.add_argument("--model-url", help="a model server on this computer")
            s.add_argument("--model")
            s.add_argument("--full", action="store_true", help="print every move")
        if name == "apply":
            s.add_argument("--yes", action="store_true", help="do not ask")
    s = sub.add_parser("leave", help="leave whole folders alone; with no folder, list them")
    s.add_argument("path")
    s.add_argument("folder", nargs="*")
    s.add_argument("--forget", action="store_true", help="sort these folders again after all")
    s = sub.add_parser("undo", help="put the files of a run back")
    s.add_argument("path")
    s.add_argument("run", nargs="?", help="default: the last run")
    s.add_argument("--journal", help="a journal file, for a drive that was sorted on another computer")
    a = ap.parse_args(argv)

    if a.cmd in (None, "ui"):
        from .server import serve
        try:
            serve(getattr(a, "path", None), getattr(a, "port", 0), not getattr(a, "no_browser", False))
        except scanner.RootRefused as e:
            print(e, file=sys.stderr)
            return 2
        return 0

    line = Line()
    store = None
    try:
        store = Store(scanner.check_root(a.path))
        if a.cmd == "scan":
            store.set("plan", None)
            r = scanner.scan(store, line)
            dupes.find(store, line)
            line.end()
            g = dupes.groups(store)
            print(f"{r['files']:,} files, {size(r['bytes'])}. {r['units']:,} projects and apps stay whole.")
            print(f"{sum(len(x['extra']) for x in g):,} extra copies take {size(sum(x['waste'] for x in g))}.")
            if r["unreadable"]:
                print(f"{r['unreadable']:,} places could not be read.")
        elif a.cmd == "plan":
            if not store.get("scan"):
                raise ValueError(f"Scan first: gmst scan \"{a.path}\"")
            if a.recipe:
                store.set("recipe", recipe.load(a.recipe))
            opts = plan.settings(store)
            opts |= {k: v for k, v in (("ocr", a.ocr), ("model_url", a.model_url), ("model", a.model),
                                       ("scope", "loose" if a.loose_only else None)) if v is not None}
            store.set("settings", opts)
            r = plan.make(store, line)
            line.end()
            p = plan.summary(store)
            print(f"{p['moves']:,} of {p['files']:,} files would move.\n")
            for f in p["folders"]:
                if f["n"]:
                    print(f"  {f['n']:>7,}  {size(f['bytes']):>8}  {f['path']}")
            print(f"  {p['dupes']['n']:>7,}  {size(p['dupes']['bytes']):>8}  _Duplicates")
            print(f"  {p['review']['n']:>7,}  {size(p['review']['bytes']):>8}  _Review")
            if a.full:
                for m in store.rows("SELECT src,dst,why FROM moves ORDER BY dst"):
                    print(f"{m['src']}  →  {m['dst']}  ({m['why']})")
            if r["problem"]:
                print(r["problem"], file=sys.stderr)
        elif a.cmd == "apply":
            if store.get("plan") is None or plan.is_stale(store):
                raise ValueError("There is no plan, or it is out of date because something changed. Run gmst plan first.")
            n = store.rows("SELECT COUNT(*) FROM moves")[0][0]
            if not n:
                raise ValueError("There is no plan with moves in it. Make one with gmst plan.")
            if not a.yes and input(f"Move {n:,} files in {store.root}? Type yes: ").strip().lower() != "yes":
                print("Nothing was moved.")
                return 0
            r = mover.apply(store, line)
            line.end()
            store.set("plan", None)
            code = _report(r, "Moved")
            print(f"To put them back: gmst undo \"{a.path}\" {r['run']}\nJournal: {r['journal']}")
            if r["empty"]:
                print(f"{len(r['empty']):,} folders are empty now. They were left in place.")
            scanner.scan(store)
            return code
        elif a.cmd == "leave":
            for f in a.folder:
                plan.leave_alone(store, f, not a.forget)
                store.set("stale", True)
            print("\n".join(["Left alone:", *(f"  {'all of this folder' if f == '.' else f}" for f in plan.alone(store))]) if plan.alone(store)
                  else "No folder is on the list.")
        elif a.cmd == "runs":
            for r in mover.runs(store):
                print(f"{r['run']}  moved {r['moved']:,}  can be put back: {r['undoable']:,}"
                      + ("" if r["finished"] else "  (was interrupted)"))
        elif a.cmd == "undo":
            run = Path(a.journal) if a.journal else a.run or next((r["run"] for r in mover.runs(store) if r["undoable"]), None)
            if not run:
                raise ValueError("There is nothing to put back.")
            r = mover.undo(store, run, line)
            line.end()
            scanner.scan(store)
            return _report(r, "Put back")
    except (ValueError, mover.Refused, OSError) as e:
        line.end()
        print(e, file=sys.stderr)
        return 2
    finally:
        if store:
            store.close()
    return 0
