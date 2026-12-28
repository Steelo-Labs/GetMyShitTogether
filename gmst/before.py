"""Before you write it: is it here already? One answer, with what it rests on.

It knows every function, class, script and command of a repository, by its name, by the comment above it and by what it calls. The question
is what somebody is about to write, in plain words. The answer is one of four:

  use     it is here, and this is how to reach it
  extend  something here does a part of it, and this is what the question asks for on top
  merge   it is here more than once: which one to keep, what the others can do that it cannot, and who has to move
  new     nothing here does it, and this is where things like it live

It reads what was committed, and changes nothing. It can be wrong, so it always says where to look.
"""

from __future__ import annotations

import hashlib
import os
import posixpath
import re
import time
from collections import Counter, defaultdict
from collections.abc import Callable

from . import git, meaning, tools, unused, work
from .scan import Cancelled, Progress

ORDER = 6          # goes up when what is kept has another shape
FEW = 400          # with more files than this changed, all are read again
DAYS = 3           # who uses what is only told anew when all are read
NEAR = 240         # how many the words pick, and how many the language model
BOTH = .05         # how much the words of the question count next to what it means
SAME = .8          # as near as this is the same job, whatever the words
JOB = .74          # and this near with WHOLE of the words too
CLOSE = .71        # below this it is no answer. Questions about chess, sheet music and faxes came to .70 at most
WHOLE = .62        # this much of the question must be in the words of one thing. Without the model this is all there is to go by
ALIKE = .6         # two things that share this much code are versions of each other
_NOTE = re.compile(r"^\s*(?:///?|\*|#|/\*\*?)\s?")
_LINES = re.compile(r"^\s*(?://|\*|#|/\*|@|\*/)")
_TITLED = re.compile(r"\b(?:it|test|describe|group|testWidgets)\s*(?:\.\w+)*\(\s*['\"`]|^\s*(?:async )?def test_", re.M)


# ---- what there is ----

def _above(lines: list[str], line: int) -> str:
    """The comment that stands right above this line, and marks such as @override in between do not matter."""
    some: list[str] = []
    for at in range(line - 2, max(-1, line - 40), -1):
        if not _LINES.match(lines[at]):
            break
        if not lines[at].lstrip().startswith("@"):
            some.append(_NOTE.sub("", lines[at]).replace("*/", "").strip())
    words = [x for x in reversed(some) if not re.fullmatch(r"[-=*─━═/#\s]*", x)]
    cut = next((i for i, x in enumerate(words) if x.startswith("@")), len(words))
    said = " ".join(words[:cut]).strip()
    return "" if re.match(r"(?:eslint|ts-|prettier|noqa|ignore|coverage|c8|istanbul)", said) else said


def _inside(lines: list[str], line: int) -> str:
    """Of Python: what stands between three quotes under the first line."""
    m = re.match(r"(?:.*\n){0,12}?[^\n]*:[ \t]*(?:#[^\n]*)?\n\s*[rRuU]?(\"\"\"|''')([\s\S]*?)\1", "\n".join(lines[line - 1:line + 60]) + "\n")
    return re.sub(r"\s+", " ", m[2]).strip() if m else ""


def _one(said: str) -> str:
    m = re.match(r"(.{15,}?[.!?])(?=\s+[A-Z“\"(`]|$)", said)
    one = (m[1] if m else said).strip()
    return one[:197] + "…" if len(one) > 198 else one


def _things(f: unused.File, text: str, helper: bool) -> list[dict]:
    """The functions and classes of one file that somebody else could want."""
    lines, out = text.split("\n"), []
    for k, p in enumerate(f.pieces):
        if p.kind not in ("function", "class", "method") and not (p.kind == "extension"):
            continue
        if p.kind == "method" and (p.name.startswith("_") or p.end - p.line < 3) or p.name in ("main", "default", "build", "dispose", "initState", "toString"):
            continue
        said = (_inside(lines, p.line) if f.ext == ".py" else "") or _above(lines, p.line)
        of = f.pieces[p.of] if p.of >= 0 else None
        out.append({"path": f.path, "line": p.line, "end": p.end, "name": f"{of.name}.{p.name}" if of else p.name, "kind": p.kind, "open": (of or p).offered or f.ext == ".py", "role": "helper" if helper else f.role,
                    "does": tools.hush(_one(said)), "by": [], "n": 0, "at": k,
                    "words": {"name": f"{of.name} {p.name}" if of else p.name, "does": tools.hush(said[:700]), "folder": " ".join(f.path.rsplit(".", 1)[0].split("/")[-2:]),
                              "parts": " ".join(sorted(x for x in p.names | p.parts if len(x) > 3)[:60])}})
    return out


def _gather(repo: str, want: list[tuple[str, str, str]], there: set[str], known: unused.Repo, tools_: dict[str, dict], progress: Progress, cancelled: Callable[[], bool]) -> list[dict]:
    """What is in these files. Scripts go into tools_ by their path, with the commands that start them."""
    out: list[dict] = []
    defined: list[tuple] = []
    for i, ((path, _, ext), raw) in enumerate(zip(want, git.read(repo, [w[1] for w in want]))):
        if i % 200 == 0:
            if cancelled():
                raise Cancelled
            progress(stage="Reading what there is", done=i, total=len(want), at=path)
        text = raw.decode("utf-8", "replace").replace("\r\n", "\n")
        if "\0" in text[:4000]:
            continue
        made = bool(tools._GENERATED.search(text[:600]))
        helper = work.role(path) == "test" and not _TITLED.search(text)
        if ext in unused.READS:
            known.add(path, text, ext, made)
            if not made and (work.role(path) != "test" or helper):
                out += _things(known.files[-1], text, helper)
        else:
            known.other(path, text, ext)
        defined += [(path, *c, tools._call(path, c[0], text, there)) for c in tools.commands(path, text) if work._user(path, "") != "ci"]
        if ext in tools.SCRIPTS and not made and tools._kind(path, ext, text) in ("tool", "hook"):
            one, whole = (tools.hush(x) for x in tools.says(path, text, ext))
            stem = posixpath.basename(path).split(".")[0]
            tools_[path] = {"path": path, "line": 0, "end": 0, "name": posixpath.basename(path), "kind": tools._kind(path, ext, text), "open": True, "role": "tool", "does": one, "by": [], "n": 0, "calls": [],
                            "words": {"name": stem if stem.lower() not in tools.PLAIN else f"{stem} {posixpath.basename(posixpath.dirname(path))}", "does": one, "more": whole[len(one):][:1500], "folder": " ".join(path.split("/")[-3:-1]),
                                      "parts": " ".join(sorted(set(tools._FLAG.findall(text)))[:40]), "call": ""}}
    by_name: dict[str, list[str]] = defaultdict(list)
    for path in tools_:
        by_name[posixpath.basename(path)].append(path)
    for path, name, runs, said, call in defined:
        starts = tools._runs(runs, by_name, path)
        for p in starts:
            if call not in tools_[p]["calls"]:
                tools_[p]["calls"].append(call)
                tools_[p]["words"]["call"] = " ".join(tools_[p]["calls"][:6])
        if len(starts) != 1:
            out.append({"path": path, "line": 0, "end": 0, "name": name, "kind": "command", "open": True, "role": "tool", "does": tools.hush(said.split("\n")[0] or re.sub(r"\s+", " ", runs))[:198], "by": [], "n": 0, "calls": [call],
                        "words": {"name": name, "does": tools.hush(said[:700]), "more": tools.hush(runs[:600])}})
    return out


def look(repo: str, version: str = "HEAD", progress: Progress = lambda **_: None, cancelled: Callable[[], bool] = lambda: False) -> dict:
    """Everything in this repository that can be used again. Kept. After a commit only the files that changed are read again, and all of them every few days."""
    commit = (git.ask(repo, "rev-parse", "--verify", "-q", version + "^{commit}") or "").strip()
    if not commit:
        raise ValueError(f"{repo} cannot be read with git at {version}.")
    home = os.path.normcase(os.path.abspath(os.path.join(repo, (git.ask(repo, "rev-parse", "--git-common-dir") or ".git").strip())))  # the same for all worktrees of it
    kept = work.load("before " + home)
    kept = kept if kept and kept["order"] == ORDER and kept.get("model") == (meaning.MODEL if meaning.ready() else None) else None
    if kept and kept["commit"] == commit:
        return kept
    began, known, scripts = time.time(), unused.Repo(), {}
    every = [(p, b, os.path.splitext(p)[1].lower()) for p, b, size in git.files(repo, commit) if size < work.MOST]
    want = [(p, b, ext) for p, b, ext in every if ext in unused.READS | unused.PAGES | unused.SETTINGS | tools.SCRIPTS and not tools._aside(p) and ext != ".md"]
    ids, there = {p: b for p, b, _ in want}, {p for p, _, _ in every}
    changed = {p for p, b in ids.items() if kept and kept["ids"].get(p) != b}
    if kept and len(changed) <= FEW and time.time() - kept["full"] < DAYS * 86_400:
        was = {(e["path"], e["name"]): e for e in kept["items"]}
        stay = [e for e in kept["items"] if e["path"] in ids and e["path"] not in changed]
        scripts = {e["path"]: e for e in stay if e["kind"] in ("tool", "hook")}
        fresh = _gather(repo, [w for w in want if w[0] in changed], there, known, scripts, progress, cancelled)
        for e in fresh:
            old = was.get((e["path"], e["name"]), {})
            e.pop("at", 0)
            e["n"], e["by"], e["idle"] = old.get("n", 0), old.get("by", []), old.get("idle", "")
        out, full = [e for e in stay if e["kind"] not in ("tool", "hook")] + fresh + [*scripts.values()], kept["full"]
    else:
        out, full = _gather(repo, want, there, known, scripts, progress, cancelled) + [*scripts.values()], time.time()
        progress(stage="Looking who uses what")
        users, idle = known.users(), {}
        for x in known.look():
            for path, line, *_ in [(x["path"], x["line"]), *x["with"]]:
                idle[path, line] = x["by"]
        for e in out:
            if (at := e.pop("at", -1)) >= 0:
                some = users.get((e["path"], at), [])
                e["n"], e["by"], e["idle"] = len(some), some[:40], idle.get((e["path"], e["line"])) or idle.get((e["path"], 0), "")
    result = {"order": ORDER, "repo": repo, "commit": commit, "ids": ids, "full": full, "at": time.time(), "took": round(time.time() - began, 1), "items": out, "model": None}
    _mean(result, kept, progress, cancelled)
    work.save("before " + home, result)
    return result


def _mean(result: dict, before: dict | None, progress: Progress, cancelled: Callable[[], bool]) -> None:
    """What each one means, in numbers. What was read the last time is not read again."""
    if not meaning.ready():
        return
    texts = [_text(e) for e in result["items"]]
    sums = [hashlib.sha1(t.encode("utf-8", "replace")).hexdigest()[:16] for t in texts]
    known: dict = {}
    if before and before.get("rows") and before.get("model") == meaning.MODEL:
        known = dict(zip(before["sums"], meaning.unpack(before["rows"])))
    new = {s: t for s, t in zip(sums, texts) if s not in known}
    got = meaning.read(list(new.values()), lambda done, total: progress(stage="Reading what it all means", done=done, total=total), cancelled) if new else []
    if got is None:
        raise Cancelled
    known.update(zip(new, meaning.small(got) if len(got) else []))
    result.update(model=meaning.MODEL, sums=sums, rows=meaning.pack([known[s] for s in sums]) if sums else "")


# ---- the question ----

def _text(e: dict) -> str:
    def plain(s: str) -> str:
        return " ".join(re.sub(r"[-_.]+", " ", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", s)).split())
    name, file = plain(e["words"]["name"]), plain(posixpath.basename(e["path"]).split(".")[0])
    return (f"{name}. {e['does']}" if e["does"] else f"{name} ({file})" if e["line"] else name)[:300]


def rank(found: dict, question: str) -> list[dict]:
    """What comes nearest: each with how much of the question is in it (has), which words are not (lacks), and how near it is in what it means (means)."""
    items, asked = found["items"], list(dict.fromkeys(tools.terms(question)))
    if not asked:
        raise ValueError("Say in a few words what it should do.")
    said_as = {t: w for w in reversed(re.findall(r"[^\W_]+", question)) for t in tools.terms(w)}  # “inside”, not “insid”
    index = tools.Index(items)
    got = {i: s for s, i, _ in index.ask(question, NEAR)}
    near: dict[int, float] = {}
    if found.get("rows") and meaning.ready() and (said := meaning.question(question)) is not None:
        all_ = (meaning.unpack(found["rows"]) @ said / 127).tolist()
        near = {i: all_[i] for i in {*got, *sorted(range(len(items)), key=lambda i: -all_[i])[:NEAR]}}
    weight = {w: index.rare(w) if w in index.where else 2.0 for w in asked}
    out = []
    for i in {*got, *near}:
        words = {w for f in ("name", "does", "more", "folder", "call") for w in tools.terms(items[i]["words"].get(f, ""))}
        about = {v for w in words for n in tools._FAMILY.get(w, ()) for v in tools._MEMBERS[n]}
        has = sum(weight[w] * (1 if w in words else .6 if w in about else 0) for w in asked) / (sum(weight.values()) or 1)
        means = near.get(i, 0)
        out.append(items[i] | {"id": i, "has": round(has, 3), "means": round(means, 3), "lacks": [said_as.get(w, w) for w in asked if w not in words and w not in about],
                               "fit": round((means + BOTH * has if near else got.get(i, 0) + .5 * has) + .01 * items[i]["open"], 4)})
    return sorted(out, key=lambda e: (-e["fit"], not e["open"], e["path"], e["line"]))


def _body(repo: str, commit: str, some: list[dict]) -> list[list[str]]:
    """The code of each of these, without the names that somebody made up."""
    ids = {p: b for p, b, _ in git.files(repo, commit)}
    paths = sorted({e["path"] for e in some})
    text = {p: raw.decode("utf-8", "replace").replace("\r\n", "\n").split("\n") for p, raw in zip(paths, git.read(repo, [ids[p] for p in paths]))}
    out = []
    for e in some:
        lines = text[e["path"]][e["line"] - 1:e["end"]] if e["line"] else text[e["path"]]
        out.append(work.tokens("\n".join(lines), posixpath.splitext(e["path"])[1].lower())[0])
    return out


def _versions(repo: str, commit: str, first: dict, others: list[dict]) -> list[tuple[dict, list[str], list[str]]]:
    """Which of these are the same thing written again, with the names each one uses and the other does not."""
    some = [first, *(e for e in others if e["kind"] != "command" and first["kind"] != "command")]
    if len(some) < 2:
        return []
    words = _body(repo, commit, some)
    pool = work.Pool(8)
    for w in words:
        pool.add(work.nameless(w), find=False)
    names = [{w for w in ws if len(w) > 3 and re.fullmatch(r"[A-Za-z_]\w*", w) and w not in work._KEEP} for ws in words]
    title = [set(tools.terms(e["words"]["name"])) for e in some]
    out = []
    for k in range(1, len(some)):
        small, big = sorted((0, k), key=lambda i: len(words[i]))
        # Two next to each other in one file are most often a pair that somebody made on purpose, such as toWhole and toFraction.
        same = min(len(words[0]), len(words[k])) >= work.SMALL and pool.share(small, big) >= (.9 if some[k]["path"] == first["path"] else ALIKE) and len(words[small]) >= .35 * len(words[big])
        if same or some[k]["path"] != first["path"] and some[k]["name"] == first["name"] and (len(title[0]) == 1 or len(names[0] & names[k]) >= .4 * min(len(names[0]), len(names[k]))):
            out.append((some[k], sorted(names[k] - names[0])[:12], sorted(names[0] - names[k])[:12]))
    return out


def _worth(e: dict) -> tuple:
    """The one to keep: open to others, used by more, with words about itself."""
    return e["open"] and not e.get("idle"), e["role"] != "helper", e["n"] + len(e.get("calls", ())), bool(e["does"]), -len(e["path"])


def _where(some: list[dict]) -> dict:
    """Where things like it live, by the ones that came nearest."""
    count: Counter = Counter()
    for k, e in enumerate(some[:12]):
        count[posixpath.dirname(e["path"])] += 1 / (3 + k)
    if not count:
        return {}
    folder = count.most_common(1)[0][0]
    return {"folder": folder, "like": list(dict.fromkeys(e["path"] for e in some[:12] if posixpath.dirname(e["path"]) == folder))[:3]}


def _short(e: dict) -> dict:
    return {k: v for k, v in e.items() if k not in ("words", "fit", "id")}


def ask(repo: str, question: str, version: str = "HEAD", progress: Progress = lambda **_: None, cancelled: Callable[[], bool] = lambda: False) -> dict:
    """The one answer: use, extend, merge or new."""
    found = look(repo, version, progress, cancelled)
    some = rank(found, question)
    out = {"question": question, "repo": found["repo"], "commit": found["commit"], "meant": meaning.ready(), "answer": "new", "keep": None, "others": [], "lacks": [], "near": [_short(e) for e in some[:5]], "where": _where(some)}

    def fits(e: dict) -> int:
        """2: the same job. 1: close to it. 0: something else."""
        if not found.get("rows") or not out["meant"]:
            return 2 if e["has"] >= .9 else e["has"] >= WHOLE
        return 2 if e["means"] >= SAME or e["means"] >= JOB and e["has"] >= WHOLE else e["means"] >= CLOSE
    first = next((e for e in some[:5] if fits(e)), None)
    if not first:
        return out
    again = _versions(repo, found["commit"], first, [e for e in some[:40] if e["id"] != first["id"] and fits(e)])
    if again:
        family = sorted([first, *(e for e, _, _ in again)], key=_worth, reverse=True)
        keep = family[0]
        # What the others can do is told from the one to keep, and that may be another one than the first.
        told = {e["id"]: (more, less) for e, more, less in _versions(repo, found["commit"], keep, family[1:])}
        out |= {"answer": "merge", "keep": _short(keep), "others": [_short(e) | {"more": told.get(e["id"], ([], []))[0], "less": told.get(e["id"], ([], []))[1]} for e in family[1:]], "lacks": keep["lacks"]}
        return out
    out |= {"answer": "use" if fits(first) == 2 and first["open"] else "extend", "keep": _short(first), "lacks": first["lacks"]}
    return out
