"""Room on a drive for people who make software: what their tools can make or fetch again, and nobody used for a while.

Two kinds of things: folders in projects, such as node_modules, and the caches that mess.py knows. Each is weighed and
checked, and only what a person picks is moved, in one piece, to _SetAside on the same drive. That frees no space yet:
it comes back when the person empties that folder. Until then everything can be put back.

What is not certain is left out, and says why: git keeps it, a program works in it, it changed lately, it has links to
other folders, or there is something in it that no tool would make again.
"""

from __future__ import annotations

import hashlib
import os
import re
import stat
import sys
import time
from collections import Counter, deque
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from fnmatch import fnmatchcase
from pathlib import Path

from . import git, mess, mover, running, work
from . import paths as P
from .scan import Cancelled, Progress
from .store import Store

DAY = 86_400 * 10**9
QUIET = 7  # days without a change before a project counts as not in use
WORTH = 20 << 20  # smaller ones are only added up
FIND, WEIGH = 300.0, 600.0  # seconds. The person sees how far it is, and can stop it

GROUPS = [
    ("done", "Finished with", "The programs were done with these. Nothing needs them back."),
    ("built", "Made by a build", "The next build or test makes these again, so that one takes longer."),
    ("again", "Downloads that programs kept", "They are fetched again when needed. You need the internet for that."),
    (
        "fetch",
        "Installed for a project",
        "The project will not run until you install these again. You need the internet for that.",
    ),
]

NODE = ("package.json",)
PYTHON = (
    "pyproject.toml",
    "requirements.txt",
    "requirements-dev.txt",
    "pipfile",
    "setup.py",
    "setup.cfg",
    "uv.lock",
    "poetry.lock",
    "environment.yml",
)
GRADLE, NET = (
    ("build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts"),
    (".csproj", ".fsproj", ".vbproj"),
)
AGAIN = "The next build makes it again."
# A folder with this name: (group, one of these must lie beside it, what it is, how it comes back).
MADE: dict[str, tuple[str, tuple[str, ...], str, str]] = {
    "node_modules": (
        "fetch",
        NODE,
        "Packages for JavaScript",
        "Run the project's install command, such as “npm install”.",
    ),
    "bower_components": ("fetch", ("bower.json",), "Packages for JavaScript", "Run “bower install”."),
    ".venv": ("fetch", PYTHON, "Python packages", "Make the environment again and install the project."),
    "venv": ("fetch", PYTHON, "Python packages", "Make the environment again and install the project."),
    "pods": ("fetch", ("podfile",), "Packages for iOS", "Run “pod install”."),
    **{
        name: ("built", (), what, "The next run makes it again.")
        for name, what in (
            ("__pycache__", "Python, translated"),
            (".pytest_cache", "Notes of a test tool"),
            (".mypy_cache", "Notes of a type checker"),
            (".ruff_cache", "Notes of a code checker"),
        )
    },
    **{
        name: ("built", (*PYTHON, "tox.ini", "noxfile.py"), "Test environments", "The next test run makes them again.")
        for name in (".tox", ".nox")
    },
    **{
        name: ("built", NODE, "Built by the project", AGAIN)
        for name in (".next", ".nuxt", ".svelte-kit", ".angular", ".parcel-cache", ".turbo")
    },
    ".dart_tool": ("built", ("pubspec.yaml",), "Built by Dart or Flutter", AGAIN),
    ".gradle": ("built", GRADLE, "Notes of Gradle", AGAIN),
    ".cxx": ("built", GRADLE, "Built by Gradle", AGAIN),
    "target": ("built", ("cargo.toml", "pom.xml", "build.sbt"), "Built by Rust, Java or Scala", AGAIN),
    "build": ("built", ("pubspec.yaml", "cmakelists.txt", *GRADLE), "Built by the project", AGAIN),
    "deriveddata": ("built", (".xcodeproj", ".xcworkspace"), "Built by Xcode", AGAIN),
    "obj": ("built", NET, "Built by .NET", AGAIN),
    "bin": ("built", NET, "Built by .NET", AGAIN),
    **{
        name: ("built", NODE, "Built by the project", AGAIN)
        for name in (".expo", ".metro", ".astro", ".vite", ".docusaurus", "storybook-static")
    },
    **{
        name: ("built", (*NODE, *PYTHON), "What tests reached", "The next test run makes it again.")
        for name in ("coverage", ".nyc_output", "htmlcov")
    },
    ".hypothesis": ("built", PYTHON, "Notes of a test tool", "The next run makes it again."),
    "__pypackages__": ("fetch", PYTHON, "Python packages", "Install the project again."),
    ".pixi": ("fetch", ("pixi.toml", "pyproject.toml"), "Packages of Pixi", "Run “pixi install”."),
    "vendor": ("fetch", ("composer.json",), "Packages for PHP", "Run “composer install”."),
    "deps": ("fetch", ("mix.exs",), "Packages for Elixir", "Run “mix deps.get”."),
    ".terraform": (
        "fetch",
        (".terraform.lock.hcl",),
        "Parts of Terraform",
        "Run “terraform init”, with the same settings as before.",
    ),
    "_build": ("built", ("mix.exs", "rebar.config", "dune-project", "conf.py"), "Built by the project", AGAIN),
    **{
        name: ("built", ("mix.exs",), "Notes of an editor", "The editor makes them again.")
        for name in (".elixir_ls", ".lexical")
    },
    ".stack-work": ("built", ("stack.yaml", "package.yaml", ".cabal"), "Built by Haskell", AGAIN),
    "dist-newstyle": ("built", ("cabal.project", ".cabal"), "Built by Haskell", AGAIN),
    ".build": ("built", ("package.swift",), "Built by Swift", AGAIN),
    **{name: ("built", ("build.zig",), "Built by Zig", AGAIN) for name in ("zig-cache", ".zig-cache", "zig-out")},
    ".xwin-cache": ("built", ("cargo.toml",), "Files of Windows for Rust", "The next build fetches them again."),
    ".godot": (
        "built",
        ("project.godot",),
        "Made by Godot",
        "Godot makes it again when you open the project. That can take long.",
    ),
    **{
        name: (
            "built",
            ("projectsettings",),
            "Made by Unity",
            "Unity makes it again when you open the project. That can take long.",
        )
        for name in ("library", "temp")
    },
    **{
        name: (
            "built",
            (".uproject",),
            "Made by Unreal",
            "Unreal makes it again when you open the project. That can take long.",
        )
        for name in ("intermediate", "deriveddatacache")
    },
    ".nx": ("built", ("nx.json",), "Kept by a build tool", AGAIN),
    ".output": ("built", NODE, "Built by the project", AGAIN),
    "env": ("fetch", PYTHON, "Python packages", "Make the environment again and install the project."),
    **{
        name: ("built", ("build.sbt",), "Notes of an editor", "The editor makes them again.")
        for name in (".bloop", ".metals")
    },
    "cmakefiles": ("built", ("cmakecache.txt", "cmake_install.cmake"), "Built by CMake", AGAIN),
    ".import": (
        "built",
        ("project.godot",),
        "Made by Godot",
        "Godot makes it again when you open the project. That can take long.",
    ),
    ".cpcache": ("built", ("deps.edn",), "Notes of Clojure", "The next run makes it again."),
    "elm-stuff": ("built", ("elm.json",), "Built by Elm", AGAIN),
    "ephemeral": ("built", ("generated_plugins.cmake",), "Built by Flutter", AGAIN),
}
PLAIN = {
    "build",
    "target",
    "bin",
    "obj",
    "venv",
    "pods",
    "coverage",
    "storybook-static",
    "vendor",
    "deps",
    "_build",
    "zig-out",
    "library",
    "temp",
    "intermediate",
    "ephemeral",
    "env",
}  # a person gives a folder such a name too, and then it is looked through like any other
INSIDE = {
    ".venv": ("pyvenv.cfg",),
    "venv": ("pyvenv.cfg",),
    "env": ("pyvenv.cfg",),
    ".output": ("nitro.json",),
    "vendor": ("autoload.php",),
    "coverage": ("lcov.info", "coverage-final.json", "clover.xml", "lcov-report", "coverage-summary.json"),
}  # and a file in it has to say what it is
PART = {".nx": "cache"}  # only this in it was made by the tool. A person writes the plans for a release beside it
CLEAR = {
    "node_modules",
    "bower_components",
    ".venv",
    "venv",
    "env",
    "pods",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    ".next",
    ".nuxt",
    ".svelte-kit",
    ".angular",
    ".parcel-cache",
    ".turbo",
    ".dart_tool",
    ".gradle",
    ".cxx",
    "deriveddata",
}  # nobody keeps own work in these. For all others, git has to ignore them
OPEN = {".github", ".claude", ".config"}  # hidden, and still full of a person's own work
# In a folder of a build, these may be the only copy: keys, settings, data, and what was given to people.
ONLY = re.compile(
    r"^\.env|\.(env|jks|keystore|p12|pfx|pem|p8|key|kdbx|sqlite3?|db3?|realm|mdb|mdf|ldf|accdb|iss|nsi|wxs|docx?|xlsx?|pptx?|psd|xcarchive|apk|aab|ipa|dmg|msi|msix|appx|pkg|deb|rpm)$|(^|[-_.])(secrets?|credentials?)([-_.]|$)",
    re.I,
)
# Names like that which every build makes again: an app for trying out, signed with a key that is for that only, a list of its own steps, and compiled code.
MADE_TOO = re.compile(
    r"(^|[-_])(debug|debug-androidtest)(-unsigned)?\.(apk|aab)$|^build\.db$|(secrets?|credentials?).*\.(class|jar|dex|o|obj|js|map|dill|pyc|flat|rmeta|rlib|d|snapshot|html|timestamp|stamp)$",
    re.I,
)
CLONED = re.compile(
    r"[\\/](\.build[\\/]checkouts|\.terraform[\\/]modules)[\\/]", re.I
)  # these tools fetch packages as whole repositories, and nobody works in those
STEPS = re.compile(
    r"[\\/]build[\\/]([^\\/]+[\\/])?intermediates[\\/]", re.I
)  # where Gradle keeps its own copies between two steps
PACKED = {
    "node_modules",
    "bower_components",
    ".venv",
    "venv",
    "pods",
    ".tox",
    ".nox",
    "__pypackages__",
    ".pixi",
    "vendor",
    "env",
}  # full of files of others, with names like that
SHARED = {
    "target",
    "node_modules",
    ".venv",
    "venv",
    "pnpm",
    "uv",
    "bun",
}  # their files can have a second name in another folder
PROJECT = (
    ".git",
    "package.json",
    "pubspec.yaml",
    "cargo.toml",
    "pom.xml",
    "podfile",
    "bower.json",
    "cmakelists.txt",
    "composer.json",
    "mix.exs",
    "rebar.config",
    "dune-project",
    "package.swift",
    "build.zig",
    "build.sbt",
    "stack.yaml",
    "cabal.project",
    "pixi.toml",
    ".terraform.lock.hcl",
    "project.godot",
    "projectsettings",
    ".uproject",
    "elm.json",
    "deps.edn",
    "package.yaml",
    ".cabal",
    *PYTHON,
    *GRADLE,
    *NET,
    ".xcodeproj",
)


def _beside(names: set[str], want: tuple[str, ...]) -> bool:
    return not want or any(w in names or w[0] == "." and any(n.endswith(w) for n in names) for w in want)


def _holds(folder: str, names: tuple[str, ...]) -> bool:
    """Is one of these in the folder? A link does not count, and is not followed: it can lead to another computer, and Windows would sign in there."""
    try:
        with os.scandir(P.native(folder)) as found:
            return any(e.name.lower() in names and not P.is_door(e) for e in found)
    except OSError:
        return False


def _within(path: str, folder: str) -> bool:
    a, b = running.plain(path), running.plain(folder)
    return a == b or a.startswith(b + "/")


# ---- where the repositories are ----


def discover(
    progress: Progress = lambda **_: None,
    cancelled: Callable[[], bool] = lambda: False,
    seconds: float = 60,
    deep: int = 6,
) -> list[str]:
    """Folders with a repository, on every drive of this computer. The highest ones: what lies in them is found later."""
    until, out, looked = time.monotonic() + seconds, [], 0
    todo = [(d, 0) for d in dict.fromkeys([str(Path.home()), *P.drives()])]
    been: set[str] = set()
    while todo and time.monotonic() < until:
        if cancelled():
            raise Cancelled
        folder, level = todo.pop(0)  # level by level, so that when the time is up only the deepest are missing
        if (key := running.plain(folder)) in been:
            continue
        been.add(key)
        try:
            with os.scandir(P.native(folder)) as it:
                found = [e for e in it if not P.is_door(e) and e.is_dir(follow_symlinks=False)]
        except OSError:
            continue
        looked += 1
        progress(stage="Looking for repositories", files=looked, at=folder)
        if os.path.isfile(os.path.join(folder, ".git", "HEAD")):
            out.append(folder)
        elif level < deep:
            names = {e.name.lower() for e in found}
            todo += [
                (os.path.join(folder, e.name), level + 1)
                for e in sorted(found, key=lambda e: e.name.lower())
                if (e.name.lower() not in MADE or e.name.lower() in PLAIN) and _enter(e, folder, names)
            ]
    return sorted(out, key=str.lower)


_OURS = {a.lower() for a in (*P.ASIDE, P.LOG)}


def _enter(e: os.DirEntry, folder: str, names: set[str], project: bool = False) -> bool:
    """May a search for projects go into this folder? A project for several systems has a folder “windows” of its own."""
    low, path = e.name.lower(), os.path.join(folder, e.name)
    try:
        hidden = P.is_hidden(e.name, e.stat(follow_symlinks=False)) and low not in OPEN
    except OSError:
        return False
    return not (
        hidden
        or low in _OURS
        or os.path.splitext(low)[1] in P.PACKAGES
        or P.is_system(e.name, lambda: names, path)
        and not (project and low == "windows")
        or P.is_synced(path)
    )


# ---- what is in them ----


class _Project:
    def __init__(self, path: str, repo: bool):
        self.path, self.repo, self.newest = path, repo, 0
        self.whole = True  # was every folder of it seen?


def _touched(repo: str) -> int:
    """When git last did something here. Its index does not count: only looking at the state already writes that."""
    note = os.path.join(repo, ".git")
    if os.path.isfile(note):
        to = git._line(note).removeprefix("gitdir:").strip()
        note = os.path.normpath(os.path.join(repo, to))
        if not to or P.WINDOWS and P.leads_away(note):
            return 0
    last = 0
    for name in ("logs/HEAD", "HEAD"):
        try:
            if git._own(at := os.path.join(note, name)):
                last = max(last, os.lstat(at).st_mtime_ns)
        except OSError:
            pass
    return last


def _above(folder: str) -> _Project | None:
    """The repository that this folder lies in, when it is not the top of one."""
    at = os.path.dirname(folder)
    while not os.path.lexists(os.path.join(folder, ".git")) and at != os.path.dirname(at):
        if os.path.lexists(os.path.join(at, ".git")):
            project = _Project(at, True)
            project.newest = _touched(at)
            return project
        at = os.path.dirname(at)
    return None


def _list(folder: str, now: int) -> tuple[set[str], list[os.DirEntry], int, int]:
    """One folder: the names in it, the folders to look at, how many files, and the last change of a file."""
    names, dirs, files, newest = set(), [], 0, 0
    with os.scandir(P.native(folder)) as it:
        for e in it:
            names.add(e.name.lower())
            try:
                if P.is_door(e):
                    continue
                if e.is_dir(follow_symlinks=False):
                    dirs.append(e)
                    continue
                files += 1
                if newest < (t := e.stat(follow_symlinks=False).st_mtime_ns) <= now:
                    newest = t
            except OSError:
                continue
    return names, dirs, files, newest


def _walk(starts: list[str], now: int, progress: Progress, cancelled: Callable[[], bool]) -> tuple[list[dict], bool]:
    """Every folder in these that a tool made, with the project it belongs to. And: was all of it looked at?"""
    until, out, seen, files = time.monotonic() + FIND, [], set(), 0
    todo: list[tuple[str, _Project | None]] = [
        (s, _above(s)) for s in reversed(starts) if not (P.is_synced(s) or P.WINDOWS and P.leads_away(s))
    ]
    asked: deque = deque()  # a drive answers several questions at once much faster than one after the other
    with ThreadPoolExecutor(8) as pool:
        while todo or asked:
            if cancelled() or time.monotonic() > until:
                pool.shutdown(wait=False, cancel_futures=True)
                if cancelled():
                    raise Cancelled
                for _, project, *_ in [*todo, *asked]:
                    if project:
                        project.whole = False
                return out, False
            while todo and len(asked) < 64:
                folder, project = todo.pop()
                if (
                    (key := running.plain(folder)) in seen
                    or project is None
                    and (P.is_synced(folder) or P.WINDOWS and P.leads_away(folder))
                ):
                    continue
                seen.add(key)
                asked.append((folder, project, pool.submit(_list, folder, now)))
            if not asked:
                continue
            folder, project, answer = asked.popleft()
            try:
                names, every, some, newest = answer.result()
            except OSError:
                continue
            files += some
            if ".git" in names or project is None and _beside(names, PROJECT):
                project = _Project(folder, ".git" in names)
                project.newest = _touched(folder) if project.repo else 0
            if project:
                project.newest = max(project.newest, newest)
            progress(stage="Looking through your projects", files=files, at=folder)
            for e in every:
                low, path = e.name.lower(), os.path.join(folder, e.name)
                made = MADE.get(low) or (MADE["build"] if low.startswith("cmake-build-") else None)
                if made and project and _beside(names, made[1]) and (low not in INSIDE or _holds(path, INSIDE[low])):
                    if low in PART:
                        if not _holds(path, (PART[low],)):
                            continue
                        path = os.path.join(path, PART[low])
                    out.append(
                        {
                            "id": low,
                            "path": path,
                            "project": project,
                            "group": made[0],
                            "name": made[2],
                            "about": made[3],
                            "calm": QUIET,
                        }
                    )
                elif (not made or low in PLAIN) and _enter(
                    e, folder, names, project is not None and folder != os.path.dirname(folder)
                ):
                    todo.append((path, project))
    return out, True


def _weigh(folder: str, packed: bool, shared: bool, cache: bool, until: float, cancelled: Callable[[], bool]) -> dict:
    """What it takes, what would come free with it, its last change, and what speaks against moving it.

    Some tools give a file several names, in a store and in each project. It only frees space when the last name goes."""
    now, last, size, frees, n, newest = time.time_ns(), 0, 0, 0, 0, 0
    whole, why = True, ""
    names: dict[tuple[int, int], list[int]] = {}
    try:
        last = os.lstat(P.native(folder)).st_mtime_ns
    except OSError:
        whole = False
    todo = [P.native(folder)]
    while todo:
        if time.monotonic() > until or cancelled():
            whole = False
            break
        try:
            with os.scandir(todo.pop()) as it:
                for e in it:
                    try:
                        st = e.stat(follow_symlinks=False)
                        last = max(last, st.st_mtime_ns)
                        if P.is_door(e):
                            why = why or _door(e.path, folder)
                            continue
                        if newest < st.st_mtime_ns <= now:
                            newest = st.st_mtime_ns
                        if not cache and not why and e.name.lower() == ".git" and not CLONED.search(e.path):
                            why = f"“{os.path.basename(os.path.dirname(e.path))}” in it is a repository, and may hold work that is nowhere else."
                        if (
                            e.name == "environment"
                            and not why
                            and os.path.basename(os.path.dirname(e.path)).lower() == ".terraform"
                        ):
                            why = "It holds the workspace that you chose. Without it, Terraform goes back to the usual one."
                        if not packed and not why and e.name.lower().endswith(".xcarchive"):
                            why = f"“{e.name}” is in it, and that may be your only copy."
                        if e.is_dir(follow_symlinks=False):
                            todo.append(e.path)
                            continue
                        takes = mess._takes(st)
                        n, size = n + 1, size + takes
                        if (
                            not packed
                            and not why
                            and ONLY.search(e.name)
                            and not MADE_TOO.search(e.name)
                            and not STEPS.search(e.path)
                        ):
                            why = f"“{e.name}” is in it, and that may be your only copy."
                        if (
                            shared and P.WINDOWS
                        ):  # elsewhere it costs nothing to know. The listing itself does not know how many names a file has
                            st = os.lstat(e.path)
                        if st.st_nlink > 1:
                            cell = names.setdefault((st.st_dev, st.st_ino), [0, st.st_nlink, takes])
                            cell[0] += 1
                        else:
                            frees += takes
                    except OSError:
                        whole = False
        except OSError:
            whole = False
    size -= sum((here - 1) * takes for here, _, takes in names.values())
    frees += sum(takes for here, every, takes in names.values() if here >= every)
    return {"size": size, "frees": frees, "n": n, "newest": newest, "last": last, "whole": whole, "why": why}


def _door(path: str, folder: str) -> str:
    """Some programs that delete a folder go through the links in it. So one that leads to a person's own files stays."""
    try:
        to = os.readlink(path)
    except (OSError, ValueError):
        return "It has a link in it that cannot be read."
    away = "It has a link that leads to another computer."
    if P.is_away(to):
        return away
    to = to.removeprefix("\\\\?\\")
    to = os.path.normpath(os.path.join(os.path.dirname(path.removeprefix("\\\\?\\")), to))
    parts = running.plain(to).split("/")
    if _within(to, folder) or "node_modules" in parts or ".pnpm-store" in parts:
        return ""
    if P.WINDOWS and P.leads_away(to):
        return away
    try:
        return (
            f"It has a link to {to}, and some programs go through links when they delete."
            if stat.S_ISDIR(os.stat(to).st_mode)
            else ""
        )
    except OSError:
        return ""  # it leads nowhere


def _blank(repo: str) -> bool:
    """A repository where nothing was ever committed or got ready for it, so git keeps none of it."""
    try:
        if git.ask(repo, "rev-parse", "--verify", "--quiet", "HEAD") is not None or git.ask(
            repo, "for-each-ref", "--count=1"
        ):
            return False
        at = git.ask(repo, "rev-parse", "--git-path", "index")
    except ValueError:
        return False
    return bool(at) and not os.path.lexists(os.path.join(repo, at.rstrip("\r\n")))


def _fits(rule: list[str], parts: list[str]) -> bool:
    if not rule or not parts:
        return not parts and all(r == "**" for r in rule)
    if rule[0] == "**":
        return _fits(rule[1:], parts) or _fits(rule, parts[1:])
    return fnmatchcase(parts[0], rule[0]) and _fits(rule[1:], parts[1:])


def _ignored(repo: str, path: str) -> bool:
    """Do the .gitignore files say that this folder is none of the project's own work? In doubt: no."""
    rel = os.path.relpath(path, repo).split(os.sep)
    said, by_content = False, False
    for k in range(len(rel) + 1):
        here, rest = os.path.join(repo, *rel[:k]), [p.lower() for p in rel[k:]]
        for note in ([os.path.join(here, ".git", "info", "exclude")] if not k else []) + [
            os.path.join(here, ".gitignore")
        ]:
            try:
                if not git._own(note):
                    continue
                with open(note, encoding="utf-8", errors="replace") as f:
                    lines = f.read(1 << 20).lower().splitlines()
            except OSError:
                continue
            for line in map(str.strip, lines):
                back, body = line.startswith("!"), line.removeprefix("!").rstrip("/")
                if not body or line.startswith("#"):
                    continue
                rule = body.lstrip("/").split("/")
                if "/" not in body:  # without one inside, it counts at any depth
                    rule = ["**", *rule]
                if back:  # something in the folder may be work after all
                    if (
                        by_content
                        and rule[0] == "**"
                        or any(_fits(rule[:n], rest) for n in range(1, len(rule) + 1))
                        or any(_fits(rule, rest[:n]) for n in range(1, len(rest) + 1))
                    ):
                        said = False
                    continue
                content = rule[-1] in ("*", "**") and len(rule) > 1
                if content and line.endswith("/"):  # only the folders in it, not the files
                    continue
                if not rest:
                    fits = rule[-1] == "*"
                else:
                    fits = any(
                        _fits(r, rest[:n])
                        for r in ([rule, rule[:-1]] if content and rule != ["**", "*"] else [rule])
                        for n in range(1, len(rest) + 1)
                    )
                if fits:
                    said, by_content = True, content
    return said


def _kept(items: list[dict]) -> dict[str, str]:
    """What git keeps a copy of was not only made by a tool. {path: why it stays}"""
    out: dict[str, str] = {}
    by: dict[str, list[dict]] = {}
    for x in items:
        if x["project"].repo:
            by.setdefault(x["project"].path, []).append(x)
    for repo, some in by.items():
        rel = {os.path.relpath(x["path"], repo).replace(os.sep, "/"): x["path"] for x in some}
        for part in git._parts(list(rel)):
            try:
                got = git.ask(repo, "ls-tree", "-z", "--name-only", "HEAD", "--", *part)
            except ValueError:
                got = None
            if got is None and _blank(repo):
                continue
            if got is None:
                out |= {rel[p]: "Git did not say if this is part of the project." for p in part}
            else:
                out |= {rel[p]: "It is part of the project: git keeps it." for p in got.split("\0") if p in rel}
        for x in some:
            if (
                x["id"] not in CLEAR
                and not x["id"].startswith("cmake-build-")
                and x["path"] not in out
                and not _ignored(repo, x["path"])
            ):
                out[x["path"]] = "Git does not ignore it, so it may hold work of yours."
    return out


def _ago(now: int, then: int) -> str:
    days = int((now - then) // DAY)
    return "today" if days < 1 else "yesterday" if days == 1 else f"{days} days ago"


def _busy(active: list[running.Program], x: dict) -> str:
    if any(_within(at, x["path"]) for at in (sys.prefix, sys.executable, __file__)):
        return "This tool itself runs from it."
    who = running.user(active, x["path"]) or (running.user(active, x["home"]) if x["home"] else "")
    return f"“{who}” is running there now." if who else ""


def _caches() -> list[dict]:
    out = []
    for p, real in mess._here(None):
        if p.group == "leave" or P.is_synced(real):
            continue
        spots = [real]
        if p.pick:
            try:
                with os.scandir(real) as it:
                    spots = sorted(
                        e.path
                        for e in it
                        if re.fullmatch(p.pick, e.name) and not P.is_door(e) and e.is_dir(follow_symlinks=False)
                    )
            except OSError:
                continue
        out += [
            {
                "id": p.id,
                "path": s,
                "project": None,
                "group": "again" if p.group == "fetch" else p.group,
                "name": p.name,
                "about": p.about,
                "calm": 0 if p.pick else p.calm,
            }
            for s in spots
        ]
    return out


def find(
    folders: list[str],
    progress: Progress = lambda **_: None,
    cancelled: Callable[[], bool] = lambda: False,
    caches: bool = True,
) -> dict:
    """Look through these folders and the known caches. Reads names, sizes and dates, and changes nothing."""
    now = time.time_ns()
    folders = list(dict.fromkeys(os.path.abspath(f) for f in folders))
    starts = folders[:]
    for f in folders:  # the other places a repository is checked out in
        if git.there() and os.path.lexists(os.path.join(f, ".git")):
            try:
                starts += [t["path"] for t in git.worktrees(f) or () if t["there"]]
            except ValueError:
                pass
    items, every = _walk([s for s in starts if os.path.isdir(s)], now, progress, cancelled)
    progress(stage="Asking git what it keeps")
    kept = _kept(items)
    if caches:
        items += _caches()
    progress(stage="Checking what is running")
    active, until = running.programs(), time.monotonic() + WEIGH

    def quiet(x: dict) -> bool:
        return not x["project"] or now - x["project"].newest >= QUIET * DAY

    def one(x: dict) -> dict:  # what stays anyway needs no answer to the slow question: how many names has each file?
        return _weigh(
            x["path"],
            x["project"] is None or x["id"] in PACKED,
            x["id"] in SHARED and quiet(x),
            x["project"] is None,
            until,
            cancelled,
        )

    items.sort(key=quiet, reverse=True)  # if time runs out, then not on these
    out, left, small = [], [], [0, 0]
    with ThreadPoolExecutor(8) as pool:
        for k, (x, w) in enumerate(zip(items, pool.map(one, items))):
            progress(stage="Weighing what is there", done=k + 1, total=len(items), at=x["path"])
            project: _Project | None = x.pop("project")
            own, its = w["newest"] if x["calm"] else 0, project.newest if project else 0
            x |= w | {
                "home": project.path if project else "",
                "touched": max(own, its),
                "key": hashlib.sha256(x["path"].encode("utf-8", "surrogatepass")).hexdigest()[:12],
            }
            if x["size"] < WORTH and w["whole"]:
                small = [small[0] + 1, small[1] + x["size"]]
                continue
            why = kept.get(x["path"]) or _busy(active or [], x) or w["why"]
            if not why and not w["whole"]:
                why = "Not all of it could be checked."
            if not why and project and not project.whole:
                why = "Time ran out before all of its project was seen."
            if not why and x["calm"] and not x["touched"]:
                why = "Its dates lie in the future, so there is no telling when it was last used."
            if not why and now - x["touched"] < x["calm"] * DAY:
                why = f"{'The project' if its >= own else 'Something in it'} changed {_ago(now, x['touched'])}, so it may still be in use."
            if not why and not base(x["path"]):
                why = "There is no place on that drive to move it to."
            x |= {"why": why, "days": int((now - x["touched"]) // DAY) if x["touched"] else None}
            (left if why else out).append(x)
    if cancelled():
        raise Cancelled
    out.sort(key=lambda x: (-x["frees"], x["path"]))
    left.sort(key=lambda x: (-x["size"], x["path"]))
    for k, x in enumerate(out):
        x["no"] = k + 1  # it keeps this number when others on the list have gone
    found = {
        "at": now // 10**9,
        "folders": folders,
        "items": out,
        "left": left,
        "small": small,
        "all": every,
        "sure": active is not None,
    }
    work.save("free", found)
    return found


# ---- moving ----


def base(path: str) -> str:
    """The folder that gets _SetAside for this: the user's own folder, or else the top of the drive, as far as this person may write there."""
    path, home = os.path.abspath(path), str(Path.home())
    in_home = _within(path, home) and not _within(home, path)
    try:
        if P.WINDOWS:
            return "" if P.is_away(path) else home if in_home else Path(path).anchor
        dev = os.lstat(path).st_dev
        if in_home and os.stat(home).st_dev == dev:
            return home
        top = ""
        for up in Path(path).parents:
            if up.parent == up or os.stat(up).st_dev != dev or not os.access(up, os.W_OK) or P.is_posix_system(up):
                break
            top = str(up)
        return top
    except OSError:
        return ""


def drive_of(path: str) -> str:
    """The drive, or the place where the disk is mounted, that a folder is on."""
    here = Path(os.path.abspath(path))
    return here.anchor if P.WINDOWS else next((str(p) for p in (here, *here.parents) if os.path.ismount(p)), "/")


def _store(root: str) -> Store:
    return Store(Path(root), "space")


def _rel(path: str, root: str) -> str:
    return os.path.relpath(path, root).replace(os.sep, "/")


def _changed(chosen: list[dict], progress: Progress, cancelled: Callable[[], bool]) -> dict[str, str]:
    """Everything the look went by, asked again: the list can be old by now. {path: why it stays}"""
    now, out = time.time_ns(), {}
    items, _ = _walk(
        [h for h in dict.fromkeys(x["home"] for x in chosen) if h and os.path.isdir(h)], now, progress, cancelled
    )
    there = {x["path"]: x for x in items}
    kept = _kept([there[x["path"]] for x in chosen if x["path"] in there])
    until = time.monotonic() + WEIGH
    for k, x in enumerate(chosen):
        progress(stage="Checking once more", done=k + 1, total=len(chosen), at=x["path"])
        why, project = kept.get(x["path"], ""), there[x["path"]]["project"] if x["path"] in there else None
        if x["home"] and not project:
            why = "Its project is not as it was when you looked."
        elif project and not project.whole:
            why = "Time ran out before all of its project was seen."
        elif project and now - project.newest < QUIET * DAY:
            why = "The project changed, so it may be in use again."
        if not why:
            w = _weigh(x["path"], not x["home"] or x["id"] in PACKED, False, not x["home"], until, cancelled)
            why = w["why"] or (
                "Not all of it could be checked."
                if not w["whole"]
                else ""
                if all(w[a] == x[a] for a in ("n", "newest", "last"))
                else "Something in it changed since you looked."
            )
        if why:
            out[x["path"]] = why
    if cancelled():
        raise Cancelled
    return out


def set_aside(
    keys: list[str], progress: Progress = lambda **_: None, cancelled: Callable[[], bool] = lambda: False
) -> dict:
    """Put these in _SetAside, each in one piece. Every check there is runs again just before."""
    found = work.load("free") or {"items": []}
    chosen = [x for x in found["items"] if x["key"] in set(keys)]
    if len(chosen) != len(set(keys)) or not chosen:
        raise ValueError("That is not on the list any more. Look again first.")
    active = running.programs()
    if active is None:
        raise ValueError(
            "Without psutil there is no telling which programs are running, so nothing moves. To install it: pip install psutil"
        )
    skipped: list[dict] = []
    by: dict[str, list[dict]] = {}
    changed = _changed(chosen, progress, cancelled)
    active = running.programs() or active  # that took a while, and a program can have started since
    for x in chosen:
        if why := changed.get(x["path"]) or _busy(active, x):
            skipped.append({"path": x["path"], "why": why})
        elif root := base(x["path"]):
            by.setdefault(root, []).append(x)
        else:
            skipped.append({"path": x["path"], "why": "There is no place on that drive to move it to."})
    known, out, gone = work.load("free-roots", []), [], set()
    work.save(
        "free-roots", [*known, *(r for r in by if r not in known)]
    )  # before the first move, so that it can always be found again
    for root, some in by.items():
        store = _store(root)
        try:
            rows, taken = [], set()
            for x in some:
                src = _rel(x["path"], root)
                dst, k = f"{P.CLEAR}/{src}", 2
                while dst.lower() in taken or os.path.lexists(os.path.join(P.native(root), *dst.split("/"))):
                    dst, k = f"{P.CLEAR}/{src} ({k})", k + 1
                taken.add(dst.lower())
                rows.append(
                    (
                        src,
                        dst,
                        "clear",
                        P.CLEAR,
                        1.0,
                        f"{x['name']}. {x['about']}",
                        x["size"],
                        x["last"],
                        None,
                        max(1, x["n"]),
                        1,
                    )
                )
            with store.db:
                store.db.execute("DELETE FROM moves")
                store.db.executemany(
                    "INSERT INTO moves(src,dst,job,folder,conf,why,size,mtime,keeper,n,whole) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    rows,
                )
            r = mover.apply(store, progress, cancelled, ("clear",))
        finally:
            store.close()
        moved = {src for src, _, _ in r["went"]}
        here = [x for x in some if _rel(x["path"], root) in moved]
        gone |= {x["key"] for x in here}
        skipped += [{"path": os.path.join(root, *s["path"].split("/")), "why": s["why"]} for s in r["skipped"]]
        if here:
            out.append(
                {
                    "root": root,
                    "to": os.path.join(root, P.CLEAR),
                    "run": r["run"],
                    "folders": len(here),
                    "size": sum(x["size"] for x in here),
                    "frees": sum(x["frees"] for x in here),
                }
            )
    found["items"] = [x for x in found["items"] if x["key"] not in gone]
    work.save("free", found)
    if out:
        work.save("free-last", [[p["root"], p["run"]] for p in out])
    return {"places": out, "folders": len(gone), "frees": sum(p["frees"] for p in out), "skipped": skipped}


def _runs(store: Store) -> list[Path]:
    return [p for p in mover._journals(store) if p.parent.parent == store.dir and not p.stem.endswith("-undo")]


def waiting() -> list[dict]:
    """What was moved and is still there: it takes room until the person empties the folder, and can go back until then."""
    out = []
    for root in work.load("free-roots", []):
        if not os.path.isdir(root):
            continue
        store = _store(root)
        try:
            seen: set[str] = set()  # what went back and was then set aside again belongs to the last run only
            for path in reversed(_runs(store)):
                back_ = [
                    b
                    for b in mover.to_undo(store, path.stem)
                    if b[0] not in seen and os.path.lexists(os.path.join(P.native(root), *b[0].split("/")))
                ]
                seen |= {b[0] for b in back_}
                if back_:
                    out.append(
                        {
                            "root": root,
                            "to": os.path.join(root, P.CLEAR),
                            "run": path.stem,
                            "at": int(mover.read_journal(path)[0].get("at") or 0),
                            "folders": len(back_),
                            "size": sum(b[2] for b in back_),
                            "from": [os.path.join(root, *b[1].split("/")) for b in back_][:200],
                        }
                    )
        finally:
            store.close()
    return sorted(out, key=lambda w: -w["at"])


def last() -> list[dict]:
    """The runs of the last move, one for each drive it was on. When all of those are back: the run before."""
    there, those = waiting(), work.load("free-last", [])
    return [w for w in there if [w["root"], w["run"]] in those] or there[:1]


def back(
    root: str, run: str, progress: Progress = lambda **_: None, cancelled: Callable[[], bool] = lambda: False
) -> dict:
    """Put everything of one run back where it was."""
    if root not in work.load("free-roots", []):
        raise ValueError("Nothing was moved there.")
    store = _store(root)
    try:
        if run not in {p.stem for p in _runs(store)}:
            raise ValueError("There is no such run.")
        r = mover.undo(store, run, progress, cancelled)
    finally:
        store.close()
    return {
        "folders": len(r["went"]),
        "skipped": [{"path": os.path.join(root, *s["path"].split("/")), "why": s["why"]} for s in r["skipped"]],
    }


def summary(found: dict) -> dict:
    """By group, for the page and the command line."""
    n = Counter(x["group"] for x in found["items"])
    return {
        "groups": [
            {
                "id": g,
                "title": t,
                "about": a,
                "n": n[g],
                "frees": sum(x["frees"] for x in found["items"] if x["group"] == g),
            }
            for g, t, a in GROUPS
            if n[g]
        ],
        "frees": sum(x["frees"] for x in found["items"]),
    }
