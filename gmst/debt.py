"""Code debt: what was left for later in a few repositories, and where it costs the most.

It points these out, and each one says what it goes by:
  unused  code that nobody uses, tested: code that only tests use, and offered: code that only somebody outside could use. See unused.py
  carried pictures, styles and packages of a phone app that nothing uses. See carried.py
  silent  places where something goes wrong and nobody hears of it, tangle: functions that are hard to follow, and
  loose   places where the type of a thing is switched off. See shape.py
  done    scripts that seem to have been written for one job, and nothing starts them any more
  off     tests that are switched off, and one test that keeps all others of its file from running
  busy    big files that change all the time: work there takes longer, and that is where mistakes collect
  later   the notes that people left for later: TODO, FIXME, HACK
  hush    files that tell the checks to be quiet

tools.look reads the repositories for this too, so that nothing is read twice. It changes nothing.
"""

from __future__ import annotations

import ast
import os
import re
import time
from collections import Counter
from collections.abc import Callable, Sequence

from . import shape, work

DAY = 86_400
OLD = 60 * DAY  # a script that did its one job has not changed for so long
FEW = 6  # and was changed in fewer commits than this
OFTEN, LONG = 8, 300  # changes in the last year, and lines that are not empty: from there a file is worth a look
WORST = 15  # of these, the first ones of each repository. Everything cannot be the worst
IDLE = ("unused", "tested", "offered")
KINDS = ("unused", "tested", "offered", "carried", "silent", "tangle", "busy", "loose", "done", "off", "later", "hush")

# What a script for one job says of itself, in its name or in its first lines.
_ONCE_NAME = re.compile(
    r"(?:^|[-_.])(?:back-?fill|one-?(?:off|time|shot)|hot-?fix|fix-?up|repro|spike|poc|scratch)(?=$|[-_.])|(?:^|[-_.])20\d\d-?[01]\d(?:-?[0-3]\d)?(?=$|[-_.])|(?:^|[-_.])(?:issue|bug|ticket|pr|gh)-?\d+(?=$|[-_.])",
    re.I,
)
# These words are in the names of tools for every day too, such as lint-fix. So they need a number, or two more words that say what it was for.
_MAYBE_NAME = re.compile(
    r"(?:^|[-_.])(?:fix|patch|repair|rename|migrate|migration|convert|recover|purge|tmp|temp)(?:[-_.][a-z]+){0,6}[-_.]?(?:v?\d{1,3}|final)(?=$|[-_.])|^(?:fix|patch|repair|rename)(?:[-_.][a-z0-9]+){2,}$",
    re.I,
)
_ONCE_SAYS = re.compile(
    r"\bone[- ](?:off|shot)\b|\bone[- ]time (?:script|tool|fix|job|run|migration|audit|repair|clean-?up|import|change|use only)\b|\bone-time,|\brun (?:this |it )(?:script )?(?:only |exactly )?once(?=\s*[.!)]|\s*$)|\btemporary (?:script|fix)\b|\bthrow-?away (?:script|tool)\b",
    re.I | re.M,
)
# A program finds these by their folder, so that nobody names them means nothing.
_FOUND = {
    "migrations",
    "migrate",
    "versions",
    "alembic",
    "seeds",
    "commands",
    "rules",
    "codemods",
    "templates",
    "examples",
    "example",
}

_LATER = re.compile(
    r"(?:^|\s)(//+|/?\*+|#+)[ \t]*@?(TODO|FIXME|HACK|XXX)(?![\w-])(?=[:(\[ \t]|$)[ \t]*(?:\([^)\n]{0,60}\)|\[[^\]\n]{0,60}\])?[: \t-]*([^\n]{0,300})",
    re.M,
)

_JS = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts"}
_REMARK = re.compile(r"^\s*(?://|\*|/\*|#(?!\[))")
_TITLE = r"""\s*\(\s*(?:['"`]|$)"""
_OFF: dict[str, list] = {
    ".js": [
        (re.compile(r"(?<![\w.$])(?:it|test|describe|suite)(?:\.concurrent)?\.(?:skip|todo|fixme)" + _TITLE), "off"),
        (re.compile(r"(?<![\w.$])(?:it|test|describe)\.skip\.each\b"), "off"),
        (re.compile(r"(?<![\w.$])(?:xit|xtest|xdescribe|xcontext)" + _TITLE), "off"),
        (
            re.compile(r"(?<![\w.$])(?:(?:it|test|describe|suite)(?:\.concurrent)?\.only|fit|fdescribe)" + _TITLE),
            "only",
        ),
    ],
    ".py": [
        (re.compile(r"^\s*@(?:pytest\.mark\.skip|(?:unittest\.)?skip)(?:\s*\(|\s*$)"), "off"),
        (re.compile(r"^pytestmark\s*=\s*pytest\.mark\.skip(?:\s*\(|\s*$)"), "off"),
    ],
    ".dart": [
        (re.compile(r"""(?<![\w.])skip:\s*(?:true\b|r?['"])"""), "off"),
        (re.compile(r"^\s*@Skip\("), "off"),
        (re.compile(r"(?<![\w.])solo:\s*true\b"), "only"),
    ],
    ".java": [(re.compile(r"^\s*@(?:Ignore|Disabled)(?:\s*\(|\s*$)"), "off")],
    ".cs": [(re.compile(r"\[(?:Fact|Theory)\([^)\n]*\bSkip\s*=|^\s*\[Ignore(?:\(|\])"), "off")],
    ".rb": [
        (re.compile(r"""^\s*(?:xit|xdescribe|xcontext)\s+['"]"""), "off"),
        (re.compile(r"""^\s*(?:fit|fdescribe|fcontext)\s+['"]"""), "only"),
    ],
}
_OFF |= {e: _OFF[".js"] for e in _JS} | {".kt": _OFF[".java"], ".scala": _OFF[".java"]}
_GO_OFF = re.compile(
    r"^func (Test\w+)\([^)\n]*\)\s*\{[ \t]*\n(?:[ \t]*//[^\n]*\n)*[ \t]*t\.Skip(?:f|Now)?\(", re.M
)  # as its very first step. Later it hangs on something

OFF_IN = {*_OFF, ".go"}

_HUSH = re.compile(
    r"(?://|/\*|#|\{/\*)[ \t]*(?:eslint-disable(?:-next-line|-line)?\b|@ts-(?:ignore|expect-error|nocheck)\b|biome-ignore\b|noqa\b|type:[ \t]*ignore\b|pyright:[ \t]*ignore\b|pylint:[ \t]*disable\b|ruff:[ \t]*noqa\b|"
    r"mypy:[ \t]*ignore-errors\b|ignore(?:_for_file)?:[ \t]*\w|nolint\b|shellcheck disable=|rubocop:disable\b|swiftlint:disable\b)|@SuppressWarnings\(|@Suppress\(|#\[allow\(|#pragma warning disable\b"
)
_WHOLE = re.compile(
    r"/\*[ \t]*eslint-disable[ \t]*(?:\*/|--)|//[ \t]*@ts-nocheck\b|^#[ \t]*(?:ruff|flake8):[ \t]*noqa[ \t]*$|^#[ \t]*mypy:[ \t]*ignore-errors|^#[ \t]*type:[ \t]*ignore[ \t]*$",
    re.M,
)


def facts(
    path: str,
    text: str,
    ext: str,
    clean: Callable[[str], str] = str,
    words: shape.Words | None = None,
    top: ast.Module | None = None,
) -> dict:
    """What one file of code has of all this, and how long it is. clean: takes out what could be a key, as this is kept and shown."""
    out: dict = {"lines": sum(1 for line in text.split("\n") if line.strip())}
    if notes := later(text, ext):
        out["later"] = [[line, word, clean(says)[:160]] for line, word, says in notes]
    if work.role(path) == "test" and (off := switched(text, ext)):
        out["off"] = [[line, what, clean(name)[:120]] for line, what, name in off]
    if hushed := len(_HUSH.findall(text)):
        out["hush"] = [hushed, bool(_WHOLE.search(text)) and "eslint-enable" not in text]
    return out | shape.facts(path, text, ext, words, top)


def later(text: str, ext: str) -> list[list]:
    """[line, the word, what it says] of each note. Only one that a comment begins with: a text about a to-do list is none."""
    out = []
    for m in _LATER.finditer(text):
        if (m[1][0] == "#") != (ext in work.HASH_LIKE):
            continue
        says = re.sub(r"\s*\*/.*$", "", m[3]).strip()
        if m[2] == "XXX" and not says:
            continue
        out.append([text.count("\n", 0, m.start(2)) + 1, m[2], says])
    return out


def switched(text: str, ext: str) -> list[list]:
    """[line, off or only, its name] of each test that never runs, whatever the computer. One that hangs on a condition is no debt."""
    out, lines, rules = [], text.split("\n"), _OFF.get(ext, ())
    for n, line in enumerate(lines, 1) if rules else ():
        if len(line) > 1000 or _REMARK.match(line):
            continue
        for rule, what in rules:
            if not (m := rule.search(line)):
                continue
            near = "\n".join(lines[n - 1 : n + 3])
            if ext in _JS and not re.search(r"(?:^|[{;]|=>)\s*$", line[: m.start()]) or _hangs(lines, n):
                continue  # inside a text, or behind a condition
            if ext == ".dart" and not line.lstrip().startswith("@"):
                if (name := _owner("\n".join(lines[max(0, n - 400) : n - 1] + [line[: m.start()]]))) is None:
                    continue
            elif ext in _JS or ext == ".rb":
                if ext in _JS and m[0].endswith("(") and not re.match(r"\s*['\"`]", near[m.end() :]):
                    continue  # the next line begins with a condition
                got = re.search(r"""(['"`])((?:\\.|(?!\1)[^\\\n]){1,400})\1""", near[m.start() :])
                name = got[2] if got else ""
            else:
                got = re.search(r"\b(def|class|fun|void|Task|fn) (\w+)", near)
                name = got[2] if got else ""
            out.append([n, what, name])
            break
    if ext == ".go":
        out += [[text.count("\n", 0, m.start()) + 1, "off", m[1]] for m in _GO_OFF.finditer(text)]
    return out


def _hangs(lines: list[str], n: int) -> bool:
    """Is this line inside an “if”, “else” or the like? By the layout: the lines above it that begin further to the left."""

    def inset(line: str) -> int:
        return len(line) - len(line.lstrip())

    left = inset(lines[n - 1])
    for line in reversed(lines[max(0, n - 1500) : n - 1]):
        if left == 0:
            break
        if line.strip() and inset(line) < left:
            left = inset(line)
            if re.match(r"\s*(?:\}\s*)?(?:if|else|elif|elsif|unless|switch|case|when|catch|except)\b", line):
                return True
    return False


_QUIET = re.compile(r"""//[^\n]*|'{3}[\s\S]*?'{3}|"{3}[\s\S]*?"{3}|'(?:\\.|[^'\\\n])*'|"(?:\\.|[^"\\\n])*["]""")


def _owner(before: str) -> str | None:
    """Dart: the name of the test that a “skip:” belongs to, from what stands before it. None when it belongs to something else."""
    bare, depth = _QUIET.sub(lambda m: re.sub(r"[^\n]", "_", m[0]), before), 0
    for at in range(len(bare) - 1, -1, -1):
        c = bare[at]
        if c in ")]}":
            depth += 1
        elif c in "([{":
            if depth == 0:
                if c != "(" or not re.search(r"(?:\w*[tT]est\w*|\w*[gG]roup)\s*$", bare[max(0, at - 60) : at]):
                    return None
                title = re.match(r"""\s*r?(['"])((?:\\.|(?!\1)[^\\\n]){1,400})\1""", before[at + 1 : at + 1000])
                return title[2] if title else ""
            depth -= 1
    return None


def deep(text: str) -> int:
    """How many steps in the deepest tenth of its lines begins: a measure of how much a reader has to keep in mind."""
    insets = [len(line) - len(line.lstrip()) for line in text.expandtabs(4).split("\n") if line.strip()]
    steps = Counter(b - a for a, b in zip(insets, insets[1:]) if b - a > 1)
    step = steps.most_common(1)[0][0] if steps else 4
    return sorted(insets)[int(len(insets) * 0.9)] // step if insets else 0


def once(e: dict, now: float) -> str:
    """Why this tool looks like a script for one job that is done. Nothing when it does not."""
    # A document, a test, or a list of all files that names it does not start it. Anything else may, such as a crontab.
    if (
        e["kind"] != "tool"
        or e["calls"]
        or e["hooks"]
        or set(e["used"]) - {"docs", "told", "test", "list"}
        or not e["last"]
        or now - e["last"] < OLD
        or e["times"] >= FEW
    ):
        return ""
    *above, name = e["path"].split("/")
    if _FOUND & {x.lower() for x in above}:
        return ""
    name = re.sub(r"(?<=[a-z])(?=[A-Z])", "-", name.rsplit(".", 1)[0])
    if m := _ONCE_NAME.search(name) or _MAYBE_NAME.search(name):
        return f"Its name has “{m[0].strip('-_.')}”"
    m = _ONCE_SAYS.search(f"{e['does']}\n{e['words'].get('more', '')[:600]}")
    return f"It says “{m[0].strip(' ,')}”" if m else ""


def gather(
    items: list[dict],
    seen: list[dict],
    repos: list[dict],
    now: float,
    idle: Sequence[dict] = (),
    carried: Sequence[dict] = (),
) -> dict:
    """items: the list of tools. seen: the facts of each file, with its repo, path, last, and how often it changed in a year. idle: code that nobody uses."""
    done = [
        {
            "repo": e["repo"],
            "path": e["path"],
            "does": e["does"],
            "last": e["last"],
            "lines": e["lines"],
            "why": why,
            "docs": e["used"].get("docs", 0) + e["used"].get("told", 0),
            "tests": e["used"].get("test", 0),
        }
        for e in items
        if (why := once(e, now))
    ]

    def some(kind: str) -> list[dict]:
        return [{"repo": f["repo"], "path": f["path"], "last": f["last"], "at": f[kind]} for f in seen if kind in f]

    def shaped(
        kind: str,
    ) -> list[dict]:  # with what it takes to say which matter the most: those in the product, where people work
        return [
            x | {"year": f["year"], "script": f["role"] == "tool"}
            for x, f in zip(some(kind), (f for f in seen if kind in f))
        ]

    busy = [
        {k: f[k] for k in ("repo", "path", "last", "lines", "year", "deep")}
        for f in seen
        if f["year"] >= OFTEN and f["lines"] >= LONG
    ]
    busy.sort(key=lambda f: (-f["year"] * f["lines"], f["path"]))
    first = Counter()
    busy = [f for f in busy if (first.update([f["repo"]]) or first[f["repo"]] <= WORST)]
    hush = [{k: v for k, v in f.items() if k != "at"} | {"n": f["at"][0], "whole": f["at"][1]} for f in some("hush")]
    idle = sorted(idle, key=lambda x: (x["kind"] != "file", -x["all"], x["path"], x["line"]))
    return {
        "unused": [x for x in idle if x["by"] == "nobody"],
        "tested": [x for x in idle if x["by"] == "tests"],
        "offered": [x for x in idle if x["by"] == "others"],
        "carried": [*carried],
        "silent": sorted(shaped("silent"), key=lambda f: (f["script"], -weight(f), f["path"])),
        "tangle": sorted(
            shaped("tangle"), key=lambda f: (f["script"], -f["at"][0][3] * (2 + f["year"]) ** 0.5, f["path"])
        ),
        "loose": sorted(
            (f for f in shaped("loose") if not f["script"]), key=lambda f: (-len(f["at"]), f["path"])
        ),  # in a script it hardly matters
        "done": sorted(done, key=lambda e: (e["last"], e["path"])),
        "off": sorted(some("off"), key=lambda f: (all(x[1] != "only" for x in f["at"]), f["last"], f["path"])),
        "busy": busy,
        "later": sorted(some("later"), key=lambda f: (all(x[1] == "TODO" for x in f["at"]), f["last"], f["path"])),
        "hush": sorted(hush, key=lambda f: (not f["whole"], -f["n"], f["path"])),
    }


def weight(f: dict) -> float:
    """How much the hidden errors of a file matter: how many, whether at least a log has them, and how often people work there."""
    return sum(1 if x[1] == "log" else 3 for x in f["at"]) * (2 + f["year"]) ** 0.5


def totals(found: dict) -> dict[str, int]:
    return (
        {"unused": len(found["unused"]), "tested": len(found["tested"]), "offered": len(found["offered"])}
        | {k: sum(len(f["at"]) for f in found[k]) for k in ("silent", "tangle", "loose")}
        | {
            "carried": len(found["carried"]),
            "done": len(found["done"]),
            "off": sum(len(f["at"]) for f in found["off"]),
            "busy": len(found["busy"]),
            "later": sum(len(f["at"]) for f in found["later"]),
            "hush": sum(f["n"] for f in found["hush"]),
        }
    )


def keep(
    items: list[dict],
    seen: list[dict],
    repos: list[dict],
    skipped: list[str],
    at: float,
    idle: list[dict],
    checks: list[dict],
    spared: Sequence[dict] = (),
    carried: Sequence[dict] = (),
) -> dict[str, int]:
    """Save it, with one note a day of how much there was, so that a person sees whether it grows."""
    found = gather(items, seen, repos, at, idle, carried)
    of = sorted(f"{os.path.normcase(r['path'])} {r['version']}" for r in repos)
    count, today = totals(found), time.strftime("%Y-%m-%d", time.localtime(at))
    past = [x for x in work.load("debt-past", []) if x["day"] != today or x["of"] != of][-400:]
    before = next(
        (x for x in past if x["of"] == of and at - x["at"] <= 31 * DAY), None
    )  # the first one of the last month
    work.save("debt-past", [*past, {"day": today, "at": at, "of": of, "count": count}])
    work.save(
        "debt",
        {
            "at": at,
            "repos": repos,
            "skipped": skipped,
            "checks": checks,
            "count": count,
            "before": before and {"at": before["at"], "count": before["count"]},
            "spared": spared,
        }
        | found,
    )
    return count
