"""Code debt: what was left for later in a few repositories, and where it costs the most.

It points out five things, and each one says what it goes by:
  done    scripts that were written for one job, and nothing starts them any more
  off     tests that are switched off, and one test that keeps all others of its file from running
  busy    big files that change all the time: work there takes longer, and that is where mistakes collect
  later   the notes that people left for later: TODO, FIXME, HACK
  hush    files that tell the checks to be quiet

tools.look reads the repositories for this too, so that nothing is read twice. It changes nothing.
"""

from __future__ import annotations

import os
import re
import time
from collections import Counter

from . import work

DAY = 86_400
OLD = 60 * DAY        # a script that did its one job has not changed for so long
FEW = 6               # and was changed in fewer commits than this
OFTEN, LONG = 8, 300  # changes in the last year, and lines that are not empty: from there a file is worth a look
WORST = 15            # of these, the first ones of each repository. Everything cannot be the worst

# What a script for one job says of itself: in its name, in its first lines, or in the commit that made it.
_ONCE_NAME = re.compile(r"(?:^|[-_.])(?:migrat(?:e|ion)|back-?fill|one-?(?:off|time|shot)|hot-?fix|fix-?up|fix|repair|recover|repro|spike|poc|scratch|tmp|temp|investigate|patch|convert|rename|purge|nuke)(?=$|[-_.])"
                        r"|(?:^|[-_.])20\d\d-?[01]\d(?:-?[0-3]\d)?(?=$|[-_.])|(?:^|[-_.])(?:issue|bug|ticket|pr|gh)-?\d+(?=$|[-_.])", re.I)
_ONCE_SAYS = re.compile(r"\bone[- ](?:off|time|shot)\b|\brun (?:this |it )?(?:only )?once\b|\btemporary (?:script|tool|fix)\b|\bthrow-?away\b|\b(?:data|one) migration\b|\bmigrat(?:e|es|ing) (?:all |the |old |existing )", re.I)
# A program finds these by their folder, so that nobody names them means nothing.
_FOUND = {"migrations", "migrate", "versions", "alembic", "seeds", "commands", "rules", "codemods", "templates", "examples", "example"}

_LATER = re.compile(r"(?:^|\s)(//+|/?\*+|#+)[ \t]*@?(TODO|FIXME|HACK|XXX)(?![\w-])(?=[:(\[ \t]|$)[ \t]*(?:\([^)\n]{0,60}\)|\[[^\]\n]{0,60}\])?[: \t-]*([^\n]{0,300})", re.M)

_JS = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts"}
_REMARK = re.compile(r"^\s*(?://|\*|/\*|#(?!\[))")
_TITLE = r"""\s*\(\s*(?:['"`]|$)"""
_OFF: dict[str, list] = {
    ".js": [(re.compile(r"(?<![\w.$])(?:it|test|describe|suite)(?:\.concurrent)?\.(?:skip|todo|fixme)" + _TITLE), "off"), (re.compile(r"(?<![\w.$])(?:it|test|describe)\.skip\.each\b"), "off"),
            (re.compile(r"(?<![\w.$])(?:xit|xtest|xdescribe|xcontext)" + _TITLE), "off"),
            (re.compile(r"(?<![\w.$])(?:(?:it|test|describe|suite)(?:\.concurrent)?\.only|fit|fdescribe)" + _TITLE), "only")],
    ".py": [(re.compile(r"^\s*@(?:pytest\.mark\.skip|(?:unittest\.)?skip)(?:\s*\(|\s*$)"), "off"), (re.compile(r"^pytestmark\s*=\s*pytest\.mark\.skip(?:\s*\(|\s*$)"), "off")],
    ".dart": [(re.compile(r"""(?<![\w.])skip:\s*(?:true\b|r?['"])"""), "off"), (re.compile(r"^\s*@Skip\("), "off"), (re.compile(r"(?<![\w.])solo:\s*true\b"), "only")],
    ".java": [(re.compile(r"^\s*@(?:Ignore|Disabled)(?:\s*\(|\s*$)"), "off")],
    ".cs": [(re.compile(r"\[(?:Fact|Theory)\([^)\n]*\bSkip\s*=|^\s*\[Ignore(?:\(|\])"), "off")],
    ".rs": [(re.compile(r"^\s*#\[ignore(?:\]|\s*=)"), "off")],
    ".rb": [(re.compile(r"""^\s*(?:xit|xdescribe|xcontext)\s+['"]"""), "off"), (re.compile(r"""^\s*(?:fit|fdescribe|fcontext)\s+['"]"""), "only")],
}
_OFF |= {e: _OFF[".js"] for e in _JS} | {".kt": _OFF[".java"], ".scala": _OFF[".java"]}
_GO_OFF = re.compile(r"^func (Test\w+)\([^)\n]*\)\s*\{[ \t]*\n(?:[ \t]*//[^\n]*\n)*[ \t]*t\.Skip(?:f|Now)?\(", re.M)  # as its very first step. Later it hangs on something

_HUSH = re.compile(r"(?://|/\*|#|\{/\*)[ \t]*(?:eslint-disable(?:-next-line|-line)?\b|@ts-(?:ignore|expect-error|nocheck)\b|biome-ignore\b|noqa\b|type:[ \t]*ignore\b|pyright:[ \t]*ignore\b|pylint:[ \t]*disable\b|ruff:[ \t]*noqa\b|"
                   r"mypy:[ \t]*ignore-errors\b|ignore(?:_for_file)?:[ \t]*\w|nolint\b|shellcheck disable=|rubocop:disable\b|swiftlint:disable\b)|@SuppressWarnings\(|@Suppress\(|#\[allow\(|#pragma warning disable\b")
_WHOLE = re.compile(r"/\*[ \t]*eslint-disable[ \t]*(?:\*/|--)|//[ \t]*@ts-nocheck\b|^#[ \t]*(?:ruff|flake8):[ \t]*noqa[ \t]*$|^#[ \t]*mypy:[ \t]*ignore-errors|^#[ \t]*type:[ \t]*ignore[ \t]*$", re.M)


def facts(path: str, text: str, ext: str) -> dict:
    """What one file of code has of all this, and how long it is."""
    out: dict = {"lines": sum(1 for line in text.split("\n") if line.strip())}
    if notes := later(text, ext):
        out["later"] = notes
    if work.role(path) == "test" and (off := switched(text, ext)):
        out["off"] = off
    if hushed := len(_HUSH.findall(text)):
        out["hush"] = [hushed, bool(_WHOLE.search(text))]
    return out


def later(text: str, ext: str) -> list[list]:
    """[line, the word, what it says] of each note. Only one that a comment begins with: a text about a to-do list is none."""
    out = []
    for m in _LATER.finditer(text):
        if (m[1][0] == "#") != (ext in work.HASH_LIKE):
            continue
        says = re.sub(r"\s*\*/.*$", "", m[3]).strip()
        if m[2] == "XXX" and not says:
            continue
        out.append([text.count("\n", 0, m.start(2)) + 1, m[2], says[:160]])
    return out


def switched(text: str, ext: str) -> list[list]:
    """[line, off or only, its name] of each test that never runs, whatever the computer. One that is left out on Windows, say, is no debt."""
    out, lines, rules = [], text.split("\n"), _OFF.get(ext, ())
    for n, line in enumerate(lines, 1) if rules else ():
        if len(line) > 1000 or _REMARK.match(line):
            continue
        for rule, what in rules:
            if not (m := rule.search(line)):
                continue
            if ext in _JS and not re.search(r"(?:^|[{;]|=>)\s*$", line[:m.start()]):
                continue  # inside a text, or behind a condition
            near = "\n".join(lines[n - 1:n + 3])
            if ext in _JS or ext == ".rb":
                name = re.search(r"""(['"`])((?:\\.|(?!\1).){1,400})\1""", near[m.start():])
            elif ext == ".dart":  # the name comes first, and skip: at the end, perhaps many lines later
                name = next((t for back in range(n, max(0, n - 400), -1) if (t := re.search(r"""\b(?:test|testWidgets|group)\(\s*r?(['"])((?:\\.|(?!\1).){1,400})\1""", "\n".join(lines[back - 1:back + 1])))), None)
            else:
                name = re.search(r"\b(def|class|fun|void|Task|fn) (\w+)", near)
            out.append([n, what, name[2][:120] if name else ""])
            break
    if ext == ".go":
        out += [[text.count("\n", 0, m.start()) + 1, "off", m[1]] for m in _GO_OFF.finditer(text)]
    return out


def deep(text: str) -> int:
    """How many steps in the deepest tenth of its lines begins: a measure of how much a reader has to keep in mind."""
    insets = [len(line) - len(line.lstrip()) for line in text.expandtabs(4).split("\n") if line.strip()]
    steps = Counter(b - a for a, b in zip(insets, insets[1:]) if b - a > 1)
    step = steps.most_common(1)[0][0] if steps else 4
    return sorted(insets)[int(len(insets) * .9)] // step if insets else 0


def once(e: dict, now: float) -> str:
    """Why this tool looks like a script for one job that is done. Nothing when it does not."""
    used = e["used"]
    if e["kind"] != "tool" or e["calls"] or e["hooks"] or any(used.get(k) for k in ("ci", "run", "code", "away")) or not e["last"] or now - e["last"] < OLD or e["times"] >= FEW:
        return ""
    *above, name = e["path"].split("/")
    if _FOUND & {x.lower() for x in above}:
        return ""
    if m := _ONCE_NAME.search(re.sub(r"(?<=[a-z])(?=[A-Z])", "-", name.rsplit(".", 1)[0])):
        return f"Its name has “{m[0].strip('-_.')}”"
    if m := _ONCE_SAYS.search(f"{e['does']}\n{e['words'].get('more', '')[:600]}"):
        return f"It says “{m[0]}”"
    m = _ONCE_SAYS.search(e["words"].get("made", ""))
    return f"A commit about it says “{m[0]}”" if m else ""


def gather(items: list[dict], seen: list[dict], repos: list[dict], now: float) -> dict:
    """items: the list of tools. seen: the facts of each file, with its repo, path, last, and how often it changed in a year."""
    cut = {i for i, r in enumerate(repos) if r.get("shallow")}  # only the newer part of its history is here: things are at least that old, and changed at least that often
    done = [{"repo": e["repo"], "path": e["path"], "does": e["does"], "last": e["last"], "lines": e["lines"], "why": why, "docs": e["used"].get("docs", 0) + e["used"].get("told", 0), "tests": e["used"].get("test", 0)}
            for e in items if (why := once(e | ({"words": e["words"] | {"made": ""}} if e["repo"] in cut else {}), now))]

    def some(kind: str) -> list[dict]:
        return [{"repo": f["repo"], "path": f["path"], "last": f["last"], "at": f[kind]} for f in seen if kind in f]
    busy = [{k: f[k] for k in ("repo", "path", "last", "lines", "year", "deep")} for f in seen if f["year"] >= OFTEN and f["lines"] >= LONG]
    busy.sort(key=lambda f: (-f["year"] * f["lines"], f["path"]))
    first = Counter()
    busy = [f for f in busy if (first.update([f["repo"]]) or first[f["repo"]] <= WORST)]
    hush = [{k: v for k, v in f.items() if k != "at"} | {"n": f["at"][0], "whole": f["at"][1]} for f in some("hush")]
    return {"done": sorted(done, key=lambda e: (e["last"], e["path"])),
            "off": sorted(some("off"), key=lambda f: (all(x[1] != "only" for x in f["at"]), f["last"], f["path"])),
            "busy": busy,
            "later": sorted(some("later"), key=lambda f: (all(x[1] == "TODO" for x in f["at"]), f["last"], f["path"])),
            "hush": sorted(hush, key=lambda f: (not f["whole"], -f["n"], f["path"]))}


def totals(found: dict) -> dict[str, int]:
    return {"done": len(found["done"]), "off": sum(len(f["at"]) for f in found["off"]), "busy": len(found["busy"]), "later": sum(len(f["at"]) for f in found["later"]), "hush": sum(f["n"] for f in found["hush"])}


def keep(items: list[dict], seen: list[dict], repos: list[dict], skipped: list[str], at: float) -> dict[str, int]:
    """Save it, with one note a day of how much there was, so that a person sees whether it grows."""
    found = gather(items, seen, repos, at)
    of = sorted(f"{os.path.normcase(r['path'])} {r['version']}" for r in repos)
    count, today = totals(found), time.strftime("%Y-%m-%d", time.localtime(at))
    past = [x for x in work.load("debt-past", []) if x["day"] != today or x["of"] != of][-400:]
    before = next((x for x in past if x["of"] == of and at - x["at"] <= 31 * DAY), None)  # the first one of the last month
    work.save("debt-past", [*past, {"day": today, "at": at, "of": of, "count": count}])
    work.save("debt", {"at": at, "repos": repos, "skipped": skipped, "count": count, "before": before and {"at": before["at"], "count": before["count"]}} | found)
    return count
