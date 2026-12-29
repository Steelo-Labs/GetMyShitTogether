"""What other checks found, in one place: ESLint, TypeScript, Dart, Semgrep, Stryker, Knip, Ruff, mypy, and anything that writes SARIF.

It starts none of them. A person or a build runs a check, and gives its report here. For each repository it says which checks are set up
in it, and how to make a report of each. A check without a report is “not here yet”, and never “nothing found”.
"""

from __future__ import annotations

import json
import ntpath
import os
import re
import time
from collections import Counter, defaultdict
from collections.abc import Callable
from urllib.parse import unquote

from . import git, work

MOST = 64 << 20  # bytes of one report
LEVELS = ("error", "warning", "note")

# How each check is set up in a repository, and the command that makes a report of it.
_SET: list[tuple[str, re.Pattern, str]] = [
    ("ESLint", re.compile(r"^(eslint\.config\.\w+|\.eslintrc(\.\w+)?)$"), "npx eslint . -f json -o eslint-report.json"),
    ("TypeScript", re.compile(r"^tsconfig\.json$"), "npx tsc --noEmit --pretty false --diagnostics > tsc-report.txt"),
    ("Dart", re.compile(r"^analysis_options\.yaml$"), "dart analyze --format=json > dart-report.json"),
    (
        "Stryker",
        re.compile(r"^(stryker\.conf(ig)?\.\w+|\.stryker\.conf(ig)?\.\w+)$"),
        "npx stryker run --reporters json",
    ),
    ("Knip", re.compile(r"^\.?knip\.(jsonc?|ts|js)$"), "npx knip --reporter json > knip-report.json"),
    ("Ruff", re.compile(r"^\.?ruff\.toml$"), "ruff check --output-format json -o ruff-report.json"),
    ("mypy", re.compile(r"^\.?mypy\.ini$"), "mypy . > mypy-report.txt"),
]


_IN_TEXT = [
    ("Ruff", re.compile(r"(^|/)pyproject\.toml$"), "[tool.ruff", "ruff check --output-format json -o ruff-report.json"),
    ("mypy", re.compile(r"(^|/)pyproject\.toml$"), "[tool.mypy", "mypy . > mypy-report.txt"),
    (
        "Semgrep",
        re.compile(r"semgrep[^\n]*\.ya?ml$"),
        "\nrules:",
        "semgrep scan --config {} --sarif -o semgrep-report.sarif",
    ),
]


def tells(path: str) -> bool:
    """Can only the text of this file say whether a check is set up?"""
    return any(name.search(path) for _, name, _, _ in _IN_TEXT)


def setups(paths: list[str], told: dict[str, str]) -> list[dict]:
    """The checks that a repository has, each at the place nearest to its top. told: the text of the files that tells() picks."""
    found: dict[str, tuple[int, str, str]] = {}

    def add(tool: str, folder: str, run: str) -> None:
        at = (folder.count("/") + 1 if folder else 0, folder, run)
        found[tool] = min(found.get(tool, at), at)

    for path in paths:
        parts = path.split("/")
        for tool, name, run in _SET:
            if name.match(parts[-1]) and not work.ASIDE & set(parts[:-1]):
                add(tool, "/".join(parts[:-1]), run)
    for path, text in sorted(told.items()):
        for tool, name, mark, run in _IN_TEXT:
            if name.search(path) and mark in "\n" + text and not work.ASIDE & set(path.split("/")):
                add(tool, "" if tool == "Semgrep" else os.path.dirname(path), run.format(path))
    return [{"tool": tool, "folder": folder, "run": run} for tool, (_, folder, run) in sorted(found.items())]


# ---- reading a report ----


def _level(x: object) -> str:
    x = str(x).lower()
    return (
        "error"
        if x in ("error", "2", "critical", "high", "fatal", "blocker")
        else "warning"
        if x in ("warning", "1", "medium", "warn", "convention", "refactor")
        else "note"
    )


def _number(x: object) -> int:
    try:
        return max(0, int(x))  # type: ignore[call-overload]
    except (TypeError, ValueError, OverflowError):
        return 0


def _sarif(d: dict) -> tuple[str, list[tuple], dict]:
    tool, out, more = "", [], {}
    for run in d.get("runs", []):
        driver = run.get("tool", {}).get("driver", {})
        tool = tool or str(driver.get("name", ""))
        rules = {
            r.get("id"): r.get("defaultConfiguration", {}).get("level", "warning") for r in driver.get("rules", [])
        }
        if any(
            x.get("executionSuccessful") is False
            or any(y.get("level") == "error" for y in x.get("toolExecutionNotifications", []))
            for x in run.get("invocations", [])
        ):
            more["partial"] = True
        for from_ in run.get("versionControlProvenance", []):
            more.setdefault("commit", str(from_.get("revisionId", ""))[:40])
        for r in run.get("results", []):
            if r.get("kind", "fail") not in ("fail", "review", "open"):
                continue
            at = (r.get("locations") or [{}])[0].get("physicalLocation") or {}
            path = unquote(str(at.get("artifactLocation", {}).get("uri", "")))
            if any(
                s.get("status", "accepted") == "accepted" for s in r.get("suppressions") or []
            ):  # somebody said that this one is fine
                more["allowed"] = more.get("allowed", 0) + 1
                more.setdefault("looked", []).append(path)
                continue
            rule = str(r.get("ruleId") or (r.get("rule") or {}).get("id") or "")
            out.append(
                (
                    path,
                    _number(at.get("region", {}).get("startLine")),
                    rule,
                    _level(r.get("level") or rules.get(rule, "warning")),
                    str(r.get("message", {}).get("text", "")),
                )
            )
    if not d["runs"]:
        more["partial"] = True
    return tool or "SARIF", out, more


def _stryker(d: dict) -> tuple[str, list[tuple], dict]:
    out, seen = [], Counter()
    for path, f in d["files"].items():
        for m in f.get("mutants", []):
            seen[m.get("status")] += 1
            if m.get("status") in ("Survived", "NoCoverage"):
                bare = m["status"] == "NoCoverage"
                out.append(
                    (
                        path,
                        _number(m.get("location", {}).get("start", {}).get("line")),
                        str(m.get("mutatorName", "")),
                        "note" if bare else "warning",
                        "No test runs this line" if bare else "Tests still pass when this line is changed",
                    )
                )
    caught = seen["Killed"] + seen["Timeout"]
    return "Stryker", out, {"score": round(100 * caught / (caught + len(out)))} if caught + len(out) else {}


def _knip(d: dict) -> tuple[str, list[tuple], dict]:
    out = [(str(f), 0, "files", "warning", "Nothing brings this file in") for f in d.get("files", [])]
    for one in d["issues"]:
        for kind, some in one.items():
            if kind in ("file", "owners") or not isinstance(some, (list, dict)):
                continue
            if isinstance(some, dict):  # the members of each type
                some = [y for x in some.values() if isinstance(x, list) for y in x]
            out += [
                (str(one.get("file", "")), _number(x.get("line")), kind, "warning", str(x.get("name", "")))
                for y in some
                for x in (y if isinstance(y, list) else [y])
                if isinstance(x, dict)
            ]
    return "Knip", out, {}


_LINES = [  # reports in plain text: one finding on each line
    (
        "TypeScript",
        re.compile(
            r"^(?P<path>[^\n(]{1,300}?)\((?P<line>\d+),\d+\): (?P<level>error|warning) (?P<rule>TS\d+): (?P<text>.*)$",
            re.M,
        ),
    ),
    (
        "TypeScript",
        re.compile(
            r"^(?P<path>[^\n:]{1,300}\.[cm]?[jt]sx?):(?P<line>\d+):\d+ - (?P<level>error|warning) (?P<rule>TS\d+): (?P<text>.*)$",
            re.M,
        ),
    ),
    (
        "Dart",
        re.compile(
            r"^(?P<level>ERROR|WARNING|INFO)\|\w+\|(?P<rule>\w+)\|(?P<path>[^|\n]{1,400})\|(?P<line>\d+)\|\d+\|\d+\|(?P<text>.*)$",
            re.M,
        ),
    ),
    (
        "Dart",
        re.compile(
            r"^[ \t]*(?P<level>error|warning|info)[ \t]+[•-][ \t]+(?P<text>[^\n]{1,900}?)\s+[•-]\s+(?P<path>[^\s:][^\n:]{0,300}\.dart):(?P<line>\d+):\d+\s+[•-]\s+(?P<rule>\w+)",
            re.M,
        ),
    ),
    (
        "Dart",
        re.compile(
            r"^[ \t]*(?P<level>error|warning|info)[ \t]+[•-][ \t]+(?P<path>[^\s:][^\n:]{0,300}\.dart):(?P<line>\d+):\d+\s+[•-]\s+(?P<text>[^\n]{1,900}?)\s+[•-]\s+(?P<rule>\w+)",
            re.M,
        ),
    ),
    (
        "mypy",
        re.compile(
            r"^(?P<path>[^\n:]{1,300}\.pyi?):(?P<line>\d+)(?::\d+)?: (?P<level>error|warning): (?P<text>.*?)(?:  \[(?P<rule>[\w-]+)\])?$",
            re.M,
        ),
    ),
]
# What they say when they found nothing. TypeScript says nothing at all then, unless it is asked how long it took.
_FAILED = re.compile(r"^error TS\d+: ", re.M)  # about the settings, and not about a file
_CLEAN = [
    ("TypeScript", re.compile(r"^Files:\s+\d+[\s\S]*^Total time:", re.M)),
    ("Dart", re.compile(r"^No issues found", re.M)),
    ("mypy", re.compile(r"^Success: no issues found", re.M)),
]


def parse(text: str) -> tuple[str, list[tuple], dict] | None:
    """(the check, [(file, line, rule, level, what it says)], more about it), or None when this is no report that can be read here."""
    try:
        d = json.loads(text)
    except (ValueError, RecursionError):
        for tool, rule in _LINES:
            if some := [
                (m["path"].strip(), int(m["line"]), m["rule"] or "", _level(m["level"]), m["text"])
                for m in rule.finditer(text)
            ]:
                return tool, some, {"partial": True} if tool == "TypeScript" and _FAILED.search(text) else {}
        if _FAILED.search(text):
            return "TypeScript", [], {"partial": True}
        return next(((tool, [], {}) for tool, says in _CLEAN if says.search(text)), None)
    try:
        if isinstance(d, dict):
            if "runs" in d:
                return _sarif(d)
            if "diagnostics" in d:
                return (
                    "Dart",
                    [
                        (
                            x["location"]["file"],
                            _number(x["location"].get("range", {}).get("start", {}).get("line")),
                            x["code"],
                            _level(x["severity"]),
                            x["problemMessage"],
                        )
                        for x in d["diagnostics"]
                    ],
                    {},
                )
            if "results" in d and "errors" in d:
                return (
                    "Semgrep",
                    [
                        (
                            x["path"],
                            _number(x["start"]["line"]),
                            x["check_id"].rsplit(".", 1)[-1],
                            _level(x["extra"]["severity"]),
                            x["extra"]["message"],
                        )
                        for x in d["results"]
                        if not x["extra"].get("is_ignored")
                    ],
                    {"partial": True} if d["errors"] else {},
                )
            if "files" in d and "schemaVersion" in d:
                return _stryker(d)
            if "issues" in d and isinstance(d["issues"], list):
                return _knip(d)
        elif d == []:
            return "Ruff", [], {"bare": True}  # so says Ruff when it found nothing
        elif isinstance(d, list) and all(isinstance(x, dict) for x in d):
            if d and all("filePath" in x and "messages" in x for x in d):
                return (
                    "ESLint",
                    [
                        (
                            x["filePath"],
                            _number(m.get("line")),
                            str(m.get("ruleId") or "could not be read"),
                            _level(m.get("severity")),
                            str(m.get("message", "")),
                        )
                        for x in d
                        for m in x["messages"]
                    ],
                    {
                        "looked": [x["filePath"] for x in d],
                        "allowed": sum(len(x.get("suppressedMessages", [])) for x in d),
                    },
                )
            if d and all("filename" in x and "code" in x for x in d):
                return (
                    "Ruff",
                    [
                        (x["filename"], _number(x["location"]["row"]), str(x["code"]), "warning", x["message"])
                        for x in d
                    ],
                    {},
                )
    except (KeyError, TypeError, AttributeError, IndexError):
        pass
    return None


# ---- which repository it is about ----


def place(paths: list[str], repos: list[tuple[str, list[str]]]) -> tuple[int, dict[str, str]] | None:
    """(which repository, {path in the report: path in the repository}). A report can come from another computer or from a folder
    inside a repository, so this goes by the ends of the paths: the start that brings most of them home is the right one."""
    want = {
        p: re.sub(r"^\./", "", re.sub(r"^file:/+(?=[A-Za-z]:)|^file://", "", p.replace("\\", "/")))
        for p in dict.fromkeys(paths)
        if p
    }
    votes: Counter = Counter()
    there = []
    for at, (_, files) in enumerate(repos):
        by_name, low = defaultdict(list), {f.lower(): f for f in files}
        there.append(low)
        for f in low:
            by_name[f.rsplit("/", 1)[-1]].append(f)
        for p in [*want.values()][:2000]:
            a = p.lower().split("/")
            for f in by_name.get(a[-1], ())[:200]:
                b, k = f.split("/"), 1
                while k < min(len(a), len(b)) and a[-k - 1] == b[-k - 1]:
                    k += 1
                votes[at, "/".join(a[:-k]), "/".join(b[:-k])] += 1
    for (at, head, front), n in sorted(votes.items(), key=lambda v: (-v[1], v[0]))[:1]:
        out = {}
        for p, x in want.items():
            if not head or x.lower().startswith(head + "/"):
                x = x[len(head) + 1 :] if head else x
                out[p] = there[at].get((f"{front}/{x}" if front else x).lower(), "")
        if 2 * n >= min(len(want), 2000) or 2 * sum(map(bool, out.values())) >= len(want):
            return at, out
    return None


def add(
    name: str,
    raw: bytes,
    made: float,
    repos: list[dict],
    clean: Callable[[str], str],
    checks: list[dict] = [],  # noqa: B006
    of: str = "",
) -> dict:
    """Take one report in. repos: as in the list of a person. clean: takes out what could be a key. checks: which checks are set up where.
    of: the repository that a person said it is about, for a report that names no file."""
    bad = ValueError(
        f"{name} is not a report that can be read here. It reads the reports of ESLint, TypeScript, Dart, Semgrep, Stryker, Knip, Ruff and mypy, and every SARIF file."
    )
    text = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig", "replace")
    got = parse(text)
    if not got or not all(isinstance(x[0], str) and isinstance(x[2], str) and isinstance(x[4], str) for x in got[1]):
        raise bad
    tool, some, more = got
    looked = [x for x in more.pop("looked", []) if isinstance(x, str)]
    if more.pop("bare", False) and not any(
        c["tool"] == "Ruff" and of in ("", repos[c["repo"]]["path"]) for c in checks
    ):
        raise bad
    if more.get("partial") and not some:
        raise ValueError(
            f"{tool} could not look at everything, says its own report ({name}). So nothing is known of what it would find."
        )
    files = []
    for r in repos:
        if of and r["path"] != of:  # a person said which one
            files.append((r["path"], []))
            continue
        try:
            files.append((r["path"], [p for p, _, _ in git.files(r["path"], r["version"])]))
        except ValueError:
            files.append((r["path"], []))
    home = place([x[0] for x in some] or looked, files)
    if not home and not (some or looked):  # it found nothing, so it names nothing
        can = [i for i, r in enumerate(repos) if r["path"] == of] or [
            i
            for i in range(len(repos))
            if len(repos) == 1 or any(c["repo"] == i and c["tool"].lower() in tool.lower() for c in checks)
        ]
        home = (can[0], {}) if len(can) == 1 else None
    if not home:
        raise ValueError(
            f"{name} is about files that are not in {os.path.basename(of)}."
            if of and (some or looked)
            else f"{name} is about files that are in none of your repositories here."
            if some or looked
            else f"{name} found nothing, and does not say in which repository it looked. Add it at the name of the check there."
        )
    at, where = home
    rules: dict[tuple[str, str], dict] = {}
    count, gone, inside = Counter(), 0, set()
    for path, line, rule, level, says in some:
        if not (path := where.get(path, "")):
            gone += 1
            continue
        count[level] += 1
        inside.add(path)
        r = rules.setdefault(
            (rule, level),
            {
                "rule": clean(rule)[:120],
                "level": level,
                "n": 0,
                "says": clean(re.sub(r"\s+", " ", says))[:240],
                "where": Counter(),
            },
        )
        r["n"] += 1
        r["where"][path, line] += 1
    out = []
    for r in sorted(rules.values(), key=lambda r: (LEVELS.index(r["level"]), -r["n"], r["rule"])):
        in_file = Counter(p for p, _ in r["where"])  # the files that have it the most
        out.append(
            r
            | {
                "files": len(in_file),
                "where": [list(x) for x in sorted(r["where"], key=lambda x: (-in_file[x[0]], x))[:40]],
            }
        )
    one = {
        "tool": tool,
        "file": ntpath.basename(name),
        "repo": repos[at]["path"],
        "at": min(made, time.time()),
        "count": dict(count),
        "files": len(inside),
        "gone": gone,
        "rules": out[:200],
    } | more
    # A newer report of the same check takes the place of the older one, unless it has another name: two parts of one project can have one each.
    work.save(
        "reports",
        [
            *(
                x
                for x in work.load("reports", [])
                if (x["tool"], x["file"], x["repo"]) != (one["tool"], one["file"], one["repo"])
            ),
            one,
        ][-60:],
    )
    return one


def drop(tool: str, file: str, repo: str) -> None:
    """Take it off the list. The report itself stays where it is."""
    work.save(
        "reports", [x for x in work.load("reports", []) if (x["tool"], x["file"], x["repo"]) != (tool, file, repo)]
    )


def shown(found: dict) -> dict:
    """For each repository that was read: the reports there are, and the checks without one."""
    out = {"here": [], "missing": []}
    for i, r in enumerate(found["repos"]):
        mine = [x for x in work.load("reports", []) if os.path.normcase(x["repo"]) == os.path.normcase(r["path"])]
        out["here"] += [x | {"repo": i, "old": x["at"] < r.get("last", 0)} for x in mine]
        have = {x["tool"].lower() for x in mine}
        out["missing"] += [
            c | {"repo": i}
            for c in found.get("checks", [])
            if c["repo"] == i and not any(c["tool"].lower() in h for h in have)
        ]
    out["here"].sort(key=lambda x: (x["repo"], -x["count"].get("error", 0), x["tool"]))
    return out
