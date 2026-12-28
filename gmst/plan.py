"""Stage 3: a proposed place for every file. Writes to the index, never to the drive."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import secrets
from collections import Counter, defaultdict, deque
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from . import clear, dupes, extract, group, hold, judge, learn, meaning, scans
from . import paths as P
from . import recipe as recipes
from .hold import alone, leave_alone  # noqa: F401
from .scan import Cancelled, Progress, add_up
from .store import Store

DEFAULTS = {
    "scope": "all",      # all: also folders with a name that lie in Downloads and the like, whole
                         # loose: only loose files
    "dupes": True,       # gather extra copies in _Duplicates
    "review": True,      # gather unplaceable loose files in _Review; else leave them
    "scans": True,       # read scans and photos of papers, if this version can
    "split": True,       # folders within folders: days, clients, and the folders a person already has
    "learn": True,       # a file that a person placed is an example for others like it
    "share": True,       # also on the other drives that this person opens
    "model_url": "", "model": "",
}
OWN = "_own"  # stands for all folders that the person made and the recipe does not know
# Files that mean nothing without the one they belong to.
SIDECAR = re.compile(r"\.(xmp|srt|vtt|ass|ssa|sub|idx|nfo|aae|thm|lrc|cue|pp3|dop|json|r\d\d|z\d\d|\d{3})$", re.I)
MEDIA = ("photo", "video", "audio")
READING = "Reading scans and pictures"
PAPER = 10  # words on a picture before it can be a paper
PHOTOS = (".heic", ".jpg", ".jpeg")


def settings(store: Store) -> dict:
    return DEFAULTS | (store.get("settings") or {})


def checked(opts: dict) -> dict:
    """The same settings, when the model that they name is on this computer and answers."""
    if opts["model_url"]:
        try:
            opts = opts | {"model_url": judge.check_local(opts["model_url"])}
            judge.connect(opts["model_url"], opts["model"])
        except judge.ModelError as e:
            raise ValueError(str(e)) from e
    return opts


def current_recipe(store: Store) -> dict:
    return store.get("recipe") or recipes.load()


def is_stale(store: Store) -> bool:
    """Was something changed since the plan was made? Also from another root: a folder to leave alone, or a new lesson.
    A plan of an older version may name a folder that is called something else now."""
    plan = store.get("plan") or {}
    return bool(store.get("stale")) or bool(store.rows("SELECT 1 FROM moves WHERE folder=? LIMIT 1", [P.CLEAR_BEFORE])) or plan.get("alone", []) != alone(store) or "elsewhere" in plan and plan["elsewhere"] != _elsewhere(store)


def _elsewhere(store: Store) -> str:
    """What the other drives have to teach, if this one listens."""
    opts = settings(store)
    return learn.state(store) if opts["learn"] and opts["share"] else ""


def _judge_all(store: Store, rows: list, recipe: dict, opts: dict, progress: Progress,
               cancelled: Callable[[], bool]) -> tuple[dict[str, judge.Verdict], str | None]:
    """Cheapest signal first: name and folder, then the text, then a model."""
    root = P.native(store.root)
    reads = extract.available()
    opts = opts | {"scans": opts["scans"] and reads["scans"]}
    model = judge.connect(opts["model_url"], opts["model"]) if opts["model_url"] else None
    problem = None
    seen: dict[str, str] = {}
    if opts["scans"]:
        # A model that can see looks at the pictures itself, but nobody asks it about the photos of a camera.
        seen, end = _read_scans(store, root, [r for r in rows if scans.unread(r["ext"], r["text"]) and judge.rules(r["path"], r["ext"], r["kind"], None, recipe).conf < 0.85
                                              and not (model and model.sees and r["ext"] in scans.PICTURES and not extract.camera_year(os.path.join(root, *r["path"].split("/"))))], progress, cancelled)
        if end == "skipped":  # and not only for now: every small change makes the plan again
            opts["scans"] = False
            store.set("settings", settings(store) | {"scans": False})
        elif end == "broken":
            problem = "The reader for scans does not start on this computer. Scans and photos of papers were placed by their names."
    folders = [{k: v for k, v in f.items() if k not in ("path", "off")} for f in recipe["folders"]]
    key = hashlib.sha256(json.dumps([folders, opts["scans"], opts["model_url"], opts["model"], reads, meaning.ready(), judge.RULES])
                         .encode()).hexdigest()[:16]
    cached = {r["path"]: r for r in store.rows("SELECT * FROM judged WHERE recipe=?", (key,))}
    out: dict[str, judge.Verdict] = {}
    fresh: list[str] = []
    hard: list[tuple[str, str]] = []
    doubted: list[tuple[str, str]] = []
    texts: list[tuple[str, str]] = []

    def save():
        with store.db:
            store.db.executemany("UPDATE files SET text=? WHERE path=?", texts)
            store.db.executemany("INSERT OR REPLACE INTO judged VALUES(?,?,?,?,?,?,?)", [
                (p, by_path[p]["size"], by_path[p]["mtime"], key, out[p].folder, out[p].conf, out[p].why)
                for p in fresh])
        texts.clear()
        fresh.clear()

    by_path = {r["path"]: r for r in rows}
    for i, r in enumerate(rows):
        if i % 200 == 0:
            if cancelled():
                save()
                raise Cancelled
            progress(stage="Reading files", done=i, total=len(rows), at=r["path"])
        c = cached.get(r["path"])
        if c and (c["size"], c["mtime"]) == (r["size"], r["mtime"]):
            out[r["path"]] = judge.Verdict(c["folder"], c["conf"], c["why"])
            continue
        v = judge.rules(r["path"], r["ext"], r["kind"], None, recipe)
        full = os.path.join(root, *r["path"].split("/"))
        picture = r["ext"] in scans.PICTURES and v.conf < 0.85
        if picture and model and model.sees and not extract.camera_year(full):  # a camera photo needs nobody to look at it
            hard.append((r["path"], ""))
        elif r["ext"] in extract.QUICK or v.conf < 0.85 and (r["ext"] in extract.READERS or picture):
            text = seen.get(r["path"], r["text"])  # also what was read before the reading was turned off
            if picture:
                text = text or ""
            elif text is None:
                if cancelled():
                    save()
                    raise Cancelled
                progress(stage="Reading files", done=i, total=len(rows), at=r["path"])
                text = extract.text(full, r["ext"], r["size"])
                texts.append((text, r["path"]))
            if picture:
                # A paper, whatever took the picture of it. It takes some words: a photo of a shop has a few on it too.
                paper = judge.rules(r["path"], r["ext"], "document", text, recipe) if len(text.split()) >= PAPER else v
                if paper.conf < judge.SURE and scans.is_receipt(text):
                    paper = judge.rules(r["path"], r["ext"], "document", f"receipt invoice number {text}", recipe)
                v = paper if paper.folder and paper.conf >= judge.SURE else v
            else:
                v = judge.rules(r["path"], r["ext"], r["kind"], text, recipe)
            if v.conf < judge.SURE and r["kind"] == "document" and r["ext"] not in P.TECHNICAL:
                hard.append((r["path"], text))
            if r["kind"] == "document" and r["ext"] not in P.TECHNICAL and len(text) >= 40 and judge.in_doubt(v):
                doubted.append((r["path"], text))
        out[r["path"]] = v
        if not any(waiting and waiting[-1][0] == r["path"] for waiting in (hard, doubted)):  # those are remembered once everybody was asked
            fresh.append(r["path"])
        if len(fresh) > 2000:
            save()

    # What the rules could not place, or by one word only: does it mean much the same as papers of one kind?
    if doubted:
        second = judge.by_meaning([text for _, text in doubted], [out[p] for p, _ in doubted], recipe,
                                  lambda done, total: progress(stage="Comparing with other papers", done=done, total=total), cancelled)
        if cancelled():
            save()
            raise Cancelled
        out |= {path: v for (path, _), v in zip(doubted, second or ()) if v}
        hard += [(p, text) for (p, text), v in zip(doubted, second or ()) if v and not v.folder]  # placed no more

    asked = True
    if model and hard:
        try:
            for i in range(0, len(hard), model.BATCH):
                if cancelled():
                    raise Cancelled
                part = hard[i:i + model.BATCH]
                progress(stage="Asking the local model", done=i, total=len(hard), at=part[0][0])
                files = [{"path": p, "text": t, "image": judge.picture(os.path.join(root, *p.split("/")), by_path[p]["ext"],
                                                                       by_path[p]["size"]) if model.sees else None}
                         for p, t in part]
                for (path, _), v in zip(part, model.judge(files, recipe)):
                    if v and v.folder and (v.conf >= judge.SURE or out[path].conf < judge.SURE):
                        out[path] = v
        except judge.ModelError as e:
            problem = f"{problem or ''} {e} The files it did not reach are marked as unsure.".strip()
            asked = False  # do not remember the gaps, or the next try would skip them
        except Cancelled:
            save()
            raise
    waited = {p for p, _ in hard}
    fresh += waited | {p for p, _ in doubted} if asked else {p for p, _ in doubted} - waited
    save()
    return out, problem


def _read_scans(store: Store, root: str, rows: list, progress: Progress, cancelled: Callable[[], bool]) -> tuple[dict[str, str], str]:
    """The text of pictures and PDFs, several at once, as each takes a moment. And how it ended: done, skipped or broken. What was read is kept, also when it is stopped halfway."""
    scans.ENOUGH.clear()
    out: dict[str, str] = {}
    kept, end = 0, "done"

    def keep():
        nonlocal kept
        new = list(out.items())[kept:]
        with store.db:
            store.db.executemany("UPDATE files SET text=? WHERE path=?", [(t, p) for p, t in new])
            store.db.executemany("DELETE FROM judged WHERE path=?", [(p,) for p, _ in new])  # that was said before anybody read it
        kept = len(out)
    with ThreadPoolExecutor(scans.AT_ONCE) as pool:
        asked = deque()
        todo = iter(rows)
        try:
            while True:
                while len(asked) < 4 * scans.AT_ONCE and (r := next(todo, None)) is not None:
                    asked.append((r["path"], pool.submit(extract.text, os.path.join(root, *r["path"].split("/")), r["ext"], r["size"], True)))
                if not asked:
                    break
                if scans.ENOUGH.is_set():
                    end = "skipped"
                    break
                if cancelled():
                    raise Cancelled
                path, answer = asked.popleft()
                progress(stage=READING, done=len(out), total=len(rows), at=path)
                try:
                    out[path] = answer.result()
                except scans.NoReader:
                    end = "broken"
                    break
                if len(out) - kept >= 200:
                    keep()
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
            keep()
    return out, end


def _year(store: Store, r, root: str) -> int:
    if r["year"]:
        return r["year"]
    year = extract.name_year(r["name"])
    if not year:  # “Images/2021/a.jpg”: someone sorted it before
        year = next((int(f) for f in reversed(r["path"].split("/")[:-1]) if re.fullmatch(r"(19[89]|20[0-4])\d", f)), None)
    if not year and r["kind"] == "photo" and (t := _taken(store, r, root)):
        year = group.day(t).year
    year = year or dt.datetime.fromtimestamp(max(0, r["mtime"]) / 1e9).year
    store.db.execute("UPDATE files SET year=? WHERE path=?", (year, r["path"]))
    return year


def _taken(store: Store, r, root: str) -> int:
    """When it was made, if the file itself says so, in its name or as the camera wrote it. Else 0."""
    if t := group.named_time(r["name"]):
        return t
    known = store.db.execute("SELECT taken FROM files WHERE path=?", (r["path"],)).fetchone()[0]
    if known is None:
        known = extract.camera_time(os.path.join(root, *r["path"].split("/"))) or 0 if r["kind"] == "photo" else 0
        store.db.execute("UPDATE files SET taken=? WHERE path=?", (known, r["path"]))
    return known


# “123456”, “AB12345678”: a case, a claim, an order.
_REF = re.compile(r"(?<![A-Za-z0-9])(?=(?:[A-Z]*\d){5})[A-Z]{0,4}\d[A-Z0-9]{4,10}(?![A-Za-z0-9])")
_DATE = re.compile(r"((19|20)\d\d(0\d|1[0-2])([0-2]\d|3[01])?|([0-2]\d|3[01])(0\d|1[0-2])((19|20)?\d\d))")
_REPLY = re.compile(r"^((fwd?|re|tr|gmail)[ _:-]+)+", re.I)
_COPY_NO = re.compile(r"(\s*\(\d+\)|[ _-]+copy)+$", re.I)


def _numbers(name: str) -> list[str]:
    return [ref for ref in _REF.findall(name) if not _DATE.fullmatch(ref)]


def _refs(rows: list) -> dict[str, str]:
    """{file: the number it shares with two or more others}. Dates and photos do not count."""
    by_ref: dict[str, set] = defaultdict(set)
    for r in rows:
        if r["kind"] in ("document", "archive"):
            for ref in _numbers(r["name"]):
                by_ref[ref].add(r["path"])
    out = {}
    for ref, paths in sorted(by_ref.items(), key=lambda b: (len(b[1]), b[0])):
        if len(paths) >= 3:
            out.update(dict.fromkeys(paths, ref))  # the number shared by most wins
    return out


def _agree(judged: dict[str, judge.Verdict], sets: dict[str, list[str]], why: str) -> None:
    """Files that belong together get one answer: that of the ones that could be read."""
    for name, paths in sets.items():
        votes = Counter()
        for p in paths:
            if judged[p].folder and judged[p].conf >= judge.SURE:
                votes[judged[p].folder] += judged[p].conf
        if len(paths) < 2 or not votes:
            continue
        fid, weight = votes.most_common(1)[0]
        # One lucky word must not decide for a dozen files.
        if weight < 0.6 * votes.total() or 3 * sum(judged[p].folder == fid and judged[p].conf >= judge.SURE for p in paths) < len(paths):
            continue
        for p in paths:
            if judged[p].folder != fid and judged[p].conf < 0.85 or judged[p].conf < judge.SURE:
                judged[p] = judge.Verdict(fid, 0.7, why.format(name))


def _companions(rows: list) -> dict[str, str]:
    """{file: the file it belongs to}: subtitles, edits beside a photo, a live photo's film."""
    leads: dict[tuple[str, str], str] = {}
    for r in rows:
        if r["state"] == "beside" or (SIDECAR.search(r["name"]) and r["ext"] != ".json"):
            continue
        folder = r["path"].rpartition("/")[0].lower()
        name = r["name"].lower()
        stem = name[:len(name) - len(r["ext"])]
        leads[(folder, name)] = r["path"]
        if (folder, stem) not in leads or r["ext"] in PHOTOS:
            leads[(folder, stem)] = r["path"]
    out = {}
    for r in rows:
        folder, name = r["path"].rpartition("/")[0].lower(), r["name"].lower()
        lead = None
        if r["state"] == "beside":
            lead = leads.get((folder, name[2:]))
        elif r["ext"] == ".mov":  # the moving half of a live photo
            lead = leads.get((folder, name[:-4]))
            lead = lead if lead and lead.lower().endswith(PHOTOS) else None
        elif SIDECAR.search(name):
            part = name
            while not lead and "." in part:  # film.en.srt, film.en, film
                part = part.rpartition(".")[0]
                # A .json belongs to a file only when it carries its whole name.
                if r["ext"] != ".json" or "." in part:
                    lead = leads.get((folder, part))
        if lead and lead != r["path"]:
            out[r["path"]] = lead
    return out


def _leads(follows: dict[str, str], moves: dict[str, tuple]) -> list[tuple[str, str]]:
    """(the file it belongs to, file) for what moves in the same part of the plan: these go together or not at all."""
    out = []
    for path in follows:
        there = [up for up in _above(follows, path) if path in moves and up in moves and moves[up][2] == moves[path][2]]
        if there:
            out.append((there[-1], path))
    return out


def _above(follows: dict[str, str], path: str) -> list[str]:
    """The file it belongs to, and the one that belongs to: the edits of the film of a live photo."""
    out: list[str] = []
    while (up := follows.get(out[-1] if out else path)) and up != path and up not in out:
        out.append(up)
    return out


def _split(store: Store, root: str, f: dict, folder: str, rows: list, there: list[str], names: group.Names,
           read: Callable[[str], str]) -> dict[str, str]:
    """{file: the folder in this folder}. First the ones that are there from an earlier run, then new ones if it is a pile."""
    out: dict[str, str] = {}
    kind = Counter(r["kind"] for r in rows).most_common(1)[0][0]
    if kind in ("photo", "video") or kind == "audio" and "{year}" in f["path"]:
        old = [(span, k) for k in there if (span := group.spans(k))]
        months = {k[:7]: k for k in there if re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])( .*)?", k)}
        if not old and not months and group.MADE_NAME not in there and len(rows) <= group.PILE[kind]:
            return out
        year = folder.rpartition("/")[2]
        taken = {r["path"]: t for r in rows if (t := _taken(store, r, root))
                 and ("{year}" not in f["path"] or str(group.day(t).year) == year)}
        for p, t in taken.items():
            hit = [k for (a, b), k in old if a <= group.day(t) <= b]
            if hit:
                out[p] = min(hit)
        left = [r for r in rows if r["path"] not in out]
        made = [r["path"] for r in left if group.MADE.match(r["name"])]
        if group.MADE_NAME in there or len(left) > group.PILE[kind] and len(made) >= group.EVENT:
            out.update(dict.fromkeys(made, group.MADE_NAME))
        if len(left) > group.PILE[kind]:
            # “Photos” are of something that happened. Screenshots and voice notes are not: for those, the months do.
            if not f["words"]:
                for name, paths in group.events({p: t for p, t in taken.items() if p not in out}).items():
                    out.update(dict.fromkeys(paths, name))
            for name, paths in group.series(r["path"] for r in left if r["path"] not in out and r["path"] not in taken).items():
                if name := group.label(name):
                    out.update(dict.fromkeys(paths, name))
            left = [r for r in rows if r["path"] not in out]
        month = {r["path"]: f"{group.day(taken.get(r['path']) or max(0, r['mtime']) // 10**9):%Y-%m}" for r in left}
        size = Counter(month.values())
        for p, m in month.items():
            if m in months or "{year}" in f["path"] and len(left) > group.PILE[kind] and size[m] >= group.EVENT and m[:4] == year:
                out[p] = months.get(m, m)
    elif kind in ("document", "archive"):
        papers = [r["path"] for r in rows]
        known = {judge._norm(k).strip(): k for k in there}
        pile = len(papers) > group.PAPERS
        for p in papers if pile else ():
            names.add(p, read(p), f["id"])
        for p in papers:
            hit = [k for k in names.seen.get(p, ()) if k in known]
            if hit:
                out[p] = known[max(hit, key=len)]
        if pile:
            for name, paths in names.parties([p for p in papers if p not in out]).items():
                if name := group.label(name):
                    out.update(dict.fromkeys(paths, name))
    return out


def certain(plain: str) -> bool:
    """Days, a month or a case number: such a name stays in front of what a person or a model adds to it."""
    return bool(re.match(r"\d{4}-\d\d", plain)) or _numbers(plain) == [plain]


def groups(store: Store, folder: str) -> list[dict]:
    """The folders within one folder of the plan, the biggest first, for a person to rename or undo."""
    given = {r["key"]: r for r in store.rows("SELECT key,name,by FROM names WHERE name<>'' OR by='flat'")}
    out = []
    for r in store.rows("SELECT grp, COUNT(*) n, MIN(dst) dst FROM moves WHERE folder=? AND grp IS NOT NULL GROUP BY grp ORDER BY 2 DESC, 1", (folder,)):
        plain = r["grp"].rpartition("/")[2]
        g = given.get(r["grp"])
        by = g["by"] if g else ""
        there = r["dst"].rpartition("/")[0]
        # What a person just typed is shown at once, also while the plan still has the old name.
        name = plain if by == "flat" else (f"{plain} {g['name']}" if certain(plain) else g["name"]) if by == "you" else there.rpartition("/")[2]
        out.append({"key": r["grp"], "n": r["n"], "folder": there, "name": name,
                    "by": by, "plain": plain, "certain": certain(plain), "own": folder == OWN})
    return out


def name_group(store: Store, key: str, name: str | None, flat: bool = False) -> None:
    """A person's word on a group: another name, no folder of its own, or neither."""
    if not store.rows("SELECT 1 FROM moves WHERE grp=? AND folder<>? LIMIT 1", (key, OWN)):
        raise ValueError("There is no such group in this plan.")
    if name and not (name := group.label(name)):
        raise ValueError("That name says nothing. Choose another.")
    with store.db:
        store.db.execute("DELETE FROM names WHERE key=?", (key,))
        if flat or name:
            store.db.execute("INSERT INTO names VALUES(?,?,?,'')", (key, "" if flat else name, "flat" if flat else "you"))


def _titles(store: Store, opts: dict, sets: dict, by_path: dict, texts: dict, root: str, kids: dict, progress: Progress,
            cancelled: Callable[[], bool]) -> tuple[dict[str, str], str | None]:
    """{group: its folder} where a person, or a model on this computer, has a better name than its days or its number."""
    out: dict[str, str] = {}
    given = {r["key"]: r for r in store.rows("SELECT * FROM names")}
    ask = []
    for (folder, sub), files in sets.items():
        ref = files[0][4]
        if not sub and not ref or files[0][1] == OWN:
            continue
        key = f"{folder}/{sub}" if sub else folder
        up, plain = (folder, sub) if sub else folder.rsplit("/", 1)
        dated = certain(plain)
        g = given.get(key)
        if g and g["by"] == "flat":
            out[key] = up
        elif g and g["by"] == "you":
            out[key] = f"{up}/{plain} {g['name']}" if dated else f"{up}/{g['name']}"
        elif sub in kids[folder.lower()]:
            continue  # it is there already, with the name it has
        elif ref and (old := [k for k in kids[up.lower()] if k == plain or k.startswith(plain + " ")]):
            out[key] = f"{up}/{min(old)}"
        elif ref and (name := group.case_name(ref, [by_path[x[0]]["name"] for x in files], [texts.get(x[0], "") for x in files])):
            out[key] = f"{up}/{plain} {name}"
        elif ref or group.spans(plain):
            ask.append((key, up, plain, sorted(x[0] for x in files)))
    if not ask or not opts["model_url"]:
        return out, None
    model = judge.connect(opts["model_url"], opts["model"])
    ask.sort(key=lambda a: (-len(a[3]), a[0]))
    for i, (key, up, plain, paths) in enumerate(ask[:60]):
        sig = hashlib.sha256(json.dumps([opts["model"], paths]).encode()).hexdigest()[:16]
        g = given.get(key)
        if g and g["sig"] == sig:
            name = g["name"]
        else:
            if cancelled():
                raise Cancelled
            progress(stage="Asking the local model for names", done=i, total=min(60, len(ask)), at=key)
            step = max(1, len(paths) // 3)
            shown = [x for p in paths[::step][:3] if by_path[p]["kind"] == "photo" and (x := group.thumb(os.path.join(root, *p.split("/"))))] \
                if model.sees_groups else []
            try:
                name = group.label(model.title(plain, [{"name": p.rpartition("/")[2], "in": p.rpartition("/")[0], "text": texts.get(p, "")[:300]}
                                                       for p in paths[::max(1, len(paths) // 20)][:20]], shown))
            except judge.ModelError as e:
                return out, f"{e} Some folders have only their dates or number as a name."
            with store.db:
                store.db.execute("INSERT OR REPLACE INTO names VALUES(?,?,'model',?)", (key, name, sig))
        if name:
            out[key] = f"{up}/{plain} {name}"
    return out, None


def make(store: Store, progress: Progress = lambda **_: None,
         cancelled: Callable[[], bool] = lambda: False, quick: bool = False) -> dict:
    """quick: a first plan, without the scans, as reading them takes long."""
    if P.is_system_drive_root(store.root):
        raise ValueError("This drive runs the computer, so it can be looked at but not rearranged as a whole. "
                         "Choose your own user folder, or another drive.")
    opts, recipe = settings(store), current_recipe(store)
    if quick:
        opts["scans"] = False
    folders = {f["id"]: f for f in recipe["folders"]}
    overrides = dict(store.rows("SELECT path,folder FROM overrides"))
    native = P.native(store.root)
    keep_out = alone(store)
    out_of_it, stays = P.holds(keep_out), hold.held(store)
    clear.look(store, lambda path, kind: out_of_it(path) or P.is_home_copy(path) or stays(path, kind) or path in overrides,
               keep_out, progress, cancelled)
    going = clear.discarded(store) + store.rows("SELECT f.path, f.size, 1 n, f.mtime newest, 0 whole FROM files f JOIN overrides o ON o.path=f.path "
                                                "WHERE o.folder='clear' AND f.state='ok'")
    going = [g for g in going if not out_of_it(g["path"])]
    gone_soon = P.holds([g["path"] for g in going])
    every = [r for r in store.rows("SELECT path,name,ext,kind,size,mtime,text,year,state,full FROM files "
                                   "WHERE state IN ('ok','beside') ORDER BY path") if not out_of_it(r["path"]) and not gone_soon(r["path"])]
    rows = [r for r in every if r["state"] == "ok"]
    by_path = {r["path"]: r for r in every}
    taken = {r[0].lower() for r in store.rows("SELECT path FROM files UNION ALL SELECT path FROM units")}
    units = [r[0] for r in store.rows("SELECT path FROM units")] + keep_out
    unit_set = {u.lower() for u in units}
    dirs = P.with_parents(p.rpartition("/")[0] for p in taken)
    kids: dict[str, list[str]] = defaultdict(list)  # the folders that are there now, as they are written
    for d in P.with_parents(p.rpartition("/")[0] for p in by_path):
        kids[d.rpartition("/")[0].lower()].append(d.rpartition("/")[2])
    moves: dict[str, tuple] = {}

    def place(dst: str) -> str:
        """A free name: “a.jpg”, “a (2).jpg”. Also steers clear of projects."""
        parts = dst.split("/")
        for n in range(1, len(parts)):
            while "/".join(parts[:n]).lower() in unit_set:
                parts[n - 1] += " (sorted)"
        folder, name = "/".join(parts[:-1]), parts[-1]
        stem, ext = os.path.splitext(name)
        n = 1
        while (new := f"{folder}/{stem}{f' ({n})' if n > 1 else ''}{ext}").lower() in taken or new.lower() in dirs:
            n += 1
        taken.add(new.lower())
        return new

    def fits(dst: str) -> bool:
        """Many Windows programs cannot open a longer path. Such a file stays where it is."""
        return not P.WINDOWS or len(str(store.root)) + len(dst) < 235

    def send(path: str, dst: str, job: str, folder: str, conf: float, why: str, keeper: str | None = None, grp: str | None = None):
        r = by_path[path]
        moves[path] = (path, place(dst), job, folder, conf, why, r["size"], r["mtime"], keeper, 1, 0, grp)

    # What the person said may go. A folder goes in one piece, if nothing in it changed since the scan.
    # Nothing new gets its name, or an undo could not put it back.
    unit_set |= {g["path"].lower() for g in going if g["whole"]}
    for g in going:
        if fits(f"{P.CLEAR}/{g['path']}"):
            moves[g["path"]] = (g["path"], place(f"{P.CLEAR}/{g['path']}"), "clear", P.CLEAR, 1.0, "you said it may go", g["size"],
                                store.get("at") if g["whole"] else g["newest"], None, g["n"], g["whole"], None)

    follows = _companions(every)
    company: dict[str, list[str]] = defaultdict(list)
    for child, lead in follows.items():
        company[lead].append(child)

    # Extra copies. A file and its companions go together or not at all.
    keepers: set[str] = set()
    # The same, from earlier runs: its twin is already in a _Duplicates folder.
    gone = {r["full"] for r in store.rows("SELECT path,full FROM files WHERE state='sorted' AND full IS NOT NULL")
            if P.DUPES.lower() in r["path"].lower().split("/")}
    if opts["dupes"]:
        keep_of = {p: g["keep"] for g in dupes.groups(store, gone_soon) for p in g["extra"] if overrides.get(p) != "stay"}
        for path, keep in keep_of.items():
            lead = follows.get(path, path)
            if lead in keep_of and all(c in keep_of for c in company[lead]) and \
                    all(fits(f"{P.DUPES}/{p}") for p in (lead, *company[lead])):
                send(path, f"{P.DUPES}/{path}", "dupe", P.DUPES, 1.0, "identical copy", keep)
                keepers.add(keep)

    # A folder with a name moves whole or stays: an album, a trip, a client.
    left = [r for r in rows if r["path"] not in moves and (r["path"] in overrides or not P.is_home_copy(r["path"]))]
    named: dict[str, list] = defaultdict(list)
    loose = []
    for r in left:
        if P.is_loose(r["path"]) or r["path"] in overrides:
            if r["path"] not in follows or r["path"] in overrides:
                loose.append(r)
        elif opts["scope"] == "all":
            top, movable = P.named_folder(r["path"])
            if movable or "/" not in top:  # one at the very top goes only if it is all media, see below
                named[top].append(r)
    fixed_places = [*units, *(store.get("held") or []),
                    *(r[0] for r in store.rows("SELECT path FROM files WHERE state IN ('pinned','cloud','sorted')"))]
    # Also a copy of someone's computer, and a song or photo that some program finds by path.
    fixed_places += [r["path"] for r in every if P.is_home_copy(r["path"]) or stays(r["path"], r["kind"])]
    broken = P.with_parents(fixed_places)
    for top in [t for t in named if t in broken]:
        named.pop(top)
    loose = [r for r in loose if r["path"] in overrides or not stays(r["path"], r["kind"]) and
             r["ext"] not in P.PLAYLISTS]
    for top, inside in list(named.items()):
        # Outside a dumping ground, a file of an unknown kind may mean that an app lives here.
        parent = top.rpartition("/")[0]
        app = not any(P.is_dump(d) for d in parent.split("/")) and any(
            r["kind"] == "other" and r["ext"] not in P.PLAYLISTS and r["path"] not in follows or r["ext"] in P.TECHNICAL for r in inside)
        if not parent:  # “Rome 2019” is an album; “Clients”, with a logo in each folder, is not
            deep = sum(r["kind"] == "photo" and r["path"].count("/") > 1 for r in inside)
            app = app or 2 * deep > len(inside) or any(r["kind"] not in MEDIA and r["path"] not in follows for r in inside)
        if app:
            named.pop(top)

    judged, problem = _judge_all(store, [r for r in loose if r["path"] not in overrides]
                                 + [r for g in named.values() for r in g], recipe, opts, progress, cancelled)

    # One case, one place: first the same name again, then the same number.
    refs = _refs(every)
    papers = [r for r in loose if r["path"] in judged and r["kind"] in ("document", "archive")]
    series: dict[str, list[str]] = defaultdict(list)
    cases: dict[str, list[str]] = defaultdict(list)
    for r in papers:
        stem = _COPY_NO.sub("", _REPLY.sub("", os.path.splitext(r["name"])[0])).lower()
        if len(stem) >= 8:
            series[stem].append(r["path"])
        if r["path"] in refs:
            cases[refs[r["path"]]].append(r["path"])
    # The number of a case often stands in the first lines, and not in the name.
    texts = {p: t for p, t in store.db.execute("SELECT path,text FROM files WHERE text<>''") if p in judged}

    def read(path: str) -> str:
        """The first words, also of a file whose name was enough so far."""
        r = by_path[path]
        if path not in texts and r["ext"] in extract.READERS and store.db.execute("SELECT text FROM files WHERE path=?", (path,)).fetchone()[0] is None:
            texts[path] = extract.text(os.path.join(native, *path.split("/")), r["ext"], r["size"], False)
            store.db.execute("UPDATE files SET text=? WHERE path=?", (texts[path], path))
        return texts.get(path, "")

    known = group.vocabulary(recipe)
    taught: dict[str, float] = {}
    lessons = learn.note(store, {p: f for p, f in overrides.items() if f not in ("stay", "clear")}, by_path, read, folders, opts["learn"] and opts["share"])
    if opts["learn"]:
        taught = learn.apply(store, lessons, opts["share"], [r for r in loose if r["path"] in judged], judged, lambda p: texts.get(p, ""), known, folders, _numbers)

    if known_refs := set(refs.values()):
        numbered = {f["id"] for f in recipe["folders"] if "/{ref}" in f["path"]}
        for r in papers:
            if r["path"] not in refs and r["ext"] not in P.TECHNICAL:
                text = read(r["path"]) if judged[r["path"]].folder in numbered else texts.get(r["path"], "")
                found = known_refs.intersection(_numbers(text[:2000]))
                if len(found) == 1:
                    refs[r["path"]] = ref = found.pop()
                    cases[ref].append(r["path"])
    _agree(judged, series, "same name as others in here")
    _agree(judged, cases, "shares the number {}")

    def base(f: dict, year: Callable[[], int | None], ref: str = "") -> str:
        dest = f["path"].replace("/{ref}", f"/{ref}" if ref else "")
        if "{year}" not in dest:
            return dest
        y = year()
        if y:
            return dest.replace("{year}", str(y))
        return "/".join(p for part in dest.split("/") if (p := part.replace("{year}", "").strip(" -_")))

    def at_home(f: dict, path: str) -> bool:
        return path.lower().startswith(f["path"].split("/{")[0].lower() + "/")

    gone_to: dict[str, str] = {}
    for top, inside in named.items():
        votes = Counter(v.folder for r in inside if (v := judged[r["path"]]).folder in folders and v.conf >= judge.SURE)
        if not votes:
            continue
        fid, agree = votes.most_common(1)[0]
        f = folders[fid]
        if all(r["kind"] in MEDIA or r["ext"] in P.PLAYLISTS for r in inside):  # a trip is one trip, films and pictures together
            agree = sum(n for i, n in votes.items() if folders[i]["path"].split("/")[0] == f["path"].split("/")[0])
        if agree < 0.8 * sum(r["ext"] not in P.PLAYLISTS for r in inside) or f["off"] or at_home(f, top + "/"):
            continue
        name = top.rsplit("/", 1)[-1]
        years = Counter()

        def album_year() -> int | None:
            if named_year := extract.name_year(name):
                return named_year
            years.update(_year(store, r, native) for r in inside if judged[r["path"]].folder == fid)
            year, most = years.most_common(1)[0]
            # “WhatsApp” or “Wallpapers”, filled over many years, belongs to none of them.
            return year if most >= 0.6 * years.total() or max(years) - min(years) <= 1 else None
        dest, n, plain = base(f, album_year), 1, name
        while f"{dest}/{name}".lower() in dirs or f"{dest}/{name}".lower() in unit_set:
            n += 1
            name = f"{plain} ({n})"  # two trips called “Trip” stay two trips
        members = [r["path"] for r in inside] + [c for r in inside for c in company[r["path"]] if by_path[c]["state"] == "beside"]
        if not all(fits(f"{dest}/{name}{p[len(top):]}") for p in members):
            continue
        dirs.add(f"{dest}/{name}".lower())
        gone_to[top] = f"{dest}/{name}"
        for path in members:
            send(path, f"{dest}/{name}{path[len(top):]}", "tidy", fid, 0.8 if agree < len(inside) else judged[inside[0]["path"]].conf,
                 f"“{plain}” moves as a whole")

    own = names = None
    if opts["split"]:
        names = group.Names(known)
        for r in papers:
            names.add(r["path"], texts.get(r["path"], ""), judged[r["path"]].folder)
        no_go = P.holds([*units, *(store.get("held") or []), *(r[0] for r in store.rows("SELECT path FROM spare"))])
        cloud = P.is_synced(native)  # in a synced folder all is synced already. Elsewhere, a move into one is an upload
        own = group.Own(recipe, known, lambda d: no_go(d) or P.is_sorted(d + "/x") or
                        not cloud and P.is_synced(os.path.join(native, *d.split("/"))), _numbers)
        here = {r["path"] for r in loose}
        for r in rows:
            if r["path"] not in here and moves.get(r["path"], ("", "", "tidy"))[2] == "tidy" and not P.is_loose(r["path"]) and not P.is_home_copy(r["path"]):
                own.add(r["path"], r["kind"], r["ext"] in P.TECHNICAL)
        own.ready(names.everywhere)

    unsure = 0
    goes: dict[str, list[tuple]] = defaultdict(list)  # {folder: [(file, recipe folder, how sure, why, number)]}
    for r in loose:
        path, choice = r["path"], overrides.get(r["path"])
        if choice == "stay":
            continue
        by_hand = choice in folders
        v = judge.Verdict(choice, 1.0, "you chose this") if by_hand else \
            judged.get(path) or judge.rules(path, r["ext"], r["kind"], r["text"] or "", recipe)
        f = folders.get(v.folder) if v.conf >= judge.SURE else None
        if f and not by_hand and (f["off"] or at_home(f, path)):
            continue
        if own and not by_hand and taught.get(path, 0) < learn.NEAR and r["kind"] in ("document", "archive") and r["ext"] not in P.TECHNICAL and not own.of_recipe(path) and \
                (mine := own.find(r["name"], texts.get(path, ""), f and f["id"], path in refs)):
            goes[mine[0]].append((path, OWN, mine[1], mine[2], ""))
            continue
        if not f:
            if r["kind"] == "other" or r["ext"] in P.TECHNICAL:
                continue  # it may belong to a program
            unsure += 1
            # The kept one of a set of copies never joins the others in a holding folder.
            if opts["review"] and fits(f"{P.REVIEW}/{path}") and path not in keepers and not (r["full"] and r["full"] in gone):
                send(path, f"{P.REVIEW}/{path}", "review", P.REVIEW, v.conf, v.why)
            continue
        ref = refs.get(path, "") if "/{ref}" in f["path"] else ""
        goes[base(f, lambda: _year(store, r, native), ref)].append((path, f["id"], v.conf, v.why, ref))

    sets: dict[tuple[str, str], list[tuple]] = {}  # {(folder, folder in it): files}
    for done, (folder, files) in enumerate(sorted(goes.items())):
        if cancelled():
            raise Cancelled
        progress(stage="Making folders within folders", done=done, total=len(goes), at=folder)
        split = {}
        if opts["split"] and files[0][1] != OWN and not files[0][4]:
            split = _split(store, native, folders[files[0][1]], folder, [by_path[x[0]] for x in files],
                           [k for k in kids[folder.lower()] if f"{folder}/{k}".lower() not in unit_set], names, read)
        for x in files:
            sets.setdefault((folder, split.get(x[0], "")), []).append(x)

    titles, trouble = _titles(store, opts, sets, by_path, texts, native, kids, progress, cancelled) if opts["split"] else ({}, None)
    problem = problem or trouble
    for (folder, sub), files in sets.items():
        # A folder of the person may itself move in this plan. Then the file goes along.
        to = next((b + folder[len(a):] for a, b in gone_to.items() if folder == a or folder.startswith(a + "/")), folder) if files[0][1] == OWN else folder
        key = f"{folder}/{sub}" if sub else folder if files[0][4] or files[0][1] == OWN else None
        better = titles.get(key, to + (f"/{sub}" if sub else ""))
        for path, fid, conf, why, _ in files:
            for there in dict.fromkeys((better, to)):
                dst = f"{there}/{by_path[path]['name']}"
                if all(fits(f"{there}/{by_path[p]['name']}") for p in (path, *company[path])):
                    if dst.lower() != path.lower():
                        send(path, dst, "tidy", fid, conf, why, grp=key)
                    break

    for child, lead in sorted(follows.items(), key=lambda f: len(_above(follows, f[0]))):
        if lead in moves and child not in moves and moves[lead][2] != "dupe" and overrides.get(child) != "stay":
            _, dst, job, fid, conf, *_, grp = moves[lead]
            old, name = by_path[lead]["name"], by_path[child]["name"]
            new = dst.rsplit("/", 1)[-1]
            if name.startswith("._"):
                name = "._" + new
            elif name.lower().startswith(old.lower()):
                name = new + name[len(old):]
            else:
                stem = os.path.splitext(old)[0]
                name = os.path.splitext(new)[0] + name[len(stem):]
            send(child, f"{dst.rpartition('/')[0]}/{name}", job, fid, conf, f"goes with {old}", grp=grp)

    with store.db:
        store.db.execute("DELETE FROM moves")
        store.db.executemany("INSERT INTO moves(src,dst,job,folder,conf,why,size,mtime,keeper,n,whole,grp) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", moves.values())
        store.db.executemany("UPDATE moves SET lead=? WHERE src=?", _leads(follows, moves))
    # The id names this very plan: a yes to it is no yes to another one with as many files.
    result = {"id": secrets.token_hex(4), "moves": sum(m[9] for m in moves.values()), "unsure": unsure, "problem": problem, "alone": keep_out, "elsewhere": _elsewhere(store),
              "taught": sum(p in moves and moves[p][5].startswith(("like “", "has “")) for p in taught)}
    store.set("plan", result)
    store.set("stale", False)
    return result


def summary(store: Store) -> dict:
    """The plan folder by folder, for a person to read."""
    recipe = current_recipe(store)
    count = {r["folder"]: r for r in store.rows(
        "SELECT folder, SUM(n) n, SUM(size) bytes, SUM(conf<0.8) shaky FROM moves GROUP BY folder")}
    total = store.rows("SELECT COALESCE(SUM(n),0) n, COALESCE(SUM(size),0) bytes FROM moves")[0]
    # From the scan, as the table has no rows for the files inside a project.
    files = (store.get("scan") or {}).get("files", total["n"])

    def row(fid: str) -> dict:
        c = count.get(fid)
        return {"n": c["n"] if c else 0, "bytes": c["bytes"] if c else 0, "shaky": c["shaky"] if c else 0}
    return {"recipe": recipe["name"], "moves": total["n"], "bytes": total["bytes"], "files": files,
            "folders": [{**f, **row(f["id"])} for f in recipe["folders"]],
            "own": row(OWN), "dupes": row(P.DUPES), "review": row(P.REVIEW), "clear": row(P.CLEAR), "id": (store.get("plan") or {}).get("id"), "settings": settings(store),
            "problem": (store.get("plan") or {}).get("problem"), "taught": (store.get("plan") or {}).get("taught", 0), "planned": store.get("plan") is not None,
            "stale": store.get("plan") is not None and is_stale(store), "alone": alone(store),
            "overrides": store.rows("SELECT COUNT(*) FROM overrides")[0][0]}


def draft(store: Store) -> dict:
    """The plan in a few lines, to show while the copies are still being looked for."""
    rows = store.rows("SELECT folder, SUM(n) n, SUM(size) bytes FROM moves GROUP BY folder ORDER BY 2 DESC")
    names = {f["id"]: f["path"].split("/{")[0] for f in current_recipe(store)["folders"]} | {OWN: "Your own folders"}
    some = store.rows("SELECT src,dst,folder,why FROM moves WHERE NOT whole ORDER BY conf DESC, size DESC LIMIT 400")
    one = {}
    for r in some:
        one.setdefault(r["folder"], {"src": r["src"], "dst": r["dst"], "why": r["why"]})
    may = store.rows("SELECT grp, SUM(size) bytes FROM offers GROUP BY grp ORDER BY 2 DESC")
    title = {g: t for g, t, _ in clear.GROUPS}
    return {"moves": sum(r["n"] for r in rows), "places": [{"name": names.get(r["folder"], r["folder"]), "n": r["n"], "bytes": r["bytes"], "one": one.get(r["folder"])} for r in rows[:8]],
            "maybe": [{"title": title.get(r["grp"], r["grp"]), "bytes": r["bytes"]} for r in may[:5]]}


def destinations(store: Store) -> dict[str, tuple[str, str, str]]:
    """{file: (new place, job, why)}, also for the files in a folder that goes in one piece."""
    out = {}
    for m in store.rows("SELECT src,dst,job,why,whole FROM moves"):
        if m["whole"]:
            for t in ("files", "units"):
                out.update({r[0]: (m["dst"] + r[0][len(m["src"]):], m["job"], m["why"]) for r in store.rows(
                    f"SELECT path FROM {t} WHERE path=? OR path>? AND path<?", (m["src"], m["src"] + "/", m["src"] + "0"))})
        else:
            out[m["src"]] = (m["dst"], m["job"], m["why"])
    return out


def _moving(store: Store):
    """(path, kind, size) of every file that the plan moves, on its own or in a folder."""
    yield from store.db.execute("SELECT f.path, f.kind, f.size FROM moves m JOIN files f ON f.path=m.src WHERE NOT m.whole")
    for m in store.rows("SELECT src FROM moves WHERE whole"):
        yield from store.db.execute("SELECT path,kind,size FROM files WHERE path>? AND path<?", (m["src"] + "/", m["src"] + "0"))


def peek(store: Store, at: str, mode: str = "now", kind: str = "", dupe: bool = False, direct: bool = False) -> dict:
    """What is in one block of the map: how much, the biggest files, and where they go or come from."""
    at = at.strip("/")
    prefix = at + "/" if at else ""
    n = size = 0
    other: Counter = Counter()

    def place(path: str) -> str:
        parts = path.split("/")[:-1]
        return parts[0] if parts and parts[0] in P.ASIDE else "/".join(parts[:2])
    if kind in ("project", "system"):
        of = "units" if kind == "project" else "closed"
        rows = [r for r in store.rows(f"SELECT path,why,size,count FROM {of} ORDER BY size DESC") if (r["path"] + "/").startswith(prefix)]
        one = rows[0] if len(rows) == 1 else next((r for r in store.rows(f"SELECT path,why,size,count FROM {of}") if prefix.startswith(r["path"] + "/")), None)
        if one:  # one of them, or a folder in it: its biggest folders
            here_ = max(prefix, one["path"] + "/", key=len)
            found: dict[str, list[int]] = {}
            all_ = [0, 0]
            for r in store.db.execute("SELECT path,size,n FROM inside WHERE unit=?", (one["path"],)):
                if (r["path"] + "/").startswith(here_):
                    name = r["path"][len(here_):].partition("/")[0]
                    cell = found.setdefault(name, [0, 0])
                    for c in (cell, all_):
                        c[0], c[1] = c[0] + r["size"], c[1] + r["n"]
            if all_[1]:
                top = sorted(((s, name) for name, (s, _) in found.items() if name), reverse=True)[:6]
                return {"n": all_[1], "bytes": all_[0], "goes": [], "files": [{"path": here_ + name, "size": s, "why": ""} for s, name in top], "why": one["why"]}
        return {"n": sum(r["count"] for r in rows), "bytes": sum(r["size"] for r in rows), "goes": [],
                "files": [{"path": r["path"], "size": r["size"], "why": r["why"]} for r in rows[:6]]}
    def here(path: str) -> bool:
        return path.startswith(prefix) and not (direct and "/" in path[len(prefix):])

    to = destinations(store)
    big: list[tuple] = []
    gone_n = gone_size = 0  # what the totals of the folders count here, but is counted on its own below
    for path, k, bytes_ in _moving(store):
        if kind and k != kind:
            continue
        dst, job, why = to[path]
        if here(path):
            gone_n, gone_size = gone_n + 1, gone_size + bytes_
        now, there = (dst, path) if mode == "after" else (path, dst)
        if here(now) and not (kind and (job == "dupe") != dupe):
            n, size = n + 1, size + bytes_
            other[place(there)] += 1
            big.append((bytes_, now, why))
    if not (kind and dupe):  # and those that stay
        where, args = "WHERE (?='' OR kind=?)", [kind, kind]
        if direct:
            t = store.rows(f"SELECT COALESCE(SUM(n),0), COALESCE(SUM(size),0) FROM totals {where} AND folder=?", [*args, at])[0]
        elif prefix:
            t = store.rows(f"SELECT COALESCE(SUM(n),0), COALESCE(SUM(size),0) FROM totals {where} AND (folder=? OR folder>? AND folder<?)",
                           [*args, at, prefix, at + "0"])[0]
        else:
            t = store.rows(f"SELECT COALESCE(SUM(n),0), COALESCE(SUM(size),0) FROM totals {where}", args)[0]
        stay = t[0] - gone_n
        n, size = n + stay, size + t[1] - gone_size
        if stay:
            other[None] += stay
            if prefix:
                where, args = where + " AND path>? AND path<?", [*args, prefix, at + "0"]
            found = 0
            for path, bytes_ in store.db.execute(f"SELECT path,size FROM files {where} ORDER BY size DESC", args):
                if path not in to and here(path):
                    big.append((bytes_, path, None))
                    found += 1
                    if found == 6:
                        break
    big = sorted(big, key=lambda b: (-b[0], b[1]))[:6]
    return {"n": n, "bytes": size, "files": [{"path": p, "size": s, "why": w} for s, p, w in big],
            "goes": [{"place": p, "n": c} for p, c in other.most_common(4)]}


def treemap(store: Store, mode: str = "now", at: str = "", limit: int = 220) -> dict:
    """Blocks for the map. At the top level each block knows its place both now and
    after the plan, so the page can move it from one to the other."""
    to = destinations(store)
    after = {src: d[0] for src, d in to.items()}
    dupe = {src for src, d in to.items() if d[1] == "dupe"}
    # A part of a project that goes, such as its node_modules, is a row of its own on the map.
    parts = store.rows("SELECT m.src, m.dst, m.size, m.n, u.path unit FROM moves m JOIN units u ON m.src>u.path||'/' AND m.src<u.path||'0' WHERE m.whole")
    at = at.strip("/")
    prefix = at + "/" if at else ""

    cells: dict[tuple, list] = defaultdict(lambda: [0, 0])

    def add(path: str, kind: str, size: int, n: int, folder: bool = False, moved: bool = True):
        dst = after.get(path, path) if moved else path
        here = dst if mode == "after" else path
        if not (here + "/" if folder else here).startswith(prefix):
            return
        if at:
            a = b = P.three(here[len(prefix):] + ("/." if folder else ""))
        else:
            a, b = (P.three(p + ("/." if folder else "")) for p in (path, dst))
        cell = cells[(*a, *b, kind, moved and path in dupe)]
        cell[0] += size
        cell[1] += n

    # Every folder as it is, and then the files that move: out of the old cell, into the new one.
    if not store.rows("SELECT 1 FROM totals LIMIT 1"):  # an index from before there were any
        with store.db:
            add_up(store)
    inside = " WHERE folder=? OR folder>? AND folder<?" if at and mode == "now" else ""
    for r in store.db.execute(f"SELECT folder,kind,size,n FROM totals{inside}", (at, at + "/", at + "0") if inside else ()):
        here = P.three(f"{r['folder']}/."[len(prefix):] if r["folder"] else ".")  # like add(), for a million files at once
        if not r["folder"].startswith(prefix) and r["folder"] != at:
            continue
        cell = cells[(*here, *here, r["kind"], False)]
        cell[0] += r["size"]
        cell[1] += r["n"]
    for path, kind, size in _moving(store):
        add(path, kind, -size, -1, moved=False)
        add(path, kind, size, 1)
    rooms: dict[str, dict] = defaultdict(dict)  # the folders in each whole or closed folder
    for r in store.db.execute("SELECT path,unit,size,n FROM inside"):
        rooms[r["unit"]][r["path"]] = [r["size"], r["n"]]
    for kind, of in (("project", "units"), ("system", "closed")):
        for r in store.db.execute(f"SELECT path,size,count FROM {of}"):
            mine = rooms.get(r["path"]) or {r["path"]: [r["size"], r["count"]]}
            for p in parts if kind == "project" else ():
                if p["unit"] != r["path"]:
                    continue
                room = p["src"]
                while room not in mine and room != r["path"]:
                    room = room.rpartition("/")[0]
                cell = mine.setdefault(room, [0, 0])
                cell[0], cell[1] = cell[0] - p["size"], cell[1] - p["n"]
                after[p["src"]] = p["dst"]
                add(p["src"], "project", p["size"], p["n"], folder=True)
            for path, (size, n) in mine.items():
                add(path, kind, size, n, folder=True)
    ranked = sorted(cells.items(), key=lambda c: -c[1][0])
    merged: dict[tuple, list] = defaultdict(lambda: [0, 0])
    for i, (k, (size, n)) in enumerate(ranked):
        if i >= limit:
            k = (k[0], "…", "", k[3], "…", "", k[6] if k[6] in ("project", "system") else "other", False)
        merged[k][0] += size
        merged[k][1] += n
    return {"at": at, "mode": mode, "tiles": [
        {"now": k[:3], "after": k[3:6], "kind": k[6], "dupe": k[7], "bytes": v[0], "n": v[1]}
        for k, v in sorted(merged.items(), key=lambda c: -c[1][0]) if v[0] > 0]}
