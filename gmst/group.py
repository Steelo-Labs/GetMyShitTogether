"""Stage 3b: folders within folders. Reads only what it is handed.

`events`, `series` and `parties` split a folder that would get too many files: photos by the
days they were taken, documents by who they are from or about. `Own` finds the folder that a
person already made for a client, a case or a subject. `label` turns what a person or a model
calls a group into one safe folder name.
When in doubt all of them say nothing, and the file goes to the plain folder.
"""

from __future__ import annotations

import datetime as dt
import re
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from pathlib import Path

from . import paths as P
from .judge import _CAMEL, _norm
from .words import listed

PILE = {"photo": 40, "video": 40, "audio": 40}  # more files than this in one folder is a pile
PAPERS = 15  # the same for documents
EVENT, PARTY = 8, 4  # fewer files than this do not make a folder
LONGEST = 10  # days. Pictures on every day for longer than that is daily life, not an event
NIGHT = 18 * 3600  # seconds without a picture that end an event
DAY = 86400

# ---- when ----

_DATE = re.compile(r"(?<!\d)((?:19[89]|20[0-4])\d)([-_. ]?)(0[1-9]|1[0-2])\2(0[1-9]|[12]\d|3[01])(?!\d)")
_WORDS = re.compile(
    r"(?i)(?<![a-z0-9])(?:(\d\d?)(?:st|nd|rd|th)?[ _-]+)?(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]{0,6}[ _-]+"
    r"(?:(\d\d?)(?:st|nd|rd|th)?,?[ _-]+)?((?:19[89]|20[0-4])\d)(?!\d)"
)
_CLOCK = re.compile(
    r"(?i)(?: at |, ?|[-_ T])(?:(\d\d)(\d\d)(\d\d)?|(\d\d?)[-_.:h](\d\d)(?:[-_.:m](\d\d))?)(?:\s?([ap])m)?"
)
_SHORT = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def named_time(name: str) -> int | None:
    """The moment in a name such as “IMG_20190704_101500”, “WhatsApp Image 2026-07-12 at 2.22.11 PM” or
    “Picture Jul 13, 2026, 01_49_15 AM”. Noon if there is only a day."""
    if m := _DATE.search(name):
        ymd = int(m[1]), int(m[3]), int(m[4])
    elif (m := _WORDS.search(name)) and (m[1] or m[3]):
        ymd = int(m[4]), _SHORT.index(m[2].lower()) + 1, int(m[3] or m[1])
    else:
        return None
    h = mi = sec = -1
    if c := _CLOCK.match(name, m.end()):
        h, mi, sec = int(c[1] or c[4]), int(c[2] or c[5]), int(c[3] or c[6] or 0)
        if c[7]:
            h = h % 12 + 12 * (c[7].lower() == "p")
    try:
        when = dt.datetime(*ymd, h, mi, sec) if 0 <= h < 24 and mi < 60 and sec < 60 else dt.datetime(*ymd, 12)
    except ValueError:  # the 31st of June
        return None
    return int((when - dt.datetime(1970, 1, 1)).total_seconds()) if when.date() <= dt.date.today() else None


# Pictures that no camera took. They come in dozens a day, and are no event.
MADE = re.compile(
    r"(?i)^(chatgpt[ _-]?image|gemini[ _-]generated|dall[ ·._-]?e|midjourney|adobe[ _-]?firefly|grok[ _-]image|copilot[ _-]?(image|\d))"
)
MADE_NAME = "AI pictures"


def day(t: int) -> dt.date:
    return dt.date(1970, 1, 1) + dt.timedelta(days=t // DAY)


def days(start: dt.date, end: dt.date) -> str:
    """“2026-07-12”, “2026-07-12 to 14”, “2026-07-30 to 08-02”."""
    if start == end:
        return f"{start}"
    return f"{start} to {end:%d}" if start.month == end.month else f"{start} to {end:%m-%d}"


_DAYS = re.compile(r"(\d{4}-\d\d-\d\d)(?: to (?:(\d\d)-)?(\d\d))?(?= |$)")


def spans(folder: str) -> tuple[dt.date, dt.date] | None:
    """The days that a folder made by `days` stands for, with or without a name after them."""
    m = _DAYS.match(folder)
    try:
        start = dt.date.fromisoformat(m[1])
        return start, start.replace(month=int(m[2] or start.month), day=int(m[3])) if m[3] else start
    except (TypeError, ValueError):
        return None


def events(taken: dict[str, int]) -> dict[str, list[str]]:
    """{days: files}. Only for files that say themselves when they were made: the date on the
    disk is often the day of a download."""
    order = sorted(taken, key=lambda p: (taken[p], p))
    runs: list[list[str]] = []
    for p in order:
        if not runs or taken[p] - taken[runs[-1][-1]] > NIGHT:
            runs.append([])
        runs[-1].append(p)
    out: dict[str, list[str]] = defaultdict(list)
    for run in runs:
        start, end = day(taken[run[0]]), day(taken[run[-1]])
        if (end - start).days < LONGEST:
            out[days(start, end)] += run
        else:
            for p in run:
                out[days(day(taken[p]), day(taken[p]))].append(p)
    return {k: v for k, v in out.items() if len(v) >= EVENT}


# ---- names shared by several files ----

_MONTHS = "january february march april may june july august september october november december jan feb mar apr jun jul aug sep sept oct nov dec"
# Words that say what a file is, not whom it is from or about.
DULL = set(
    f"""{_MONTHS} monday tuesday wednesday thursday friday saturday sunday mon tue wed thu fri sat sun q1 q2 q3 q4
the a an and or of for from to in on at by with without about your our my his her their this that re fw fwd via vs no nr number ref reference
dear hello hi mr mrs ms miss dr sir madam
file files document documents doc docs pdf scan scans scanned image images img picture pictures photo photos pic dsc dscn pxl mvi vid video videos
audio sound recording recordings note notes text page pages sheet slide slides form forms letter letters email emails mail message messages
attachment attachments copy copies draft drafts final version versions v1 v2 v3 ver rev revised revision updated update updates new old latest
signed unsigned approved original edited edit export exported download downloads downloaded untitled unnamed temp tmp test sample example
template templates report reports summary overview list plan plans details detail info information data record records history log logs
financial finance finances account accounts accounting bank banking payment payments paid due total monthly annual yearly weekly daily year month
personal private confidential important urgent public general misc miscellaneous other others stuff various
work home business company companies office client clients customer customers supplier suppliers project projects team meeting meetings
legal law court case cases claim claims claimant defendant defence hearing judgment judgement exhibit witness respondent order orders agreement agreements contract contracts policy policies terms conditions
request requests response reply application applications certificate certificates statement statements invoice invoices receipt receipts quote quotes
proposal proposals presentation presentations deck brief briefs review reviews guide manual manuals instructions readme
english french german spanish dutch uk us usa eu united kingdom ltd limited inc llc plc gmbh sarl sas bv group holdings
paperwork papers admin administration folder archive archives backup backups sorted unsorted inbox outbox sent
app web website online digital mobile desktop computer software system user users
whatsapp chatgpt screenshot screen shot capture gemini""".split()
)
_PUBLIC = set(
    """gmail googlemail google outlook hotmail live msn yahoo icloud apple me aol proton protonmail gmx btinternet microsoft office
adobe w3 schema schemas openxmlformats purl iso facebook instagram twitter x linkedin youtube tiktok whatsapp github gitlab wikipedia bit goo
example docusign dropbox wetransfer notion slack zoom canva amazonaws cloudfront mailchimp sendgrid gov nhs org com co""".split()
)
_DOMAIN = re.compile(r"(?:@|https?://|www\.)((?:[a-z0-9-]+\.)+[a-z]{2,12})\b", re.I)
_SECOND = {"co", "com", "org", "net", "ac", "gov", "ltd", "plc"}
_CAPITAL = re.compile(r"[^\W\d_][^\W_]*(?:['’&][^\W\d_]+)*")
_REPLY = re.compile(r"^((fwd?|re|tr|gmail)[ _:-]+)+", re.I)


def vocabulary(recipe: dict) -> set[str]:
    """All words the recipe goes by, one by one: “invoice” is a kind of paper, never a client."""
    return {
        w
        for f in recipe["folders"]
        for s in (*(w for w, _ in listed(f)), *f["path"].split("/"))
        for w in _norm(s).replace("*", " ").split()
    }


def _plain(word: str, known: set[str]) -> bool:
    return (
        word in DULL
        or word in known
        or (word.endswith("s") and word[:-1] in known)
        or len(word) < 3
        or word[0].isdigit()
    )


def _terms(name: str, text: str, known: set[str]) -> dict[str, str]:
    """{key: how it is written}: names of people and companies in a file's name, and the address it was sent from."""
    out: dict[str, str] = {}
    stem = _CAMEL.sub(" ", _REPLY.sub("", name.rpartition(".")[0] or name))
    run: list[str] = []
    at = None
    for m in [*_CAPITAL.finditer(stem), None]:
        good = m and m[0][0].isupper() and not _plain(_norm(m[0]).strip(), known)
        if run and (not good or at is None or stem[at : m.start()].strip(" _-.")):
            for n in range(1, 4):
                for i in range(len(run) - n + 1):
                    words = " ".join(run[i : i + n])
                    out.setdefault(_norm(words), words)
            run = []
        if good:
            run.append(m[0])
            at = m.end()
    hosts: dict[str, str] = {}
    for host in _DOMAIN.findall(text):
        parts = host.lower().split(".")
        word = parts[-3] if len(parts) > 2 and parts[-2] in _SECOND else parts[-2]  # “acme” in mail.acme.co.uk
        if len(word) > 2 and word not in _PUBLIC and not _plain(word, known):
            hosts[_norm(word).strip()] = word.capitalize()
    if len(hosts) == 1:  # a talk between several says nothing about whom it is about
        out = hosts | out
    return {k: v for k, v in out.items() if len(k) > 2}


class Names:
    """Who files are from or about, seen over all documents. Whoever is in most of them, or in
    many of every sort, is the owner or their own company, and tells nothing."""

    def __init__(self, known: set[str]):
        self.known = known | {w for w in _norm(Path.home().name).split() if len(w) > 2}
        self.seen: dict[str, dict[str, str]] = {}
        self.often: Counter = Counter()
        self.spread: dict[str, set] = defaultdict(set)

    def add(self, path: str, text: str, fid: str | None) -> None:
        old = self.seen.get(path, {})
        new = _terms(path.rpartition("/")[2], text, self.known)
        self.often.subtract(old.keys())
        self.often.update(new.keys())
        self.seen[path] = new
        for k in new:
            self.spread[k].add(fid)

    def everywhere(self, key: str) -> bool:
        share = self.often[key] / max(20, len(self.seen))
        return share > 0.4 or share > 0.2 and len(self.spread[key]) > 2

    def parties(self, paths: list[str]) -> dict[str, list[str]]:
        """{name: files}, the biggest first. A longer name wins from a part of it."""
        left, out = set(paths), {}
        while True:
            count = Counter(k for p in left for k in self.seen.get(p, ()))
            good = [k for k, n in count.items() if n >= PARTY and n <= 0.6 * len(paths) and not self.everywhere(k)]
            if not good:
                return out
            best = max(good, key=lambda k: (count[k] * (1 + 0.3 * k.count(" ")), len(k), k))
            files = sorted(p for p in left if best in self.seen.get(p, ()))
            out[Counter(self.seen[p][best] for p in files).most_common(1)[0][0]] = files
            left -= set(files)


_CODE = re.compile(r"(?i)(?<![a-z0-9])[0-9a-f]{8}-[0-9a-f-]{20,}|(?<![a-z0-9])(?=[a-z]*\d)[a-z0-9]{12,}(?![a-z0-9])")
_TRAIL = re.compile(r"(?i)[ _-]+copy$")


def series(paths: Iterable[str]) -> dict[str, list[str]]:
    """{name: files} for “Poster 1”, “Poster 2”…: the same words, then only a number."""
    out: dict[str, list[str]] = defaultdict(list)
    written: dict[str, str] = {}
    for p in sorted(paths):
        name = p.rpartition("/")[2]
        stem = re.split(r"(?<!\d)(?:19|20)\d\d[-_. ]?[01]\d", name.rpartition(".")[0])[0]
        stem = _CODE.sub(" ", stem[:80]).rstrip(" 0123456789_-.:()[]")
        stem = re.sub(r"[_\s]+", " ", _TRAIL.sub("", stem)).strip(" -_.([")
        words = _norm(stem).split()
        if len(stem) >= 4 and any(len(w) > 2 and w.isalpha() and w not in DULL for w in words):
            out[written.setdefault(_norm(stem), stem)].append(p)
    return {k[:60]: v for k, v in out.items() if len(v) >= EVENT}


# ---- what a person made themselves ----

_OLD = re.compile(
    r"(?i)(^|/)[_.]?(te?mp|scratch(pad)?|cache|archived?|archives|old|back-?ups?|trash|node_modules|src|build|dist|logs?)([-_ ][^/]*)?(/|$)"
)


class Own:
    """The folders that a person already keeps papers in. A new paper goes there when its name says so."""

    def __init__(self, recipe: dict, known: set[str], blocked: Callable[[str], bool], refs: Callable[[str], list[str]]):
        self.known, self.blocked, self.refs = known, blocked, refs
        self.bases = {f["path"].split("/{")[0].lower() for f in recipe["folders"]}
        self.kinds = {
            f["id"]: {
                _norm(w).strip() for w in (f["path"].split("/{")[0].rpartition("/")[2], *(w for w, _ in listed(f)))
            }
            for f in recipe["folders"]
        }
        self.count: dict[str, Counter] = defaultdict(Counter)
        self.sub: dict[str, set[str]] = defaultdict(set)
        self.cases: dict[str, Counter] = defaultdict(Counter)

    def _dull(self, name: str) -> bool:
        return bool(P.MESSY.match(name)) or all(_plain(w, self.known) for w in _norm(name).split())

    def of_recipe(self, path: str) -> bool:
        p = path.lower()
        return any(p == b or p.startswith(b + "/") for b in self.bases)

    def add(self, path: str, kind: str, technical: bool) -> None:
        """A file that lies in a folder with a name and stays there."""
        folder = path.rpartition("/")[0]
        if not folder or self.of_recipe(folder) or self.blocked(folder):
            return
        what = "other" if technical or kind == "other" else "paper" if kind in ("document", "archive") else "media"
        parts = folder.split("/")
        self.count[folder][what] += 1
        n = len(parts)  # “Acme/Invoices/2024” is about Acme
        while n > 1 and self._dull(parts[n - 1]):
            n -= 1
        top = "/".join(parts[:n])
        if n < len(parts):
            self.sub[top].add("/".join(parts[: n + 1]))
            self.count[top][what] += 1
        if what == "paper":
            for ref in self.refs(path.rpartition("/")[2]):
                self.cases[ref][top] += 1

    def ready(self, often: Callable[[str], bool]) -> None:
        good = {f for f, c in self.count.items() if c["paper"] >= 2 and c["other"] <= 0.2 * c.total()}
        named: dict[str, list[str]] = defaultdict(list)
        self.ref_of: dict[str, list[str]] = defaultdict(list)
        self.plain: dict[str, list[str]] = defaultdict(list)
        for f in sorted(good):
            leaf = f.rpartition("/")[2]
            for ref in self.refs(leaf):
                self.ref_of[ref].append(f)
            if not self._dull(leaf):
                key = " ".join(w for w in _norm(leaf).split() if not w.isdigit())
                # “London” deep in a course, or “pack” in some old scratch folder, is no place for a new paper.
                one = " " not in key
                if (
                    len(key) >= 4
                    and not often(key)
                    and not _OLD.search(f)
                    and f.count("/") < (3 if one else 6)
                    and not (one and leaf.islower())
                ):
                    named[key].append(f)
            elif self.count[f]["paper"] >= 3 and all(self._dull(x) for x in f.split("/")):
                self.plain[_norm(leaf).strip()].append(f)
        self.named = {k: v[0] for k, v in named.items() if len(v) == 1}  # two folders called “Acme”: nobody knows which
        self.starts: dict[str, list[str]] = defaultdict(list)
        for k in self.named:
            self.starts[k.split()[0]].append(k)
        self.good = good

    def _within(self, folder: str, fid: str | None) -> str:
        """“Acme/Invoices” for an invoice of Acme, if there is one."""
        fits = [s for s in sorted(self.sub[folder]) if s in self.good and self._is(s.rpartition("/")[2], fid)]
        return fits[0] if len(fits) == 1 else folder

    def _is(self, leaf: str, fid: str | None) -> bool:
        name = _norm(leaf).strip()
        return bool(fid) and any(name in (w, w + "s") for w in self.kinds.get(fid, ()))

    def find(self, name: str, text: str, fid: str | None, case: bool = False) -> tuple[str, float, str] | None:
        """(folder, how sure, why) or None. The strongest sign first, and only when it points to one place."""
        for ref in self.refs(name):
            there = self.ref_of.get(ref, [])
            if len(there) == 1:
                return self._within(there[0], fid), 0.95, f"your folder for {ref}"
            count = self.cases.get(ref)
            if count and not there:
                folder, n = count.most_common(1)[0]
                if folder in self.good and n >= 2 and n >= 0.8 * count.total():
                    return self._within(folder, fid), 0.9, f"its number {ref} is on other files in there"
        if case:  # it has a number of its own, which says more than a name
            return None
        for hay, least, conf, where in (
            (f"{_norm(name)} {_norm(_CAMEL.sub(' ', name))}", 1, 0.85, "its name"),
            (_norm(text[:300]), 2, 0.75, "its first lines"),
        ):
            words, hits = hay.split(), set()
            for i, w in enumerate(words):
                for key in self.starts.get(w, ()):
                    size = key.count(" ") + 1
                    if size >= least and words[i : i + size] == key.split():
                        hits.add(key)
            hits = {k for k in hits if not any(k != o and k in o for o in hits)}
            if len(hits) == 1:
                key = hits.pop()
                folder = self._within(self.named[key], fid)
                return folder, conf, f"you have a folder for it: “{self.named[key].rpartition('/')[2]}” is in {where}"
            if hits:
                return None
        if fid:
            same = [f for k, v in self.plain.items() if self._is(k, fid) for f in v]
            if len(same) == 1:
                return same[0], 0.85, "you already keep these there"
        return None


# ---- what a group is called ----

_EMPTY_NAMES = {
    "photos",
    "pictures",
    "images",
    "documents",
    "files",
    "misc",
    "miscellaneous",
    "unknown",
    "untitled",
    "group",
    "folder",
    "various",
    "other",
    "none",
    "n a",
    "null",
    "unsure",
    "event",
    "mixed photos",
    "various photos",
}


def label(name: str) -> str:
    """One safe folder name, or an empty string. Never a path."""
    flat = re.sub(r"[\\/]+", " ", str(name))
    flat = (
        re.sub(r"\s+", " ", re.sub(r'[<>:"|?*\x00-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069]', "", flat))
        .strip(" .-–—_'“”‘’`")[:48]
        .strip(" .")
    )
    if not re.search(r"\w", flat) or _norm(flat).strip() in _EMPTY_NAMES:
        return ""
    try:
        return P.clean_folder("x/" + flat)[2:]
    except ValueError:
        return ""


_SIDE = re.compile(r"[A-Z][\w'’&.-]{0,30}")
_LINK = {"and", "of", "de", "&"}


def _side(words: list[str]) -> list[str]:
    """The name that begins here: capitals, with “and” or “of” between them. Four words at most."""
    out: list[str] = []
    for w in words[:4]:
        bare = w.rstrip(",;:.")
        if not (_SIDE.fullmatch(bare) or bare in _LINK and out):
            break
        out.append(bare)
        if bare != w:
            break
    while out and out[-1] in _LINK:
        out.pop()
    return out


def _versus(text: str) -> set[str]:
    """“Hollis v Pryce”, wherever it stands in the text."""
    words, found = text.replace("_", " ").split(), set()
    for i, w in enumerate(words):
        if w in ("v", "vs", "V", "c", "v.", "vs.", "c."):
            left: list[str] = []
            for x in reversed(words[max(0, i - 4) : i]):
                if not (_SIDE.fullmatch(x) or x in _LINK and left):
                    break
                left.insert(0, x)
            while left and left[0] in _LINK:
                left.pop(0)
            if left and (right := _side(words[i + 1 : i + 5])):
                found.add(f"{' '.join(left)} v {' '.join(right)}")
    return found


def case_name(ref: str, names: list[str], texts: list[str]) -> str:
    """What a case is called: “Hollis v Pryce”, or the words most of its files begin with. Empty when they do not agree."""
    sides: Counter = Counter()
    for name, text in zip(names, texts):
        sides.update(_versus(f"{name.rpartition('.')[0]} | {text[:600]}".replace(ref, "|")))
    if sides:
        best, n = min(sides.items(), key=lambda x: (-x[1], len(x[0]), x[0]))
        if n >= 2 and len(best) <= 48:
            return label(best)
    stems: Counter = Counter()
    for name in names:
        stem = _REPLY.sub("", name.rpartition(".")[0])
        stem = _CODE.sub(" ", stem.replace(ref, " ")[:80]).rstrip(" 0123456789_-.:()[]")
        stem = re.sub(r"[_\s]+", " ", _TRAIL.sub("", stem)).strip(" -–—_.,:([")
        if 4 <= len(stem) <= 40 and not re.search(r"\d", stem) and any(w not in DULL for w in _norm(stem).split()):
            stems[stem.title() if stem.isupper() else stem] += 1
    if stems and (top := stems.most_common(1)[0])[1] >= max(2, len(names) / 2):
        return label(top[0])
    return ""


def thumb(path: str) -> str | None:
    """A small picture for a model on this computer to look at, or None. Needs Pillow."""
    import base64
    import io

    try:
        from .alike import open_picture

        im, *_ = open_picture(path, 384)
        im.thumbnail((384, 384))
        out = io.BytesIO()
        im.save(out, "JPEG", quality=80)
        return f"data:image/jpeg;base64,{base64.b64encode(out.getvalue()).decode()}"
    except Exception:  # a broken picture, or no Pillow
        return None
