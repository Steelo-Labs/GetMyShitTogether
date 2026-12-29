"""Your tools: one list of every script, test, hook and command in a few repositories, and an answer to “do we have this already?”.

A developer, or an agent, writes a tool again because nobody knows that there is one. So this reads what each one says
about itself, what starts it and when it last changed, and it can be asked in plain words. It also points out what is
broken, what nothing starts, and which hooks run at the same moment. It reads what was committed, through git, and
changes nothing.
"""

from __future__ import annotations

import ast
import hashlib
import json
import math
import os
import re
import shlex
import threading
import time
from collections import Counter, defaultdict
from collections.abc import Callable
from fnmatch import fnmatchcase
from functools import lru_cache

from . import debt, git, keep, meaning, reports, shape, unused, work
from .scan import Cancelled, Progress

SCRIPTS = work.CODE | {".bat", ".cmd", ".psm1", ".fish", ".pl", ".lua", ""}
STARTS = {".sh", ".bash", ".zsh", ".fish", ".ps1", ".bat", ".cmd", ".pl"}  # nothing else to do with such a file than to start it
HOOKS = {"hooks", ".husky", ".githooks", "githooks", ".git-hooks", "git-hooks"}
GIT_HOOKS = {"pre-commit", "commit-msg", "pre-push", "post-merge", "post-checkout", "prepare-commit-msg", "pre-rebase", "post-commit", "post-rewrite", "applypatch-msg", "pre-receive", "update", "post-receive"}
OPEN = {".github", ".claude", ".husky", ".githooks", ".cursor", ".codex", ".agents", ".gemini", ".circleci", ".vscode", ".gitlab", ".git-hooks"}  # hidden, and still where tools lie
PLAIN = work.EVERYWHERE


# ---- what a tool says about itself ----

_NOISE = re.compile(r"^(eslint|prettier|ts-|@ts|tslint|noqa|pylint|ruff|type:|coding[:=]|-\*-|shellcheck|copyright|licen[sc]ed?|spdx|all rights|use strict|jshint|istanbul|c8 |v8 |#region|#requires|vim:|"
                    r"global |globals |biome|deno|@jest|@vitest|author|@author|created|date:|version|dart format|ignore_for_file|ignore:|import |require\(|set -|region\b|<reference)", re.I)
_ITSELF = (re.compile(r"ArgumentParser\([^)]{0,300}?\bdescription\s{0,9}=\s{0,9}[fr]?(['\"]{1,3})(.{1,600}?)\1", re.S), re.compile(r"\.description\(\s{0,99}(['\"`])(.{1,600}?)\1", re.S), re.compile(r"\bdescription\s{0,9}[:=]\s{0,9}(['\"`])(.{12,300}?)\1", re.S))
_FLAG = re.compile(r"(?<![\w-])--([a-z][a-z0-9-]{2,30})")
_DEF = re.compile(r"^[ \t]{0,4}(?:export[ \t]+)?(?:default[ \t]+)?(?:async[ \t]+)?(?:def|function|func|fn|fun)[ \t]+([A-Za-z_][\w-]*)|^[ \t]{0,2}(?:export[ \t]+)?const[ \t]+(\w+)[ \t]*=[ \t]*(?:async\s{0,9})?(?:\([^)\n]{0,300}\)|\w+)[ \t]*=>|^(?:Future<[^>\n]{0,99}>|void|bool|int|String)\s+(\w+)\(", re.M)
_PRINTS = re.compile(r"(?:echo|print|console\.(?:log|error|warn)|Write-(?:Host|Output|Error)|raise SystemExit|throw new Error|sys\.exit|die|fail)[ \t]{0,9}\(?\s{0,99}f?(['\"`])((?:\\.|(?!\1)[^\\\n]){12,160})\1")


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


_KEYS = re.compile(r"""(?ix) (?: \b[\w-]*(?:token|secret|passw(?:or)?d|pwd|api[-_]?key|access[-_]?key|private[-_]?key|credentials?|authorization)["']? (?: \s{0,9}[:=]\s{0,9} (?:(?:bearer|basic|token)\s+)? | (?<=[a-z]) \s{1,9} (?=\S*\d) )
                             | \b(?:bearer|basic)\s+ | (?<![\w-])(?:-u|--user|--password|--token|--key|--secret)(?:\s+|=) )
                            (?: "((?:\\.|[^"\\\n]){4,})(?:"|$|(?=\n)) | '([^'\n]{4,})(?:'|$|(?=\n)) | ([^\s"']{4,}) )""")  # a text that was cut off may miss its last quote
_PROSE = {"kept", "stored", "saved", "required", "optional", "none", "missing", "unset", "empty", "never", "always", "only", "read", "from", "true", "false", "null", "string", "with", "what", "where", "this", "that", "they", "your"}
_PLACE = re.compile(r"""\$\w+|\$\{[^{}]*\}|\$?\{\{[^{}]*\}\}|\{[\w.]+\}|%\w+%|<[\w -]+>|…|["'`$(].*""")  # where the key will be put, and not the key


def hush(text: str) -> str:
    """Without what could be a key or a password. Somebody may have written one in a command, and this list is kept and shown."""
    def named(m: re.Match) -> str:
        k = next(i for i in (1, 2, 3) if m[i])
        if _PLACE.fullmatch(m[k]) or k == 3 and m[k].rstrip(".,;") in _PROSE:  # “password: kept in the vault”
            return m[0]
        return m[0][:m.start(k) - m.start()] + "…" + m[0][m.end(k) - m.start():]

    def long(m: re.Match) -> str:
        w, count = m[0], lambda f: sum(map(f, m[0]))
        mixed = any(len(x) >= 16 and sum(map(str.isdigit, x)) >= 3 and re.search(r"[A-Za-z]", x) for x in re.split(r"[-_/+=]", w))
        odd = len(w) >= 20 and count(str.isdigit) >= 2 and count(str.isupper) >= 3 and count(str.islower) >= 3 and len(re.findall(r"(?<![A-Za-z0-9])(?:[a-z]{3,}|[A-Z]?[a-z]{3,}|[A-Z]{2,})(?![A-Za-z0-9])", w)) < 2
        return "…" if mixed or odd or re.fullmatch(r"[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", w) else w
    text = re.sub(r"://[^\s/:@\"']{0,99}:(?!\d{1,5}(?:[\"'][\s,;)\]}]|\s|$))\S{1,300}@", "://…@", text)  # up to the last @, as a password can have one in it, or a quote. An address with only a port has none
    text = re.sub(r"(://[^\s/:@\"']{0,99}:)(?!\d{1,5}(?!\w))(?![$%{<*])[^\s\"'/]{3,}", r"\1…", text)  # and not a port
    return re.sub(r"[\w+/=-]{16,}", long, _KEYS.sub(named, text))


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
                part = part if isinstance(part, dict) else {}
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
                for r in re.finditer(r"^[ \t]+run:[ \t]*(?:[|>][+-]?[ \t]*\n[ \t]*)?(\S.*)$", m[2], re.M):
                    add(m[1], "", r[1].strip().strip("\"'"))
    elif name in GIT_HOOKS and (folder in HOOKS or folder == "_"):
        for line in text.split("\n"):
            line = line.strip()
            if line and not line.startswith("#") and not re.match(r"(?:set|if|fi|then|else|elif|export|exit|echo|for|do|done|cd|\.|case|esac|while|local|return|function|[{}\[(])(?:\W|$)|[A-Za-z_]\w*=(?:\S*|\"[^\"]*\"|\$\(.*)$", line):
                add(name, "", line)
    return out


_ENDS = r"\.(?:[cm]?[jt]sx?|py|sh|bash|zsh|ps1|psm1|dart|rb|go|bat|cmd|pl|lua|php)$"
_PROGRAMS = {"node", "python", "python3", "py", "sh", "bash", "zsh", "dash", "pwsh", "powershell", "tsx", "ts-node", "bun", "deno", "ruby", "dart", "php", "perl", "lua", "source", ".", "exec", "call", "run", "nohup", "time", "sudo", "uv", "uvx", "poetry",
             "pipenv", "npx", "nodemon", "cross-env", "env", "vite-node", "xvfb-run", "go"}
_TAKES = {"-r", "--require", "--import", "--loader", "--experimental-loader", "-executionpolicy", "-ep", "--env-file", "-w", "--config", "--cov", "-o"}  # what follows is not the script


def _started(line: str) -> list[tuple[str, bool]]:
    """(script, is it the first thing that this line does) of each program that a command line starts. A file that is only handed to a program is not started: “shellcheck a.sh”, “--outfile=b.js”."""
    out = []
    for row in line[:20_000].split("\n"):
        for n, part in enumerate(re.split(r"&&|\|\||[;|&]", row)):
            words, skip = [w.strip("\"'`(){}@") for w in part.split()[:40]], False
            for i, w in enumerate(words):
                low = w.lower()
                if skip:
                    skip = False
                elif low in _TAKES:
                    skip = True
                elif low == "-m" and i + 1 < len(words) and re.fullmatch(r"\w+(\.\w+)*", words[i + 1]):
                    out.append((words[i + 1].replace(".", "/") + ".py", False))  # it may be a library, so nothing is missing when it is not there
                    break
                elif low in ("-c", "-e", "--eval", "-command", "-p", "--print"):
                    break
                elif low.startswith("-") or re.fullmatch(r"\w+=.*", w) or low.removesuffix(".exe").rsplit("/", 1)[-1] in _PROGRAMS or not w:
                    continue
                else:
                    if re.search(_ENDS, low) or "/" in w and "." not in low.rsplit("/", 1)[-1]:
                        out.append((w.replace("\\", "/"), n == 0))
                    break
    return out


def _runs(line: str, by_name: dict[str, list[str]], here: str) -> list[str]:
    """Which of the known files does this command line start?"""
    out = []
    for m, _ in _started(line):
        if "node_modules/" in m or "://" in m:
            continue
        some = by_name.get(m.rsplit("/", 1)[-1], [])
        near = os.path.normpath(os.path.join(os.path.dirname(here), m)).replace(os.sep, "/")
        # The parts of its path that are written out have to be those of the file.
        parts = [q for q in re.sub(r"^.*[$%{}~:][^/]*/", "", m).split("/") if q not in ("", ".", "..")]
        out += [p for p in some if p == near][:1] or [p for p in some if sum(1 for _ in _same_end(p, parts)) == len(parts)][:1 if len(some) == 1 else 0 if len(parts) < 2 else 3]
    return list(dict.fromkeys(out))


def _same_end(path: str, parts: list[str]):
    for a, b in zip(reversed(path.split("/")), reversed(parts)):
        if a != b:
            return
        yield a


def _missing(line: str, there: set[str], names: set[str], here: str) -> list[str]:
    """Files of this repository that a command line starts and that are not there. Only a plain path is judged, and only the first thing in the line: what comes later may be made by what comes before.

    there: also links, folders with a repository in them (with / at the end), and what git ignores, as a build may make it."""
    out = []
    if re.search(r"\bcd\s|--prefix|--dir|--cwd|\s-C\s", line):  # it runs somewhere else
        return out
    for m, first in _started(line):
        m = m.removeprefix("./")
        if not first or not re.fullmatch(r"(?:[\w-][\w.-]*/)+[\w.-]+\.(?:[cm]?[jt]s|py|sh|ps1|dart|rb)", m) or re.search(r"(^|/)(node_modules|dist|build|lib|out|target|compiled|generated)/", m):
            continue
        near = os.path.normpath(os.path.join(os.path.dirname(here), m)).replace(os.sep, "/")
        if not {m, near} & there and m.rsplit("/", 1)[-1] not in names and not any(x.startswith(p) for p in there if p.endswith("/") for x in (m, near)):
            out.append(m)
    return list(dict.fromkeys(out))


def _steps(text: str) -> str:
    """Of a workflow only what it runs. A note, or a list of the files it waits for, starts nothing."""
    out: list[str] = []
    inside = -1
    for line in text.split("\n"):
        deep = len(line) - len(line.lstrip())
        if inside >= 0 and line.strip():
            if deep > inside:
                out.append("" if line.lstrip().startswith("#") else line)
                continue
            inside = -1
        if m := re.match(r"\s*(?:-\s+)?run:[ \t]*(.*)", line):
            if re.fullmatch(r"[|>][+-]?\d?\s*(#.*)?", m[1]):
                inside = deep
            else:
                out.append(m[1])
    return "\n".join(out)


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

_GENERATED = re.compile(r"@generated|\b(?:this|the) (?:file|script|code) (?:is|was|has been) (?:[\w-]+ )?generated|^[^\w\n]{0,20}(?:auto-?|automatically )generated (?:by|from|file|code|using|with)|\bcode generated\b"
                        r"|generated by [^\n]{0,80}do not (?:edit|modify)|do not (?:edit|modify)[^\n]{0,60}generated", re.I | re.M)
_FOREIGN = {"node_modules", "vendor", "third_party", "third-party", "pods", "archive", "archives", "_archive", "_archives", "deprecated", "fixtures", "__fixtures__", "__snapshots__", "snapshots", "goldens", "testdata"}
LONGEST = 5_000_000  # bytes. Of a longer file of code nothing is read
_NOT_READ = {".svg", ".lock", ".map", ".snap", ".csv", ".tsv", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".woff", ".woff2", ".ttf", ".otf", ".zip", ".gz", ".jar", ".mp3", ".mp4", ".wasm", ".exe", ".dll", ".so", ".dylib", ".class", ".pyc", ".ipynb", ".log"}

def _aside(path: str) -> bool:
    parts = path.lower().split("/")
    under = next((i for i, x in enumerate(parts[:-1]) if x in work.TOOLS), len(parts))  # “scripts/build/release.sh” is about a build, and not the result of one
    return bool(work.ASIDE & set(parts[:min(under, len(parts) - 1)]) or _FOREIGN & set(parts[:-1])) or bool(work.MADE.search(parts[-1])) or any(p.startswith(("generated", "vendor")) or p[0] == "." and p not in OPEN for p in parts[:-1] if p)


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


def learn(uses: unused.Repo, path: str, text: str, ext: str) -> tuple[shape.Words | None, ast.Module | None]:
    """Tell what one file brings in and names. Gives back the words that it was read as, for whoever needs them too."""
    if ext in unused.READS and "\0" not in text[:4000]:
        words, top = (None, shape.tree(text)) if ext == ".py" else (shape.Words(text, ext), None)
        uses.add(path, text, ext, work.aside(path) or bool(_GENERATED.search(text[:600])), words, top)
        return words, top
    if ext not in (".md", ".txt", ".rst", ".arb") and path != keep.FILE:  # to be told of is no use
        uses.other(path, text, ext)
    return None, None


def look(repos: list[dict], progress: Progress = lambda **_: None, cancelled: Callable[[], bool] = lambda: False) -> dict:
    """repos: [{"path": …, "version": "HEAD"}]. Every script, test, hook and command in them, with what is known of each."""
    if not repos:
        raise ValueError("Choose at least one repository first.")
    began, names = time.time(), work._short([r["path"] for r in repos])
    out: list[dict] = []
    notes: list[dict] = []
    events: list[dict] = []
    texts: list[list[tuple[str, str, str]]] = []  # of each repository: (path, ending, text) of what can name a tool
    skipped: list[dict] = []
    code: list[dict] = []  # what each file of code has of debt
    uses: list[unused.Repo] = []  # of each repository: what its code brings in
    checks: list[dict] = []  # the checks that are set up in them
    bases: list[set[str]] = []  # the names of all files of each repository
    cut: list[bool] = []  # is a part of its history not here?
    when: list[tuple[float, dict[str, float]]] = []  # of each repository: when it last changed, and each file of it
    left = 0  # files that a program made
    for at, repo in enumerate(repos):
        progress(stage=f"Asking git what is in {names[at]}")
        try:
            every = git.files(repo["path"], repo["version"])
        except ValueError:  # nothing was committed in it yet, for example. The others can still be read
            skipped.append({"name": names[at], "path": repo["path"]})
            texts.append([])
            uses.append(unused.Repo())
            bases.append(set())
            cut.append(False)
            when.append((0, {}))
            continue
        cut.append(git.shallow(repo["path"]))
        past, links = git.story(repo["path"], repo["version"]), git.elsewhere(repo["path"], repo["version"])
        ends = [(p, b, os.path.splitext(p)[1].lower(), size) for p, b, size in every]
        want = [(p, b, ext) for p, b, ext, size in ends if size <= (work.MOST if ext in work.TEXT | SCRIPTS else 200_000) and ext not in _NOT_READ]
        longer: list[tuple[str, str, str]] = []
        long = [(p, b, ext) for p, b, ext, size in ends if ext in unused.READS and work.MOST < size <= LONGEST and not work.aside(p)]  # a test of ten thousand lines uses things too
        for (path, _, ext), raw in zip(long, git.read(repo["path"], [x[1] for x in long])):
            longer.append((path, raw.decode("utf-8", "replace"), ext))
        there, base = {p for p, _, _ in every} | set(links) | {f"{p}/" for p in links}, {p.rsplit("/", 1)[-1] for p in [*(p for p, _, _ in every), *links]}
        bases.append(base)
        uses.append(uses_ := unused.Repo())
        for x in longer:
            uses_.big(*x)
        told: dict[str, str] = {}  # settings that can say which checks there are
        kept, defined, mine, seen = [], [], [], {}
        for i, ((path, blob, ext), raw) in enumerate(zip(want, git.read(repo["path"], [w[1] for w in want]))):
            if i % 200 == 0:
                if cancelled():
                    raise Cancelled
                progress(stage=f"Reading {names[at]}", done=i, total=len(want), at=path)
            text = raw.decode("utf-8", "replace").replace("\r\n", "\n")
            if reports.tells(path):
                told[path] = text
            words, top = learn(uses_, path, text, ext)
            if ext != ".json":  # nobody wrote a line that long
                text = re.sub(r"[^\n]{3000,}", lambda m: m[0][:3000], text)
            if ext not in work.TEXT | SCRIPTS and "\0" in text[:4000]:
                continue
            if not _FOREIGN & set(path.lower().split("/")[:-1]) and not work.MADE.search(path.lower().rsplit("/", 1)[-1]):
                kept.append((path, ext, text))
            if path == ".gitignore":  # what git ignores may be made by a build
                there |= {f"{x}/" for x in (line.strip().strip("/") for line in text.split("\n")) if re.fullmatch(r"[\w.-]+(/[\w.-]+)*", x)}
            if _aside(path):
                continue
            if ext in work.CODE and not work.aside(path) and not _GENERATED.search(text[:600]):
                have = debt.facts(path, text, ext, hush, words, top)
                last, _, _, _, year = past.get(path, (0, 0, "", "", 0))
                if len(have) > 1 or have["lines"] >= debt.LONG and year >= debt.OFTEN:
                    code.append({"repo": at, "path": path, "last": last, "year": year, "role": work.role(path), "deep": debt.deep(text)} | have)
            defined += [(path, *c, _call(path, c[0], text, there)) for c in commands(path, text)]
            events += [h | {"repo": at} for h in hooks(path, text)]
            what = _kind(path, ext, text) if ext in SCRIPTS else ""
            if not what or len(text) < 20:
                continue
            if what != "hook" and _GENERATED.search(text[:600]):
                left += 1
                continue
            if blob in seen and len(text) > 200:  # the same file twice in one repository is one tool
                seen[blob]["also"].append(path)
                continue
            one, whole = (hush(x) for x in says(path, text, ext))
            stem_ = os.path.basename(path).split(".")[0]
            titles = [m[2] for m in work._TITLES.finditer(text)] + [(m[1] or m[2]).removeprefix("test_") for m in work._PY_TITLES.finditer(text)] if what == "test" else []
            titles = [hush(t) for t in titles[:400]]
            if not one and titles:
                one = titles[0] if len(titles) == 1 else f"{titles[0]}, and {len(titles) - 1} more"
            last, times, made, latest, _ = past.get(path, (0, 0, "", "", 0))
            e = {"repo": at, "path": path, "kind": what, "does": one, "last": last, "times": times, "lines": text.count("\n") + 1, "calls": [], "used": {}, "also": [], "hooks": [],
                 "words": {"name": stem_ if stem_.lower() not in PLAIN else f"{stem_} {os.path.basename(os.path.dirname(path))}", "does": one, "more": whole[len(one):] if whole.startswith(one) else whole,
                           "folder": " ".join(path.split("/")[-3:-1]), "parts": " ".join(sorted({x for m in _DEF.findall(text) for x in m if x})[:80]) + " " + " ".join(sorted(set(_FLAG.findall(text)))[:40]),
                           "prints": hush((" ".join(titles) if titles else " ".join(m[2] for m in _PRINTS.finditer(text)))[:2500]), "call": "", "told": "", "made": hush(_plain(". ".join(re.sub(r"^\w+(?:\([^)]*\))?!?:\s+", "", x) for x in dict.fromkeys((made, latest)))))}}
            e["_code"] = frozenset(hash(line) for line in map(str.strip, text.split("\n")) if len(line) > 8) if what in ("tool", "hook") else frozenset()
            seen[blob] = e
            mine.append(e)
        checks += [c | {"repo": at} for c in reports.setups([p for p, _, _ in every], told)]
        repo_last = max((x[0] for x in past.values()), default=0)
        when.append((repo_last, {p: x[0] for p, x in past.items()}))
        by_name: dict[str, list[str]] = defaultdict(list)
        for e in mine:
            for p in (e["path"], *e["also"]):
                by_name[p.rsplit("/", 1)[-1]].append(p)
        of = {p: e for e in mine for p in (e["path"], *e["also"])}
        twice: dict[tuple[str, str], str] = {}
        for i, (path, name, runs, said, call) in enumerate(defined):
            if i % 50 == 0 and cancelled():
                raise Cancelled
            ci = work._user(path, "") == "ci"
            # A step can work in another folder, or in a second repository that the workflow fetched.
            sure = not ci or not re.search(r"^[ \t]*(?:working-directory|repository):", runs, re.M)
            runs = _steps(runs) if ci else runs
            starts = _runs(runs, by_name, path)
            for p in starts:
                if not ci and call not in of[p]["calls"] and len(of[p]["calls"]) < 12:
                    of[p]["calls"].append(call)
            for gone in _missing(runs, there, base, path) if sure else ():
                notes.append({"what": "gone", "repo": at, "path": path, "name": name, "says": gone})
            runs, said = hush(runs[:3000]), hush(said[:3000])
            if ci or len(starts) != 1:
                mine.append({"repo": at, "path": path, "kind": "command", "name": name, "does": (said.split("\n")[0] or ("" if ci else re.sub(r"\s+", " ", runs)))[:198], "last": past.get(path, (0, 0))[0], "times": 0, "lines": 0,
                             "calls": [call] if not ci else [], "used": {}, "also": [], "hooks": [], "words": {"name": name, "does": said, "more": "" if ci else runs[:600], "prints": " ".join(re.findall(r"- name:[ \t]*(.+)", runs))[:1500] if ci else ""}})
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
        wanted, known = work._wanted([p for p in of]), {}
        for i, (path, ext, text) in enumerate(kept):
            if i % 200 == 0:
                if cancelled():
                    raise Cancelled
                progress(stage=f"Looking who uses them in {names[at]}", done=i, total=len(kept), at=path)
            who = "test" if work.role(path) == "test" else work._user(path, ext)
            named = work._mentions(path, text, ext, wanted) | (work._put_together(path, text, wanted, known) if who != "docs" else set()) | {p for m in re.findall(r"-m[\s\"',]{1,9}(\w+(?:\.\w+)*)", text) for p in _runs(f"python -m {m}", by_name, path)}
            if who == "data" and len(named) > work.MANY:  # a list of them all, and no use of one
                who = "list"
            for p in named:
                if path not in (of[p]["path"], *of[p]["also"]):
                    of[p]["used"][who] = of[p]["used"].get(who, 0) + 1
                    if who == "docs" and len(of[p]["words"]["told"]) < 900 and (said := _line_about(p, text)):
                        of[p]["words"]["told"] += hush(said) + "\n"
    if len(repos) > 1:
        progress(stage="Looking who uses them from another repository")
        of_all = {(e["repo"], p): e for e in out if e["kind"] in ("tool", "hook") for p in (e["path"], *e["also"])}
        others = work.Others([r["path"] for r in repos], [[p for r, p in of_all if r == at] for at in range(len(repos))], bases)
        for at, kept in enumerate(texts):
            if cancelled():
                raise Cancelled
            for path, ext, text in kept:
                who = "told" if work._user(path, ext) == "docs" else "away"  # a document that names it does not start it
                for key in others.named(at, text):
                    of_all[key]["used"][who] = of_all[key]["used"].get(who, 0) + 1
    for h in events:  # what is long and has no spaces in it can be a key, so that is not kept
        runs = re.sub(r"\s+", " ", re.sub(r"[\w+/=-]{24,}|(?<==)\S+", "…", hush(h.pop("runs")[:3000])))
        h["program"] = runs[:97] + "…" if len(runs) > 98 else runs
    for e in out:
        if not e["does"] and e["kind"] != "test":  # it says nothing itself. So: what others say, and else what was said when it was made
            e["does"], e["by"] = next(((w, by) for by in ("told", "made") if len((w := e["words"].get(by, "").split("\n")[0][:198]).split()) >= 4), ("", ""))
        e["name"] = e.get("name") or e["path"].rsplit("/", 1)[-1]
        if e["kind"] in ("tool", "hook") and not e["used"] and not e["calls"] and not e["hooks"] and not (e["kind"] == "hook" and e["path"].rsplit("/", 1)[-1] in GIT_HOOKS):  # git itself starts those
            e["alone"] = True
    if len(skipped) == len(repos):
        raise ValueError("None of these repositories can be read with git. Perhaps nothing was committed in them yet.")
    idle = []
    stays, unread = [], []  # what people decided to keep is no question
    for at, r in enumerate(repos):
        try:
            stays.append(keep.read(r["path"], r["version"]) if bases[at] else [])
        except ValueError as e:
            stays.append([])
            unread.append(f"{names[at]}: {e}")
    spared: list[dict] = []
    for at, u in enumerate(uses):
        progress(stage=f"Looking for code in {names[at]} that nobody uses")
        if cancelled():
            raise Cancelled
        idle += [x | {"repo": at, "last": when[at][1].get(x["path"], 0), "with": x["with"][:200], "also": len(x["with"])} for x in [*u.look([o for o in uses if o is not u]), *u.offered]
                 if keep.why(stays[at], x["path"], x["name"]) is None]
        spared += [x | {"repo": at} for x in u.spared()[:200]]
    known = {e["path"] for e in out if e["kind"] != "command"}  # one that another repository has was perhaps fetched from there
    notes = [n for n in notes if n["what"] != "gone" or n["says"] not in known]
    out.sort(key=lambda e: (e["repo"], e["path"], e["name"]))
    progress(stage="Comparing what they say they do")
    worth = _worth(out, _once(notes))
    result = {"at": time.time(), "took": round(time.time() - began, 1), "repos": [r | {"name": names[i], "commit": git.commit(r["path"], r["version"])} for i, r in enumerate(repos)], "items": out, "worth": worth, "events": events, "counts": dict(Counter(e["kind"] for e in out)), "skipped": skipped, "left": left}
    owed = debt.keep([e for e in out if keep.why(stays[e["repo"]], e["path"]) is None], code, [r | {"shallow": x, "last": w[0]} for r, x, w in zip(result["repos"], cut, when)], [*(r["name"] for r in skipped), *unread], result["at"], idle, checks, spared)
    work.save("tools", result)
    work.save("tools-at", result["at"])
    _mean(result, progress, cancelled)
    return {k: result[k] for k in ("took", "counts")} | {"worth": {k: len(v) for k, v in worth.items()}, "events": len(events), "debt": owed}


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
    return {"gone": [{k: n[k] for k in ("repo", "path", "name")} | {"text": f"Starts {n['says']}, and that is not in the repository."} for n in notes if n["what"] == "gone"],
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


def quoted(word: str) -> str:
    """As one word on a command line. A name can hold a space, or a sign that starts something else. Double quotes work in every shell, but not around a $ or a `."""
    word = f"./{word}" if word.startswith("-") else word
    if word.endswith("\\") and (os.sep == "\\" or re.match(r"[A-Za-z]:", word)):  # E:\ is E:/, as a \ before the closing quote is read as a part of the word
        word = word.rstrip("\\") + "/"
    return word if re.fullmatch(r"[\w@%+=:,./-]+", word) else shlex.quote(word) if re.search(r"[\"$`!%]|\\$", word) else f'"{word}"'


def _call(path: str, name: str, text: str = "", there: set[str] | frozenset = frozenset()) -> str:
    """What a person types to start this command, from the top folder of the repository."""
    folder, _, file = path.rpartition("/")
    file = file.lower()
    how = {"package.json": "npm run", "composer.json": "composer", "justfile": "just", ".justfile": "just", "taskfile.yml": "task", "taskfile.yaml": "task", "melos.yaml": "melos run", "pubspec.yaml": "melos run"}.get(file, "make" if "make" in file or file.endswith(".mk") else "")
    if file == "package.json":
        how = next((h for lock, h in (("pnpm-lock.yaml", "pnpm run"), ("yarn.lock", "yarn run"), ("bun.lock", "bun run"), ("bun.lockb", "bun run")) if lock in there or f"{folder}/{lock}" in there), how)
    if file.endswith(".mk"):
        how = f"make -f {path.rpartition('/')[2]}"
    if file == "pyproject.toml":
        for part, h in (("tool.poe.tasks", "poe"), ("tool.taskipy.tasks", "task"), ("tool.pdm.scripts", "pdm run")):
            if (m := re.search(rf"^\[{re.escape(part)}\]\n([\s\S]*?)(?=^\[|\Z)", text, re.M)) and re.search(rf"^[\"']?{re.escape(name)}[\"']?[ \t]*=", m[1], re.M):
                how = h
    return (f"cd {quoted(folder)} && " if folder else "") + f"{how} {quoted(name)}".strip()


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


def _mean(found: dict, progress: Progress, cancelled: Callable[[], bool]) -> None:
    """Note what each tool means, in numbers. The list is saved by now, so a stop here only leaves the search with the words alone.
    Tests are left out: there are far more of them, and they are asked for by name."""
    if not meaning.ready():
        return
    old, texts, of = work.load("tools-meaning") or {}, [], []
    for i, e in enumerate(found["items"]):
        if e["kind"] != "test":
            for text in meaning.pieces(e["words"]["name"], e["does"], e["words"]):
                texts.append(text)
                of.append(i)
    sums = [hashlib.sha1(t.encode("utf-8", "replace")).hexdigest()[:16] for t in texts]
    rows = meaning.unpack(old["rows"]) if old.get("model") == meaning.MODEL else []
    known = {s: rows[k] for k, s in enumerate(old["sums"])} if len(rows) else {}
    new = {s: t for s, t in zip(sums, texts) if s not in known}
    got = meaning.read(list(new.values()), lambda done, total: progress(stage="Reading what they mean", done=done, total=total), cancelled)
    if got is None:
        return
    known.update(zip(new, meaning.small(got)))
    work.save("tools-meaning-at", 0)  # so that nobody reads the new numbers with the old time, or the other way round
    work.save("tools-meaning", {"at": found["at"], "model": meaning.MODEL, "of": of, "sums": sums, "rows": meaning.pack([known[s] for s in sums])})
    work.save("tools-meaning-at", found["at"])


def _near(found: dict, question: str) -> dict[int, float]:
    """How near each tool is to the question in what it means, from 0 to 1. Empty when that was not noted, or cannot be told here."""
    if not meaning.ready():
        return {}
    with _ONE:
        if _KEPT.get("meant") != found["at"]:
            if work.load("tools-meaning-at") != found["at"]:
                return {}  # not yet: a look saves its list first, and may still be reading. So ask again next time
            noted = work.load("tools-meaning")
            if noted["at"] != found["at"] or noted["model"] != meaning.MODEL:
                return {}
            _KEPT.update(meant=found["at"], means=(noted["of"], meaning.unpack(noted["rows"])))
        means = _KEPT["means"]
    if (said := meaning.question(question)) is None:
        return {}
    best: dict[int, float] = {}
    for i, s in zip(means[0], (means[1] @ said / 127).tolist()):
        if s > best.get(i, -1):
            best[i] = s
    return best


BY = {"told": "From a document: ", "made": "From its commits: "}  # it says nothing itself


def short(e: dict) -> dict:
    """Without the words that are only there to be searched."""
    return {k: v for k, v in e.items() if k != "words"}


NOTHING = .655  # how near the nearest tool must be. Questions about bread and guitars came to .65 at most, and real ones began at .67
FAR = .62  # one that shares no word with the question and is no nearer than this is no answer. All right answers of the test were nearer


def _named(items: list[dict], question: str) -> list[int]:
    """The ones whose name or path is in the question, as in: where is sweep.py?"""
    whole = re.sub(r"[\\/]+", "/", question.strip().lower())
    said = {whole, *(w for w in (w.strip("\"'`“”‘’(),;?!").rstrip(".") for w in whole.split()) if re.search(r"\w[./:_-]\w", w))} - {""}
    ends = tuple("/" + w.removeprefix("./") for w in said)
    return [i for i, e in enumerate(items) if e["name"].lower() in said or e["kind"] != "command" and any(f"/{p}".lower().endswith(ends) for p in (e["path"], *e["also"]))]


def ask(question: str, kind: str = "", most: int = 20) -> dict:
    """Do we have this already? The best answers from the last look, best first. Tests only when asked for: there are so many that they hide the tools."""
    found = _found()
    items = found["items"]

    def only(i: int) -> bool:
        return items[i]["kind"] == kind if kind else items[i]["kind"] != "test"
    most = asked_for = max(1, most)
    far = False
    got = _index(found).ask(question, max(200, most), only)
    near = {i: s for i, s in _near(found, question).items() if only(i)} if terms(question) else {}
    if near:
        words = {i: (s, w) for s, i, w in got}
        said = len(set(terms(question)))
        if max(near.values()) < NOTHING and not any(len(w) >= said for _, w in words.values()):
            far, most = True, min(most, 3) if words or max(near.values()) > .55 else 0  # some word of it is always somewhere, but nothing here is about this
        if most:
            place: dict[int, float] = defaultdict(float)
            for k, (_, i, _) in enumerate(got):
                place[i] += .7 / (30 + k)
            for k, i in enumerate(sorted(near, key=lambda i: (-near[i], i))[:200]):
                place[i] += 1 / (30 + k)
            got = [(round(max(words.get(i, (0,))[0], min(1, max(0, (near.get(i, 0) - .63) / .18))), 3), i, words.get(i, (0, []))[1]) for i in sorted(place, key=lambda i: (-place[i], i))
                   if i in words or near[i] >= FAR]
    if named := [i for i in _named(items, question) if not kind or items[i]["kind"] == kind]:
        before = {i: w for _, i, w in got}
        far, most = False, asked_for
        got = [*((1.0, i, before.get(i, [])) for i in named), *(x for x in got if x[1] not in set(named))]
    got = got[:most]
    return {"meant": bool(near), "far": far, "items": [short(items[i]) | {"fits": s, "why": w, "id": i} for s, i, w in got], "repos": found["repos"], "at": found["at"]}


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
    return {"repos": found["repos"], "at": found["at"], "total": len(items), "counts": found["counts"], "skipped": found.get("skipped", []), "left": found.get("left", 0), "hooks": moments,
            "worth": worth | {"alone": [one(i) for i in worth["alone"]], "drift": [{"name": d["name"], "items": [one(i) for i in d["items"]]} for d in worth["drift"]],
                              "twins": [{"items": [one(i) for i in t["items"]], "keep": 0, "close": t["close"]} for t in worth["twins"]]}}


JOBS = [(title, n) for title, some in (
    ("Check", "check"), ("Clean up", "delete unused"), ("Release", "deploy"), ("Copy, back up and restore", "copy backup restore"), ("Fill and repair data", "seed fix"), ("Find and report", "find list count compare"),
    ("Start and stop", "start stop"), ("Watch", "watch"), ("Make", "create")) for w in some.split() for n, family in enumerate(_SAME) if family[0] == w]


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
