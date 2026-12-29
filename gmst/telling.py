"""How likely is it that two functions do one job? From their code, in numbers, and without a model.

The numbers were weighed with 350 pairs from public projects, each read by two readers who did not know of each other: could one of the two go, and would a
careful developer do that? What speaks for it is in WEIGHTS with a plus: the same words, names, calls and texts. What speaks against it has a minus: a form that
each page, handler or class of a kind has to have looks the same too, and is no second one.
"""

from __future__ import annotations

import math
import posixpath
import re
from collections import Counter

LIKELY = 0.7  # from here on a pair is shown
LONGEST = 40_000  # signs of a function that are weighed
_WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")
_TOKEN = re.compile(r"[A-Za-z_$][\w$]*|\d+(?:\.\d+)?|[^\s\w]")
_TEXT = re.compile(r"'(?:[^'\\\n]|\\.)*'|\"(?:[^\"\\\n]|\\.)*\"|`(?:[^`\\]|\\.){0,2000}`")
_NOTE = re.compile(
    r"(?m)^[ \t]*+(?://|#(?!!)|\*|/\*).*$|\s//\s.*$|\"\"\"[\s\S]*?\"\"\"|/\*[\s\S]*?\*/"
)  # what is said about the code is not the code
remarks = _NOTE.findall
_CALL = re.compile(r"(?<![\w$])([A-Za-z_$][\w$]*+)\s*+(?:<[^<>()]{0,60}>)?\(")
_TAG = re.compile(r"<([A-Z][\w.]*)")
# Words of the languages themselves
_KEYS = set(
    "const let var function return if else for of in while async await new this self cls def class export default import from try catch except finally with as not "
    "and or is null None undefined true false True False typeof void string number boolean any str int float bool dict list Promise Optional public private static "
    "readonly throw raise type interface final late required override fn elif lambda yield switch case break continue instanceof unknown never".split()
)
# Folders and files that are called like this say nothing about what is in them
_PLAIN = set(
    "src lib app apps web server client index utils util helpers helper common shared components component pages page packages package core modules module main "
    "service services api hooks hook views view py ts tsx js dart types type constants config the and for get set".split()
)
# A framework or a class asks for these by their name, so each file of its kind has one
_FIXED = set(
    "GET POST PUT PATCH DELETE HEAD OPTIONS loader action clientLoader clientAction meta links headers metadata generateMetadata generateStaticParams "
    "getServerSideProps getStaticProps getStaticPaths middleware setup main run register up down init render handler default onRequest page layout build close "
    "stop start".split()
)
_SCREEN = set(
    "web website dashboard frontend ui client extension browser desktop mobile phone ios android native electron".split()
)
_BACK = set("server backend api worker functions gateway".split())


def words(name: str) -> list[str]:
    return [w.lower() for w in _WORD.findall(name)]


def _stem(w: str) -> str:
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    return w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w


def _set(some: list[str]) -> set[str]:
    return {_stem(w) for w in some if len(w) > 2}


def _both(a: set, b: set) -> float:
    """How much of the two is in both. One thing more or less in a short function says little, and nothing in either says nothing: 0.5."""
    return (len(a & b) + 1) / (len(a | b) + 2)


def _bag(a: Counter, b: Counter) -> float:
    return sum((a & b).values()) / max(1, sum((a | b).values()))


class Read:
    """One function: its words, names, calls and texts."""

    def __init__(self, item: dict, text: str) -> None:
        code = _NOTE.sub("", text[:LONGEST])
        self.path, self.home = item["path"], posixpath.dirname(item["path"])
        owner, _, self.name = item["name"].rpartition(".")
        self.texts = {s[1:-1].strip() for s in _TEXT.findall(code) if 1 < len(s.strip("'\"`")) < 200}
        plain = _TEXT.sub(" 'S' ", code)
        tokens = _TOKEN.findall(plain)
        self.bag = Counter(tokens)
        self.names = {x for x in tokens if len(x) > 1 and _own(x) and x != self.name}
        self.calls = {*_CALL.findall(plain), *_TAG.findall(plain)} - _KEYS - {self.name}
        self.inside = _set([w for x in (*self.names, *self.texts) for w in words(x)])
        self.called = _set(words(self.name))
        self.place = _set(words(f"{posixpath.splitext(self.path)[0]} {owner}"))
        self.method, self.drawn = bool(owner), self.path.endswith(("x", ".vue")) and self.name[:1].isupper()
        spots = set(re.split(r"[/_.\-]", self.path.lower()))
        self.side = bool(spots & _SCREEN), bool(spots & _BACK)


def _own(token: str) -> bool:
    return (token[0].isalpha() or token[0] in "_$") and token not in _KEYS


def signs(a: Read, b: Read, named: float, other: bool, family: int) -> dict[str, float]:
    """named: how much of the names they share, the rare words counting more. other: one gets, the other sets. family: files beside it with a function of this name."""
    only_a, only_b = a.called - b.called, b.called - a.called
    return {
        "words": _bag(a.bag, b.bag),
        "names": _both(a.names, b.names),
        "calls": _both(a.calls, b.calls),
        "texts": _both(a.texts, b.texts),
        "named": named,
        "other texts": min(len(a.texts - b.texts), len(b.texts - a.texts), 5) / 5,
        "about something else": bool(only_a & a.inside - b.inside and only_b & b.inside - a.inside),
        "called after its place": bool(only_a & (a.place - b.place) and only_b & (b.place - a.place)),
        "one folder": a.home == b.home,
        "one file name": posixpath.basename(a.path) == posixpath.basename(b.path),
        "drawn": a.drawn and b.drawn,
        "methods": a.method and b.method,
        "other side": a.side != b.side,
        "other verb": other,
        "family": min(family, 8) / 8,
        "fixed name": a.name in _FIXED and b.name in _FIXED,
        "one word": a.name == b.name and len(words(a.name)) == 1,
    }


# Of each sign: what one step of it counts for.
BASE = -5.74
WEIGHTS = {
    "words": 3.8,
    "names": 2.23,
    "calls": 0.98,
    "texts": 1.48,
    "named": 1.39,
    "other texts": -2.9,
    "about something else": -1.43,
    "called after its place": -0.92,
    "one folder": -1.04,
    "one file name": -1.03,
    "drawn": -1.18,
    "methods": -2.62,
    "other side": -1.16,
    "other verb": -2.42,
    "family": -2.19,
    "fixed name": -2.17,
    "one word": -1.13,
}


def chance(found: dict[str, float]) -> float:
    return 1 / (1 + math.exp(-BASE - sum(WEIGHTS[k] * v for k, v in found.items())))
