"""Where did it go? The lists left on the drive, and the search behind `gmst where`.

A person, or an agent working for one, comes with an old path or part of a name.
The journals of all runs say what moved, the indexes say what is there. Reads only.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

from . import paths as P

GUIDE = f"""# Where things went

GetMyShitTogether sorted files on this drive. It moved them and deleted none.
Is a file or folder not where you expect it? It is listed here.

- `<run>.md` is a summary of one run: which folder went where.
- `<run>.tsv` has every file: old path, new path, number of files, reason. A name that ends in `-undo` is a run that was put back.

Later runs count: a file can move twice, or go back. This command follows all of it and checks the drive:

    gmst where "part of a name"
    gmst where "D:\\old\\path\\file.pdf" --json
    gmst recent "D:\\"

Without the command, search the `.tsv` files for the old path or the name. Start with the newest.

`{P.DUPES}` has extra copies, `{P.REVIEW}` has files that nothing could place, `{P.CLEAR}` has what the owner said may go (older versions called it `{P.CLEAR_BEFORE}`). **Do not delete anything there without asking the owner.**
"""


def _shown(root: Path, rel: str) -> str:
    return os.path.join(str(root), *rel.split("/"))


def folders(went: list[tuple]) -> list[tuple[str, str, int]]:
    """(old folder, new folder, files). A folder that kept its shape is one line, not one for each folder in it."""
    pairs: Counter = Counter()
    for src, dst, n, whole, _ in went:
        pairs[(src, dst) if whole else (src.rpartition("/")[0], dst.rpartition("/")[0])] += n
    for a, b in sorted(pairs, key=lambda p: -p[0].count("/")):  # the deepest first, so that they add up
        (up_a, _, name), (up_b, _, new) = a.rpartition("/"), b.rpartition("/")
        if name == new and up_a and up_b and (up_a, up_b) in pairs:
            pairs[(up_a, up_b)] += pairs.pop((a, b))
    return sorted(((a, b, n) for (a, b), n in pairs.items()), key=lambda r: (-r[2], r[0]))


def log(root: Path, run: str, went: list[tuple], undoes: str | None = None) -> list[tuple[str, str]]:
    """The files to leave on the drive: [(name, text)]. went: (from, to, files, whole folder?, why)."""

    def cell(s: str) -> str:
        return s.replace("|", "\\|").replace("`", "'")

    rows, total = folders(went), sum(w[2] for w in went)
    top = [
        f"# {'Put back' if undoes else 'Moved'} on {dt.datetime.now():%Y-%m-%d at %H:%M}",
        "",
        f"{total:,} files in `{root}`. None were deleted." + (f" This undoes the run `{undoes}`." if undoes else ""),
        "",
        f'Every file is in `{run}.tsv`. To find one: `gmst where "part of its name"`.',
        "",
        "| Files | Was in | Is now in |",
        "|---:|---|---|",
    ]
    top += [f"| {n:,} | {cell(a or 'the top folder')} | {cell(b or 'the top folder')} |" for a, b, n in rows[:500]]
    if len(rows) > 500:
        top += ["", f"{len(rows) - 500:,} more folders are in `{run}.tsv`."]
    lines = ["was\tis now\tfiles\twhy"]
    lines += ["\t".join([_shown(root, a), _shown(root, b), str(n), " ".join(why.split())]) for a, b, n, _, why in went]
    return [("READ ME.md", GUIDE), (f"{run}.md", "\n".join(top) + "\n"), (f"{run}.tsv", "\n".join(lines) + "\n")]


# ---- the search ----


def _key(path: str) -> str:
    return path.replace("\\", "/").rstrip("/").lower() if P.WINDOWS else path.rstrip("/")


def _things() -> list[dict]:
    """Everything that ever moved: {places: [first … now], whole}, from the journals of all runs and undos."""
    from .mover import read_journal

    out: list[dict] = []
    now: dict[str, dict] = {}
    runs = [steps for path in P.home().glob("*/runs/*.jsonl") if (steps := read_journal(path)) and "root" in steps[0]]
    for steps in sorted(runs, key=lambda s: s[0]["at"]):
        root = Path(steps[0]["root"])
        done, skipped = ({r["n"] for r in steps if r["op"] == op} for op in ("done", "skip"))
        for r in steps:
            if r["op"] != "move" or r["n"] in skipped:
                continue
            a, b = _shown(root, r["src"]), _shown(root, r["dst"])
            if r["n"] not in done and not os.path.lexists(P.native(b)):  # it stopped right there
                continue
            if "whole" in r:  # what moved into that folder before goes with it
                start = _key(a) + "/"
                for k in [k for k in now if k.startswith(start)]:
                    t = now.pop(k)
                    t["places"].append(b + t["places"][-1][len(a) :])
                    now[_key(t["places"][-1])] = t
            t = now.pop(_key(a), None)
            if t is None:
                t = {"places": [a], "whole": "whole" in r}
                out.append(t)
            t["places"].append(b)
            now[_key(b)] = t
    return out


def _seen(path: str) -> dict:
    """What the drive says about a path at this moment."""
    try:
        st = os.stat(P.native(path))
    except OSError:
        return {"path": path, "exists": False}
    return {
        "path": path,
        "exists": True,
        "folder": os.path.isdir(P.native(path)),
        "changed": dt.datetime.fromtimestamp(max(0, st.st_mtime)).isoformat(timespec="seconds"),
    }


def _indexes():
    """(root, open index) for every place that was scanned."""
    for path in sorted(P.home().glob("*/index.sqlite")):
        try:
            with closing(sqlite3.connect(path.absolute().as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
                row = db.execute("SELECT value FROM meta WHERE key='root'").fetchone()
                if row:
                    yield Path(json.loads(row[0])), db
        except sqlite3.Error:
            continue


def find(asked: str, most: int = 20) -> list[dict]:
    """Answers to “where is …?”, the best one first. asked: a path from before, or words from a name."""
    asked = asked.strip().strip('"')
    if not asked:
        raise ValueError("Say what you are looking for: an old path, or part of a name.")
    things = _things()
    if os.path.isabs(asked):
        full = os.path.abspath(asked)
        q, out = _key(full), []
        for t in things:
            for p in t["places"][:-1]:
                rest = (
                    full[len(p.rstrip("\\/")) :] if _key(p) == q or t["whole"] and q.startswith(_key(p) + "/") else None
                )
                if rest is not None:
                    out.append(_seen(t["places"][-1] + rest) | {"was": full, "files": 1})
                    break
        if out:
            return out[:most]
        # A folder whose files went their own ways.
        to: dict[str, int] = Counter()
        for t in things:
            old = next((p for p in t["places"][:-1] if _key(p).startswith(q + "/")), None)
            if old and not _key(t["places"][-1]).startswith(q + "/"):
                a, b = Path(os.path.dirname(old)), Path(os.path.dirname(t["places"][-1]))
                while _key(str(a)) != q and a.name == b.name:  # the folder it kept its shape under
                    a, b = a.parent, b.parent
                to[str(b)] += 1
        out = [_seen(p) | {"was": full, "files": n} for p, n in to.most_common(most)]
        here = _seen(full)
        return ([here | {"was": full, "files": None}] if here["exists"] else []) + out
    words = [w.lower() for w in asked.split()]
    hits: dict[str, dict] = {}

    def hit(path: str, was: str | None, n: int, when: int):
        """The shortest part of the path that has all the words: a folder, or the file itself."""
        parts = path.replace("\\", "/").split("/")
        depth = next(
            (i for i in range(1, len(parts) + 1) if all(w in "/".join(parts[:i]).lower() for w in words)), None
        )
        if depth is None:  # only its old name fits
            depth = len(parts)
        at = os.sep.join(parts[:depth]) or os.sep
        h = hits.setdefault(
            _key(at),
            {"path": at, "was": None, "files": 0, "when": 0, "leaf": all(w in parts[depth - 1].lower() for w in words)},
        )
        h["files"] += n
        h["when"] = max(h["when"], when or 0)
        h["was"] = h["was"] or was

    like = " AND ".join("lower(path) LIKE ? ESCAPE '!'" for _ in words)
    args = [f"%{w.replace('!', '!!').replace('%', '!%').replace('_', '!_')}%" for w in words]
    for root, db in _indexes():
        for path, when in db.execute(f"SELECT path, max(mtime, 0) FROM files WHERE {like}", args):
            hit(_shown(root, path), None, 1, when)
        for path, n, when in db.execute(f"SELECT path, count, newest FROM units WHERE {like}", args):
            hit(_shown(root, path), None, n, when)
    for t in things:
        old = next((p for p in t["places"][:-1] if all(w in p.lower() for w in words)), None)
        if old and _key(old) != _key(t["places"][-1]):
            now = t["places"][-1]
            if all(w in now.lower() for w in words):
                hit(now, old, 0, 0)  # counted already, from the index
            else:
                hit(now, old, 1, 0)
    ranked = sorted(hits.values(), key=lambda h: (not h["leaf"], -h["when"], h["path"]))
    out = []
    for h in ranked[: most * 3]:
        seen = _seen(h["path"])
        if seen["exists"]:
            newest = (
                dt.datetime.fromtimestamp(h["when"] / 1e9).isoformat(timespec="seconds")
                if h["when"]
                else seen["changed"]
            )
            out.append(
                seen
                | {
                    "was": h["was"] if h["was"] and _key(h["was"]) != _key(h["path"]) else None,
                    "files": max(1, h["files"]),
                    "changed": newest,
                }
            )
    return out[:most]


def recent(root: Path | None = None, most: int = 20) -> list[dict]:
    """The folders someone worked in last, newest first: “where is what I was working on?”"""
    out = []
    for base, db in _indexes():
        if root and _key(str(base)) != _key(str(root)):
            continue
        newest: dict[str, list] = defaultdict(lambda: [0, 0])
        for path, when in db.execute("SELECT path, mtime FROM files WHERE state<>'sorted'"):
            cell = newest["/".join(path.split("/")[:-1][:3])]
            cell[0] = max(cell[0], when)
            cell[1] += 1
        for path, when, n in db.execute("SELECT path, newest, count FROM units WHERE newest IS NOT NULL"):
            newest[path] = [when, n]
        out += [
            {
                "path": _shown(base, p),
                "changed": dt.datetime.fromtimestamp(max(0, w) / 1e9).isoformat(timespec="seconds"),
                "files": n,
            }
            for p, (w, n) in newest.items()
            if p
        ]
    return sorted(out, key=lambda r: r["changed"], reverse=True)[:most]
