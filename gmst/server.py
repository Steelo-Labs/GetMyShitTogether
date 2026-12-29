"""What the page can ask for, and the page in a browser for those who want that (gmst ui --browser).
Listens on this machine only, and only answers its own page.

Any website open in the browser can send requests to 127.0.0.1. So every call
needs the token that is in the page's address, and a Host header that is ours.
"""

from __future__ import annotations

import hmac
import json
import os
import secrets
import shutil
import threading
import time
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import (
    added,
    alike,
    before,
    branch,
    clear,
    dupes,
    extract,
    first,
    fix,
    flow,
    free,
    front,
    health,
    job,
    judge,
    learn,
    mess,
    mover,
    plan,
    preview,
    recipe,
    reports,
    scans,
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
from . import paths as P
from . import scan as scanner
from .store import Store

UI = Path(__file__).parent / "ui"
TYPES = {".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".svg": "image/svg+xml"}


class Busy(Exception):
    pass


class App:
    """One root at a time, one job at a time."""

    def __init__(self) -> None:
        self.root: Path | None = None
        self.job: dict = {"state": "idle"}
        self.flow: flow.Flow | None = None
        self.pairs: list | None = None  # the duplicates, kept from page to page until something changes
        self.trip: dict = {}  # what the last move or undo was, for the page to draw
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.closing = False  # the window waits for the last file

    def store(self) -> Store:
        if not self.root:
            raise ValueError("Choose a drive or a folder first.")
        return Store(self.root)

    def run(self, name: str, work, own: bool = True) -> dict:
        """own: a job for the drive that is open. Work mode has no drive."""
        with self.lock:
            if self.job["state"] == "running":
                raise Busy
            self.stop.clear()
            self.job = {"state": "running", "name": name, "stage": "Starting", "began": time.time()}
        job = self.job

        def progress(**kw):
            if self.flow and "ok" in kw:
                self.flow.went(kw["at"], kw.pop("ok"))
            job.update({"done": None, "total": None} | kw)

        def body():
            store = None
            try:
                store = self.store() if own else None
                job["result"] = work(store, progress, self.stop.is_set)
                job["state"] = "done"
            except scanner.Cancelled:
                job["state"] = "cancelled"
            except (ValueError, mover.Refused, OSError) as e:
                job.update(state="failed", error=str(e))
            except Exception as e:
                traceback.print_exc()
                job.update(state="failed", error=broke(e))
            finally:
                self.pairs = None
                if store:
                    store.close()

        threading.Thread(target=body, daemon=True).start()
        return job

    # ---- reads ----

    def get_state(self, q) -> dict:
        out = {
            "root": str(self.root) if self.root else None,
            "job": dict(self.job),
            "sep": os.sep,
            "scan": None,
            "planned": False,
        }
        if self.root:
            s = self.store()
            out |= {
                "scan": s.get("scan"),
                "planned": s.get("plan") is not None and s.get("scan") is not None,
                "canPlan": not P.is_system_drive_root(self.root),
            }
            if out["scan"] and os.path.ismount(self.root):  # say what the map leaves out
                out["canQuick"] = table.can(self.root) and len(self.root.parts) == 1
                out["old"] = (
                    "closed" not in out["scan"]
                )  # that version left out what it does not sort, and said so only in passing
                try:
                    out["uncounted"] = max(0, shutil.disk_usage(self.root).used - out["scan"]["bytes"])
                except OSError:
                    pass
            s.close()
        return out

    def get_job(self, q) -> dict:
        job = dict(self.job)  # a copy, as the job goes on while this is written out
        if job.get("trip") and self.flow:
            job |= {"arrived": self.flow.done[:], "stayed": self.flow.stayed[:]}
        return job

    def get_trip(self, q) -> dict:
        return self.trip

    def get_peek(self, q) -> dict:
        return self._read(
            lambda s: plan.peek(
                s,
                q.get("at", ""),
                "after" if q.get("mode") == "after" else "now",
                q.get("kind", ""),
                q.get("dupe") == "1",
                q.get("direct") == "1",
            )
        )

    def get_places(self, q) -> dict:
        drives = []
        for d in P.drives():
            try:
                u = shutil.disk_usage(d)
            except OSError:
                continue
            drives.append(
                {
                    "path": d,
                    "used": u.used,
                    "total": u.total,
                    "system": P.is_system_drive_root(Path(d)),
                    "quick": table.can(Path(d)),
                }
            )
        user = [
            str(p)
            for n in ("Downloads", "Desktop", "Documents", "Pictures")
            if (p := Path.home() / n).is_dir() and not P.is_synced(str(p))
        ]
        return {"drives": drives, "folders": [str(Path.home()), *user]}

    def get_browse(self, q) -> dict:
        path = Path(os.path.abspath(q.get("path") or str(Path.home())))
        found = []
        try:
            with os.scandir(path) as it:
                for e in it:
                    if (
                        e.is_dir(follow_symlinks=False)
                        and not P.is_door(e)
                        and not P.is_hidden(e.name, e.stat(follow_symlinks=False))
                    ):
                        found.append(e.name)
        except OSError as e:
            raise ValueError(f"That folder cannot be opened: {e.strerror}") from e
        return {
            "path": str(path),
            "parent": str(path.parent) if path.parent != path else None,
            "folders": sorted(found, key=str.lower)[:500],
        }

    def get_tools(self, q) -> dict:
        return {"servers": judge.find_local(), "reads": extract.available(), "recipes": recipe.built_in()}

    def get_map(self, q) -> dict:
        return self._read(lambda s: plan.treemap(s, "after" if q.get("mode") == "after" else "now", q.get("at", "")))

    def get_units(self, q) -> dict:
        return self._read(
            lambda s: {
                "units": [dict(r) for r in s.rows("SELECT path,why,size,count FROM units ORDER BY size DESC LIMIT 300")]
            }
        )

    def get_dupes(self, q) -> dict:
        def work(s: Store):
            every = self.pairs = self.pairs if self.pairs is not None else dupes.groups(s)
            stay = {r[0] for r in s.rows("SELECT path FROM overrides WHERE folder='stay'")}
            at, whole = max(0, int(q.get("offset", 0))), every
            if find := q.get("find", "").lower():
                every = [g for g in every if any(find in p.lower() for p in (g["keep"], *g["extra"], *g["also"]))]
            gone = [g["size"] for g in whole for p in g["extra"] if p not in stay]
            return {
                "places": dupes.places(whole) if not at else [],
                "all": len(whole),
                "aside": {"n": len(gone), "bytes": sum(gone)},
                "groups": [g | {"stay": [p for p in g["extra"] if p in stay]} for g in every[at : at + 60]],
                "total": len(every),
                "copies": sum(len(g["extra"]) for g in whole),
                "waste": sum(g["waste"] for g in whole),
                "also": sum(len(g["also"]) for g in whole),
                "alsoBytes": sum(g["size"] * len(g["also"]) for g in whole),
                "looked": s.rows("SELECT COUNT(*) FROM files WHERE state='ok'")[0][0],
            }

        return self._read(work)

    def get_alike(self, q) -> dict:
        def work(s: Store):
            every, at = alike.groups(s), max(0, int(q.get("offset", 0)))
            open_ = [g for g in every if not g["answered"]]
            return {
                "ready": bool(alike.readable()),
                "last": s.get("alike"),
                "total": len(every),
                "open": len(open_),
                "more": sum(g["more"] for g in every),
                "discard": {
                    "n": sum(i["choice"] == "discard" for g in every for i in g["items"]),
                    "bytes": sum(i["size"] for g in every for i in g["items"] if i["choice"] == "discard"),
                },
                "groups": every[at : at + 30],
                **({} if at else alike.waiting(s)),
            }

        return self._read(work)

    # ---- work mode: only looks, at repositories the person added ----

    def get_work(self, q) -> dict:
        found = work.load("found")
        if found and any(
            "do" not in s for s in found["same"]
        ):  # an older version found these, and did not say what to do
            try:
                sets.judge(found)
                found["same"].sort(key=lambda s: s["do"]["after"] - s["do"]["before"])
                work.save("found", found)
            except (OSError, ValueError):
                found = None  # the repository has gone or no longer has them
        repos = [r | {"there": os.path.isdir(r["path"])} for r in work.load("repos", [])]
        return {
            "git": repo.there(),
            "repos": repos,
            "found": job.mark(found),
            "picks": work.load("picks", {}),
            "products": bool(work.load("products", False)),
            "old": bool(found)
            and {(r["path"], r["version"]) for r in found["repos"]}
            != {(r["path"], r["version"]) for r in repos if r["on"] and r["there"]},
        }

    def get_sides(self, q) -> dict:
        parts = [int(q.get(k, 0)) for k in ("af", "at", "bf", "bt")]
        return work.sides(int(q.get("a", -1)), int(q.get("b", -1)), (parts[:2], parts[2:]) if all(parts) else None)

    def get_shapes(self, q) -> dict:
        return {"shapes": sets.shapes(int(q.get("set", 0)))}

    def get_brief(self, q) -> dict:
        """A finding, or the first ones of a kind, as a job for an agent. Without a name: all that is on the start page."""
        if q.get("id"):
            return {"text": job.brief(job.pick(str(q["id"]).split(","), of=str(q.get("of", ""))))}
        d = first.code()
        return {"text": job.start(d["cards"], d["repos"])}

    def post_repos(self, b) -> dict:
        """Add the repositories in a folder, or change which ones to look at."""
        known = work.load("repos", [])
        if b.get("add"):
            every = work.repositories(folder := str(scanner.real(b["add"])))
            if b.get("only"):  # this one, and not those that lie in it
                every = [p for p in every if os.path.normcase(p) == os.path.normcase(folder)]
            new = [p for p in every if p not in {r["path"] for r in known}]
            if not every:
                raise ValueError(
                    f"There is no git repository in {folder}, or right inside it. Choose the folder that holds the code: it has a hidden folder “.git” in it."
                )
            known += [{"path": p, "versions": v, "version": v[0], "on": True} for p in new if (v := repo.versions(p))]
        for r in known:
            change = next((c for c in b.get("change", []) if c.get("path") == r["path"]), {})
            r["on"] = bool(change.get("on", r["on"]))
            if change.get("version") in r["versions"]:
                r["version"] = change["version"]
        gone = {str(p) for p in b.get("forget", [])}
        work.save("repos", [r for r in known if r["path"] not in gone])
        if "products" in b:
            work.save("products", b["products"] is True)
        return self.get_work({})

    # ---- where to begin ----

    def get_glance(self, q) -> dict:
        return {"found": first.glance()}

    def get_near(self, q) -> dict:
        return {"repos": first.near()}

    def get_first(self, q) -> dict:
        return first.code()

    def get_repos(self, q) -> dict:
        d = self.get_work({})
        return {k: d[k] for k in ("git", "repos", "products", "old")}

    def post_everything(self, b) -> dict:
        repos, products = self._repos(), bool(work.load("products", False))
        return self.run(
            "everything", lambda _, progress, stop: first.everything(repos, products, progress, stop), own=False
        )

    def post_work(self, b) -> dict:
        repos = [{"path": r["path"], "version": r["version"]} for r in work.load("repos", []) if r["on"]]
        products = bool(work.load("products", False))
        return self.run("work", lambda _, progress, stop: work.find(repos, products, progress, stop), own=False)

    def post_workpick(self, b) -> dict:
        """The list of what to look into. It is only a list: nothing happens to the files."""
        picks = work.load("picks", {})
        for key, why in b.get("set", {}).items():
            if why is None:
                picks.pop(str(key), None)
            else:
                picks[str(key)] = str(why)[:1000]
        work.save("picks", picks)
        return {"picks": picks}

    # ---- one list of all scripts, tests, hooks and commands ----

    def _repos(self) -> list[dict]:
        return [
            {"path": r["path"], "version": r["version"]}
            for r in work.load("repos", [])
            if r["on"] and os.path.isdir(r["path"])
        ]

    def get_devtools(self, q) -> dict:
        threading.Thread(target=tools.ready, daemon=True).start()
        return (tools.page() or {"repos": []}) | {"known": self._repos()}

    def get_ask(self, q) -> dict:
        return tools.ask(q.get("q", "")[:500], q.get("kind", ""))

    def get_toollist(self, q) -> dict:
        return tools.listing(q.get("kind", ""), q.get("repo", ""), q.get("q", "")[:200])

    def post_devtools(self, b) -> dict:
        return self.run("tools", lambda _, progress, stop: tools.look(self._repos(), progress, stop), own=False)

    def get_debt(self, q) -> dict:
        found = work.load("debt")
        if not found:
            return {"found": None, "known": self._repos()}
        given = reports.shown(found)
        plans = steps.make(found, given)
        return {
            "found": job.mark(found),
            "known": self._repos(),
            "given": given,
            "plans": job.mark_steps(found, plans),
            "stages": steps.STAGES,
            "text": steps.text(found, plans),
        }

    def post_report(self, b) -> dict:
        """Take in what another check found, or take it off the list."""
        if (off := b.get("off")) is not None:
            reports.drop(*(str(off[k]) for k in ("tool", "file", "repo")))
            return {}
        found = work.load("debt") or {"repos": []}
        got = reports.add(
            str(b["name"])[:200],
            str(b["text"]).encode(),
            float(b.get("at") or 0) or time.time(),
            found["repos"],
            tools.hush,
            found.get("checks", []),
            str(b.get("of", "")),
        )
        return {k: got[k] for k in ("tool", "count", "files", "gone")} | {
            "of": next(r.get("name", "") for r in found["repos"] if r["path"] == got["repo"])
        }

    def post_debt(self, b) -> dict:
        return self.run("debt", lambda _, progress, stop: tools.look(self._repos(), progress, stop), own=False)

    # ---- which scripts could go into folders, and what would have to change with them ----

    def get_tidy(self, q) -> dict:
        tried, job = work.load("tried"), self.job
        if tried and job.get("name") == "try" and (last := job.get("result")) and last["at"] == tried["at"]:
            tried["said"] = last["said"]  # what the tests said is only in memory, as nobody knows what is in it
        return {"found": work.load("tidy"), "known": self._repos(), "tried": tried}

    def get_try(self, q) -> dict:
        """What could run before and after, for the plan that was made last."""
        plan = work.load("fix" if q.get("of") == "fix" else "tidy")
        if not plan or not any(r["path"] == plan["repo"] for r in self._repos()):
            raise ValueError("Make a plan first.")
        return {
            "runs": [
                {k: o[k] for k in ("id", "say", "folder", "on")}
                | {"first": o["first"] and {k: o["first"][k] for k in ("say", "folder")}}
                for o in branch.offers(plan["repo"], plan["commit"])
            ]
        }

    def post_try(self, b) -> dict:
        repos, one, runs, first = (
            self._repos(),
            str(b.get("repo", "")),
            [str(r) for r in b.get("runs", [])[:100]],
            b.get("setup") is not False,
        )
        return self.run(
            "try", lambda _, progress, stop: branch.attempt(repos, one, runs, first, progress, stop), own=False
        )

    def post_tidy(self, b) -> dict:
        repos, one, moves = self._repos(), str(b.get("repo", "")), b.get("moves")
        if moves is not None:
            moves = {str(m["from"]): str(m["to"]) for m in moves[:2000]}
        return self.run("tidy", lambda _, progress, stop: tidy.look(repos, one, moves, progress, stop), own=False)

    # ---- one repository at a time: its commands, what is in it already, what it says twice and what is tangled ----

    def _of(self, b) -> tuple[str, str]:
        if not (one := next((r for r in self._repos() if r["path"] == b.get("repo")), None)):
            raise ValueError("Choose one of your repositories first.")
        return one["path"], one["version"]

    def _kept(self, name: str) -> dict:
        found, known = work.load(name), self._repos()
        return {"found": found if found and any(r["path"] == found["repo"] for r in known) else None, "known": known}

    def get_everyday(self, q) -> dict:
        d = self._kept("front")
        if f := d["found"]:
            some = front.find(f, q["q"][:300], 12) if q.get("q") else [e for e in f["items"] if e["every"]]
            d["found"] = {k: v for k, v in f.items() if k != "items"} | {
                "total": len(f["items"]),
                "items": [e | {"warns": front.warns(e)} for e in some],
                "files": {k: front.write(f, k) for k in dict.fromkeys(("md", f["fits"]))},
                "bare": sum(e["kind"] == "script" for e in some),
            }
        return d

    def post_everyday(self, b) -> dict:
        one, version = self._of(b)
        return self.run(
            "everyday",
            lambda _, progress, stop: {
                "total": len(front.look(one, version, progress=progress, cancelled=stop)["items"])
            },
            own=False,
        )

    def get_before(self, q) -> dict:
        return self._kept("asked")

    def post_before(self, b) -> dict:
        (one, version), question = self._of(b), str(b.get("q", "")).strip()[:500]
        if not question:
            raise ValueError("Say what you are about to write.")

        def look(_, progress, stop):
            work.save("asked", before.ask(one, question, version, progress, stop) | {"at": time.time()})
            return {}

        return self.run("before", look, own=False)

    def get_new(self, q) -> dict:
        return self._kept("added")

    def post_new(self, b) -> dict:
        one, _ = self._of(b)

        def look(_, progress, stop):  # always what is checked out: that is where somebody works
            work.save("added", added.look(one, "", "HEAD", progress, stop) | {"at": time.time()})
            return {}

        return self.run("new", look, own=False)

    def get_untangle(self, q) -> dict:
        return self._kept("untangle")

    def post_untangle(self, b) -> dict:
        one, version = self._of(b)
        return self.run(
            "untangle",
            lambda _, progress, stop: {
                "circles": len(untangle.look(one, version, progress=progress, cancelled=stop)["circles"])
            },
            own=False,
        )

    def get_fix(self, q) -> dict:
        tried, job = work.load("fixed"), self.job
        if tried and job.get("name") == "tryfix" and (last := job.get("result")) and last["at"] == tried["at"]:
            tried |= {"said": last["said"], "left": last.get("left", [])}
        return self._kept("fix") | {"tried": tried}

    def post_fix(self, b) -> dict:
        (one, version), product = self._of(b), b.get("product") is True
        return self.run(
            "fix",
            lambda _, progress, stop: {
                "fixes": len(fix.look(one, version, product=product, progress=progress, cancelled=stop)["fixes"])
            },
            own=False,
        )

    def post_tryfix(self, b) -> dict:
        (one, _), repos, runs, first = (
            self._of(b),
            self._repos(),
            [str(r) for r in b.get("runs", [])[:100]],
            b.get("setup") is not False,
        )
        if (work.load("fix") or {}).get("id") != b.get("plan"):
            raise ValueError("The plan changed since you read it. Look at it again first.")
        return self.run(
            "tryfix",
            lambda _, progress, stop: branch.attempt(repos, one, runs, first, progress, stop, fixes=True),
            own=False,
        )

    # ---- how this computer is doing ----

    def get_health(self, q) -> dict:
        return work.load("health") or {"found": None}

    def post_health(self, b) -> dict:
        return self.run("health", lambda _, progress, stop: health.look(progress, stop), own=False)

    # ---- room on the drives: what developer tools can make again ----

    def get_free(self, q) -> dict:
        found = work.load("free")
        places, drives = work.load("free-places"), []
        for d in dict.fromkeys(
            free.drive_of(x)
            for x in [*(x["path"] for x in (found or {"items": []})["items"]), *work.load("free-roots", [])]
        ):
            try:
                u = shutil.disk_usage(d)
                drives.append({"path": d, "free": u.free, "total": u.total})
            except OSError:
                continue
        if places is None:  # the first time: the ones that work mode knows
            places = [{"path": r["path"], "on": True} for r in work.load("repos", [])]
        return {
            "places": [p | {"there": os.path.isdir(p["path"])} for p in places],
            "found": found,
            "sums": free.summary(found) if found else None,
            "waiting": free.waiting(),
            "drives": drives,
        }

    def post_freeplaces(self, b) -> dict:
        """Which folders with projects to look in."""
        known = self.get_free({})["places"]
        if b.get("add"):
            folder = str(scanner.real(b["add"]))
            if P.is_synced(folder):
                raise ValueError(f"{folder} is synced with the cloud, so it is left alone.")
            if folder not in {p["path"] for p in known}:
                known.append({"path": folder, "on": True})
        change, gone = (
            {str(c.get("path")): bool(c.get("on")) for c in b.get("change", [])},
            {str(p) for p in b.get("forget", [])},
        )
        work.save(
            "free-places",
            [{"path": p["path"], "on": change.get(p["path"], p["on"])} for p in known if p["path"] not in gone],
        )
        return self.get_free({})

    def post_discover(self, b) -> dict:
        """Find the repositories on every drive, and put them on the list of places."""

        def look(_, progress, stop):
            known = self.get_free({})["places"]
            new = [p for p in free.discover(progress, stop) if p not in {k["path"] for k in known}]
            work.save(
                "free-places",
                [{"path": p["path"], "on": p["on"]} for p in known] + [{"path": p, "on": True} for p in new],
            )
            return {"new": len(new)}

        return self.run("discover", look, own=False)

    def post_free(self, b) -> dict:
        folders = [p["path"] for p in self.get_free({})["places"] if p["on"] and p["there"]]

        def look(_, progress, stop):
            free.find(folders, progress, stop)

        return self.run("free", look, own=False)

    def post_setaside(self, b) -> dict:
        keys = [str(k) for k in b.get("keys", [])]
        if len(set(keys)) != b.get("folders"):
            raise ValueError("That is not what the page showed. Look again first.")
        return self.run("setaside", lambda _, progress, stop: free.set_aside(keys, progress, stop), own=False)

    def post_freeback(self, b) -> dict:
        return self.run(
            "freeback",
            lambda _, progress, stop: free.back(str(b.get("root", "")), str(b.get("run", "")), progress, stop),
            own=False,
        )

    def get_picture(self, q) -> dict:
        return self._read(
            lambda s: {
                "src": preview.picture(
                    s, q.get("path", ""), min(1600, max(64, int(q.get("side", 320)))), q.get("asked") == "1"
                )
            }
        )

    def get_clear(self, q) -> dict:
        return self._read(lambda s: clear.offers(s, min(5000, int(q.get("most", 60)))))

    def get_mess(self, q) -> dict:
        def work(s: Store):
            try:
                free = shutil.disk_usage(s.root).free
            except OSError:
                free = None
            return {"here": mess.any_here(s.root), "free": free, "last": s.get("mess")}

        return self._read(work)

    def get_where(self, q) -> dict:
        return {"found": where.find(q.get("q", ""))}

    def get_plan(self, q) -> dict:
        return self._read(plan.summary)

    def get_moves(self, q) -> dict:
        def work(s: Store):
            where, args = _shown(q)
            n = s.rows(f"SELECT COUNT(*) FROM moves WHERE {where}", args)[0][0]
            rows = s.rows(
                f"SELECT src,dst,job,conf,why,size,keeper,n,whole FROM moves WHERE {where} "
                "ORDER BY conf, src LIMIT 80 OFFSET ?",
                [*args, max(0, int(q.get("offset", 0)))],
            )
            return {"moves": [dict(r) for r in rows], "total": n, "groups": plan.groups(s, q.get("folder", ""))}

        return self._read(work)

    def get_changed(self, q) -> dict:
        """What the person decided here, and what the other drives remember."""
        return self._read(
            lambda s: {
                "files": [
                    dict(r)
                    for r in s.rows(
                        "SELECT path,folder FROM overrides UNION SELECT path,folder FROM spent WHERE path NOT IN (SELECT path FROM overrides) ORDER BY path LIMIT 500"
                    )
                ],
                "elsewhere": [{k: x[k] for k in ("root", "path", "drive", "place")} for x in learn.elsewhere(s)[:500]],
            }
        )

    def get_runs(self, q) -> dict:
        return self._read(lambda s: {"runs": mover.runs(s)})

    def _read(self, work):
        s = self.store()
        try:
            return work(s)
        finally:
            s.close()

    # ---- actions ----

    def _edit(self, work) -> dict:
        """A change to the plan. Never while a job reads it."""
        if self.job["state"] == "running":
            raise Busy

        def and_mark(s: Store):
            work(s)
            s.set("stale", True)

        self._read(and_mark)
        return {"ok": True}

    def post_open(self, b) -> dict:
        root = scanner.check_root(str(b.get("path", "")))
        if self.job["state"] == "running":
            raise Busy
        self.root, self.job, self.flow, self.trip = root, {"state": "idle"}, None, {}
        return self.get_state({})

    def post_scan(self, b) -> dict:
        def work(s, progress, stop):
            s.set("plan", None)
            if isinstance(b.get("quick"), bool):
                s.set("quick", b["quick"])
            result = scanner.scan(s, progress, stop, quick=bool(s.get("quick")))
            if not P.is_system_drive_root(
                s.root
            ):  # a first plan now, as looking for copies can take long. It is made again after that
                progress(stage="Making a first plan", step=1)
                plan.make(s, progress, stop, quick=True)
                s.set("stale", True)
                progress(stage="Looking for copies", step=2, draft=plan.draft(s))
            else:
                progress(stage="Looking for copies", step=2)
            dupes.find(s, progress, stop)
            if not P.is_system_drive_root(s.root):
                progress(stage="Finishing the plan", step=3)
                plan.make(s, progress, stop)
            return result

        out = self.run("scan", work)
        self.flow, self.trip = None, {}
        return out

    def post_replan(self, b) -> dict:
        return self.run("plan", plan.make)

    def post_settings(self, b) -> dict:
        def work(s: Store):
            now = plan.settings(s)
            for k, default in plan.DEFAULTS.items():
                if k in b:
                    if type(b[k]) is not type(default):
                        raise ValueError(f"Wrong value for {k}.")
                    now[k] = b[k]
            s.set("settings", plan.checked(now))

        return self._edit(work)

    def post_recipe(self, b) -> dict:
        if "id" in b:
            if b["id"] not in {r["id"] for r in recipe.built_in()}:
                raise ValueError("There is no such recipe.")
            new = recipe.load(b["id"])
        else:
            new = recipe.validate(b)
        return self._edit(lambda s: s.set("recipe", new))

    def post_group(self, b) -> dict:
        return self._edit(
            lambda s: plan.name_group(s, str(b.get("key", "")), str(b.get("name") or ""), b.get("flat") is True)
        )

    def post_suggest(self, b) -> dict:
        def work(s, progress, stop):
            opts = plan.settings(s)
            if not opts["model_url"]:
                raise ValueError("Choose a local model first.")
            progress(stage="Asking the local model for folder ideas")
            now = plan.current_recipe(s)
            sample = [
                r[0]
                for r in s.rows(
                    "SELECT path FROM files WHERE state='ok' AND kind='document' "
                    "ORDER BY substr(full||path, 3), random() LIMIT 150"
                )
            ]
            sample = sample or [
                r[0] for r in s.rows("SELECT path FROM files WHERE state='ok' ORDER BY random() LIMIT 150")
            ]
            try:
                model = judge.connect(opts["model_url"], opts["model"])
                if not isinstance(model, judge.ChatModel):
                    raise ValueError("This model decides but does not write. Choose a chat model for ideas.")
                ideas = model.suggest(sample, now)
            except judge.ModelError as e:
                raise ValueError(str(e)) from e
            have = {f["path"].lower() for f in now["folders"]}
            good = []
            for idea in ideas:
                try:
                    f = recipe.validate({"folder": [idea | {"kinds": ["document"]}]})["folders"][0]
                except (ValueError, AttributeError):
                    continue
                if f["path"].lower() not in have:
                    good.append(f)
            return {"ideas": good}

        return self.run("suggest", work)

    def post_keep(self, b) -> dict:
        """Which copies of one set are kept. The others are set aside. At least one is always kept."""
        group, keep = [str(p) for p in b.get("group", [])], [str(p) for p in b.get("keep", [])]
        if not keep or not set(keep) <= set(group):
            raise ValueError("One copy always stays. Choose which one.")
        return self._edit(lambda s: dupes.keep(s, group, keep))

    def post_keepin(self, b) -> dict:
        """Of every set with a copy in this folder, keep that one. Says how it was, so that it can be taken back."""
        before = []
        out = self._edit(lambda s: before.append(dupes.keep_in(s, str(b.get("folder", "")))))
        return out | {"before": before[0]}

    def post_keepers(self, b) -> dict:
        return self._edit(lambda s: dupes.restore(s, b.get("before") or {}))

    def post_override(self, b) -> dict:
        paths, folder, every, before = [str(p) for p in b.get("paths", [])][:5000], b.get("folder"), b.get("every"), []

        def work(s: Store):
            if isinstance(b.get("restore"), list):  # take back what was done to many at once
                with s.db:
                    s.db.executemany("DELETE FROM overrides WHERE path=?", [(str(p),) for p, _ in b["restore"]])
                    s.db.executemany(
                        "INSERT INTO overrides VALUES(?,?)", [(str(p), str(f)) for p, f in b["restore"] if f]
                    )
                return learn.taken_back(s, [str(p) for p, _ in b["restore"]])
            if isinstance(every, dict):  # all that the page shows, also what is further down
                where, args = _shown(every)
                paths.extend(
                    r[0] for r in s.rows(f"SELECT src FROM moves WHERE {where} AND job IN ('tidy','review')", args)
                )
                had = dict(s.rows("SELECT path,folder FROM overrides"))
                before.extend([p, had.get(p)] for p in paths)
            if folder not in (None, "stay", "clear") and folder not in {
                f["id"] for f in plan.current_recipe(s)["folders"]
            }:
                raise ValueError("There is no such folder in the recipe.")
            with s.db:
                s.db.executemany("DELETE FROM overrides WHERE path=?", [(p,) for p in paths])
                s.db.executemany("DELETE FROM spent WHERE path=?", [(p,) for p in paths])
                if folder:
                    s.db.executemany("INSERT INTO overrides VALUES(?,?)", [(p, folder) for p in set(paths)])
            learn.taken_back(s, paths)

        return self._edit(work) | {"before": before}

    def post_forget(self, b) -> dict:
        """Learn nothing more from a file on another drive."""
        return self._edit(lambda s: learn.forget(str(b.get("root", "")), str(b.get("path", ""))))

    def post_alike(self, b) -> dict:
        """Look for photos that look the same. Only when asked: every photo has to be read. Films only when that is asked too."""
        films = b.get("films") is True
        return self.run("alike", lambda *a: alike.find(*a, films=films))

    def post_mess(self, b) -> dict:
        """Weigh what developer programs left behind. Changes nothing, not even the plan."""
        return self.run("mess", mess.look)

    def post_pick(self, b) -> dict:
        keep = b.get("keep")
        return self._edit(
            lambda s: alike.choose(
                s, [str(p) for p in b.get("group", [])], None if keep is None else [str(p) for p in keep]
            )
        )

    def post_choose(self, b) -> dict:
        """Keep or discard. Only a “discard”, or taking one back, changes the plan."""
        paths, choice = [str(p) for p in b.get("paths", [])], b.get("choice")
        if self.job["state"] == "running":
            raise Busy

        def work(s: Store) -> dict:
            before = {r["path"] for r in clear.discarded(s)}
            if isinstance(b.get("restore"), dict):
                for c in ("keep", "discard", None):
                    clear.choose(s, [str(p) for p, was in b["restore"].items() if was == c], c)
                s.set("stale", True)
                return {"ok": True, "stale": True}
            many = clear.of_group(s, str(b["group"]), choice) if "group" in b else []
            had = dict(s.rows("SELECT path,choice FROM choices"))
            clear.choose(s, many or paths, choice)
            if before != {r["path"] for r in clear.discarded(s)}:
                s.set("stale", True)
            return {"ok": True, "stale": plan.is_stale(s), "before": {p: had.get(p) for p in many}}

        return self._read(work)

    def post_alone(self, b) -> dict:
        return self._edit(lambda s: plan.leave_alone(s, str(b.get("path", "")), b.get("on") is not False))

    def post_apply(self, b) -> dict:
        def work(s, progress, stop):
            now = s.get("plan")
            if now is None or plan.is_stale(s) or not b.get("plan") or now.get("id") != b["plan"]:
                raise ValueError("The plan changed since you read it. Look at it again first.")
            parts = tuple(p for p in mover.PARTS if p in b.get("parts", ()))
            moves = mover.planned(s, parts)
            if not moves or sum(m["n"] for m in moves) != b.get("files"):
                raise ValueError("That is not what the page showed. Look at the plan again first.")
            every = {m["job"] for m in s.rows("SELECT DISTINCT job FROM moves")} <= set(parts)
            self._set_out(
                flow.Flow((r["src"], r["dst"], r["size"], r["n"]) for r in moves),
                {"back": False, "tiles": plan.treemap(s)["tiles"] if every else None, "facts": flow.facts(s, parts)},
            )
            result = mover.apply(s, progress, stop, parts)
            self.trip["run"] = result["run"] if not result["stopped"] and not result["skipped"] else None
            return self._landed(
                s,
                progress,
                result,
                result
                | {
                    "skipped": result["skipped"][:300],
                    "skippedCount": len(result["skipped"]),
                    "empty": result["empty"][:300],
                    "emptyCount": len(result["empty"]),
                },
            )

        return self.run("apply", work)

    def post_undo(self, b) -> dict:
        def work(s, progress, stop):
            run = str(b.get("run", ""))
            back = mover.to_undo(s, run)
            if sum(f[3] for f in back) != b.get("files"):
                raise ValueError("What can be put back changed since you looked. Look again first.")
            # Straight after a move that went to plan, the same map plays backwards.
            tiles = self.trip.get("tiles") if self.trip.get("run") == run and not self.trip["back"] else None
            self._set_out(flow.Flow(back, back=True), {"back": True, "tiles": tiles, "facts": None})
            result = mover.undo(s, run, progress, stop)
            clear.forget(s, [b for _, b, _ in result["went"]])
            return self._landed(
                s,
                progress,
                result,
                result | {"skipped": result["skipped"][:300], "skippedCount": len(result["skipped"])},
            )

        return self.run("undo", work)

    def _set_out(self, lanes: flow.Flow, trip: dict) -> None:
        self.flow, self.trip = lanes, trip | {"lanes": lanes.lanes, "run": None}
        self.job["trip"] = True

    def _landed(self, s: Store, progress, full: dict, result: dict) -> dict:
        """The files are in place, and the page may say so. Then the index is made to match the drive.
        If that fails the move still happened, so it must not be called a failure."""
        result.pop("went")
        self.job["result"] = result
        s.set("plan", None)
        progress(stage="Checking the result")
        try:
            scanner.follow(s, full["went"], [f["path"] for f in full["skipped"]])
            plan.make(s)
        except Exception:
            traceback.print_exc()
            s.set("scan", None)
        return result

    def post_enough(self, b) -> dict:
        """No more reading of scans: the plan is made without the rest."""
        scans.ENOUGH.set()
        return {"ok": True}

    def post_cancel(self, b) -> dict:
        self.stop.set()
        return {"ok": True}


def _shown(q: dict) -> tuple[str, list]:
    """The moves that the plan page shows: of one folder, with this in their name, in this folder within it."""
    where, args = "folder=?", [str(q.get("folder", ""))]
    if q.get("find"):
        where += " AND instr(lower(src), ?)>0"
        args.append(str(q["find"]).lower())
    if q.get("group"):
        where += " AND grp=?"
        args.append(str(q["group"]))
    return where, args


def answer(app: App, prefix: str, name: str, arg: dict) -> tuple[int, dict]:
    """One call of the page, through the window or through the local address."""
    method = getattr(app, f"{prefix}_{name}", None)
    if not method:
        return 404, {"error": "There is no such call."}
    try:
        out = method(arg)
        if prefix == "post":
            app.pairs = None
        return 200, out
    except Busy:
        return 409, {"error": "Wait for the current job to finish, or stop it."}
    except (ValueError, mover.Refused, OSError) as e:
        return 400, {"error": str(e), "instead": getattr(e, "instead", "")}
    except Exception as e:
        traceback.print_exc()
        return 500, {"error": broke(e)}


def broke(e: Exception) -> str:
    return f"Something broke inside the tool ({type(e).__name__}: {str(e)[:200]}). Nothing was lost. Please tell us on GitHub."


def handler(app: App, token: str, port: int):
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = 60

        def log_message(self, *a):
            pass

        def _send(self, code: int, body: bytes, kind: str = "application/json"):
            self.send_response(code)
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none'; "
                "frame-ancestors 'none'",
            )
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, data):
            self._send(code, json.dumps(data, ensure_ascii=False).encode("utf-8", "replace"))

        def _known(self) -> bool:
            return hmac.compare_digest(self.headers.get("X-GMST-Token", "").encode(), token.encode())

        def _api(self, prefix: str, name: str, arg):
            if not self._known():
                return self._json(403, {"error": "Open the page from the link in the terminal."})
            self._json(*answer(app, prefix, name, arg))

        def do_GET(self):
            if self.headers.get("Host") not in hosts:
                return self._json(403, {"error": "Wrong address."})
            u = urlsplit(self.path)
            if u.path.startswith("/api/"):
                return self._api("get", u.path[5:], {k: v[0] for k, v in parse_qs(u.query).items()})
            name = "index.html" if u.path == "/" else u.path[1:]
            file = UI / name
            if "/" in name or "\\" in name or file.suffix not in TYPES or not file.is_file():
                return self._json(404, {"error": "Not found."})
            self._send(200, file.read_bytes(), TYPES[file.suffix])

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            if self.headers.get("Host") not in hosts or length > (
                2 * reports.MOST if self.path.partition("?")[0] == "/api/report" else 8 << 20
            ):
                self.close_connection = True
                return self._json(403, {"error": "Refused."})
            if not self._known():  # before anything of it is read
                self.close_connection = True
                return self._json(403, {"error": "Open the page from the link in the terminal."})
            try:
                body = json.loads(self.rfile.read(length) or b"{}")
                if not isinstance(body, dict):
                    raise ValueError
            except ValueError:
                return self._json(400, {"error": "That request makes no sense."})
            path = urlsplit(self.path).path
            self._api("post", path[5:] if path.startswith("/api/") else "", body)

    return Handler


def serve(path: str | None = None, port: int = 0, open_browser: bool = True) -> None:
    app = App()
    if path:
        app.root = scanner.check_root(path)
    token = os.environ.get("GMST_TOKEN") or secrets.token_urlsafe(24)
    server = ThreadingHTTPServer(("127.0.0.1", port), BaseHTTPRequestHandler)
    server.RequestHandlerClass = handler(app, token, server.server_port)
    server.daemon_threads = True
    url = f"http://127.0.0.1:{server.server_port}/#{token}"
    print(f"GetMyShitTogether is open at {url}\nTo stop, press Ctrl+C or close this window.", flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        if app.job["state"] == "running":
            app.stop.set()
            print("Finishing the current file…")
            while app.job["state"] == "running":
                time.sleep(0.1)
