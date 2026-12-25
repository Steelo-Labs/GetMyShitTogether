"""Reads a repository through git, and only reads it.

This is the one file that starts another program for that, and it can only ask the questions in ASKS. What it reads
is what was committed, so a file that is being edited does not matter, and nothing is written, not even git's own index.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Iterator
from pathlib import Path

from . import paths as P

ASKS = {"rev-parse", "ls-tree", "cat-file", "log", "for-each-ref"}
# A repository may come from anywhere, and its settings can name programs to run. None of these asks needs one.
CALM = ["--no-pager", "--no-optional-locks", "--no-replace-objects", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "-c", "log.showSignature=false",
        "-c", "protocol.allow=never", "-c", "core.quotePath=false"]


def program() -> str | None:
    """Git, from the places where programs are installed. Never from the folder we happen to be in, where Windows would look first."""
    name, here = "git.exe" if P.WINDOWS else "git", os.path.realpath(os.getcwd())
    for d in os.environ.get("PATH", "").split(os.pathsep):
        d = d.strip('"')
        if os.path.isabs(d) and os.path.realpath(d) != here and os.path.isfile(p := os.path.join(d, name)) and os.access(p, os.X_OK):
            return p
    return None


def there() -> bool:
    return bool(program())


def _start(repo: str, ask: str, *rest: str, **how) -> subprocess.Popen:
    if ask not in ASKS:
        raise ValueError(f"git {ask} is not a question")
    exe = program()
    if not exe:
        raise ValueError("This needs git, and it was not found on this computer.")
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")} | {
        "GIT_TERMINAL_PROMPT": "0", "GIT_NO_LAZY_FETCH": "1", "LC_ALL": "C",
        "GIT_ALLOW_PROTOCOL": "none"}  # a list of what may be used to fetch. The settings of a repository cannot add to it
    return subprocess.Popen([exe, *CALM, "-C", repo, ask, *rest], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env,
                            creationflags=0x08000000 if P.WINDOWS else 0, **how)  # no black window for each question


def ask(repo: str, question: str, *rest: str) -> str | None:
    """The answer, or None when git has none."""
    with _start(repo, question, *rest, stdin=subprocess.DEVNULL) as p:
        out = p.stdout.read()
    return out.decode("utf-8", "replace") if p.returncode == 0 else None


def top(folder: str) -> str | None:
    """The top folder of the repository that this folder is in."""
    got = ask(folder, "rev-parse", "--show-toplevel") if os.path.isdir(folder) else None
    return str(Path(got.strip())) if got and got.strip() else None


def versions(repo: str) -> list[str]:
    """Which versions can be read: what is checked out here, and the main one that others share."""
    out = ["HEAD"] if ask(repo, "rev-parse", "--verify", "-q", "HEAD^{commit}") else []
    for ref in ("origin/HEAD", "origin/main", "origin/master"):
        got = ask(repo, "rev-parse", "--abbrev-ref", ref) if ref == "origin/HEAD" else ref
        if got and got.strip().startswith("origin/") and got.strip() != "origin/HEAD" and ask(repo, "rev-parse", "--verify", "-q", got.strip() + "^{commit}"):
            return [*out, got.strip()]
    return out


def _named(version: str) -> str:
    if version.startswith("-") or not version:
        raise ValueError("There is no such version.")
    return version


def files(repo: str, version: str) -> list[tuple[str, str, int]]:
    """(path, id of its content, bytes) of every file. Links and repositories inside this one are left out."""
    got = ask(repo, "ls-tree", "-r", "-l", "-z", "--full-tree", _named(version))
    if got is None:
        raise ValueError(f"{repo} cannot be read with git at {version}.")
    out = []
    for line in got.split("\0"):
        head, _, path = line.partition("\t")
        if path and (h := head.split())[1] == "blob" and h[0] != "120000":
            out.append((path, h[2], int(h[3])))
    return out


def read(repo: str, ids: list[str]) -> Iterator[bytes]:
    """What is in these files, in that order."""
    with _start(repo, "cat-file", "--batch", stdin=subprocess.PIPE) as p:
        try:
            for start in range(0, len(ids), 100):  # so that neither side waits for the other with a full pipe
                part = ids[start:start + 100]
                p.stdin.write("".join(i + "\n" for i in part).encode())
                p.stdin.flush()
                for _ in part:
                    head = p.stdout.readline().split()
                    if len(head) != 3:
                        yield b""
                        continue
                    yield p.stdout.read(int(head[2]))
                    p.stdout.read(1)
        finally:
            p.stdin.close()


def history(repo: str, version: str) -> dict[str, tuple[int, int]]:
    """For each path: when it last changed, in seconds, and in how many commits it changed."""
    out: dict[str, tuple[int, int]] = {}
    with _start(repo, "log", "--format=%x01%ct", "--name-only", "--no-renames", "-z", _named(version), "--", stdin=subprocess.DEVNULL) as p:
        when, rest = 0, b""
        while chunk := p.stdout.read(1 << 20):
            *whole, rest = (rest + chunk).split(b"\0")
            for part in whole:
                part = part.strip(b"\n")
                if part.startswith(b"\x01"):
                    # with -z the date ends in a line break, and the first path follows it
                    head, _, part = part[1:].partition(b"\n")
                    when = int(head or 0)
                    part = part.strip(b"\n")
                if part:
                    path = part.decode("utf-8", "replace")
                    last, n = out.get(path, (when, 0))
                    out[path] = (max(last, when), n + 1)
    return out
