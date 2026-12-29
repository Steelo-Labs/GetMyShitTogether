"""Tries a plan of tidy.py or of fix.py: a new branch, in a new folder beside the project, with the project's own tests before and after.

This is the one file that writes to a repository, and what it can write is in STEPS: new objects, one new branch, one new
folder for it. The folder you work in, its files, its index and the branch you are on stay as they are. Nothing is merged,
pushed or taken away, and the new branch and its folder stay for you to look at.

It is also the one file that runs commands of a project. Only those that offers() finds in the commit itself, only when a
person picked them, and only in the new folder.
"""

from __future__ import annotations

import atexit
import json
import os
import posixpath
import re
import subprocess
import sys
import threading
import time
import tomllib
from collections import defaultdict
from collections.abc import Callable

from . import fix, git, tidy, work
from . import paths as P
from .scan import Cancelled, Progress

_ID, _NEW, _WORDS = r"[0-9a-f]{40,64}", r"gmst-tidy-[0-9]{1,4}", r"[^-\0][^\0]*"
# All that git may be told to do here, each with the only words that may follow. hash-object, mktree and commit-tree add
# objects that nothing names yet. update-ref with only zeros at the end refuses when there is such a branch already.
# config only lists. switch is only used in the new folder, and refuses when a changed file would be lost.
STEPS = [
    ("config", "--list", "--includes", "--show-scope", "-z"),
    ("hash-object", "-w", "--stdin"),
    ("mktree", "-z", "--batch"),
    ("commit-tree", "-p", _ID, "-m", _WORDS, _ID),
    ("update-ref", f"refs/heads/{_NEW}", _ID, "0{40,64}"),
    ("worktree", "add", "--detach", _WORDS, _ID),
    ("switch", "--no-guess", _NEW),
    ("switch", "--detach", _ID),
]
# The second would make git write a line into the settings of the person's own repository.
STILL = ["-c", "submodule.recurse=false", "-c", "worktree.useRelativePaths=false"]
LFS = {
    "git-lfs clean -- %f",
    "git-lfs smudge -- %f",
    "git-lfs smudge --skip -- %f",
    "git-lfs filter-process",
    "git-lfs filter-process --skip",
}
# What LFS notes in a repository by itself. Its other settings can name programs, so they count as one.
LFS_NOTES = re.compile(
    r"lfs\.(repositoryformatversion|url|pushurl|locksverify|fetchinclude|fetchexclude|.*\.(access|locksverify))", re.S
)
LONGEST = 30 * 60  # seconds for one command
WIDE = 12  # folders of one repository with commands of their own
CHECKS = re.compile(r"(tests?|check|lint|typecheck|type-check|types|tsc|build|validate|verify|unit)([:._-][\w:.-]*)?")
NOT_CHECKS = re.compile(
    r"(^|[:._-])(watch|update|deploy|release|publish|prod|production|live|fix|write|open|ui|debug|dev|serve|start|clean|reset|seed|push)([:._-]|$)"
)
ASIDE = re.compile(r"(^|/)(node_modules|vendor|third_party|fixtures?|examples?|templates?|testdata|\.[^/]+)(/|$)")
TOPS = {
    "package.json",
    "pyproject.toml",
    "setup.py",
    "requirements.txt",
    "pytest.ini",
    "tox.ini",
    "go.mod",
    "Cargo.toml",
    "pubspec.yaml",
    "Makefile",
    "makefile",
    "composer.json",
    "deno.json",
    "deno.jsonc",
}


# ---- what git is told ----


def _write(repo: str, *step: str, given: bytes = b"", env: dict | None = None) -> str | None:
    if not any(len(step) == len(known) and all(map(re.fullmatch, known, step)) for known in STEPS):
        raise ValueError(f"git {' '.join(step)} is not one of the steps")
    if not (exe := git.program()):
        raise ValueError("This needs git, and it was not found on this computer.")
    if why := git.refused(repo):
        raise ValueError(why)
    around = (
        {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        | {
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_NO_LAZY_FETCH": "1",
            "LC_ALL": "C",
            "GIT_ALLOW_PROTOCOL": "none",
            "GIT_LFS_SKIP_SMUDGE": "1",
        }
        | (env or {})
    )  # LFS would fetch what is not here, with the programs and places that the repository names
    with subprocess.Popen(
        [exe, *git.CALM, *STILL, "-C", repo, *step],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env=around,
        creationflags=0x08000000 if P.WINDOWS else 0,
    ) as p:
        out, _ = p.communicate(given)
    return out.decode("utf-8", "replace") if p.returncode == 0 else None


def _must(got: str | None, what: str) -> str:
    if got is None:
        raise ValueError(f"Git could not {what}. Your own folder and branch are as they were.")
    return got.strip()


def _starts(repo: str) -> str:
    """What the settings of this repository itself could start when files are written, if anything. A repository may come from anywhere, and nobody picked that.
    Git reads them, as only git knows how. What a person set for all of their repositories is their own choice, and Git LFS does one known thing."""
    said = _must(
        _write(repo, "config", "--list", "--includes", "--show-scope", "-z"), "read the settings of this repository"
    ).split("\0")
    for scope, line in zip(said[::2], said[1::2]):
        key, _, value = line.partition("\n")
        what = key.lower()
        if scope in ("local", "worktree") and (
            what.startswith(("hook.", "include.", "includeif."))
            or re.fullmatch(r"filter\..*\.(clean|smudge|process)", what, re.S)
            and value not in LFS
            or what.startswith("lfs.")
            and not LFS_NOTES.fullmatch(what)
        ):
            return "".join(c if c.isprintable() else "\ufffd" for c in f"{key} = {value}")[:120]
    return ""


def _state(repo: str) -> dict[str, object]:
    """What the new folder shares with the person's own: a command that runs there can reach it."""
    notes = {}
    for ask in ("--git-common-dir", "--git-dir"):
        where = os.path.join(repo, (git.ask(repo, "rev-parse", ask) or "").strip())
        for name in ("config", "config.worktree", "HEAD"):
            try:
                with open(os.path.join(where, name), "rb") as f:
                    notes[ask, name] = f.read()
            except OSError:
                pass
    refs = (git.ask(repo, "for-each-ref", "--format=%(refname) %(objectname)") or "").splitlines()
    return {
        "settings": [v for (_, name), v in notes.items() if name != "HEAD"],
        "branches, tags or stash": [r for r in refs if not re.match(rf"refs/heads/{_NEW} ", r)],
        "checked out version": [v for (_, name), v in notes.items() if name == "HEAD"],
    }


def _entries(repo: str, at: str) -> dict[bytes, tuple[bytes, bytes, bytes]]:
    """Every file of a commit: path to (mode, kind, id). In bytes, as a path may be in any letters."""
    with git._start(repo, "ls-tree", "-r", "-z", "--full-tree", at, stdin=subprocess.DEVNULL) as p:
        out = p.stdout.read()
    if p.returncode:
        raise ValueError(f"{repo} cannot be read with git.")
    return {path: tuple(head.split()) for head, _, path in (line.partition(b"\t") for line in out.split(b"\0") if line)}


def _tree(repo: str, entries: dict[bytes, tuple[bytes, bytes, bytes]]) -> str:
    """The id of a tree with these files, from the deepest folders up. No index is used, neither theirs nor another."""

    def deep(folder: bytes) -> int:
        return folder.count(b"/") + 1 if folder else 0

    inside: dict[bytes, list[bytes]] = defaultdict(list)
    known = {b""}
    for path, (mode, kind, blob) in entries.items():
        folder, _, name = path.rpartition(b"/")
        inside[folder].append(b"%s %s %s\t%s" % (mode, kind, blob, name))
        while folder not in known:
            known.add(folder)
            folder = folder.rpartition(b"/")[0]
    made = ""
    for level in sorted(set(map(deep, known)), reverse=True):
        some = sorted(d for d in known if deep(d) == level)
        got = _must(
            _write(
                repo,
                "mktree",
                "-z",
                "--batch",
                given=b"".join(b"".join(e + b"\0" for e in inside[d]) + b"\0" for d in some),
            ),
            "write the new version",
        ).split()
        if len(got) != len(some):
            raise ValueError("Git could not write the new version. Your own folder and branch are as they were.")
        for d, made in zip(some, got):
            if d:
                up, _, name = d.rpartition(b"/")
                inside[up].append(b"040000 tree %s\t%s" % (made.encode(), name))
    return made


def make(
    repo: str, at: str, moves: dict[str, str], texts: dict[str, str], said: str, added: dict[str, str] | None = None
) -> str:
    """A commit on top of this one, with the files moved, these texts by their old path, and these files added. No branch names it yet."""
    entries = _entries(repo, at)
    if _tree(repo, entries) != (git.ask(repo, "rev-parse", "--verify", "-q", at + "^{tree}") or "").strip():
        raise ValueError("This repository cannot be written the way it was read, so nothing was made.")
    for path, text in texts.items():
        mode, kind, _ = entries[path.encode()]
        entries[path.encode()] = (
            mode,
            kind,
            _must(_write(repo, "hash-object", "-w", "--stdin", given=text.encode()), "keep a changed file").encode(),
        )
    new = {p.encode(): to.encode() for p, to in moves.items()}
    out = {new.get(path, path): e for path, e in entries.items()}
    if len(out) != len(entries) or not new.keys() <= entries.keys():
        raise ValueError("Two files would land on the same place, so nothing was made.")
    there = {
        p.lower() for path in out for p in (path, *(path[:i] for i, c in enumerate(path) if c == 47))
    }  # files and folders. Windows and Mac take a.ts and A.ts for one
    for path, text in (added or {}).items():
        up = [path.encode()[:i] for i, c in enumerate(path.encode()) if c == 47]
        if path.encode().lower() in there or any(d in out for d in up):
            raise ValueError(f"{path} is there already, so nothing was made.")
        out[path.encode()] = (
            b"100644",
            b"blob",
            _must(_write(repo, "hash-object", "-w", "--stdin", given=text.encode()), "keep a new file").encode(),
        )
    words = ("-p", at, "-m", said, _tree(repo, out))
    nobody = {
        f"GIT_{who}_{what}": v
        for who in ("AUTHOR", "COMMITTER")
        for what, v in (("NAME", "GetMyShitTogether"), ("EMAIL", "gmst@localhost"))
    }
    return _must(
        _write(repo, "commit-tree", *words) or _write(repo, "commit-tree", *words, env=nobody), "make the commit"
    )  # who never told git a name gets this one


def shows(folder: str) -> str:
    """The command that shows the change. None for a path with a sign that some terminal may read as more than a path, such as a curly quote in PowerShell."""
    return f'git -C "{folder}" show' if re.fullmatch(r"[\w .:/\\()+@,-]+", folder) else ""


def _place(repo: str) -> tuple[str, str]:
    """A folder beside the project and a branch, both with a name that is not taken."""
    up, name = os.path.split(os.path.abspath(repo).rstrip("/\\"))
    if not name:
        raise ValueError("The project is a whole drive, so there is no place beside it.")
    taken = {
        b.lower() for b in (git.ask(repo, "for-each-ref", "--format=%(refname:short)", "refs/heads") or "").split()
    }
    listed = {
        os.path.normcase(os.path.abspath(w["path"])) for w in git.worktrees(repo) or []
    }  # git keeps the name of one that was moved or taken away
    for n in range(1, 10_000):
        if (
            (branch := f"gmst-tidy-{n}") not in taken
            and not os.path.lexists(folder := os.path.join(up, f"{name}-tidy-{n}"))
            and os.path.normcase(folder) not in listed
        ):
            return folder, branch
    raise ValueError("There are too many tries beside this project already.")


# ---- which commands the project has ----


def offers(repo: str, at: str) -> list[dict]:
    """The tests and checks that this commit has: id, say (the command as a person writes it), folder, on (picked at first), and first: what sets up the folder."""
    ids = {path: blob for path, blob, size in git.files(repo, at) if size < 2_000_000}
    folder_of, name_of = posixpath.dirname, posixpath.basename
    want = [
        p
        for p in ids
        if (name_of(p) in TOPS or re.fullmatch(r"requirements[\w.-]*\.txt", name_of(p)) or p.endswith(".sln"))
        and p.count("/") <= 2
        and not ASIDE.search(folder_of(p))
        and re.fullmatch(r"[\w@.+/-]*", p)
    ]
    dirs = sorted({folder_of(p) for p in want} | {""}, key=lambda d: (d.count("/") if d else -1, d))[:WIDE]
    want = [p for p in want if folder_of(p) in dirs]
    text = {p: raw.decode("utf-8", "replace") for p, raw in zip(want, git.read(repo, [ids[p] for p in want]))}
    out: list[dict] = []

    def add(
        folder: str, command: list[str], setup: list[list[str]] = (), where: str | None = None, on: bool = True
    ) -> None:
        first = (
            {
                "steps": list(setup),
                "folder": folder if where is None else where,
                "say": " && ".join(map(" ".join, setup)),
            }
            if setup
            else None
        )
        out.append(
            {
                "id": f"{folder}: {' '.join(command)}",
                "say": " ".join(command),
                "folder": folder,
                "command": command,
                "on": on,
                "first": first,
            }
        )

    def has(folder: str, *names: str) -> bool:
        return any(posixpath.join(folder, n) in ids for n in names)

    def table(text: str) -> dict:
        try:
            got = json.loads(text or "{}")
        except ValueError:
            return {}
        return got if isinstance(got, dict) else {}

    tested = [
        folder_of(p)
        for p in ids
        if re.fullmatch(r"(test_.*|.*_test)\.py", name_of(p)) and not ASIDE.search(folder_of(p))
    ]
    python = {
        d
        for d in dirs
        if d
        and has(d, "pyproject.toml", "setup.py", "requirements.txt", "pytest.ini", "tox.ini")
        and any((t + "/").startswith(d + "/") for t in tested)
    }
    if any(not any((t + "/").startswith(d + "/") for d in python) for t in tested):
        python.add("")
    for d in dirs:

        def read(name: str, d: str = d) -> str:
            return text.get(posixpath.join(d, name), "")

        package = table(read("package.json"))
        scripts = package.get("scripts") if isinstance(package.get("scripts"), dict) else {}
        checks = [
            k
            for k, v in scripts.items()
            if CHECKS.fullmatch(k) and not NOT_CHECKS.search(k) and "no test specified" not in str(v)
        ]
        if checks:
            program, setup, where = _manager(d, has, package)
            for k in sorted(checks, key=lambda k: (k not in ("test", "tests"), "type" not in k, k))[:12]:
                add(d, [program, "run", k], setup, where, k in ("test", "tests", "typecheck", "type-check"))
        if d in python:
            if has(d, "uv.lock"):
                add(d, ["uv", "run", "pytest"], [["uv", "sync"]])
            elif has(d, "poetry.lock"):
                add(d, ["poetry", "run", "pytest"], [["poetry", "install"]])
            else:
                add(
                    d,
                    ["python", "-m", "pytest"],
                    [
                        ["python", "-m", "venv", ".venv"],
                        ["python", "-m", "pip", "install", "--quiet", *_needs(d, ids, read), "pytest"],
                    ],
                )
        if has(d, "go.mod"):
            add(d, ["go", "test", "./..."])
        if has(d, "Cargo.toml") and not any(o["command"][0] == "cargo" for o in out):
            add(d, ["cargo", "test"])
        if has(d, "pubspec.yaml") and any(p.startswith(posixpath.join(d, "test/")) for p in ids):
            tool = "flutter" if re.search(r"sdk:\s*flutter", read("pubspec.yaml")) else "dart"
            add(d, [tool, "test"], [[tool, "pub", "get"]])
        if any(folder_of(p) == d and p.endswith(".sln") for p in want):
            add(d, ["dotnet", "test"])
        if re.search(r'"test"\s*:', read("deno.json") + read("deno.jsonc")):
            add(d, ["deno", "task", "test"])
        composer = table(read("composer.json")).get("scripts")
        if isinstance(composer, dict) and "test" in composer:
            add(d, ["composer", "run-script", "test"], [["composer", "install", "--no-interaction"]])
        for k in dict.fromkeys(
            re.findall(r"^(test|tests|check|lint)[ \t]*:(?!=)", read("Makefile") or read("makefile"), re.M)
        ):
            add(d, ["make", k], on=k in ("test", "tests") and not any(o["folder"] == d and o["on"] for o in out))
    if any(o["on"] and not o["folder"] for o in out):  # what the top folder tests is the first choice
        for o in out:
            o["on"] = o["on"] and not o["folder"]
    return out


def _manager(folder: str, has: Callable, package: dict) -> tuple[str, list[list[str]], str]:
    """The program that installs the packages of this folder, how, and in which folder: in a workspace that is one further up."""
    up = folder
    while True:
        if has(up, "pnpm-lock.yaml"):
            return "pnpm", [["pnpm", "install", "--frozen-lockfile"]], up
        if has(up, "yarn.lock"):
            return "yarn", [["yarn", "install", "--immutable" if has(up, ".yarnrc.yml") else "--frozen-lockfile"]], up
        if has(up, "bun.lock", "bun.lockb"):
            return "bun", [["bun", "install", "--frozen-lockfile"]], up
        if has(up, "package-lock.json", "npm-shrinkwrap.json"):
            return "npm", [["npm", "ci"]], up
        if not up:
            break
        up = posixpath.dirname(up)
    named = str(package.get("packageManager", "")).split("@")[0]
    program = named if named in ("pnpm", "yarn", "bun") else "npm"
    return (
        program,
        [[program, "install"]]
        if any(package.get(k) for k in ("dependencies", "devDependencies", "workspaces"))
        else [],
        folder,
    )


def _needs(folder: str, ids: dict, read: Callable) -> list[str]:
    """What pip has to install for the tests of this folder."""
    out = []
    for p in sorted(ids):
        name = posixpath.basename(p)
        if posixpath.dirname(p) == folder and re.fullmatch(
            r"requirements([-_.](dev|tests?|testing|ci))?\.txt|(dev|test)[-_]requirements\.txt", name
        ):
            out += ["-r", name]
    try:
        project = tomllib.loads(read("pyproject.toml"))
    except tomllib.TOMLDecodeError:
        project = {}
    about = project.get("project") if isinstance(project.get("project"), dict) else {}
    extras = [e for e in about.get("optional-dependencies") or {} if e in ("dev", "test", "tests", "testing")]
    if about or "build-system" in project or read("setup.py"):
        out += ["-e", f".[{','.join(extras)}]" if extras else "."]
    return out


# ---- running them ----

_running: set[Callable] = set()


@atexit.register
def _end_all() -> None:
    for end in list(_running):
        end()


def _path() -> list[str]:
    inside = os.path.normcase(getattr(sys, "_MEIPASS", ""))  # the folder that the download unpacks itself in
    return [
        d
        for d in (d.strip('"') for d in os.environ.get("PATH", "").split(os.pathsep))
        if os.path.isabs(d) and not (inside and os.path.normcase(d).startswith(inside))
    ]


def _program(name: str, folder: str) -> str | None:
    """From the places where programs are installed. Never from the folder we happen to be in. The one exception is the Python that was just set up."""
    names = [name]
    if name == "python":
        if os.path.isfile(
            own := os.path.join(folder, ".venv", *(("Scripts", "python.exe") if P.WINDOWS else ("bin", "python")))
        ):
            return own
        names = ["python", "py"] if P.WINDOWS else ["python3", "python"]
    here = os.path.realpath(os.getcwd())
    for one in names:
        for d in _path():
            for ext in (".exe", ".cmd", ".bat") if P.WINDOWS else ("",):
                if (
                    os.path.realpath(d) != here
                    and os.path.isfile(p := os.path.join(d, one + ext))
                    and os.access(p, os.X_OK)
                ):
                    return p
    return None


def _around() -> dict[str, str]:
    """HUSKY and CI: what sets up git hooks leaves that out then. It would write into the settings that the new folder shares with the person's own. And Poetry would install into the Python environment that is switched on."""
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("GIT_", "GMST_", "_PYI_"))
        and k not in ("VIRTUAL_ENV", "CONDA_PREFIX", "CONDA_DEFAULT_ENV")
    } | {"CI": "true", "PATH": os.pathsep.join(_path()), "HUSKY": "0", "COREPACK_ENABLE_DOWNLOAD_PROMPT": "0"}
    for k in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH"):  # the download has set these for itself, and kept what was there
        if getattr(sys, "frozen", False) and env.pop(k, None) and (was := os.environ.get(k + "_ORIG")):
            env[k] = was
    return env


def _go(command: list[str], folder: str) -> tuple[subprocess.Popen, Callable[[], None]]:
    """Starts a command, and gives what ends it with everything that it started. On Linux and Mac that is all but what put itself in a session of its own."""
    if not P.WINDOWS:
        import signal

        p = subprocess.Popen(
            command,
            cwd=folder,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env=_around(),
            start_new_session=True,
        )

        def stop() -> None:
            _running.discard(stop)
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except OSError:
                pass  # all of it has ended

        _running.add(stop)
        return p, stop
    import ctypes

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = ctypes.c_void_p
    job = ctypes.c_void_p(k.CreateJobObjectW(None, None))
    limits = (ctypes.c_uint64 * 18)()  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION. The third holds the flags
    limits[2] = 0x2000  # all of it ends when the job is closed, and it is closed when we end
    k.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits))
    p = subprocess.Popen(
        command,
        cwd=folder,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env=_around(),
        creationflags=0x08000000 | 0x4,
    )  # no window, and asleep until it is in the job
    handle = ctypes.c_void_p(int(p._handle))
    k.AssignProcessToJobObject(job, handle)
    ctypes.WinDLL("ntdll").NtResumeProcess(handle)

    def end() -> None:
        if end in _running:
            _running.discard(end)
            k.TerminateJobObject(job, 1)
            k.CloseHandle(job)
            if p.poll() is None:
                p.kill()

    _running.add(end)
    return p, end


def _run(
    command: list[str], folder: str, cancelled: Callable[[], bool] = lambda: False, longest: float | None = None
) -> tuple[str, str]:
    """(passed, failed, slow or missing, the last of what it said). What it said is not written down anywhere."""
    if not os.path.isdir(folder):
        return "missing", "The folder is not there."
    if not (exe := _program(command[0], folder)):
        return "missing", f"{command[0]} was not found on this computer."
    try:
        p, end = _go([exe, *command[1:]], folder)
    except OSError as e:
        return "missing", f"{command[0]} could not start: {e.strerror}"
    last = bytearray()

    def listen() -> None:
        while chunk := p.stdout.read1(65536):
            last.extend(chunk)
            del last[:-8000]

    ear = threading.Thread(target=listen, daemon=True)
    ear.start()
    until, state = time.monotonic() + (longest or LONGEST), "slow"
    try:
        while time.monotonic() < until:
            if cancelled():
                raise Cancelled
            try:
                state = "passed" if p.wait(0.2) == 0 else "failed"
                break
            except subprocess.TimeoutExpired:
                pass
    finally:
        end()
        p.wait()
        ear.join(5)
    text = re.sub(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07", "", bytes(last).decode("utf-8", "replace")).replace(
        "\r\n", "\n"
    )
    return state, "\n".join(
        "".join(c if c.isprintable() or c == "\t" else "\ufffd" for c in line)[:400]
        for line in text.strip().split("\n")[-40:]
    )


# ---- the try ----


def _left(folder: str, moves: dict[str, str], known: set[str]) -> str:
    """Something that a build made of a script at its old place, such as dist/scripts/a.js. A test may have used that one, so its answer says less."""
    old = {(posixpath.basename(posixpath.dirname(p)), posixpath.basename(p).split(".")[0]) for p in moves if "/" in p}
    seen = 0
    for at, dirs, names in os.walk(folder):
        dirs[:] = [
            d
            for d in dirs
            if not d.startswith(".")
            and d not in ("node_modules", "venv", "__pycache__", "coverage")
            and not P.is_link(os.path.join(at, d))
        ]
        seen += len(names)
        if seen > 200_000:
            break
        for n in names:
            if n.endswith((".js", ".cjs", ".mjs", ".py", ".exe")) and (os.path.basename(at), n.split(".")[0]) in old:
                path = os.path.relpath(os.path.join(at, n), folder).replace("\\", "/")
                if path not in known:
                    return path
    return ""


TRIES = 12  # fixes that may be left out one by one. After that only those that passed stay


def _say(f: dict) -> str:
    """The message of the commit for one fix."""
    return f"Bring in {f['name']} from one place\n\nIt was in {len(f['at'])} files, word for word. Now it is in {f['keep']}, and they bring it in from there.\n\nMade by GetMyShitTogether."


def attempt(
    repos: list[dict],
    repo: str,
    picked: list[str],
    setup: bool = True,
    progress: Progress = lambda **_: None,
    cancelled: Callable[[], bool] = lambda: False,
    fixes: bool = False,
) -> dict:
    """Makes the branch for the plan that was kept, and runs the picked commands before and after. What came of it is kept for the page.

    fixes: the plan is one of fix.py. Then each fix is a commit, and one that the tests do not pass with is left out."""
    plan, this = work.load("fix" if fixes else "tidy"), next((r for r in repos if r["path"] == repo), None)
    if not this or not plan or plan["repo"] != repo or not plan["fixes" if fixes else "moves"]:
        raise ValueError("Make a plan first.")
    at = plan["commit"]
    if tidy.commit(repo, plan["version"]) != at:
        raise ValueError("Something newer was committed after this plan. Look again first.")
    tests = [o for o in offers(repo, at) if o["id"] in picked]
    if len(tests) != len(set(picked)):
        raise ValueError("That is not one of the commands of this repository.")
    if what := _starts(repo):
        raise ValueError(
            f"The settings of this repository (.git/config) can start something by themselves: {what}. Nobody picked that, so no branch was made."
        )
    moves: dict[str, str] = {}
    chain: list[tuple[dict, str]] = []  # each fix, and the commit with it and all before it

    def commits(some: list[dict]) -> None:
        chain.clear()
        for i, f in enumerate(some):
            progress(stage="Making the changes", done=i, total=len(some))
            if cancelled():
                raise Cancelled
            chain.append((f, make(repo, chain[-1][1] if chain else at, {}, f["texts"], _say(f), f["added"])))

    if fixes:
        got = fix.plan(repo, at, most=plan["most"], product=plan["product"], progress=progress, cancelled=cancelled)
        if [f["id"] for f in got["fixes"]] != [f["id"] for f in plan["fixes"]]:
            raise ValueError("The plan would be another one now. Look again first.")
        commits(got["fixes"])
        new = chain[-1][1]
    else:
        moves = {m["from"]: m["to"] for m in plan["moves"]}
        got = tidy.plan(repo, at, moves, [r for r in repos if r["path"] != repo], progress, cancelled)
        if {m["from"]: m["to"] for m in got["moves"]} != moves or json.loads(json.dumps(got["edits"])) != plan["edits"]:
            raise ValueError("The plan would be another one now. Look again first.")
        progress(stage="Making the branch")
        many = f"{len(moves):,} script{'s' * (len(moves) != 1)}"
        new = make(
            repo,
            at,
            moves,
            got["texts"],
            f"Move {many} into folders\n\nMade by GetMyShitTogether, with the lines that name them. Only paths changed.",
        )
    if cancelled():
        raise Cancelled
    folder, branch = _place(repo)
    _must(_write(repo, "worktree", "add", "--detach", folder, at), f"make the folder {folder}")

    firsts = {(f["folder"], f["say"]): f for o in tests if setup and (f := o["first"])}
    todo = [f["steps"] for f in firsts.values()] + [[o["command"]] for o in tests]
    steps = [
        {"say": x["say"], "folder": x["folder"], "setup": "steps" in x, "before": "", "after": ""}
        for x in [*firsts.values(), *tests]
    ]
    said: list[str] = [""] * len(steps)
    out = {
        "at": time.time(),
        "plan": plan["at"],
        "repo": repo,
        "name": os.path.basename(repo.rstrip("/\\")),
        "commit": at,
        "new": new,
        "branch": "",
        "folder": folder,
        "show": shows(folder),
        "moves": len(moves),
        "verdict": "stopped",
        "why": "It was stopped before the end.",
        "steps": steps,
        "changed": [],
    } | ({"fixes": [], "out": [], "show": shows(folder) and f'git -C "{folder}" diff {at[:12]} HEAD'} if fixes else {})
    was, kept = _state(repo), "fixed" if fixes else "tried"
    work.save(kept, out)  # if we are ended half way, the page still knows about the folder

    def one(i: int) -> tuple[str, str]:
        for command in todo[i]:
            place = os.path.join(folder, *steps[i]["folder"].split("/"))
            if command[:3] == ["python", "-m", "venv"] and (_program("python", place) or "").startswith(place):
                continue  # it is there already
            if command[:3] == ["python", "-m", "pip"] and not (_program("python", place) or "").startswith(place):
                return "missing", "The Python of the new folder is not there."  # and nothing goes into the person's own
            state, words = _run(command, place, cancelled)
            if state != "passed":
                return state, words
        return "passed", ""

    def all_of(when: str) -> bool:
        """Whether the set-up worked. Without it no test can say anything."""
        for i, step in enumerate(steps):
            progress(
                stage=f"{'With' if when == 'after' else 'Before'} the change: {step['say']}",
                done=i + len(steps) * (when == "after"),
                total=2 * len(steps),
            )
            step[when], words = one(i)
            said[i] = said[i] or words
            if step["setup"] and step[when] != "passed":
                return False
        return True

    def end(verdict: str, why: str) -> dict:
        now = _state(repo)
        out.update(verdict=verdict, why=why, changed=[k for k in was if was[k] != now[k]])
        work.save(kept, out)
        return out | {"said": said} | ({"left": left_out} if fixes else {})

    why: dict[str, str] = {}  # what a command said when it did not pass with this version

    def fails(commit: str, some: list[int]) -> list[int] | None:
        """Which of these commands do not pass with this version. None when the folder cannot be brought to it."""
        if _write(folder, "switch", "--detach", commit) is None:
            return None
        bad = []
        for i in some:
            for again in (False, True):
                state, words = one(i)
                if state == "passed":
                    if again:
                        steps[i]["after"] = "shaky"  # what says no one time and yes the next is not about the change
                    break
                why[commit] = words
            else:
                bad.append(i)
        return bad

    left_out: list[str] = []

    def narrow() -> str:
        """Leaves out the fixes that a command does not pass with. Gives the reason when it cannot tell."""
        nonlocal new
        sure = [i for i, s in enumerate(steps) if not s["setup"] and s["before"] == "passed"]
        gone: set[str] = set()
        stuck = "The tests changed files that the fixes change too, so the folder could not go from one version to the other."
        while sure and chain:
            progress(stage=f"With {len(chain):,} {'fix' if len(chain) == 1 else 'fixes'}")
            if (bad := fails(chain[-1][1], sure)) is None:
                return stuck
            if not bad:
                break
            low, high = 0, len(chain)  # with the first “low” fixes it passes, with the first “high” it does not
            if (base := fails(at, bad)) is None:
                return stuck
            if base:  # it does not pass without them either, this time
                for i in base:
                    steps[i]["after"] = "shaky"
                sure = [i for i in sure if i not in base]
                continue
            while high - low > 1:
                middle = (low + high) // 2
                progress(stage=f"Looking for the fix that does not work, among {high - low}")
                if (now := fails(chain[middle - 1][1], bad)) is None:
                    return stuck
                low, high = (low, middle) if now else (middle, high)
            gone.add(chain[high - 1][0]["id"])
            left_out.append(why.get(chain[high - 1][1], ""))
            out["out"].append(
                {k: chain[high - 1][0][k] for k in ("id", "name", "keep", "at")}
                | {"why": f"“{steps[bad[0]]['say']}” did not pass with it"}
            )
            left = {f["id"] for f, _ in (chain[:low] if len(gone) >= TRIES else chain)} - gone
            commits(fix.plan(repo, at, gone, plan["most"], plan["product"], progress, cancelled, left)["fixes"])
            new = chain[-1][1] if chain else at  # right away: when it ends early, the branch has what the list says
        for i in sure if chain else ():
            steps[i]["after"] = steps[i]["after"] or "passed"
        return ""

    ready = all_of("before")
    if fixes:
        doubt = narrow() if ready else ""
        out.update(new=new, fixes=[{k: f[k] for k in ("id", "name", "keep", "new", "at", "saves")} for f, _ in chain])
        if not chain:
            return end("broke", "The tests did not pass with any of them, so there is no branch.")
    _must(_write(repo, "update-ref", f"refs/heads/{branch}", new, "0" * len(new)), "make the branch")
    out["branch"] = branch
    work.save(kept, out)
    if _write(folder, "switch", "--no-guess", branch) is None:
        return end(
            "unsure",
            "The set-up or the tests changed files that the branch changes too. So the folder still has the version from before, and the branch was not tested.",
        )
    if not ready:
        return end(
            "unsure",
            "The project could not be set up in a new folder, so no test can say anything. The change has nothing to do with that.",
        )
    if not tests:
        return end("untested", "No test ran.")
    if fixes:
        if doubt:
            return end("unsure", doubt)
        if bad := next((s for s in steps if s["before"] != "passed"), None):
            return end(
                "unsure",
                f"“{bad['say']}” did not pass before the fixes either, so it cannot tell whether they are right.",
            )
        if any(s["after"] != "passed" for s in steps if not s["setup"]):
            return end(
                "unsure",
                "Something did not give the same answer each time it ran, also without the fixes. So it cannot tell.",
            )
        return end(
            "ready",
            "What passed before the fixes also passes with them."
            + (
                f" {len(out['out']):,} did not, and {'is' if len(out['out']) == 1 else 'are'} left out."
                if out["out"]
                else ""
            ),
        )
    all_of("after")
    for i, step in enumerate(steps):
        if step["before"] == "passed" and step["after"] in ("failed", "slow"):
            progress(stage=f"Once more: {step['say']}")  # what says yes one time and no the next is not about the moves
            if one(i)[0] == "passed":
                step["after"] = "shaky"
                continue
            progress(
                stage=f"Once more without the change: {step['say']}"
            )  # it may only work the first time in a folder
            if _write(folder, "switch", "--detach", at) is None:
                return end(
                    "unsure",
                    f"“{step['say']}” did not pass with the change. But it changed files, so it could not run once more without it.",
                )
            if one(i)[0] != "passed":
                step["after"] = "shaky"
            if _write(folder, "switch", "--no-guess", branch) is None:
                return end(
                    "unsure",
                    "The tests changed files that the branch changes too. So the folder has the version from before.",
                )
    if broke := next(
        (s for s in steps if s["before"] == "passed" and s["after"] in ("failed", "slow", "missing")), None
    ):
        return end("broke", f"“{broke['say']}” passed before the change, and not with it.")
    if bad := next((s for s in steps if s["before"] != "passed"), None):
        return end(
            "unsure",
            f"“{bad['say']}” did not pass before the change either, so it cannot tell whether the change is right.",
        )
    if any(s["after"] != "passed" for s in steps):
        return end(
            "unsure",
            "Something did not give the same answer each time it ran, also without the change. So it cannot tell.",
        )
    if built := _left(folder, moves, {p for p, _, _ in git.files(repo, new)}):
        return end(
            "unsure",
            f"All passed, but {built} was built from a script at its old place, and a test may have used that one.",
        )
    return end("ready", "What passed before the change also passes with it.")
