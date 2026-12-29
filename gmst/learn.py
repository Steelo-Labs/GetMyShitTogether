"""What the tool learns when a person puts a file in another folder than the plan did.

A choice for one file is a lesson for the next one like it. How far it reaches depends on how alike they are:
- the same name but for dates and numbers, or the same case number: one lesson is enough, also against the rules
- nearly the same name, or the same first lines, and the same kind of paper: one lesson is enough, unless the rules are certain
- only one name in common, such as a sender: it takes two lessons, and nothing that speaks against them
Lessons that disagree teach nothing. A lesson lasts as long as the choice it comes from, and stays on this computer.
It only ever picks a folder of the recipe, for a file that the plan would sort anyway.

The drives share what they learned, in one small file next to their indexes. What was chosen on this drive comes
first; another drive is only asked when nothing here is alike.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass

from . import group
from . import paths as P
from .judge import _CAMEL, Verdict, _norm
from .store import Store

LIKE, NEAR, HINT = 0.9, 0.8, 0.7
_COPY = re.compile(r"(\s*\(\d+\)|[ _-]+(copy|kopie|copie|copia))+$", re.I)
# When, and which copy: words that differ from one letter to the next of the same kind.
WHEN = set(
    _norm(f"""{group._MONTHS} januar februar maerz märz mai juni juli oktober dezember okt dez
janvier fevrier mars avril juin juillet aout septembre octobre novembre decembre
enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre
gennaio febbraio aprile maggio giugno luglio settembre ottobre dicembre
januari februari maart mei augustus janeiro fevereiro marco maio junho julho setembro outubro novembro dezembro
q1 q2 q3 q4 monday tuesday wednesday thursday friday saturday sunday mon tue wed thu fri sat sun
the a an and or of for from to in on at by with der die das und von vom zu fur im am le la les du des de et pour el los las y para il lo gli per het een en van
copy copies kopie copie copia draft final version neu new old latest signed scan scanned pdf doc docx file download downloads export exported fw fwd re""").split()
)


@dataclass(frozen=True)
class Marks:
    """What there is to recognise a file by."""

    name: frozenset[str]  # the words of its name
    head: frozenset[str]  # the words it begins with
    names: frozenset[str]  # those that say whom or what it is about, and not only what kind of paper it is
    numbers: frozenset[str]


def _words(text: str) -> frozenset[str]:
    return frozenset(w for w in re.findall(r"[^\W\d_]+", _norm(_CAMEL.sub(" ", text))) if len(w) > 1 and w not in WHEN)


def marks(name: str, text: str, known: set[str], numbers: Callable[[str], list[str]]) -> Marks:
    stem = name.rpartition(".")[0] or name
    clean = re.sub(
        r"\S*\d\S*",
        lambda m: re.sub(r"\d+", " ", m[0]) if sum(c.isdigit() for c in m[0]) <= 8 else " ",
        _COPY.sub("", group._REPLY.sub("", stem)),
    )
    words, head = _words(clean), _words(text[:200])
    hosts = {_norm(h) for h in group._terms("", text, known)} if text else set()
    return Marks(
        words,
        head,
        frozenset({w for w in words | head if len(w) > 2 and not group._plain(w, known)} | hosts),
        frozenset(numbers(stem)),
    )


# ---- what the drives share ----


def _me(store: Store) -> str:
    return P.identity(store.root) or str(store.root)


def _shared(work: Callable[[sqlite3.Connection], list]) -> list:
    """Do something with the shared list. A plan must never fail for want of it: then it only knows less."""
    try:
        with closing(sqlite3.connect(P.home() / "lessons.sqlite", timeout=10)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute(
                "CREATE TABLE IF NOT EXISTS lessons(root TEXT, path TEXT, drive TEXT, folder TEXT, place TEXT, kind TEXT, text TEXT, "
                "off INT DEFAULT 0, PRIMARY KEY(root, path))"
            )
            return work(db)
    except sqlite3.Error:
        return []


def place(folder: dict) -> str:
    """What a folder is called in every recipe that has it. Two recipes may use one id for different things."""
    return folder["path"].split("/{")[0]


def elsewhere(store: Store) -> list[dict]:
    """What was chosen on other drives, and is not forgotten."""
    me = _me(store)
    return [
        dict(r)
        for r in _shared(
            lambda db: db.execute(
                "SELECT * FROM lessons WHERE NOT off AND root<>? ORDER BY drive, path", (me,)
            ).fetchall()
        )
    ]


def state(store: Store) -> str:
    """Changes when another drive learned something, or forgot it."""
    return hashlib.sha256(json.dumps(elsewhere(store), sort_keys=True).encode()).hexdigest()[:16]


def forget(root: str, path: str) -> None:
    """Teach nothing more, anywhere. The file itself still goes where the person said."""
    _shared(lambda db: db.execute("UPDATE lessons SET off=1 WHERE root=? AND path=?", (root, path)).fetchall())


def taken_back(store: Store, paths: list[str]) -> None:
    """A choice on this drive was changed or undone: the other drives should not wait for the next plan here."""
    me = _me(store)
    _shared(
        lambda db: db.executemany("DELETE FROM lessons WHERE root=? AND path=?", [(me, p) for p in paths]).fetchall()
    )


def note(
    store: Store,
    chosen: dict[str, str],
    by_path: dict,
    read: Callable[[str], str],
    folders: dict[str, dict],
    share: bool = True,
) -> list[dict]:
    """Write down what the chosen files look like, as after the move nothing leads back to them. Returns all lessons of this drive."""
    said = dict(store.rows("SELECT path,folder FROM spent")) | chosen
    with store.db as db:
        for path, folder in store.rows("SELECT path,folder FROM lessons"):
            if said.get(path) != folder:
                db.execute("DELETE FROM lessons WHERE path=?", (path,))  # a row of the index: the choice was taken back
        for path, folder in chosen.items():
            r = by_path.get(path)
            if r:
                db.execute(
                    "INSERT OR REPLACE INTO lessons VALUES(?,?,?,?)", (path, folder, r["kind"], read(path)[:400])
                )
    mine = [dict(r) for r in store.rows("SELECT * FROM lessons ORDER BY path")]
    me = _me(store)

    def swap(db: sqlite3.Connection) -> list:
        off = {
            (r["path"], r["folder"]) for r in db.execute("SELECT path,folder FROM lessons WHERE root=? AND off", (me,))
        }
        db.execute("DELETE FROM lessons WHERE root=?", (me,))
        db.executemany(
            "INSERT INTO lessons VALUES(?,?,?,?,?,?,?,?)",
            [
                (
                    me,
                    x["path"],
                    str(store.root),
                    x["folder"],
                    place(folders[x["folder"]]),
                    x["kind"],
                    x["text"],
                    (x["path"], x["folder"]) in off,
                )
                for x in mine
                if x["folder"] in folders and (share or (x["path"], x["folder"]) in off)
            ],
        )
        return list(off)

    off = set(_shared(swap))
    return [x for x in mine if (x["path"], x["folder"]) not in off]


def _others(store: Store, mine: list[dict], folders: dict[str, dict]) -> list[dict]:
    """The lessons of other drives, in the folders of this recipe. A file that was seen twice, as E:/Downloads was
    opened and then all of E:, is one lesson."""
    ids = {place(f).lower(): i for i, f in folders.items()}
    seen = {(x["path"].rpartition("/")[2], x["text"]) for x in mine}
    out = []
    for x in elsewhere(store):
        what = x["path"].rpartition("/")[2], x["text"]
        if x["place"].lower() in ids and what not in seen:
            seen.add(what)
            out.append(x | {"folder": ids[x["place"].lower()]})
    return out


def _alike(a: frozenset[str], b: frozenset[str], names: frozenset[str], least: int, known: set[str]) -> bool:
    both = a & b
    paper = {w for w in a if w in known or w in group.DULL}
    return (
        len(both) >= least
        and bool(both & names)
        and paper == {w for w in b if w in known or w in group.DULL}
        and len(both) >= 0.6 * len(a | b)
    )


def apply(
    store: Store,
    mine: list[dict],
    share: bool,
    rows: list,
    judged: dict[str, Verdict],
    text: Callable[[str], str],
    known: set[str],
    folders: dict[str, dict],
    numbers: Callable[[str], list[str]],
) -> dict[str, float]:
    """Change the verdicts of files that are like the ones a person placed. Returns {file: how sure}."""
    lessons = [
        x
        for x in (*mine, *(_others(store, mine, folders) if share else ()))
        if x["folder"] in folders and not folders[x["folder"]]["off"]
    ]
    rows = [r for r in rows if r["kind"] != "other" and r["ext"] not in P.TECHNICAL and r["path"] in judged]
    if not lessons or not rows:
        return {}
    looks = {r["path"]: marks(r["name"], text(r["path"]), known, numbers) for r in rows}
    taught = [(x, marks(x["path"].rpartition("/")[2], x["text"], known, numbers)) for x in lessons]
    often = Counter(n for m in (*looks.values(), *(m for _, m in taught)) for n in m.names)
    # The owner's own name is on every letter, and says nothing.
    dull = {n for n, c in often.items() if c > 0.2 * max(20, len(looks) + len(taught))}
    placed: dict[str, set[str]] = defaultdict(set)  # {name: the folders of files that the rules are certain of}
    for p, m in looks.items():
        if judged[p].folder and judged[p].conf >= 0.85:
            for n in m.names:
                placed[n].add(judged[p].folder)

    def here_first(found: list[tuple[dict, Marks]]) -> list[tuple[dict, Marks]]:
        return [f for f in found if "drive" not in f[0]] or found

    def pick(found: list[tuple[dict, Marks]]) -> dict | None:
        return found[0][0] if found and len({x["folder"] for x, _ in found}) == 1 else None

    by_word: dict[str, list[int]] = defaultdict(
        list
    )  # so that a big drive need not hold every file against every lesson
    for i, (_, k) in enumerate(taught):
        for w in k.names | k.numbers:
            by_word[w].append(i)

    out: dict[str, float] = {}
    for r in rows:
        path, m = r["path"], looks[r["path"]]
        own_names = m.names - dull
        same_kind = [
            taught[i]
            for i in sorted({i for w in m.names | m.numbers for i in by_word.get(w, ())})
            if taught[i][0]["kind"] == r["kind"]
        ]
        like = here_first(
            [(x, k) for x, k in same_kind if m.numbers & k.numbers or m.name == k.name and m.name & own_names]
        )
        near = here_first(
            [
                (x, k)
                for x, k in same_kind
                if _alike(m.name, k.name, own_names, 2, known) or _alike(m.head, k.head, own_names, 3, known)
            ]
        )
        certain = judged[path].conf >= 0.85
        if like and near and "drive" in like[0][0] and "drive" not in near[0][0]:
            like = []  # this drive comes first, also with a weaker likeness
        if like or near and not certain:
            found, sure = (pick(like), LIKE) if like else (pick(near), NEAR)
            if found:
                where = f" on {found['drive']}" if "drive" in found else ""
                judged[path] = Verdict(
                    found["folder"], sure, f"like “{found['path'].rpartition('/')[2]}”, which you put here{where}"
                )
                out[path] = sure
            continue
        if certain:
            continue
        hints = []
        for n in sorted(own_names):
            told = [(x, k) for x, k in same_kind if n in k.names]
            if len(told) > 1 and (x := pick(told)) and placed[n] <= {x["folder"]}:
                hints.append((n, x))
        if hints and len({x["folder"] for _, x in hints}) == 1:
            n, x = hints[0]
            judged[path] = Verdict(x["folder"], HINT, f"has “{n}” in it, like files you put here")
            out[path] = HINT
    return out
