"""What the tool learns when a person puts a file in another folder than the plan did.

A choice for one file is a lesson for the next one like it. How far it reaches depends on how alike they are:
- the same name but for dates and numbers, or the same case number: one lesson is enough, also against the rules
- nearly the same name, or the same first lines, and the same kind of paper: one lesson is enough, unless the rules are certain
- only one name in common, such as a sender: it takes two lessons, and nothing that speaks against them
Lessons that disagree teach nothing. A lesson lasts as long as the choice it comes from, and stays in the index on
this computer. It only ever picks a folder of the recipe, for a file that the plan would sort anyway.
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from . import group
from . import paths as P
from .judge import _CAMEL, _norm, Verdict
from .store import Store

LIKE, NEAR, HINT = 0.9, 0.8, 0.7
_COPY = re.compile(r"(\s*\(\d+\)|[ _-]+(copy|kopie|copie|copia))+$", re.I)
# When, and which copy: words that differ from one letter to the next of the same kind.
WHEN = set(_norm(f"""{group._MONTHS} januar februar maerz märz mai juni juli oktober dezember okt dez
janvier fevrier mars avril juin juillet aout septembre octobre novembre decembre
enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre
gennaio febbraio aprile maggio giugno luglio settembre ottobre dicembre
januari februari maart mei augustus janeiro fevereiro marco maio junho julho setembro outubro novembro dezembro
q1 q2 q3 q4 monday tuesday wednesday thursday friday saturday sunday mon tue wed thu fri sat sun
the a an and or of for from to in on at by with der die das und von vom zu fur im am le la les du des de et pour el los las y para il lo gli per het een en van
copy copies kopie copie copia draft final version neu new old latest signed scan scanned pdf doc docx file download downloads export exported fw fwd re""").split())


@dataclass(frozen=True)
class Marks:
    """What there is to recognise a file by."""
    name: frozenset[str]   # the words of its name
    head: frozenset[str]   # the words it begins with
    names: frozenset[str]  # those that say whom or what it is about, and not only what kind of paper it is
    numbers: frozenset[str]


def _words(text: str) -> frozenset[str]:
    return frozenset(w for w in re.findall(r"[^\W\d_]+", _norm(_CAMEL.sub(" ", text))) if len(w) > 1 and w not in WHEN)


def marks(name: str, text: str, known: set[str], numbers: Callable[[str], list[str]]) -> Marks:
    stem = name.rpartition(".")[0] or name
    clean = re.sub(r"\S*\d\S*", lambda m: re.sub(r"\d+", " ", m[0]) if sum(c.isdigit() for c in m[0]) <= 8 else " ", _COPY.sub("", group._REPLY.sub("", stem)))
    words, head = _words(clean), _words(text[:200])
    hosts = {_norm(h) for h in group._terms("", text, known)} if text else set()
    return Marks(words, head, frozenset({w for w in words | head if len(w) > 2 and not group._plain(w, known)} | hosts), frozenset(numbers(stem)))


def note(store: Store, chosen: dict[str, str], by_path: dict, read: Callable[[str], str]) -> list[dict]:
    """Write down what the chosen files look like, as after the move nothing leads back to them. Returns all lessons."""
    with store.db as db:
        for path, folder in store.rows("SELECT path,folder FROM lessons"):
            if chosen.get(path) != folder:
                db.execute("DELETE FROM lessons WHERE path=?", (path,))  # a row of the index: the choice was taken back
        for path, folder in chosen.items():
            r = by_path.get(path)
            if r:
                db.execute("INSERT OR REPLACE INTO lessons VALUES(?,?,?,?)", (path, folder, r["kind"], read(path)[:400]))
    return [dict(r) for r in store.rows("SELECT * FROM lessons ORDER BY path")]


def _alike(a: frozenset[str], b: frozenset[str], names: frozenset[str], least: int, known: set[str]) -> bool:
    both = a & b
    paper = {w for w in a if w in known or w in group.DULL}
    return len(both) >= least and bool(both & names) and paper == {w for w in b if w in known or w in group.DULL} and len(both) >= .6 * len(a | b)


def apply(lessons: Iterable[dict], rows: list, judged: dict[str, Verdict], text: Callable[[str], str], known: set[str], folders: dict[str, dict],
          numbers: Callable[[str], list[str]]) -> dict[str, float]:
    """Change the verdicts of files that are like the ones a person placed. Returns {file: how sure}."""
    lessons = [x for x in lessons if x["folder"] in folders and not folders[x["folder"]]["off"]]
    rows = [r for r in rows if r["kind"] != "other" and r["ext"] not in P.TECHNICAL and r["path"] in judged]
    if not lessons or not rows:
        return {}
    looks = {r["path"]: marks(r["name"], text(r["path"]), known, numbers) for r in rows}
    taught = [(x, marks(x["path"].rpartition("/")[2], x["text"], known, numbers)) for x in lessons]
    often = Counter(n for m in (*looks.values(), *(m for _, m in taught)) for n in m.names)
    # The owner's own name is on every letter, and says nothing.
    dull = {n for n, c in often.items() if c > .2 * max(20, len(looks) + len(taught))}
    placed: dict[str, set[str]] = defaultdict(set)  # {name: the folders of files that the rules are certain of}
    for p, m in looks.items():
        if judged[p].folder and judged[p].conf >= .85:
            for n in m.names:
                placed[n].add(judged[p].folder)

    def pick(found: list[tuple[dict, Marks]]) -> dict | None:
        return found[0][0] if found and len({x["folder"] for x, _ in found}) == 1 else None

    by_word: dict[str, list[int]] = defaultdict(list)  # so that a big drive need not hold every file against every lesson
    for i, (_, k) in enumerate(taught):
        for w in k.names | k.numbers:
            by_word[w].append(i)

    out: dict[str, float] = {}
    for r in rows:
        path, m = r["path"], looks[r["path"]]
        mine = m.names - dull
        same_kind = [taught[i] for i in sorted({i for w in m.names | m.numbers for i in by_word.get(w, ())}) if taught[i][0]["kind"] == r["kind"]]
        like = [(x, k) for x, k in same_kind if m.numbers & k.numbers or m.name == k.name and m.name & mine]
        near = [(x, k) for x, k in same_kind if _alike(m.name, k.name, mine, 2, known) or _alike(m.head, k.head, mine, 3, known)]
        certain = judged[path].conf >= .85
        if like or near and not certain:
            found, sure = (pick(like), LIKE) if like else (pick(near), NEAR)
            if found:
                judged[path] = Verdict(found["folder"], sure, f"like “{found['path'].rpartition('/')[2]}”, which you put here")
                out[path] = sure
            continue
        if certain:
            continue
        hints = []
        for n in sorted(mine):
            told = [(x, k) for x, k in same_kind if n in k.names]
            if len(told) > 1 and (x := pick(told)) and placed[n] <= {x["folder"]}:
                hints.append((n, x))
        if hints and len({x["folder"] for _, x in hints}) == 1:
            n, x = hints[0]
            judged[path] = Verdict(x["folder"], HINT, f"has “{n}” in it, like files you put here")
            out[path] = HINT
    return out
