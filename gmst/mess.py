"""What programs for making software leave behind: caches, downloads and folders a test tool threw aside.

These lie in hidden folders and app folders, which this tool never sorts and otherwise never looks into. So it
goes by a short list of known places and looks at nothing else in there. It only weighs them. They are never in the
plan for a drive. Under Clear out there is the path and the program's own command to clean up, for the person to run.
Work mode can set one aside when the person picks it: see free.py.
"""

from __future__ import annotations

import datetime as dt
import os
import re
import sys
import time
from collections.abc import Callable, Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from . import paths as P
from .scan import Cancelled, Progress
from .store import Store

DAY = 86_400 * 10**9
WORTH = 20 << 20  # smaller ones are not worth a question
ALL = 240.0  # seconds for all places together

# By how a thing comes back, the safest first: (id, title, what to know).
GROUPS = [
    ("done", "Finished with", "The programs were done with these. Nothing needs them back."),
    (
        "again",
        "Comes back by itself",
        "Downloads that a program kept. It fetches them again when it needs them, so the next time is slower and needs the internet.",
    ),
    ("fetch", "Comes back when you ask for it", "Something will not work until you install these again."),
]


@dataclass(frozen=True)
class Place:
    """A known place. A command is only ever shown for the very folder it cleans."""

    id: str
    name: str
    group: str  # one of GROUPS, or "leave"
    path: Path
    about: str
    command: str = ""  # {path} is that folder, or the one above it when up is set
    up: bool = False
    pick: str = ""  # only the folders in it with such a name
    calm: int = 7  # days without a change before it counts as not in use
    moved: str = ""  # where the program's settings point now, if that is elsewhere


def world() -> tuple[Mapping[str, str], Path, str]:
    """Whose places these are. The tests put another one here."""
    return os.environ, Path.home(), sys.platform


def _inside(folder: Path, start: str) -> list[Path]:
    try:
        with os.scandir(folder) as it:
            return sorted(
                Path(e.path)
                for e in it
                if e.name.startswith(start) and not P.is_door(e) and e.is_dir(follow_symlinks=False)
            )
    except OSError:
        return []


def temps(env: Mapping[str, str], home: Path, system: str) -> list[Path]:
    """Where test tools leave their folders. It can hold many thousands of things, so nobody lists it without need."""
    usual = str(Path(env.get("LOCALAPPDATA") or home / "AppData/Local") / "Temp") if system == "win32" else "/tmp"
    return list(
        {
            os.path.normcase(t): Path(t)
            for t in (env.get("TEMP"), env.get("TMP"), env.get("TMPDIR"), usual)
            if t and os.path.isabs(t)
        }.values()
    )


def thrown(temp: Path) -> list[Place]:
    """What pytest threw aside in there."""
    try:
        with os.scandir(temp) as it:
            tests = sorted(e.path for e in it if e.name.startswith("pytest-of-") and e.is_dir())
    except OSError:
        return []
    return [
        Place(
            "pytest",
            "Old test folders",
            "done",
            Path(p),
            "pytest was done with these. It named them “garbage” itself, and could not remove them.",
            pick=r"garbage-[0-9a-f-]{36}",
        )
        for p in tests
    ]


def _said(files: list[Path], keys: str, env: Mapping[str, str], home: Path) -> str:
    """The folder that a program's own settings name, or nothing. Such a file can hold passwords too: only this one path is ever kept."""
    for f in files:
        try:
            if P.WINDOWS and P.leads_away(str(f)):
                continue
            with open(f, encoding="utf-8-sig", errors="replace") as text:
                every = text.read(200_000)
        except (OSError, ValueError):
            continue
        for m in reversed(
            list(
                re.finditer(
                    rf"^[ \t]*[\"']?(?:{keys})[\"']?(?:[ \t]*[=:][ \t]*|[ \t]+)(\S[^\r\n]{{0,1000}})$", every, re.M
                )
            )
        ):  # the last one counts
            path = re.split(r"\s[#;]", m[1], maxsplit=1)[0].strip().strip("\"'")
            if "\\\\" in path and m[1].lstrip()[0] == '"':
                path = path.replace("\\\\", "\\")
            path = re.sub(r"\$\{(\w+)\}|%(\w+)%", lambda v: env.get(v[1] or v[2]) or v[0], path)
            if path == "~" or path.startswith(("~/", "~\\")):
                path = str(home) + path[1:]
            if os.path.isabs(path) and not P.is_away(path):
                return path
    return ""


def places(env: Mapping[str, str], home: Path, system: str) -> list[Place]:
    win, mac = system == "win32", system == "darwin"
    local = Path(env.get("LOCALAPPDATA") or home / "AppData/Local")
    roaming = Path(env.get("APPDATA") or home / "AppData/Roaming")
    cache = local if win else home / "Library/Caches" if mac else Path(env.get("XDG_CACHE_HOME") or home / ".cache")
    config = (
        roaming
        if win
        else home / "Library/Application Support"
        if mac
        else Path(env.get("XDG_CONFIG_HOME") or home / ".config")
    )
    pnpm = Path(
        env.get("PNPM_CONFIG_HOME")
        or (
            Path(env["XDG_CONFIG_HOME"]) / "pnpm"
            if env.get("XDG_CONFIG_HOME")
            else local / "pnpm/config"
            if win
            else home / ("Library/Preferences/pnpm" if mac else ".config/pnpm")
        )
    )
    npmrc, shared = home / ".npmrc", Path(env.get("XDG_CONFIG_HOME") or (roaming if win else home / ".config"))
    # Where each program is told where to keep things, for when no setting of the computer says so: its files, and the word for it in there.
    settings: dict[str, tuple[list[Path], str]] = {
        "npm": ([npmrc, *([roaming / "npm/etc/npmrc"] if win else [])], "cache"),
        "pnpm": ([pnpm / "config.yaml", pnpm / "rc", npmrc], "storeDir|store-dir"),
        "yarn": ([home / ".yarnrc.yml", home / ".yarnrc"], "cacheFolder|cache-folder"),
        "pip": (
            [home / "pip/pip.ini", roaming / "pip/pip.ini"]
            if win
            else [home / ".pip/pip.conf", shared / "pip/pip.conf"],
            "cache-dir",
        ),
        "uv": ([shared / "uv/uv.toml"], "cache-dir"),
    }
    data = local if win else home / "Library" if mac else Path(env.get("XDG_DATA_HOME") or home / ".local/share")
    out: list[Place] = []

    def add(
        id: str,
        name: str,
        group: str,
        usual: Path,
        about: str,
        *,
        var: str = "",
        tail: str = "",
        command: str = "",
        only_in_use: bool = False,
        **more,
    ):
        """usual: where it is when nobody changed that. var: the setting that puts it elsewhere. Both are looked at: after a move the old one stays behind.
        only_in_use: the command has no way to name a folder, so it is only right for the place in use."""
        told = (
            env.get(var)
            or (env.get(var.upper()) if var else None)
            or (_said(*settings[id], env, home) if id in settings else None)
        )
        now = Path(told) if told and os.path.isabs(told) else None
        spots = {os.path.normcase(usual): (usual, now)}
        if now:
            spots[os.path.normcase(now)] = (now, None)
        for spot, elsewhere in spots.values():
            out.append(
                Place(
                    id,
                    name,
                    group,
                    spot / tail if tail else spot,
                    about,
                    "" if only_in_use and elsewhere else command,
                    moved=str(elsewhere or ""),
                    **more,
                )
            )

    if win:
        add(
            "dumps",
            "Crash reports",
            "done",
            local / "CrashDumps",
            "What Windows noted when a program crashed. Only of use to someone who is looking into that crash.",
        )

    for id, name in (
        ("Code", "VS Code"),
        ("Code - Insiders", "VS Code Insiders"),
        ("Cursor", "Cursor"),
        ("VSCodium", "VSCodium"),
        ("Windsurf", "Windsurf"),
    ):
        add(
            id,
            f"{name}: installers of extensions",
            "again",
            config / id / "CachedExtensionVSIXs",
            f"The extensions stay installed. Close {name} first.",
            calm=1,
        )
    add(
        "gradle-tool",
        "Gradle: old build tools",
        "again",
        home / ".gradle",
        "Versions of Gradle itself, for Android and Java projects.",
        var="GRADLE_USER_HOME",
        tail="wrapper/dists",
    )
    add(
        "gradle",
        "Gradle: downloads for projects",
        "again",
        home / ".gradle",
        "Libraries for Android and Java projects. Stop any build first.",
        var="GRADLE_USER_HOME",
        tail="caches",
    )
    add(
        "npm",
        "npm: downloaded packages",
        "again",
        local / "npm-cache" if win else home / ".npm",
        "Your projects keep the packages they have.",
        var="npm_config_cache",
        tail="_cacache",
        command='npm cache clean --force --cache "{path}"',
        up=True,
    )

    def store(spot: Path, **more):
        add(
            "pnpm",
            "pnpm: packages for all projects",
            "again",
            spot,
            "Projects share these files with it, so clearing it can free far less than this. The command takes out only what no project uses.",
            command='pnpm store prune --store-dir "{path}"',
            **more,
        )

    store(Path(env["PNPM_HOME"]) / "store" if env.get("PNPM_HOME") else data / "pnpm/store", var="npm_config_store_dir")
    add(
        "yarn",
        "Yarn: downloaded packages",
        "again",
        local / "Yarn/Cache" if win else cache / ("Yarn" if mac else "yarn"),
        "Your projects keep the packages they have.",
        var="YARN_CACHE_FOLDER",
    )
    add(
        "bun",
        "Bun: downloaded packages",
        "again",
        home / ".bun/install/cache",
        "Your projects keep the packages they have.",
        var="BUN_INSTALL_CACHE_DIR",
    )
    add(
        "pip",
        "pip: downloaded packages",
        "again",
        local / "pip/Cache" if win else cache / "pip",
        "What is installed stays installed.",
        var="PIP_CACHE_DIR",
        command='pip cache purge --cache-dir "{path}"',
    )
    add(
        "uv",
        "uv: downloaded packages",
        "again",
        local / "uv/cache" if win else home / ".cache/uv",
        "What is installed stays installed. Files that a project shares with it free no space.",
        var="UV_CACHE_DIR",
        command='uv cache clean --cache-dir "{path}"',
    )
    add(
        "pub",
        "Dart and Flutter: downloaded packages",
        "fetch",
        local / "Pub/Cache" if win else home / ".pub-cache",
        "Run “flutter pub get” in each project afterwards. Tools you added with “pub global” have to be added again.",
        var="PUB_CACHE",
        command="dart pub cache clean",
        only_in_use=True,
    )
    add(
        "nuget",
        "NuGet: downloaded packages",
        "again",
        home / ".nuget/packages",
        "The next build fetches what it needs.",
        var="NUGET_PACKAGES",
    )
    add(
        "cargo",
        "Rust: downloaded packages",
        "again",
        home / ".cargo",
        "The next build fetches what it needs.",
        var="CARGO_HOME",
        tail="registry",
    )
    add(
        "go",
        "Go: what it built",
        "again",
        cache / "go-build",
        "The next build makes it again, and takes longer.",
        var="GOCACHE",
        command="go clean -cache",
        only_in_use=True,
    )
    add(
        "go-mod",
        "Go: downloaded modules",
        "again",
        Path(env.get("GOPATH") or home / "go") / "pkg/mod",
        "The next build fetches what it needs.",
        var="GOMODCACHE",
        command="go clean -modcache",
        only_in_use=True,
    )
    for maker, which in (("JetBrains", ""), ("Google", "AndroidStudio")):
        for spot in _inside(
            cache / maker, which
        ):  # only the index: “caches” beside it goes with the local history of a person's own files, which cannot do without it
            add(
                "jetbrains",
                f"{spot.name}: what it noted about your code",
                "again",
                spot / "index",
                "It makes this again the next time you open a project, and that takes a while. Close it first.",
            )
    add(
        "electron",
        "Electron: downloads",
        "again",
        cache / "electron" / ("Cache" if win else ""),
        "For building desktop apps. Apps you use are not in here.",
        var="electron_config_cache",
    )
    add(
        "electron-builder",
        "Electron Builder: downloads",
        "again",
        cache / "electron-builder" / ("Cache" if win else ""),
        "For building desktop apps. Apps you use are not in here.",
        var="ELECTRON_BUILDER_CACHE",
    )
    add(
        "node-gyp",
        "node-gyp: files to build with",
        "again",
        cache / "node-gyp" / ("Cache" if win else ""),
        "The next build fetches what it needs.",
    )
    if mac:
        add(
            "xcode",
            "Xcode: what it built",
            "again",
            home / "Library/Developer/Xcode/DerivedData",
            "The next build makes it again, and takes longer. Close Xcode first.",
        )
        add(
            "brew",
            "Homebrew: downloads",
            "again",
            cache / "Homebrew",
            "What is installed stays installed.",
            var="HOMEBREW_CACHE",
        )
    add(
        "playwright",
        "Playwright: browsers for tests",
        "fetch",
        cache / "ms-playwright",
        "Run “npx playwright install” before the next test.",
        var="PLAYWRIGHT_BROWSERS_PATH",
        command="npx playwright uninstall --all",
        only_in_use=True,
    )
    add(
        "puppeteer",
        "Puppeteer: browsers for tests",
        "fetch",
        home / ".cache/puppeteer",
        "Run “npx puppeteer browsers install” before the next test.",
        var="PUPPETEER_CACHE_DIR",
    )
    add(
        "cypress",
        "Cypress: the test program",
        "fetch",
        local / "Cypress/Cache" if win else cache / "Cypress",
        "Run “npx cypress install” before the next test.",
        var="CYPRESS_CACHE_FOLDER",
    )

    # pnpm makes one more on every drive with projects on it. Only drives that something above is on are looked at.
    for drive in sorted({p.path.anchor for p in out if win and p.path.drive}):
        store(Path(drive) / ".pnpm-store")

    keep = "leave"
    if win:
        add(
            "docker",
            "Docker",
            keep,
            local / "Docker/wsl",
            "Its disk can hold databases and other work that is nowhere else.",
        )
    elif mac:
        add(
            "docker",
            "Docker",
            keep,
            home / "Library/Containers/com.docker.docker/Data",
            "Its disk can hold databases and other work that is nowhere else.",
        )
    add(
        "avd",
        "Android emulators",
        keep,
        home / ".android/avd",
        "A pretend phone keeps its apps and data in here.",
        var="ANDROID_AVD_HOME",
    )
    add(
        "vbox",
        "Virtual machines",
        keep,
        home / "VirtualBox VMs",
        "A whole computer lies in each, with the work done on it.",
    )
    add(
        "hf",
        "Hugging Face models",
        keep,
        home / ".cache/huggingface",
        "Models take long to fetch again, and some are withdrawn.",
        var="HF_HOME",
        tail="hub",
    )
    add(
        "ollama",
        "Ollama models",
        keep,
        home / ".ollama/models",
        "Models take long to fetch again, and some are your own.",
        var="OLLAMA_MODELS",
    )
    add(
        "lmstudio",
        "LM Studio models",
        keep,
        home / ".lmstudio/models",
        "Models take long to fetch again, and some are withdrawn.",
    )
    return out


def _here(root: Path | None) -> Iterator[tuple[Place, str]]:
    """The places that exist inside this folder, or anywhere without one, by their real path. Each once. The slow part comes last, and only if it can matter."""
    base, seen = os.path.normcase(os.path.realpath(root)).rstrip("\\/") + os.sep if root else "", set()

    def inside(path: Path) -> str | None:
        try:
            if P.WINDOWS and P.leads_away(str(path)):
                return None
            if P.is_link(str(path)) or not path.is_dir():  # a link says nothing about what it leads to
                return None
            real = os.path.realpath(path).removeprefix("\\\\?\\")
        except (OSError, ValueError):
            return None
        return real if (os.path.normcase(real) + os.sep).startswith(base) else None

    def every() -> Iterator[Place]:
        yield from places(*world())
        for t in temps(*world()):
            real = os.path.normcase(os.path.realpath(t)).rstrip("\\/") + os.sep
            if real.startswith(base) or base.startswith(real):  # the opened folder can also lie in there
                yield from thrown(t)

    for p in every():
        real = inside(p.path)
        if real and os.path.normcase(real) + os.sep != base and os.path.normcase(real) not in seen:
            seen.add(os.path.normcase(real))
            yield p, real


def any_here(root: Path) -> bool:
    return next(_here(root), None) is not None


def _takes(st: os.stat_result) -> int:
    """The space a file really takes. Windows keeps a very small one in its list of files, and gives any other whole blocks."""
    if not P.WINDOWS:
        return st.st_blocks * 512
    return st.st_size if st.st_size <= 600 else -(-st.st_size // 4096) * 4096


def under(root: Path) -> list[str]:
    """The same places as paths in the index. Clear out leaves them to this check: a program would miss a cache that moved."""
    base = os.path.realpath(root).removeprefix("\\\\?\\")
    return [os.path.relpath(real, base).replace(os.sep, "/") for _, real in _here(root)]


def _weigh(folder: str, now: int, until: float, cancelled: Callable[[], bool]) -> tuple[int, int, int, bool]:
    """Bytes, files, last change, and was all of it counted? Links are not followed. A date in the future is no date."""
    size = n = newest = 0
    todo, whole = [P.native(folder)], True
    while todo:
        if time.monotonic() > until or cancelled():
            return size, n, newest, False
        try:
            with os.scandir(todo.pop()) as it:
                for e in it:
                    try:
                        if P.is_door(e):
                            continue
                        st = e.stat(follow_symlinks=False)
                    except OSError:  # it may be cleaned up at this very moment
                        whole = False
                        continue
                    if newest < st.st_mtime_ns <= now:
                        newest = st.st_mtime_ns
                    if e.is_dir(follow_symlinks=False):
                        todo.append(e.path)
                    else:
                        size, n = size + _takes(st), n + 1
        except FileNotFoundError:
            continue
        except OSError:
            whole = False
    return size, n, newest, whole


def _command(p: Place, real: str) -> str:
    """Only for a path that means the same in every shell."""
    path = os.path.dirname(real) if p.up else real
    return p.command.replace("{path}", path) if p.command and re.fullmatch(r"[\w .:\\/()+-]+", path) else ""


def look(store: Store, progress: Progress = lambda **_: None, cancelled: Callable[[], bool] = lambda: False) -> dict:
    """Weigh every known place in the opened folder, and remember it for the page."""
    out = weigh(store.root, progress, cancelled)
    store.set("mess", out)
    return out


def weigh(
    root: Path | None, progress: Progress = lambda **_: None, cancelled: Callable[[], bool] = lambda: False
) -> dict:
    """Weigh every known place in this folder, or all of them on this computer. Reads names, sizes and dates, and changes nothing."""
    now, until = time.time_ns(), time.monotonic() + ALL
    parts: list[tuple[int, str]] = []
    found = list(_here(root))
    names: dict[int, list[str]] = {}
    for i, (p, real) in enumerate(found):
        if p.pick:
            try:
                with os.scandir(real) as it:
                    names[i] = sorted(
                        e.name
                        for e in it
                        if re.fullmatch(p.pick, e.name) and not P.is_door(e) and e.is_dir(follow_symlinks=False)
                    )
            except OSError:
                names[i] = []
        parts += [(i, os.path.join(real, name)) for name in names[i]] if p.pick else [(i, real)]
    sums = [[0, 0, 0, True] for _ in found]
    files = 0
    parts.sort(
        key=lambda part: bool(found[part[0]][0].pick)
    )  # finished test folders can hold millions of files, so they go last
    with ThreadPoolExecutor(8) as pool:
        for k, ((i, _), (size, n, newest, whole)) in enumerate(
            zip(parts, pool.map(lambda part: _weigh(part[1], now, until, cancelled), parts))
        ):
            s = sums[i]
            s[0], s[1], s[2], s[3] = s[0] + size, s[1] + n, max(s[2], newest), s[3] and whole
            files += n
            progress(stage="Weighing known places", done=k + 1, total=len(parts), files=files, at=found[i][0].name)
    if cancelled():
        raise Cancelled

    groups: dict[str, list[dict]] = {g: [] for g, *_ in GROUPS}
    left = []
    for i, (p, real) in enumerate(found):
        size, n, newest, whole = sums[i]
        if size < WORTH:
            continue
        item = {
            "id": p.id,
            "name": p.name,
            "path": real,
            "size": size,
            "n": n,
            "whole": whole,
            "about": p.about,
            "moved": p.moved,
            "folders": len(names.get(i, ())),
        }
        why = ""
        if p.group == "leave":
            why = p.about
        elif p.pick:  # the program's own word for it counts for more than a date
            pass
        elif not whole:
            why = "Not all of it could be checked."
        elif not newest:
            why = "Its dates lie in the future, so there is no telling when it was last used."
        elif now - newest < p.calm * DAY:
            days = (dt.date.fromtimestamp(now / 1e9) - dt.date.fromtimestamp(newest / 1e9)).days
            why = f"Something in it changed {'today' if days < 1 else 'yesterday' if days == 1 else f'{days} days ago'}, so it may still be needed."
        if why:
            left.append(item | {"why": why})
            continue
        when = (
            f"Last changed {(d := dt.datetime.fromtimestamp(newest / 1e9)).day} {d:%B %Y}"
            if newest and not p.pick
            else ""
        )
        groups[p.group].append(item | {"when": when, "command": _command(p, real)})
    for items in (*groups.values(), left):
        items.sort(key=lambda x: (-x["size"], x["path"]))
    out = {
        "at": now // 10**9,
        "groups": [
            {"id": g, "title": t, "about": a, "bytes": sum(x["size"] for x in groups[g]), "items": groups[g]}
            for g, t, a in GROUPS
            if groups[g]
        ],
        "left": left,
        "bytes": sum(x["size"] for g in groups.values() for x in g),
        "n": sum(map(len, groups.values())),
    }
    return out
