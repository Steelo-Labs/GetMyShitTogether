"""Your tools: one list of every script, test, hook and command in a few repositories, and an answer to “do we have this already?”.

A developer, or an agent, writes a tool again because nobody knows that there is one. So this reads what each one says
about itself, what starts it and when it last changed, and it can be asked in plain words. It also points out what is
broken, what nothing starts, and which hooks run at the same moment. It reads what was committed, through git, and
changes nothing.
"""

from __future__ import annotations

import json
import math
import os
import re
import threading
import time
from collections import Counter, defaultdict
from collections.abc import Callable
from fnmatch import fnmatchcase
from functools import lru_cache

from . import git, work
from .scan import Cancelled, Progress

SCRIPTS = work.CODE | {".bat", ".cmd", ".psm1", ".fish", ".pl", ".lua", ""}
STARTS = {".sh", ".bash", ".zsh", ".fish", ".ps1", ".bat", ".cmd", ".pl"}  # nothing else to do with such a file than to start it
HOOKS = {"hooks", ".husky", ".githooks", "githooks", ".git-hooks", "git-hooks"}
GIT_HOOKS = {"pre-commit", "commit-msg", "pre-push", "post-merge", "post-checkout", "prepare-commit-msg", "pre-rebase", "post-commit", "post-rewrite", "applypatch-msg", "pre-receive", "update", "post-receive"}
OPEN = {".github", ".claude", ".husky", ".githooks", ".cursor", ".codex", ".agents", ".gemini", ".circleci", ".vscode", ".gitlab", ".git-hooks"}  # hidden, and still where tools lie
PLAIN = {"index", "main", "utils", "util", "helpers", "helper", "common", "constants", "types", "config", "setup", "cli", "run", "shared", "lib", "mod", "app", "test", "conftest", "__init__", "__main__"}


# ---- what a tool says about itself ----

_NOISE = re.compile(r"^(eslint|prettier|ts-|@ts|tslint|noqa|pylint|ruff|type:|coding[:=]|-\*-|shellcheck|copyright|licen[sc]ed?|spdx|all rights|use strict|jshint|istanbul|c8 |v8 |#region|#requires|vim:|"
                    r"global |globals |biome|deno|@jest|@vitest|author|@author|created|date:|version|dart format|ignore_for_file|ignore:|import |require\(|set -|region\b|<reference)", re.I)
_ITSELF = (re.compile(r"ArgumentParser\([^)]{0,300}?\bdescription\s{0,9}=\s{0,9}[fr]?(['\"]{1,3})(.{1,600}?)\1", re.S), re.compile(r"\.description\(\s{0,99}(['\"`])(.{1,600}?)\1", re.S), re.compile(r"\bdescription\s{0,9}[:=]\s{0,9}(['\"`])(.{12,300}?)\1", re.S))
_FLAG = re.compile(r"(?<![\w-])--([a-z][a-z0-9-]{2,30})")
_DEF = re.compile(r"^\s{0,4}(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:def|function|func|fn|fun)\s+([A-Za-z_][\w-]*)|^\s{0,2}(?:export\s+)?const\s+(\w+)\s*=\s*(?:async\s*)?(?:\([^)]*\)|\w+)\s*=>|^(?:Future<[^>]*>|void|bool|int|String)\s+(\w+)\(", re.M)
_PRINTS = re.compile(r"(?:echo|print|console\.(?:log|error|warn)|Write-(?:Host|Output|Error)|raise SystemExit|throw new Error|sys\.exit|die|fail)\s*\(?\s*f?(['\"`])((?:\\.|(?!\1)[^\\\n]){12,160})\1")


_BEFORE = re.compile(r"\s*(?:$|import\b|from\s+[\w.]+\s+import|(?:const|let|var)\s+.*\brequire\(|export\s+\{|\}\s*from|use strict|['\"]use |set\s+[-+]|@echo|setlocal|package\s|using\s|library\b|part\s|#|\[CmdletBinding|require\b|use\s)")


def _head(text: str, ext: str) -> str:
    """The words at the top that say what this is for: a docstring, or the first comment that is about the whole file and not about the line under it."""
    top = re.sub(r"\A\ufeff?(#!.*\n)?", "", text[:12000])
    if ext == ".py" and (m := re.match(r"(?:[ \t\f]*(?:#[^\n]*)?\n)*[ \t]*[rRuU]?(\"\"\"|\'\'\')([\s\S]*?)\1", top)) and m[2].strip():
        return m[2]
    if ext in (".ps1", ".psm1") and (m := re.search(r"<#([\s\S]*?)#>", top)):
        body = m[1]
        parts = [p.strip() for p in re.findall(r"\.(?:SYNOPSIS|DESCRIPTION)\s*\n([\s\S]*?)(?=\n\s*\.[A-Z]{4,}|\Z)", body)]
        return "\n".join(parts) or body
    mark = r"(?:rem\b|::)" if ext in (".bat", ".cmd") else r"(?:///|//+!?)" if ext in work.C_LIKE else r"#+"
    block = re.compile(r"(?:\s*/\*+!?([\s\S]*?)\*/[ \t]*\n?)|((?:[ \t]*" + mark + r"[^\n]*\n?)+)", re.I)
    at, inside, seen, weak = 0, False, 0, ""
    while at < len(top) and seen < 80:
        m = block.match(top, at)
        if not m:
            end = top.find("\n", at)
            line = top[at:end if end >= 0 else len(top)]
            at = end + 1 if end >= 0 else len(top)
            seen += 1
            if inside:  # an import over several lines
                inside = not re.search(r"['\")\]]\s*;?\s*$", line)
                continue
            if not _BEFORE.match(line):
                break  # the code begins
            inside = bool(re.match(r"\s*(import|from|export|const|let)\b[^'\"]*[{(]\s*[^})]*$", line))
            continue
        body = m[1] if m[1] is not None else re.sub(r"(?mi)^[ \t]*" + mark + " ?", "", m[2])
        lines = [re.sub(r"^\s*\* ?", "", line).strip() for line in body.split("\n")]
        while lines and (not lines[0] or _NOISE.match(lines[0]) or not re.search(r"[A-Za-z]{3}", lines[0]) or re.fullmatch(r"[\w./-]+\.\w{1,5}", lines[0])):
            lines.pop(0)
        said = re.sub(r"[─━═]{2,}", " ", "\n".join(line for line in lines if not _NOISE.match(line))).strip()
        if at and re.match(r"(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:function|const|let|var|class|type|interface|enum|def|void|Future|final|[A-Z_]{3,}\s*=)\b", top[m.end():m.end() + 80]):
            weak = weak or said  # it is about what comes right under it
            break
        if len(said.split()) >= 4:
            return said
        weak = weak or said
        at = m.end()
    return "" if len(weak.split()) < 4 else "\0" + weak


def says(path: str, text: str, ext: str) -> tuple[str, str]:
    """(one line, all it says about itself)"""
    head = _head(text, ext)
    if head.startswith("\0"):  # only of use for a search
        return "", head[1:1500]
    if len(head.split()) < 4:
        for r in _ITSELF:
            if m := r.search(text[:40000]):
                head = m[2].strip() + ("\n" + head if head else "")
                break
    if ext == "" and not head and "\0" in text[:2000]:
        return "", ""
    whole = re.sub(r"[ \t]+", " ", head).strip()
    name = re.escape(os.path.basename(path))
    one = re.sub(rf"^(?:{name}|{re.escape(os.path.basename(path).split('.')[0])})\s*[:—–-]+\s*", "", re.split(r"\n\s*\n", whole)[0].replace("\n", " "), flags=re.I)
    one = re.sub(r"^(?:usage|description|purpose|summary|synopsis)\s*:\s*", "", one, flags=re.I)
    m = re.match(r"(.{15,}?[.!?])(?=\s+[A-Z“\"(`]|$)", one)
    one = (m[1] if m else one).strip(" =-*#")
    return (one[:197] + "…" if len(one) > 198 else one), whole[:4000]


def _blocks(text: str, start: str) -> list[tuple[tuple[str, ...], str, str]]:
    """Of a Makefile or a justfile: (what the pattern found in the first line, the lines under it that stand further in, the comment above it)."""
    out: list[tuple[tuple[str, ...], list[str], str]] = []
    before: list[str] = []
    r, inside = re.compile(start), False
    for line in text.split("\n"):
        if line[:1] in (" ", "\t"):
            if inside:
                out[-1][1].append(line.strip())
        elif line.startswith("#"):
            before.append(line.lstrip("#").strip())
        elif line:
            m = r.match(line)
            inside = bool(m)
            if m:
                out.append((m.groups(), [], "\n".join(before).strip()))
        if not line.startswith("#"):
            before = []
    return [(a, "\n".join(b).strip(), c) for a, b, c in out]


# ---- commands: names that a project gives to what it can do ----

def commands(path: str, text: str) -> list[tuple[str, str, str]]:
    """(name, what it runs, what is said about it) of each command that this file defines."""
    name, out = path.rsplit("/", 1)[-1].lower(), []
    if name in ("package.json", "composer.json"):
        try:
            d = json.loads(text)
            out = [(k, v if isinstance(v, str) else " && ".join(map(str, v)), "") for k, v in (d.get("scripts") or {}).items() if isinstance(v, (str, list)) and not k.startswith(("//", "_"))]
        except (ValueError, AttributeError, RecursionError):
            pass
    elif name in ("makefile", "gnumakefile") or name.endswith(".mk"):
        for (name_, rest), body, before in _blocks(text, r"([A-Za-z][\w./-]*)[ \t]*:(?![=:])(.*)"):
            out.append((name_, body, (re.search(r"##[ \t]*(.*)", rest) or [None, ""])[1] or before))
    elif name in ("justfile", ".justfile"):
        for (name_, _), body, before in _blocks(text, r"@?([A-Za-z_][\w-]*)((?:[ \t][^:]*)?):(?!=)"):
            out.append((name_, body, before))
    elif re.fullmatch(r"taskfile\.ya?ml|melos\.ya?ml|lefthook\.ya?ml|\.pre-commit-config\.ya?ml", name) or name == "pubspec.yaml" and re.search(r"^scripts:", text, re.M) or name == "pyproject.toml":
        if name == "pyproject.toml":
            for part in re.findall(r"^\[(?:project\.scripts|tool\.poetry\.scripts|tool\.poe\.tasks|tool\.pdm\.scripts|tool\.taskipy\.tasks)\]\n([\s\S]*?)(?=^\[|\Z)", text, re.M):
                out += [(m[1].strip("\"'"), m[2].strip().strip("\"'"), "") for m in re.finditer(r"^([\w\"'.:-]+)\s*=\s*(.+)$", part, re.M)]
        elif name.startswith(".pre-commit"):
            pass  # its hooks are read as hooks
        elif not name.startswith("lefthook"):
            top = re.search(r"^(?:tasks|scripts):\s*\n([\s\S]*?)(?=^\S|\Z)", text, re.M)
            step = re.match(r"[ \t]+", top[1]) if top else None
            if step:
                for m in re.finditer(rf"^{step[0]}([\w:.-]+):[ \t]*([^\n]*)((?:\n(?:{step[0]}[ \t]+[^\n]*|[ \t]*(?=\n)))*)", top[1], re.M):
                    said = re.search(r"\b(?:desc|description|summary):\s*[\"']?([^\n\"']+)", m[3])
                    out.append((m[1], (m[2] + "\n" + m[3]).strip(), said[1] if said else ""))
    elif re.search(r"(^|/)\.github/workflows/[^/]+\.ya?ml$", path):
        said = re.search(r"^name:\s*[\"']?([^\n\"']+)", text, re.M)
        head = re.match(r"(?:#[^\n]*\n)+", text)
        out.append((path.rsplit("/", 1)[-1], text, ((said[1].strip() + ". ") if said else "") + (re.sub(r"(?m)^#+ ?", "", head[0]).strip() if head else "")))
    return out[:400]


_KEYS = re.compile(r"""(?ix) (?: \b[\w-]*(?:token|secret|passw(?:or)?d|pwd|api[-_]?key|access[-_]?key|private[-_]?key|credentials?|authorization)["']? (?: \s*[:=]\s* (?:(?:bearer|basic|token)\s+)? | (?<=[a-z]) \s+ (?=\S*\d) )
                             | \b(?:bearer|basic)\s+ | (?<![\w-])(?:-u|--user|--password|--token|--key|--secret)(?:\s+|=) | ://[^\s/:@"']{0,99}: )
                            (["']?) (?![$%{<…]) ([^\s"'@]{4,}) """)


def hush(text: str) -> str:
    """Without what could be a key or a password. Somebody may have written one in a command, and this list is kept and shown."""
    def long(m: re.Match) -> str:
        return "…" if any(len(x) >= 16 and sum(c.isdigit() for c in x) >= 3 and re.search(r"[A-Za-z]", x) for x in re.split(r"[-_/+=]", m[0])) else m[0]
    return re.sub(r"[\w+/=-]{16,}", long, _KEYS.sub(lambda m: m[0][:m.start(2) - m.start()] + "…", text))


# ---- hooks: what runs by itself at a certain moment ----

def hooks(path: str, text: str) -> list[dict]:
    """[{event, only (for which tools or files), runs, at (its place in the order)}]. Of a settings file nothing else is read or kept."""
    name, out = path.rsplit("/", 1)[-1].lower(), []
    folder = path.rsplit("/", 2)[-2] if "/" in path else ""

    def add(event: str, only: str, runs: str) -> None:
        if len(out) < 400:
            out.append({"event": event, "only": only, "runs": runs, "at": sum(h["event"] == event for h in out) + 1, "file": path})
    if name.endswith(".json") and (name.startswith(("settings", "hooks")) and ("hooks" in text) or name == "package.json"):
        try:
            d = json.loads(text)
        except (ValueError, RecursionError):
            return []
        if not isinstance(d, dict):
            return []
        if name == "package.json":
            for key in ("simple-git-hooks", "husky"):
                part = d.get(key)
                part = part.get("hooks", part) if isinstance(part, dict) else {}
                for event, runs in part.items():
                    if event in GIT_HOOKS and isinstance(runs, str):
                        add(event, "", runs)
            return out
        for event, groups in (d.get("hooks") or {}).items() if isinstance(d.get("hooks"), dict) else ():
            for g in groups if isinstance(groups, list) else ():
                if not isinstance(g, dict):
                    continue
                for h in g.get("hooks") if isinstance(g.get("hooks"), list) else [g]:
                    if isinstance(h, dict) and isinstance(h.get("command"), str):
                        args = " ".join(a for a in h.get("args", []) if isinstance(a, str)) if isinstance(h.get("args"), list) else ""
                        add(event, str(g.get("matcher") or ""), (h["command"] + " " + args).strip())
    elif re.fullmatch(r"\.pre-commit-config\.ya?ml", name):
        for m in re.finditer(r"^[ \t]*-[ \t]+id:[ \t]*([\w.-]+)((?:\n(?![ \t]*-[ \t]+(?:id|repo):)[^\n]*)*)", text, re.M):
            entry = re.search(r"^[ \t]*entry:[ \t]*(.+)$", m[2], re.M)
            only = re.search(r"^[ \t]*files:[ \t]*(.+)$", m[2], re.M)
            stage = re.search(r"^[ \t]*stages:[ \t]*\[?\s{0,9}-?\s{0,9}([\w-]+)", m[2], re.M)
            add({"commit": "pre-commit", "push": "pre-push"}.get(stage[1], stage[1]) if stage else "pre-commit", only[1].strip() if only else "", (entry[1].strip() if entry else m[1]))
    elif re.fullmatch(r"\.?lefthook(-local)?\.ya?ml", name):
        for m in re.finditer(r"^([a-z-]+):[^\n]*((?:\n(?:[ \t][^\n]*|(?=\n)))*)", text, re.M):
            if m[1] in GIT_HOOKS:
                for r in re.finditer(r"^[ \t]+run:[ \t]*(\S.*)$", m[2], re.M):
                    add(m[1], "", r[1].strip().strip("\"'"))
    elif name in GIT_HOOKS and (folder in HOOKS or folder == "_"):
        for line in text.split("\n"):
            line = line.strip()
            if line and not line.startswith("#") and not re.match(r"(?:set|if|fi|then|else|elif|export|exit|echo|for|do|done|cd|\.|case|esac|while|local|return|function|[{}\[(])(?:\W|$)|[A-Za-z_]\w*=(?:\S*|\"[^\"]*\"|\$\(.*)$", line):
                add(name, "", line)
    return out


def _starts(pattern: str, line: str) -> list[str]:
    """What the pattern finds, word by word: a line without a space in it can be a whole program, and looking through that takes for ever."""
    return [m for word in dict.fromkeys(re.split(r"[\s\"'`;&|()<>,=]+", line)) if 3 < len(word) < 300 for m in re.findall(pattern, word)]


def _runs(line: str, by_name: dict[str, list[str]], here: str) -> list[str]:
    """Which of the known files does this command line start?"""
    out = []
    for m in _starts(r"[\w@.~$%{}/\\:-]*[\w-]\.(?:[cm]?[jt]sx?|py|sh|bash|zsh|ps1|psm1|dart|rb|go|bat|cmd|pl|lua)\b", line):
        m = m.replace("\\", "/")
        some = by_name.get(m.rsplit("/", 1)[-1], [])
        if len(some) > 1:
            near = os.path.normpath(os.path.join(os.path.dirname(here), re.sub(r"^\./", "", m))).replace(os.sep, "/")
            tail = [p for p in some if p == near] or [p for p in some if p == m.removeprefix("./")]
            if not tail:
                parts = [q for q in m.split("/") if q and not re.search(r"[$%{}~:]", q)]
                n = max((sum(1 for _ in _same_end(p, parts)) for p in some), default=0)
                tail = [p for p in some if sum(1 for _ in _same_end(p, parts)) == n] if n > 1 else []
            some = tail
        out += some[:3]
    return list(dict.fromkeys(out))


def _same_end(path: str, parts: list[str]):
    for a, b in zip(reversed(path.split("/")), reversed(parts)):
        if a != b:
            return
        yield a


def _missing(line: str, there: set[str], names: set[str], here: str) -> list[str]:
    """Files of this repository that a command line starts and that are not there. Only a plain path is judged: anything put together may exist somewhere else."""
    out = []
    if re.search(r"\bcd\s|--prefix|--dir|--cwd|\s-C\s", line):  # it runs somewhere else
        return out
    for m in _starts(r"^(?:\./)?((?:[\w.-]+/)+[\w.-]+\.(?:[cm]?[jt]s|py|sh|ps1|dart|rb))$", line):
        if m.startswith(("node_modules/", "dist/", "build/", "lib/", "out/", ".next/", "../", "http")) or "*" in m or "/dist/" in m or "/lib/" in m or "/build/" in m:
            continue
        here_ = os.path.normpath(os.path.join(os.path.dirname(here), m)).replace(os.sep, "/")
        if "generated" not in m and m not in there and here_ not in there and m.rsplit("/", 1)[-1] not in names:
            out.append(m)
    return list(dict.fromkeys(out))


# ---- words, and asking ----

_STOP = set("a an the and or of to in on is are be it its this that these those with for from by as at if not no do does did we our us you your i my me have has had there something anything thing things some any already "
            "exist exists tool tools script scripts can could would should will which what when where who how one thats whats theres into than then them they their was were so just need needs want wants make makes "
            "way help helps please about all every each other out up over via per using use uses used run runs file files also only got get gets go like kind sort isnt dont existing code repo repository somewhere".split())
# Words that people use for the same job. The first one stands for all.
_SAME = [s.split() for s in (
    "check verify validate assert ensure confirm lint audit inspect guard gate enforce test prove sanity",
    "delete remove clean cleanup purge prune sweep wipe clear drop erase trash tidy gc reap",
    "create generate make scaffold build produce emit new init bootstrap",
    "list show print report display dump enumerate inventory summary summarise summarize overview census",
    "copy sync mirror synchronise synchronize replicate propagate clone",
    "deploy publish release ship rollout launch upload push",
    "find search locate discover detect lookup scan spot grep query",
    "start launch boot serve spin spawn up",
    "stop kill halt shutdown terminate end",
    "count measure tally statistics stats metrics metric number total",
    "compare diff difference drift mismatch parity discrepancy differ consistency match agree",
    "fix repair heal correct patch migrate backfill convert upgrade",
    "seed populate fill fixture fixtures sample fake mock dummy demo",
    "secret credential credentials token key keys password apikey",
    "block prevent stop forbid deny refuse reject guard",
    "watch monitor observe track poll",
    "photo image picture screenshot thumbnail img images",
    "doc docs documentation readme guide markdown md",
    "user account member person people profile",
    "pay payment charge billing invoice stripe checkout money",
    "pr pull mergerequest merge",
    "translation translate locale l10n i18n language localisation localization arb strings",
    "speed performance perf slow fast latency benchmark timing duration",
    "size weight bytes big large bundle",
    "env environment environments config configuration settings setting",
    "db database firestore sql table collection",
    "permission permissions access role roles rights iam rules acl",
    "email mail newsletter smtp inbox",
    "job task cron schedule scheduled scheduler queue",
    "phone device simulator emulator android ios",
    "flaky flake intermittent unstable retry rerun",
    "unused dead orphan orphaned stale obsolete leftover abandoned",
    "duplicate duplicates twice repeated copy clone redundant",
    "lock mutex lease claim exclusive",
    "commit commits committed git",
    "branch branches worktree worktrees checkout",
    "crash error exception failure fail failing broken",
    "log logs logging trace journal",
    "video film clip mux stream footage",
    "font typeface typography icon icons asset assets",
    "backup archive snapshot save export",
    "restore rollback revert undo recover",
    "import load ingest read parse",
    "notify notification alert message slack telegram ping",
    "version versions bump semver changelog",
    "dependency dependencies package packages library libraries module modules npm pnpm pip",
)]


@lru_cache(1 << 16)
def stem(w: str) -> str:
    """The part of a word that stays the same: checks, checked, checking, checker → check."""
    w = w.lower()
    if len(w) <= 3 or not w.isascii():
        return w
    for a, b in (("ies", "y"), ("sses", "ss"), ("ches", "ch"), ("shes", "sh"), ("xes", "x")):
        if w.endswith(a) and len(w) > len(a) + 2:
            return stem(w[:-len(a)] + b)
    if w.endswith("s") and not w.endswith(("ss", "us", "is")):
        w = w[:-1]
    for a in ("ations", "ation", "ization", "isation", "ments", "ment", "ingly", "edly", "ing", "ers", "er", "ors", "ed", "or", "ly", "ness", "able", "ity", "ive"):
        if w.endswith(a) and len(w) - len(a) >= 4:
            w = w[:-len(a)]
            break
    if len(w) > 4 and w[-1] == w[-2] and w[-1] not in "aeiousl":
        w = w[:-1]
    return w[:-1] if len(w) > 4 and w.endswith("e") else w


_FAMILY: dict[str, set[int]] = defaultdict(set)
for _n, _some in enumerate(_SAME):
    for _w in _some:
        _FAMILY[stem(_w)].add(_n)
_MEMBERS = [{stem(w) for w in some} for some in _SAME]


def terms(text: str) -> list[str]:
    return [stem(w) for w in (x.lower() for x in work._SPLIT.findall(text)) if len(w) > 1 and w not in _STOP and not w.isdigit()]


FIELDS = {"name": (3.0, .3), "call": (2.0, .3), "does": (2.6, .4), "more": (1.2, .6), "folder": (.8, .2), "parts": (.7, .7), "prints": (.5, .7), "told": (1.4, .6), "made": (1.2, .4)}  # (how much a word there counts, how much a long text takes away)


class Index:
    """All tools by their words. BM25F, as search machines do it: a rare word says more, and a word in the name more than one in the small print."""

    def __init__(self, entries: list[dict]):
        self.n = len(entries)
        self.where: dict[str, dict[int, float]] = defaultdict(dict)
        long: dict[str, list[int]] = {f: [] for f in FIELDS}
        counted = []
        for e in entries:
            row = {f: Counter(terms(e["words"].get(f, ""))) for f in FIELDS}
            counted.append(row)
            for f in FIELDS:
                long[f].append(sum(row[f].values()))
        usual = {f: (sum(v) / max(1, sum(x > 0 for x in v))) or 1 for f, v in long.items()}
        for i, row in enumerate(counted):
            for f, (much, less) in FIELDS.items():
                for w, k in row[f].items():
                    self.where[w][i] = self.where[w].get(i, 0) + much * k / (1 - less + less * long[f][i] / usual[f])
        self.by_start: dict[str, list[str]] = defaultdict(list)
        for w in self.where:
            self.by_start[w[:1]].append(w)

    def rare(self, w: str) -> float:
        k = len(self.where.get(w, ()))
        return math.log(1 + (self.n - k + .5) / (k + .5))

    def near(self, w: str) -> list[str]:
        """A word that is not there may be typed wrong, or be part of a longer one."""
        if len(w) < 4:
            return []
        return [v for v in self.by_start[w[:1]] if abs(len(v) - len(w)) <= 1 and _one_off(v, w)] if len(w) > 4 else []

    def ask(self, question: str, most: int = 20, only: Callable[[int], bool] = lambda i: True) -> list[tuple[float, int, list[str]]]:
        """(how well it fits, 0 to 1; which entry; the words that say so)"""
        want: dict[str, dict[str, float]] = {}
        for w in dict.fromkeys(terms(question)):
            means = {w: 1.0}
            for n in _FAMILY.get(w, ()):
                for v in _MEMBERS[n]:
                    means.setdefault(v, .45)
            if w not in self.where:
                for v in self.near(w):
                    means.setdefault(v, .8)
                    for n in _FAMILY.get(v, ()):
                        for u in _MEMBERS[n]:
                            means.setdefault(u, .35)
            want[w] = means
        if not want:
            return []
        sums: dict[int, float] = defaultdict(float)
        why: dict[int, list[str]] = defaultdict(list)
        full = 0.0
        for w, means in want.items():
            best: dict[int, tuple[float, str]] = {}
            weight = self.rare(w) if w in self.where else max((self.rare(v) for v in means if v in self.where), default=2.0)
            full += weight
            for v, close in means.items():
                rare = min(self.rare(v), weight * 1.2)
                for i, k in self.where.get(v, {}).items():
                    s = close * rare * k * 2.2 / (k + 1.2)
                    if s > best.get(i, (0, ""))[0]:
                        best[i] = (s, v)
            for i, (s, v) in best.items():
                sums[i] += s
                why[i].append(v)
        # What answers more of the question goes before what says one word of it very often.
        out = [(s * (.55 + .45 * len(why[i]) / len(want)), i, why[i]) for i, s in sums.items() if only(i)]
        out.sort(key=lambda x: (-x[0], x[1]))
        return [(round(min(1.0, s / (full * 2.2 or 1)), 3), i, words) for s, i, words in out[:most]]


def _one_off(a: str, b: str) -> bool:
    if a == b:
        return True
    if len(a) == len(b):
        d = [i for i in range(len(a)) if a[i] != b[i]]
        return len(d) == 1 or len(d) == 2 and d[1] == d[0] + 1 and a[d[0]] == b[d[1]] and a[d[1]] == b[d[0]]
    if len(a) > len(b):
        a, b = b, a
    return any(b[:i] + b[i + 1:] == a for i in range(len(b)))


# ---- the list ----

def _aside(path: str) -> bool:
    parts = path.lower().split("/")
    return bool(work.ASIDE & set(parts[:-1])) or bool(work.MADE.search(parts[-1])) or any(p.startswith(("generated", "vendor")) or p[0] == "." and p not in OPEN for p in parts[:-1] if p)


def _part_of_page(path: str, ext: str, text: str) -> bool:
    """React and Vue call something else a hook: a function named useThis, a part of the page."""
    return ext in (".tsx", ".jsx", ".vue") or bool(re.match(r"use(?=[A-Z_-])", path.rsplit("/", 1)[-1])) or ext in work.C_LIKE and bool(re.search(r"""(?:from|require\()\s*['"](?:react|react-native|preact|vue|solid-js|svelte)(?:/[\w-]+)?['"]""", text))


def _kind(path: str, ext: str, text: str) -> str:
    """tool, test, hook, or nothing: a part of the product."""
    parts = path.lower().split("/")
    if work.role(path) == "test":
        return "test"
    if HOOKS & set(parts[:-1]) and (ext or parts[-1] in GIT_HOOKS):
        return "" if _part_of_page(path, ext, text) else "hook"
    if ext in STARTS or text.startswith("#!") or work.role(path) == "tool" and ext:
        return "tool"
    return "tool" if len(parts) == 1 and ext in (".py", ".mjs", ".cjs", ".rb") and not re.search(r"config|\.d\.", parts[-1]) else ""


def look(repos: list[dict], progress: Progress = lambda **_: None, cancelled: Callable[[], bool] = lambda: False) -> dict:
    """repos: [{"path": …, "version": "HEAD"}]. Every script, test, hook and command in them, with what is known of each."""
    if not repos:
        raise ValueError("Choose at least one repository first.")
    began, names = time.time(), work._short([r["path"] for r in repos])
    out: list[dict] = []
    notes: list[dict] = []
    events: list[dict] = []
    texts: list[list[tuple[str, str, str]]] = []  # of each repository: (path, ending, text) of what can name a tool
    for at, repo in enumerate(repos):
        progress(stage=f"Asking git what is in {names[at]}")
        every, past = git.files(repo["path"], repo["version"]), git.story(repo["path"], repo["version"])
        want = [(p, b, os.path.splitext(p)[1].lower()) for p, b, size in every if size <= work.MOST and os.path.splitext(p)[1].lower() in work.TEXT | SCRIPTS]
        there, base = {p for p, _, _ in every}, {p.rsplit("/", 1)[-1] for p, _, _ in every}
        kept, defined, mine, seen = [], [], [], {}
        for i, ((path, blob, ext), raw) in enumerate(zip(want, git.read(repo["path"], [w[1] for w in want]))):
            if i % 200 == 0:
                if cancelled():
                    raise Cancelled
                progress(stage=f"Reading {names[at]}", done=i, total=len(want), at=path)
            text = raw.decode("utf-8", "replace").replace("\r\n", "\n")
            if ext != ".json":  # nobody wrote a line that long
                text = re.sub(r"[^\n]{3000,}", lambda m: m[0][:3000], text)
            if not work.aside(path) or not _aside(path):
                kept.append((path, ext, text))
            if _aside(path):
                continue
            defined += [(path, *c) for c in commands(path, text)]
            events += [h | {"repo": at} for h in hooks(path, text)]
            what = _kind(path, ext, text) if ext in SCRIPTS else ""
            if not what or work.SAYS_MADE.search(text[:600]) and what != "hook" or len(text) < 20:
                continue
            if blob in seen and len(text) > 200:  # the same file twice in one repository is one tool
                seen[blob]["also"].append(path)
                continue
            one, whole = (hush(x) for x in says(path, text, ext))
            stem_ = os.path.basename(path).split(".")[0]
            titles = [m[2] for m in work._TITLES.finditer(text)] + [(m[1] or m[2]).removeprefix("test_") for m in work._PY_TITLES.finditer(text)] if what == "test" else []
            if not one and titles:
                one = titles[0] if len(titles) == 1 else f"{titles[0]}, and {len(titles) - 1} more"
            last, times, made, latest = past.get(path, (0, 0, "", ""))
            e = {"repo": at, "path": path, "kind": what, "does": one, "last": last, "times": times, "lines": text.count("\n") + 1, "calls": [], "used": {}, "also": [], "hooks": [],
                 "words": {"name": stem_ if stem_.lower() not in PLAIN else f"{stem_} {os.path.basename(os.path.dirname(path))}", "does": one, "more": whole[len(one):] if whole.startswith(one) else whole,
                           "folder": " ".join(path.split("/")[-3:-1]), "parts": " ".join(sorted({x for m in _DEF.findall(text) for x in m if x})[:80]) + " " + " ".join(sorted(set(_FLAG.findall(text)))[:40]),
                           "prints": hush((" ".join(titles) if titles else " ".join(m[2] for m in _PRINTS.finditer(text)))[:2500]), "call": "", "told": "", "made": _plain(". ".join(re.sub(r"^\w+(?:\([^)]*\))?!?:\s+", "", x) for x in dict.fromkeys((made, latest))))}}
            e["_code"] = frozenset(hash(line) for line in map(str.strip, text.split("\n")) if len(line) > 8) if what in ("tool", "hook") else frozenset()
            seen[blob] = e
            mine.append(e)
        by_name: dict[str, list[str]] = defaultdict(list)
        for e in mine:
            for p in (e["path"], *e["also"]):
                by_name[p.rsplit("/", 1)[-1]].append(p)
        of = {p: e for e in mine for p in (e["path"], *e["also"])}
        twice: dict[tuple[str, str], str] = {}
        for i, (path, name, runs, said) in enumerate(defined):
            if i % 50 == 0 and cancelled():
                raise Cancelled
            ci = work._user(path, "") == "ci"
            starts = _runs(runs, by_name, path)
            for p in starts:
                call = name if ci else f"{_call(path)} {name}"
                if call not in of[p]["calls"] and len(of[p]["calls"]) < 12:
                    of[p]["calls"].append(call)
            for gone in _missing(runs, there, base, path):
                notes.append({"what": "gone", "repo": at, "path": path, "name": name, "says": gone})
            runs, said = hush(runs[:3000]), hush(said[:3000])
            if ci or len(starts) != 1:
                mine.append({"repo": at, "path": path, "kind": "command", "name": name, "does": (said.split("\n")[0] or ("" if ci else re.sub(r"\s+", " ", runs)))[:198], "last": past.get(path, (0, 0))[0], "times": 0, "lines": 0,
                             "calls": [f"{_call(path)} {name}"] if not ci else [], "used": {}, "also": [], "hooks": [], "words": {"name": name, "does": said, "more": "" if ci else runs[:600], "prints": " ".join(re.findall(r"- name:\s*(.+)", runs))[:1500] if ci else ""}})
            key = (os.path.dirname(path), name)
            if key in twice and twice[key] != path and not ci:
                notes.append({"what": "two", "repo": at, "path": path, "name": name, "says": twice[key]})
            twice.setdefault(key, path)
        for h in events:
            if h["repo"] == at:
                h["starts"] = _runs(h["runs"], by_name, h["file"])
                for gone in _missing(h["runs"], there, base, h["file"]):
                    notes.append({"what": "gone", "repo": at, "path": h["file"], "name": h["event"], "says": gone})
                for p in h["starts"]:
                    of[p]["hooks"].append(h["event"] + (f" ({h['only']})" if h["only"] else ""))
        for e in mine:
            e["words"]["call"] = " ".join(e["calls"][:6]) + " " + " ".join(e["hooks"][:6])
        out += mine
        texts.append(kept)
        # Who names it, in its own repository.
        wanted = work._wanted([p for p in of])
        for i, (path, ext, text) in enumerate(kept):
            if i % 200 == 0:
                if cancelled():
                    raise Cancelled
                progress(stage=f"Looking who uses them in {names[at]}", done=i, total=len(kept), at=path)
            who = "test" if work.role(path) == "test" else work._user(path, ext)
            for p in work._mentions(path, text, ext, wanted):
                if path not in (of[p]["path"], *of[p]["also"]):
                    of[p]["used"][who] = of[p]["used"].get(who, 0) + 1
                    if who == "docs" and len(of[p]["words"]["told"]) < 900 and (said := _line_about(p, text)):
                        of[p]["words"]["told"] += hush(said) + "\n"
    # And in the others: there a name has to be one that no two files have.
    if len(repos) > 1:
        progress(stage="Looking who uses them from another repository")
        whole: dict[str, list[dict]] = defaultdict(list)
        for e in out:
            if e["kind"] in ("tool", "hook"):
                whole[e["path"].rsplit("/", 1)[-1]].append(e)
        whole = {k: v for k, v in whole.items() if len(v) == 1 and "." in k and k.split(".")[0].lower() not in PLAIN}
        for at, kept in enumerate(texts):
            for _, _, text in kept:
                for m in {m.rstrip(".").rsplit("/", 1)[-1] for m in work._MENTION.findall(text) if "." in m}:
                    for e in whole.get(m, ()):
                        if e["repo"] != at:
                            e["used"]["away"] = e["used"].get("away", 0) + 1
    for h in events:  # what is long and has no spaces in it can be a key, so that is not kept
        runs = re.sub(r"\s+", " ", re.sub(r"[\w+/=-]{24,}|(?<==)\S+", "…", hush(h.pop("runs")[:3000])))
        h["program"] = runs[:97] + "…" if len(runs) > 98 else runs
    for e in out:
        if not e["does"] and e["kind"] != "test":  # it says nothing itself. So: what others say, and else what was said when it was made
            e["does"], e["by"] = next(((w, by) for by in ("told", "made") if len((w := e["words"].get(by, "").split("\n")[0][:198]).split()) >= 4), ("", ""))
        e["name"] = e.get("name") or e["path"].rsplit("/", 1)[-1]
        if e["kind"] in ("tool", "hook") and not e["used"] and not e["calls"] and not e["hooks"]:
            e["alone"] = True
    known = {e["path"] for e in out if e["kind"] != "command"}  # one that another repository has was perhaps fetched from there
    notes = [n for n in notes if n["what"] != "gone" or n["says"] not in known]
    out.sort(key=lambda e: (e["repo"], e["path"], e["name"]))
    progress(stage="Comparing what they say they do")
    worth = _worth(out, _once(notes))
    result = {"at": time.time(), "took": round(time.time() - began, 1), "repos": [r | {"name": names[i]} for i, r in enumerate(repos)], "items": out, "worth": worth, "events": events, "counts": dict(Counter(e["kind"] for e in out))}
    work.save("tools", result)
    work.save("tools-at", result["at"])
    return {k: result[k] for k in ("took", "counts")} | {"worth": {k: len(v) for k, v in worth.items()}, "events": len(events)}


def _worth(items: list[dict], notes: list[dict]) -> dict:
    """What a person may want to look into. Numbers are places in the list."""
    some = [i for i, e in enumerate(items) if e["kind"] in ("tool", "hook")]
    code = {i: items[i].pop("_code", frozenset()) for i in range(len(items))}

    def much(i: int) -> tuple:  # the one to keep: used by more, and newer
        e = items[i]
        u = e["used"]
        return len(e["calls"]) + 2 * len(e["hooks"]) + u.get("code", 0) + u.get("ci", 0) + u.get("run", 0) + u.get("away", 0), e["last"]
    drift, by = [], defaultdict(list)
    for i in some:
        name = items[i]["path"].rsplit("/", 1)[-1]
        if name.split(".")[0].lower() not in PLAIN:
            by[name].append(i)
    for name, those in sorted(by.items()):
        those = [i for i in those if any(i != j and code[i] != code[j] and len(code[i] & code[j]) >= .3 * min(len(code[i]), len(code[j])) >= 1.5 for j in those)]
        if len(those) > 1:
            drift.append({"name": name, "items": sorted(those, key=much, reverse=True)[:12]})
    same_name = {frozenset((a, b)) for d in drift for a in d["items"] for b in d["items"] if a != b}
    twins = [t for t in _twins(items, some) if not any(frozenset((a, b)) in same_name for a in t["items"] for b in t["items"])]
    for t in twins:
        t["items"].sort(key=much, reverse=True)
    return {"gone": [{k: n[k] for k in ("repo", "path", "name")} | {"text": f"Starts {n['says']}, which is not in the repository."} for n in notes if n["what"] == "gone"],
            "two": [{k: n[k] for k in ("repo", "path", "name")} | {"text": f"{n['says'].rsplit('/', 1)[-1]} beside it has a command with this name too."} for n in notes if n["what"] == "two"],
            "drift": sorted(drift, key=lambda d: -len(d["items"])), "twins": twins, "alone": [i for i in some if items[i].get("alone")]}


def _twins(items: list[dict], some: list[int], least: float = .5) -> list[dict]:
    """Pairs that say nearly the same about themselves. Rare words count, and it takes several of them."""
    rows = []
    for i in some:
        w = items[i]["words"]
        row: Counter = Counter()
        for f, k in (("name", 2.0), ("does", 2.0), ("more", 1.0), ("prints", .4), ("parts", .4)):
            for t in set(terms(w.get(f, "")[:1500])):
                row[t] = max(row[t], k)
        rows.append(row)
    seen = Counter(t for r in rows for t in r)
    n = len(rows) or 1
    long = [math.sqrt(sum((k * math.log(n / seen[t])) ** 2 for t, k in r.items())) or 1 for r in rows]
    of = defaultdict(list)
    for i, r in enumerate(rows):
        for t, k in r.items():
            if 1 < seen[t] <= max(6, n // 25):
                of[t].append((i, k * math.log(n / seen[t])))
    sums: dict[tuple[int, int], float] = defaultdict(float)
    shared: Counter = Counter()
    for v in of.values():
        for x, (i, a) in enumerate(v):
            for j, b in v[x + 1:]:
                sums[i, j] += a * b
                shared[i, j] += 1
    out: list[dict] = []
    group: dict[int, dict] = {}  # a third one that says the same goes with the first two
    for (i, j), v in sorted(sums.items(), key=lambda x: (-x[1] / long[x[0][0]] / long[x[0][1]], x[0])):
        close = v / long[i] / long[j]
        if close < least:
            break
        a, b = items[some[i]], items[some[j]]
        if shared[i, j] < 5 or not a["does"] or not b["does"] or a.get("by") or b.get("by"):  # only what they say themselves
            continue
        x, y = group.get(i), group.get(j)
        if x is None and y is None:
            group[i] = group[j] = made = {"items": [some[i], some[j]], "close": round(close, 3)}
            out.append(made)
        elif x is None or y is None:
            into, new = (y, i) if x is None else (x, j)
            if len(into["items"]) < 12:
                into["items"].append(some[new])
                group[new] = into
    return out[:200]


def _plain(text: str) -> str:
    """Without the marks of a table, a list or a link."""
    text = re.sub(r"</?[A-Za-z][^<>]*>|<!--.*?(?:-->|$)", " ", re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text))
    return re.sub(r"\s+", " ", re.sub(r"\(#\d+\)|[|*`#>]+|^\s*[-+]\s|^\s*\d+\.\s", " ", text)).strip()


def _line_about(path: str, text: str) -> str:
    """The first line of a document that names this file and says something about it. A line that has only its name without the ending may be about anything."""
    name = path.rsplit("/", 1)[-1]
    for word in dict.fromkeys((name, name.rsplit(".", 1)[0])):
        if word == name or re.search(r"[-_]|[a-z][A-Z]", word):
            for m in re.finditer(rf"^.*(?<![\w-]){re.escape(word)}(?![\w-]).*$", text, re.M):
                if len((said := _plain(m[0][:2000])).split()) >= 5:
                    return said[:300]
    return ""


def _once(notes: list[dict]) -> list[dict]:
    return list({(n["what"], n["repo"], n["path"], n["name"], n["says"]): n for n in notes}.values())


def _call(path: str) -> str:
    name = path.rsplit("/", 1)[-1].lower()
    return {"package.json": "npm run", "composer.json": "composer", "justfile": "just", ".justfile": "just", "pyproject.toml": "", "taskfile.yml": "task", "taskfile.yaml": "task", "melos.yaml": "melos"}.get(name, "make" if "make" in name or name.endswith(".mk") else "")


_ONE = threading.RLock()
_KEPT: dict = {}  # the list and its index, as reading them for every letter that is typed takes too long


def _found() -> dict:
    at = work.load("tools-at")  # small, so asked every time: the list may be made again from the command line while the page is open
    if not at:
        raise ValueError("There is no list yet. Look at your tools first.")
    with _ONE:
        if _KEPT.get("at") != at:
            _KEPT.update(found=work.load("tools"), at=at)
        return _KEPT["found"]


def _index(found: dict) -> Index:
    with _ONE:  # the page asks for it while the first question is still being typed
        if _KEPT.get("of") is not found:
            _KEPT.update(index=Index(found["items"]), of=found)
        return _KEPT["index"]


def ready() -> None:
    """Make the index now, so that the first question does not have to wait for it."""
    try:
        _index(_found())
    except ValueError:
        pass


def short(e: dict) -> dict:
    """Without the words that are only there to be searched."""
    return {k: v for k, v in e.items() if k != "words"}


def ask(question: str, kind: str = "", most: int = 20) -> dict:
    """Do we have this already? The best answers from the last look, best first. Tests only when asked for: there are so many that they hide the tools."""
    found = _found()
    items = found["items"]
    got = _index(found).ask(question, max(1, most), lambda i: items[i]["kind"] == kind if kind else items[i]["kind"] != "test")
    return {"items": [short(items[i]) | {"fits": s, "why": w, "id": i} for s, i, w in got], "repos": found["repos"], "at": found["at"]}


def page() -> dict | None:
    """What the page shows first: all that is worth a look, and the hooks. Not the whole list."""
    found = work.load("tools")
    if not found:
        return None
    items, worth = found["items"], found["worth"]

    def one(i: int) -> dict:
        return short(items[i]) | {"id": i}
    at = {(e["repo"], p): i for i, e in enumerate(items) if e["kind"] != "command" for p in (e["path"], *e["also"])}
    moments = []
    for g in clashes(found):
        rows = []
        for x in g["hooks"]:
            i = at.get((x["repo"], x["starts"][0])) if x.get("starts") else None
            rows.append({"name": items[i]["name"] if i is not None else x["program"], "does": items[i]["does"] if i is not None else "", "only": x["only"][:200], "item": i})
        for a, x in enumerate(rows):
            for y in rows[:a]:
                if x["item"] is not None and y["item"] is not None and x["item"] != y["item"] and overlap(x["only"], y["only"]) and any({x["item"], y["item"]} <= set(t["items"]) for t in worth["twins"]):
                    x["like"] = y["name"]
        moments.append({k: g[k] for k in ("repo", "file", "event")} | {"hooks": rows})
    return {"repos": found["repos"], "at": found["at"], "total": len(items), "counts": found["counts"], "hooks": moments,
            "worth": worth | {"alone": [one(i) for i in worth["alone"]], "drift": [{"name": d["name"], "items": [one(i) for i in d["items"]]} for d in worth["drift"]],
                              "twins": [{"items": [one(i) for i in t["items"]], "keep": 0, "close": t["close"]} for t in worth["twins"]]}}


JOBS = [("Check", 0), ("Clean up", 1), ("Clean up", 23), ("Release", 5), ("Copy, back up and restore", 4), ("Copy, back up and restore", 34), ("Copy, back up and restore", 35), ("Fill and repair data", 12), ("Fill and repair data", 11),
        ("Find and report", 3), ("Find and report", 6), ("Find and report", 9), ("Find and report", 10), ("Start and stop", 7), ("Start and stop", 8), ("Watch", 15), ("Make", 2)]


def job(e: dict) -> str:
    """The work it does, by the first word in its name, or else in what it says, that stands for one."""
    if e["kind"] in ("test", "hook"):
        return "Tests" if e["kind"] == "test" else "Hooks"
    for text in (e["name"], e["does"]):
        for w in work._SPLIT.findall(text.rsplit(".", 1)[0] if text is e["name"] else text):
            has = _FAMILY.get(stem(w), ())
            for title, n in JOBS:
                if n in has:
                    return title
    return "Other"


def listing(kind: str = "", repo: str = "", q: str = "") -> dict:
    found = _found()
    q, groups = q.strip().lower(), defaultdict(list)
    for i, e in enumerate(found["items"]):
        if (not kind or e["kind"] == kind) and (not repo or str(e["repo"]) == repo) and (not q or q in f"{e['path']} {e['name']} {e['does']}".lower()):
            groups[job(e)].append(short(e) | {"id": i})
    for some in groups.values():
        some.sort(key=lambda e: (e["repo"], e["path"], e["name"]))
    return {"total": sum(map(len, groups.values())), "repos": found["repos"], "groups": [{"title": t, "n": len(v), "items": v[:400]} for t, v in sorted(groups.items(), key=lambda x: (x[0] == "Other", x[0] in ("Tests", "Hooks"), -len(x[1])))]}


def clashes(found: dict) -> list[dict]:
    """Hooks by the moment they run at, in their order. Two that run for the same thing can say the opposite, and each one takes time."""
    by: dict[tuple[int, str, str], list[dict]] = defaultdict(list)
    for h in found["events"]:
        by[h["repo"], h["file"], h["event"]].append(h)
    return [{"repo": r, "file": f, "event": e, "hooks": some} for (r, f, e), some in sorted(by.items(), key=lambda x: (-len(x[1]), x[0]))]


def overlap(a: str, b: str) -> bool:
    """Could both of these run for one and the same thing? They are names with | between, or nothing for all."""
    if not a or not b or "*" in (a, b):
        return True
    return any(fnmatchcase(x, y) or fnmatchcase(y, x) for x in a.split("|") for y in b.split("|"))
