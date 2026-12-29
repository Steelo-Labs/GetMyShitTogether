"""The front door of a repository: the few commands that people type every day, by the job they do, out of the hundreds that are there.

It goes by what is used: what the documents name, what the checks run, what other commands start. It follows each command into the scripts that it
starts and says what it can do to things that are live, or that it may take away. When it cannot tell, it says that. No mark is no promise.
It reads what was committed, through git, and changes nothing. What it prints, somebody can put in a file.
"""

from __future__ import annotations

import json
import os
import posixpath
import re
import time
from collections import Counter, defaultdict
from collections.abc import Callable

from . import debt, git, tools, work
from .scan import Cancelled, Progress

MOST = 20  # commands at the front door. What a person can take in, and what an agent can read each time
EACH = 4  # of one job
JOBS = [
    ("Set up", "install setup bootstrap init prepare env doctor onboard login configure"),
    ("Start", "start dev serve run watch up emulator emulators emu server open storybook preview menu shell"),
    (
        "Check",
        "test tests lint check typecheck types verify validate gate audit format fmt analyze analyse ci smoke coverage e2e unit safety ready",
    ),
    ("Build", "build compile bundle generate gen codegen package make icons"),
    ("Release", "deploy release publish ship rollback promote submit version bump changelog"),
    ("Data", "seed migrate migration backup restore import export db database backfill sync fetch"),
    ("Look at", "logs log status list show report find monitor cost census budget stats inspect help commands"),
    ("Clean up", "clean clear reset prune kill stop down purge"),
]
_JOB = {w: title for title, some in JOBS for w in some.split()}
USUAL = {
    "install",
    "setup",
    "start",
    "dev",
    "serve",
    "test",
    "lint",
    "typecheck",
    "check",
    "format",
    "build",
    "deploy",
    "clean",
    "seed",
    "migrate",
    "logs",
    "release",
    "bench",
    "bootstrap",
    "gate",
    "verify",
    "ci",
    "watch",
    "emulators",
    "e2e",
    "help",
}
FIRST = {
    "readme.md",
    "agents.md",
    "claude.md",
    "contributing.md",
    "gemini.md",
}  # what a new person, or an agent, reads first
_ASKS = re.compile(
    r"(?:\$[({]MAKE[)}]|\b(?:npm|pnpm|yarn|bun|make|just|task|composer|poe|pdm|melos))[ \t]+(?:(?:(?:workspace|--filter|-F|--workspace|-C|--dir|--prefix|--cwd)[ \t]+(?P<at>[^\s-]\S*)|run|exec|--?[\w-]+(?:=\S+)?)[ \t]+)*(?P<name>[A-Za-z][\w:./-]*\w)"
)
_MANY = re.compile(
    r"\b(?:run-[sp]|npm-run-all2?|turbo(?:[ \t]+run)?|concurrently)[ \t]+([^\n;&|]+)"
)  # these start several at once
# Between these and what comes after there is no end of a command, so it is only said: echo "then git push"
_SAID = re.compile(
    r"""\b(?:echo|print|printf|console\.\w+|Write-\w+)\b(?:"[^"\n]*"|'[^'\n]*'|`[^`\n]*`|[^\n;|&"'`])*(?:"[^"\n]*|'[^'\n]*|`[^`\n]*)?$"""
)
_FED = re.compile(
    r"\|\s*(?:sudo\s+)?(?:(?:ba|z)?sh|psql|mysql|sqlite3|sqlcmd|xargs|iex|Invoke-Expression)\b"
)  # what is said goes to somebody who does it
_CALLS = re.compile(
    r"\b(?:exec\w*|spawn\w*|system|popen|check_call|check_output|subprocess\.\w+)\s*\(|\$`", re.I
)  # in a language that is no shell
SHELLS = {".sh", ".bash", ".zsh", ".ps1", ".bat", ".cmd"}
_LINES = re.compile(r"^\s*(?://|\*|#|/\*|REM\b|::)", re.I)
LIVE = re.compile(r"""(?ix) \bfirebase\b[^\n;|&]{0,80}\bdeploy\b | \bwrangler\b[^\n;|&]{0,40}\b(?:deploy|publish)\b | \b(?:npm|pnpm|yarn|bun|cargo|poetry|uv|twine|gem|dart[ ]pub|flutter[ ]pub)(?:[ ]+-[\w-]+(?:[= ][^\s;|&]+)?){0,4}[ ]+(?:publish|upload|push)\b | \bgit(?:[ ]+-[cC][ ]+\S+){0,4}[ ]+push\b
    | \bterraform(?:[ ]+-\S+){0,4}[ ]+(?:apply|destroy)\b | \bkubectl(?:[ ]+-[\w-]+(?:[= ][^\s;|&]+)?){0,4}[ ]+(?:apply|delete|rollout|scale)\b | \bhelm(?:[ ]+-[\w-]+(?:[= ][^\s;|&]+)?){0,4}[ ]+(?:install|upgrade|uninstall)\b | \bdocker[ ]+push\b | \bgh[ ]+release[ ]+(?:create|upload|delete|edit)\b
    | \bgcloud\b[^\n;|&]{0,120}\b(?:deploy|update|delete|create|set-iam-policy|add-iam-policy-binding|remove-iam-policy-binding)\b | \baws[ ]+[\w-]+[ ]+(?:deploy|delete|put|create|update|sync)[\w-]* | \bvercel\b[^\n;|&]{0,40}--prod\b
    | \b(?:netlify|serverless|sls|fly|flyctl|cdk|pulumi)[ ]+(?:deploy|up|remove|destroy)\b | \bshorebird[ ]+(?:release|patch)\b | \bfastlane\b | \beas[ ]+(?:build|submit|update)\b | \bsupabase[ ]+db[ ]+push\b | \bprisma[ ]+migrate[ ]+deploy\b""")
TAKES = re.compile(r"""(?ix) \brm[ ]+-\w*[rf] | \brimraf\b | \brd[ ]+/s | \brmdir[ ]+/s | \bRemove-Item\b | \bshutil\.rm\w+ | \bfs(?:\.promises)?\.rm(?:Sync)?\( | \bgit(?:[ ]+-[cC][ ]+\S+){0,4}[ ]+(?:clean[ ]+-\w*f | reset[ ]+--hard)
    | \bDROP[ ]+(?:TABLE|DATABASE|SCHEMA)\b | \bDELETE[ ]+FROM\b | \bTRUNCATE[ ]+TABLE\b | \bfirestore:delete\b | \bdocker[ ]+(?:system|volume|image)[ ]+(?:prune|rm)\b | \bprisma[ ]+migrate[ ]+reset\b | \bflushall\b""")
_SHELL = re.compile(
    r"\b(?:curl|wget|iwr|irm|Invoke-WebRequest)\b[^\n;&]{0,200}\|\s*(?:(?:ba|z)?sh|iex|Invoke-Expression)\b", re.I
)  # it runs what nobody can read here
_BLIND = re.compile(
    _SHELL.pattern + r"|(?:^|&&)\s*[\"']?\$\{?\w+\}?[\"']?(?=\s+[^=\s]|$)", re.I
)  # in a script a line may well begin with a $
_ITS_OWN = re.compile(
    r"\bte?mp\b|\bte?mp[-_]?dir|mktemp|\bEnv:(?!TE?MP)", re.I
)  # it takes away what it made itself, or only a setting
_NO_THING = re.compile(
    r"-\S*|/[sq]|\W*(?:\w+[=:]|true|false)\W*|\w+=\S*|\d?>\S*|SilentlyContinue|Stop|Ignore|EXIT", re.I
)  # words after a command that are not what it takes away
_ALIVE = re.compile(r"prod(?!uc)\w*|production|live|mainnet")
# npm starts these by itself, at an install or when a package goes out. And pre… and post… of another one, see _free_name
BY_ITSELF = {
    "install",
    "preinstall",
    "postinstall",
    "prepare",
    "preprepare",
    "postprepare",
    "prepublish",
    "prepublishonly",
    "publish",
    "postpublish",
    "prepack",
    "pack",
    "postpack",
    "version",
    "preversion",
    "postversion",
    "dependencies",
    "uninstall",
    "preuninstall",
    "postuninstall",
    "restart",
    "shrinkwrap",
}
SAYS = {
    "live": "may change what is live",
    "takes": "may take things away",
    "blind": "starts something that cannot be read here",
}
WITH = {
    ".py": "python",
    ".sh": "bash",
    ".bash": "bash",
    ".zsh": "zsh",
    ".ps1": "pwsh",
    ".js": "node",
    ".mjs": "node",
    ".cjs": "node",
    ".ts": "npx tsx",
    ".mts": "npx tsx",
    ".dart": "dart run",
    ".rb": "ruby",
    ".go": "go run",
    ".pl": "perl",
    ".lua": "lua",
}
AS = {"md": "COMMANDS.md", "package.json": "package.json", "make": "Makefile", "just": "justfile"}


def job(name: str) -> str:
    """The first word that stands for one. “test:deploy” tests, and “deploy:check” is about a deploy. “run” and “make” say little when there is another word."""
    some = [w for w in (x.lower() for x in work._SPLIT.findall(name)) if w in _JOB]
    return next(
        (_JOB[w] for w in some if w not in ("run", "make")),
        _JOB[some[0]] if some and name.lower() == some[0] else "Other",
    )


def _starts(path: str, ext: str, text: str) -> bool:
    """Is it made to be started, or only to be brought in by others?"""
    if ext in tools.STARTS or text.startswith("#!"):
        return True
    if ext == ".py":
        return "__main__" in text
    if ext == ".dart":
        return bool(re.search(r"^(?:Future<void>|void)?\s*main\(", text, re.M))
    return ext in WITH and (
        "process.argv" in text or not re.search(r"^\s*(?:export\b|module\.exports|exports\.)", text, re.M)
    )


def _needs(e: dict) -> set[str]:
    """The other commands of the same file that come with this one: what a Makefile or a justfile names after the colon, what a Taskfile calls, and what npm starts before and after it."""
    file, runs = e["path"].rsplit("/", 1)[-1].lower(), e["runs"]
    if file == "package.json":
        return {f"pre{e['name']}", f"post{e['name']}"}
    if file == "composer.json":
        return set(re.findall(r"@([\w:-]+)", runs)) | {f"pre-{e['name']}-cmd", f"post-{e['name']}-cmd"}
    if file.startswith("taskfile"):
        some = re.findall(r"\btask:\s*[\"']?([\w:.-]+)", runs)
        for m in re.finditer(r"\bdeps:[ \t]*(\[[^\]]*\]|(?:\n[ \t]*-[^\n]*)+)", runs):
            some += re.findall(r"[\w:.-]*\w", m[1])
        return set(some)
    if file == "pyproject.toml":
        return set(re.findall(r"[\"']([\w:.-]+)[\"']", runs)) if re.search(r"^\[|sequence", runs) else set()
    return set(re.findall(r"[\w./-]*\w", e["after"]))


def _its_own(text: str, m: re.Match) -> bool:
    """Is all that this takes away something that it made itself?"""
    end = re.search(r"[;|&\n]", text[m.end() :])
    rest = text[m.end() : m.end() + end.start() if end else len(text)]
    if m[0].endswith("(") or rest.startswith("("):  # a call: what is before the first comma
        deep, first = 0, ""
        for c in rest.removeprefix("("):
            deep += (c == "(") - (c == ")")
            if deep < 0 or c == "," and not deep:
                break
            first += c
        return bool(_ITS_OWN.search(first))
    some = [w for w in re.split(r"[\s,]+", rest) if re.search(r"\w", w) and not _NO_THING.fullmatch(w)]
    return bool(some) and all(_ITS_OWN.search(w) for w in some)


def _spoken(text: str, m: re.Match) -> bool:
    """Is it only said, and not done?"""
    a, b = text.rfind("\n", 0, m.start()) + 1, text.find("\n", m.end())
    return bool(_SAID.search(text[max(a, m.start() - 400) : m.start()])) and not _FED.search(
        text[m.end() : b if b >= 0 else len(text)]
    )


def _risks(name: str, some: list[tuple[str, str]], lost: list[str]) -> list[dict]:
    """some: (where it stands, text). What it can do, each with the first line that shows it."""
    out: dict[str, dict] = {}
    for where, text in some:
        for what, r in (("live", LIVE), ("takes", TAKES), ("blind", _SHELL if where else _BLIND)):
            if what in out:
                continue
            for m in r.finditer(text):
                a = text.rfind("\n", 0, m.start()) + 1
                line = text[a : text.find("\n", m.end()) if "\n" in text[m.end() :] else len(text)]
                if where and _LINES.match(line) or _spoken(text, m):
                    continue  # it only speaks of it
                if what == "takes" and where and _its_own(text, m):
                    continue
                out[what] = {
                    "what": what,
                    "at": f"{where}:{text.count(chr(10), 0, m.start()) + 1}" if where else "",
                    "shows": tools.hush(re.sub(r"\s+", " ", m[0]))[:60],
                }
                break
    if "live" not in out and (
        word := next((w for w in (x.lower() for x in work._SPLIT.findall(name)) if _ALIVE.fullmatch(w)), "")
        or (job(name) == "Release" and name)
    ):
        out["live"] = {"what": "live", "at": "", "shows": f"by its name: {word}"}
    if "blind" not in out and lost:
        out["blind"] = {"what": "blind", "at": "", "shows": lost[0]}
    return [out[k] for k in SAYS if k in out]


def look(
    repo: str,
    version: str = "HEAD",
    most: int = MOST,
    progress: Progress = lambda **_: None,
    cancelled: Callable[[], bool] = lambda: False,
) -> dict:
    at = (git.ask(repo, "rev-parse", "--verify", "-q", git._named(version) + "^{commit}") or "").strip()
    if not at:
        raise ValueError(f"{repo} cannot be read with git at {version}.")
    began = time.time()
    every = [(p, b, os.path.splitext(p)[1].lower(), size) for p, b, size in git.files(repo, at)]
    there, base = {p for p, *_ in every}, {p.rsplit("/", 1)[-1] for p, *_ in every}
    want = [
        (p, b, e)
        for p, b, e, size in every
        if size < work.MOST
        and (e in work.TEXT | tools.SCRIPTS)
        and not tools._FOREIGN & set(p.lower().split("/")[:-1])
        and not work.MADE.search(p.lower())
        and (work._user(p, e) != "code" or work.role(p) == "tool" or "/" not in p)
        and (e != ".json" or p.endswith(("package.json", "composer.json")))
    ]
    texts: dict[str, str] = {}
    for i, ((path, _, _), raw) in enumerate(zip(want, git.read(repo, [w[1] for w in want]))):
        if i % 200 == 0:
            if cancelled():
                raise Cancelled
            progress(stage="Reading the commands", done=i, total=len(want), at=path)
        text = raw.decode("utf-8", "replace").replace("\r\n", "\n")
        if "\0" not in text[:4000]:
            texts[path] = text
    if any(p.startswith(".gitignore") for p in texts):
        there |= {
            f"{x}/"
            for x in (line.strip().strip("/") for line in texts.get(".gitignore", "").split("\n"))
            if re.fullmatch(r"[\w.-]+(/[\w.-]+)*", x)
        }

    items: list[dict] = []
    for path, text in texts.items():
        if work._user(path, "") != "ci" and not work.aside(path):
            after = _after(path, text)
            for name, runs, said in tools.commands(path, text):
                items.append(
                    {
                        "kind": "command",
                        "name": name,
                        "path": path,
                        "runs": runs,
                        "does": said,
                        "call": tools._call(path, name, text, there),
                        "after": after.get(name, ""),
                    }
                )
    scripts = {
        p: t
        for p, t in texts.items()
        if (e := os.path.splitext(p)[1].lower()) in tools.SCRIPTS and tools._kind(p, e, t) in ("tool", "hook")
    }
    by_name: dict[str, list[str]] = defaultdict(list)
    for p in scripts:
        by_name[p.rsplit("/", 1)[-1]].append(p)
    of: dict[str, list[int]] = defaultdict(list)
    for i, e in enumerate(items):
        of[e["name"]].append(i)

    def asked(text: str, path: str) -> set[int]:
        """The commands that this text names."""
        out = set()
        for n, to in {
            (m["name"].rstrip(".:"), (m["at"] or "").strip("\"'").rstrip("/").rpartition("/")[2])
            for m in _ASKS.finditer(text)
        }:
            if some := of.get(n):
                its = [i for i in some if to and posixpath.basename(posixpath.dirname(items[i]["path"])) == to]
                out |= set(
                    its
                    or (
                        some
                        if to
                        else [i for i in some if posixpath.dirname(items[i]["path"]) == posixpath.dirname(path)]
                        or [i for i in some if "/" not in items[i]["path"]]
                        or some
                    )
                )
        for m in _MANY.finditer(text):
            every = m[0].startswith("turbo")
            for w in (w.strip("\"'").removeprefix("npm:") for w in m[1].split()):
                some = [i for n in of if n.startswith(w[:-1]) for i in of[n]] if w.endswith(":*") else of.get(w, [])
                out |= set(
                    some
                    if every
                    else [i for i in some if posixpath.dirname(items[i]["path"]) == posixpath.dirname(path)]
                )
        return out

    def told_to(path: str, text: str) -> set[int]:
        """The commands that a script starts, and not those that it only speaks of."""
        shell, out = os.path.splitext(path)[1].lower() in SHELLS, set()
        for line in text.split("\n") if _ASKS.search(text) or _MANY.search(text) else []:
            if (
                (m := _ASKS.search(line) or _MANY.search(line))
                and not _LINES.match(line)
                and (shell or _CALLS.search(line[: m.start()]))
                and not (shell and _spoken(line, m))
            ):
                out |= asked(line, path)
        return out

    # What each one starts, all the way down.
    beside = {(e["path"], e["name"]): i for i, e in enumerate(items)}
    first: list[tuple[set[int], list[str]]] = [
        (
            (asked(e["runs"], e["path"]) | {beside[e["path"], n] for n in _needs(e) if (e["path"], n) in beside}) - {i},
            tools._runs(e["runs"], by_name, e["path"]),
        )
        for i, e in enumerate(items)
    ]
    called = Counter(p for _, some in first for p in some)
    deeper = {
        p: tools._runs("\n".join(x for x in t.split("\n") if not _LINES.match(x)), by_name, p)
        if os.path.splitext(p)[1].lower() in SHELLS
        else []
        for p, t in scripts.items()
    }

    calls = {p: told_to(p, t) for p, t in scripts.items()}

    def reach(some: set[int], files: list[str]) -> tuple[set[int], list[str]]:
        seen, todo, done = set(some), sorted(some), dict.fromkeys(files)
        rest = list(done)
        while todo or rest:
            if todo:
                more, its = first[todo.pop()]
            else:
                p = rest.pop(0)
                more, its = calls.get(p, set()), deeper.get(p, [])
            todo += sorted(more - seen)
            seen |= more
            rest += [q for q in dict.fromkeys(its) if q not in done]
            done |= dict.fromkeys(its)
        return seen, list(done)

    used = [Counter() for _ in items]
    fronts = [0] * len(items)
    told: dict[str, Counter] = defaultdict(Counter)
    front_of: Counter = Counter()
    wanted = work._wanted(list(scripts))
    for i, (path, text) in enumerate(texts.items()):
        if i % 100 == 0:
            if cancelled():
                raise Cancelled
            progress(stage="Looking which are used", done=i, total=len(texts), at=path)
        who, is_front = (
            work._user(path, os.path.splitext(path)[1].lower()),
            path.lower().rsplit("/", 1)[-1] in FIRST and path.count("/") <= 1,
        )
        if who != "run":
            for j in asked(text, path):
                used[j][who] += 1
                fronts[j] += is_front
        for p in work._mentions(path, text, os.path.splitext(path)[1].lower(), wanted):
            told[p][who] += 1
            front_of[p] += is_front
    for more, _ in first:
        for j in more:
            used[j]["run"] += 1

    past = git.story(repo, at)
    out = []
    for i, e in enumerate(items):
        inner, files = reach({i}, [])
        lost = tools._missing(e["runs"], there, base, e["path"])
        does = tools.hush(e["does"].split("\n")[0])
        if (
            not does and len(first[i][1]) == 1 and called[first[i][1][0]] <= 2
        ):  # one that many of them go through says nothing about this one
            p = first[i][1][0]
            does = tools.hush(tools.says(p, scripts[p], os.path.splitext(p)[1].lower())[0])
        out.append(
            {
                "kind": "command",
                "name": e["name"],
                "path": e["path"],
                "call": e["call"],
                "does": does[:198],
                "runs": tools.hush(re.sub(r"\s+", " ", e["runs"]))[:300],
                "starts": files[:6],
                "used": dict(used[i]),
                "front": fronts[i],
                "once": "",
                "last": past.get(e["path"], [0])[0],
                "risk": _risks(
                    e["name"],
                    [("", items[j]["runs"]) for j in sorted(inner)] + [(p, scripts[p]) for p in files if p in scripts],
                    lost,
                ),
            }
        )
    now = time.time()
    for p, text in scripts.items():
        ext = os.path.splitext(p)[1].lower()
        if p in called or tools._kind(p, ext, text) == "hook" or not _starts(p, ext, text) or work._user(p, "") == "ci":
            continue
        one, whole = tools.says(p, text, ext)
        name = p.rsplit("/", 1)[-1]
        last = past.get(p, [0])[0]
        inner, files = reach(set(), [p])
        out.append(
            {
                "kind": "script",
                "name": name,
                "path": p,
                "call": f"{WITH[ext]} {tools.quoted(p)}" if ext in WITH else tools.quoted(p),
                "does": tools.hush(one)[:198],
                "runs": "",
                "starts": files[1:7],
                "used": dict(told[p]),
                "front": front_of[p],
                "once": debt.once(
                    {
                        "kind": "tool",
                        "path": p,
                        "name": name,
                        "does": one,
                        "words": {"more": whole},
                        "last": last,
                        "times": past.get(p, [0, 0])[1],
                        "used": {},
                        "calls": [],
                        "hooks": [],
                        "alone": True,
                    },
                    now,
                )
                or "",
                "last": last,
                "risk": _risks(
                    name, [("", items[j]["runs"]) for j in sorted(inner)] + [(q, scripts[q]) for q in files], []
                ),
            }
        )
    for e in out:
        e["job"] = job(e["name"]) if e["kind"] == "command" else job(e["name"].rsplit(".", 1)[0])
        e["every"] = False
    _pick(out, most)
    out.sort(
        key=lambda e: (
            not e["every"],
            [t for t, _ in JOBS].index(e["job"]) if e["job"] != "Other" else len(JOBS),
            e["path"].count("/"),
            e["name"],
        )
    )
    result = {
        "at": now,
        "took": round(time.time() - began, 1),
        "repo": repo,
        "name": os.path.basename(repo.rstrip("/\\")),
        "version": version,
        "commit": at,
        "items": out,
        "fits": _fits(there),
    }
    work.save("front", result)
    return result


def _after(path: str, text: str) -> dict[str, str]:
    """What stands after the colon in a Makefile or a justfile: the commands that go first."""
    name = path.rsplit("/", 1)[-1].lower()
    if not (name in ("makefile", "gnumakefile", "justfile", ".justfile") or name.endswith(".mk")):
        return {}
    out: dict[str, str] = defaultdict(str)
    for m in re.finditer(
        r"^@?([A-Za-z_][\w./-]*)(?:[ \t][^:=\n]*)?:(?![=:])([^#\n]*)", text.replace("\\\n", " "), re.M
    ):  # one name may stand there more than once
        out[m[1]] += " " + m[2]
    return out


def _worth(e: dict) -> float:
    """How likely somebody types it on a usual day."""
    u, parts = e["used"], re.split(r"[:/]", e["name"]) if e["kind"] == "command" else [e["name"]]
    s = (
        4 * min(e["front"], 2)
        + 1.5 * min(u.get("docs", 0), 5)
        + 1.5 * min(u.get("ci", 0), 2)
        + 1.0 * min(u.get("run", 0), 2)
    )
    s += 5 * (parts[0].lower() in USUAL and len(parts) == 1) + 2 * (parts[0].lower() in USUAL and len(parts) == 2)
    s -= (
        1.5 * max(0, len(parts) - 2)
        + 1.5 * (e["path"].count("/") if e["kind"] == "command" else 0)
        + 8 * bool(e["once"])
    )
    if e["kind"] == "script":  # one that only a program starts, one for the checks, one for the others
        s -= 3 * (set(u) <= {"ci", "code"}) + 9 * bool(
            {"ci", ".github", "lib", "tests", "test"} & set(e["path"].lower().split("/")[:-1])
        )
    return s


def _pick(items: list[dict], most: int) -> None:
    jobs, alike, n = Counter(), Counter(), 0
    for e in sorted(items, key=lambda e: (-_worth(e), len(e["name"]), e["path"], e["name"])):
        near = (e["job"], ":".join(e["name"].split(":")[:2]) if e["kind"] == "command" else e["path"])
        if n >= most or _worth(e) < 3:
            return
        if (
            jobs[e["job"]] >= EACH + (e["job"] == "Check")
            or alike[near] >= 1
            and e["kind"] == "command"
            and ":" in e["name"]
            or any(x["every"] and x["name"] == e["name"] for x in items)
        ):
            continue
        e["every"], n = True, n + 1
        jobs[e["job"]] += 1
        alike[near] += 1


def _fits(there: set[str]) -> str:
    """The kind of file that this project starts its commands from already. None: a document, that needs nothing installed."""
    low = {p.lower() for p in there if "/" not in p}
    return next(
        (
            k
            for k, names in (
                ("just", ("justfile", ".justfile")),
                ("make", ("makefile", "gnumakefile")),
                ("package.json", ("package.json",)),
            )
            if low & set(names)
        ),
        "md",
    )


def find(d: dict, question: str, most: int = 10) -> list[dict]:
    index = tools.Index(
        [
            {
                "words": {
                    "name": re.sub(r"[:._/-]", " ", e["name"]),
                    "does": e["does"],
                    "more": e["runs"],
                    "folder": e["path"].rpartition("/")[0],
                    "parts": " ".join(e["starts"]),
                }
            }
            for e in d["items"]
        ]
    )
    return [d["items"][i] for _, i, _ in index.ask(question, most)]


def warns(e: dict) -> str:
    return "; ".join(
        SAYS[r["what"]] + (f" ({r['at'] or r['shows']})" if r["at"] or r["shows"] else "") for r in e["risk"]
    )


def write(d: dict, kind: str) -> str:
    """The front door as a file of this kind: a document with all of it, or what to add so that the scripts without a command get one."""
    some = [e for e in d["items"] if e["every"]]

    def flat(text: str) -> str:
        return re.sub(r"[\r\n|`]+", " ", text).strip()

    if kind == "md":
        out = ["# Commands", "", "The ones for every day. Start them from the top folder of the repository."]
        for title in [*(t for t, _ in JOBS), "Other"]:
            if its := [e for e in some if e["job"] == title]:
                out += ["", f"## {title}", ""] + [
                    f"- `{flat(e['call'])}`"
                    + (f": {flat(e['does']).rstrip('.')}." if e["does"] else "")
                    + (f" **Careful:** {flat(warns(e))}." if e["risk"] else "")
                    for e in its
                ]
        rest = len(d["items"]) - len(some)
        return "\n".join(
            [
                *out,
                *(
                    ["", f'There are {rest:,} more. Find one by what it does: `gmst commands --find "what you need"`']
                    if rest
                    else []
                ),
                "",
                "A warning says what was found in a command and in the scripts that it starts. No warning is no promise.",
                "",
            ]
        )
    names = {e["name"] for e in d["items"] if e["kind"] == "command"}

    def free(n: str) -> bool:
        if n in names:
            return False
        # npm starts some names by itself, and pre… and post… with another one
        return (
            kind != "package.json"
            or n not in BY_ITSELF
            and not any(f"{x}{n}" in names or n.startswith(x) and n[len(x) :] in names for x in ("pre", "post"))
        )

    new: list[tuple[str, dict]] = []
    for e in some:
        if e["kind"] == "script" and re.fullmatch(
            r"[\w@+][\w@+./-]*", e["path"]
        ):  # another name would need quotes, and those are not the same everywhere
            stem = (
                re.sub(
                    r"[^a-z0-9]+", "-", re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "-", e["name"].rsplit(".", 1)[0]).lower()
                ).strip("-")
                or "script"
            )
            stem += "-script" * (kind == "package.json" and stem in BY_ITSELF)
            name = next(n for n in (stem, *(f"{stem}-{i}" for i in range(2, 1000)), f"script-{len(new)}") if free(n))
            names.add(name)
            new.append((name, e))
    if kind == "package.json":
        return json.dumps({"scripts": {n: e["call"] for n, e in new}}, indent=2, ensure_ascii=False) + "\n"
    note = [
        [
            f"# {flat(' '.join(filter(None, [e['does'], f'Careful: {warns(e)}.' if e['risk'] else ''])))}".rstrip(),
            f"{n}:",
            f"{'\t' if kind == 'make' else '    '}{e['call']}",
            "",
        ]
        for n, e in new
    ]
    return "\n".join(
        [
            *([f".PHONY: {' '.join(n for n, _ in new)}", ""] if kind == "make" and new else []),
            *(x for some_ in note for x in some_ if x != "#"),
        ]
    )
