"""Finds the words of a recipe, and of words.toml, in a name or a text.

A text is cut into words once, and each word is looked up. So four thousand words cost no more
than forty, and nothing is found inside a longer word unless words.toml says so.
"""

from __future__ import annotations

import re
import tomllib
import unicodedata
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

VAGUE, PLAIN, SURE = 1, 2, 3  # how much a word says
NOWHERE = -1  # the folder of words that speak against all folders
_FOLD = str.maketrans(
    {"ß": "ss", "ø": "o", "æ": "ae", "œ": "oe", "ł": "l", "đ": "d", "ð": "d", "þ": "th", "ı": "i", "’": "'", "‘": "'"}
)
_UMLAUT = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "å": "aa", "ø": "oe"})
_WORD = re.compile(r"\w+")


@lru_cache(4096)
def norm(s: str) -> str:
    s = "".join(c for c in unicodedata.normalize("NFKD", s.lower().translate(_FOLD)) if not unicodedata.combining(c))
    return re.sub(r"[_\-.()\[\]+]+", " ", s)


@lru_cache(1)
def _file() -> dict:
    with open(Path(__file__).parent / "words.toml", "rb") as f:
        return tomllib.load(f)


def _more(fid: str) -> dict:
    return _file().get(_file()["same"].get(fid, fid), {}) if fid not in ("same", "shapes", "none") else {}


def kind_of(fid: str) -> str:
    """The folder of the everyday recipe that holds the same kind of thing."""
    return _file()["same"].get(fid, fid)


def exts(f: dict) -> set[str]:
    return {*f["exts"], *_more(f["id"]).get("exts", ())}


def listed(f: dict) -> list[tuple[str, int]]:
    """(word, how much it says) for a folder of a recipe: its own words, and those in words.toml."""
    found: dict[str, int] = {}
    if f["words"] or not f["kinds"]:  # one with neither words nor file types takes what is left, and goes on doing that
        for lang, words in _more(f["id"]).items():
            for w in words if lang != "exts" else ():
                found.setdefault(w.lstrip("!?"), {"!": SURE, "?": VAGUE}.get(w[0], PLAIN))
    return list(({w: PLAIN for w in f["words"]} | found).items())


class Index:
    """All words of one recipe, ready to be found."""

    def __init__(self, folders: list[dict]):
        self.whole: dict[str, list] = defaultdict(list)  # {word: [(folder, as written, how much)]}
        self.phrases: dict[str, list] = defaultdict(list)  # {first word: [(all words, folder, as written, how much)]}
        self.ends: dict[str, list] = defaultdict(list)
        self.starts: dict[str, list] = defaultdict(list)
        self.exts = [exts(f) for f in folders]
        self.worded = [bool(f["words"]) or not f["kinds"] and bool(listed(f)) for f in folders]
        shapes = _file()["shapes"]
        self.shapes = [
            (i, re.compile(s.lstrip("!")), SURE if s[0] == "!" else PLAIN)
            for i, f in enumerate(folders)
            if f["words"] or f["exts"]
            for s in shapes.get(_file()["same"].get(f["id"], f["id"]), ())
        ]
        self.shapes += [(NOWHERE, re.compile(s), PLAIN) for s in shapes["none"]]
        every = [(i, w, how) for i, f in enumerate(folders) for w, how in listed(f)]
        every += [
            (NOWHERE, w.lstrip("!"), SURE if w[0] == "!" else PLAIN)
            for words in _file()["none"].values()
            for w in words
        ]
        seen = set()
        for i, w, how in every:
            for form in {norm(w), norm(w.lower().translate(_UMLAUT))}:
                parts = tuple(_WORD.findall(form))
                if not parts or (i, form) in seen:
                    continue
                seen.add((i, form))
                if w[0] == "*":
                    self.ends[parts[0]].append((i, w, how))
                elif w[-1] == "*":
                    self.starts[parts[0]].append((i, w, how))
                elif len(parts) == 1:
                    self.whole[parts[0]].append((i, w, how))
                else:
                    self.phrases[parts[0]].append((parts, i, w, how))
        self.long = [sorted({len(k) for k in d}, reverse=True) for d in (self.ends, self.starts)]
        self.of = lru_cache(1 << 15)(self._of)

    def _of(self, word: str) -> list[tuple[int, str, int]]:
        if hit := self.whole.get(word) or (word[-1] == "s" and self.whole.get(word[:-1])):
            return hit
        for sizes, known, cut in (
            (self.long[0], self.ends, lambda n: word[-n:]),
            (self.long[1], self.starts, lambda n: word[:n]),
        ):
            for n in sizes:
                if len(word) >= n + 3 and (hit := known.get(cut(n))):
                    return hit
        return []

    def find(self, hay: str) -> list[tuple[int, str, int, int, int]]:
        """(folder, word, how much it says, begin, end). `hay` went through norm."""
        words = [(m[0], m.start(), m.end()) for m in _WORD.finditer(hay)]
        out = []
        for at, (word, a, b) in enumerate(words):
            out += [(i, w, how, a, b) for i, w, how in self.of(word)]
            for parts, i, w, how in self.phrases.get(word, ()):
                run = words[at : at + len(parts)]
                if (
                    len(run) == len(parts)
                    and all(x[0] == p for x, p in zip(run[:-1], parts))
                    and run[-1][0] in (parts[-1], parts[-1] + "s")
                    and all(y[1] - x[2] == 1 for x, y in zip(run, run[1:]))
                ):
                    out.append((i, w, how, a, run[-1][2]))
        return out


_last: tuple[list, Index] | None = None


def index(folders: list[dict]) -> Index:
    """The same one for as long as the recipe is the same: it is asked for every file."""
    global _last
    if _last is None or _last[0] is not folders:
        _last = folders, Index(folders)
    return _last[1]
