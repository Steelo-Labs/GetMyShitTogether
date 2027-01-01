"""Reads a repository through git, and only reads it.

This is the one file that starts git to read, and it can only ask the questions in ASKS. What it reads
is what was committed, so a file that is being edited does not matter, and nothing is written, not even git's own index. What writes is in branch.py.
Only now() looks at the folder itself, for what an agent has just changed.
"""

from __future__ import annotations

import hashlib
import os
import posixpath
import re
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path

from . import paths as P

ASKS = {"rev-parse", "ls-tree", "ls-files", "cat-file", "log", "for-each-ref"}
NOW = ":now"  # the version that is in the folder at this moment, with what was not committed. See now()
# A repository may come from anywhere, and its settings can name programs to run. None of these asks needs one.
CALM = [
    "--no-pager",
    "--no-optional-locks",
    "--no-replace-objects",
    "-c",
    "core.fsmonitor=false",
    "-c",
    "core.hooksPath=/dev/null",
    "-c",
    "log.showSignature=false",
    "-c",
    "protocol.allow=never",
    "-c",
    "core.quotePath=false",
    "-c",
    "safe.bareRepository=explicit",
]


def program() -> str | None:
    """Git, from the places where programs are installed. Never from the folder we happen to be in, where Windows would look first."""
    name, here = "git.exe" if P.WINDOWS else "git", os.path.realpath(os.getcwd())
    for d in os.environ.get("PATH", "").split(os.pathsep):
        d = d.strip('"')
        if (
            os.path.isabs(d)
            and os.path.realpath(d) != here
            and os.path.isfile(p := os.path.join(d, name))
            and os.access(p, os.X_OK)
        ):
            return p
    return None


def there() -> bool:
    return bool(program())


def _says_away(text: str, settings: bool = False) -> bool:
    """Whether a path to another computer is written anywhere in this text, however it is written.

    Two slashes next to each other are one, except in an address such as https://. Git's own rules for quotes, comments and
    line ends are not followed here: whatever they are, the two slashes are there. So a doubled slash that means nothing counts too.
    settings: there a backslash is written twice, and a line can go on after one."""
    if settings:
        text = re.sub(r"\\\r?\n", "", text).replace('"', "").replace("\\\\", "/")
    plain = text.replace("\\", "/")
    return bool(re.search(r"(?<![a-z0-9]:)//|/\?\?/", plain, re.I))


def _setting_away(text: str) -> bool:
    if re.search(r"\[\s*include", text, re.I):
        return True  # it brings in another file
    lines, rest = text.split("\n"), []
    for i, line in enumerate(lines):
        # Where to fetch from may be anywhere, and nothing here fetches. Only when the line is nothing but that.
        if not (
            re.fullmatch(r"[ \t]*(push)?url[ \t]*=[^\r\n]*\r?", line, re.I)
            and not (i and lines[i - 1].rstrip("\r").endswith("\\"))
        ):
            rest.append(line)
    return _says_away("\n".join(rest), settings=True)


def _points_away(folder: str) -> bool:
    """Whether something in this repository sends git to another computer. Read here, as git would already have gone there.

    What cannot be followed with certainty counts as pointing away: a setting that brings in another file, a file that is too long, too many steps."""
    if P.leads_away(folder):
        return True
    # Every one on the way up: git passes over one that is empty or broken, and goes on to the next.
    todo = [
        ("git", g)
        for d in (folder, *map(str, Path(os.path.abspath(folder)).parents))
        if os.path.lexists(g := os.path.join(d, ".git"))
    ]
    seen = set()
    while todo:
        kind, path = todo.pop()
        path = os.path.abspath(path)
        if (kind, path) in seen:
            continue
        seen.add((kind, path))
        if len(seen) > 100 or P.leads_away(path):
            return True
        if kind == "git" and os.path.isdir(path):
            todo += [
                ("config", os.path.join(path, "config")),
                ("config", os.path.join(path, "config.worktree")),
                ("git", os.path.join(path, "commondir")),
                ("store", os.path.join(path, "objects/info/alternates")),
            ]
            for sub in (
                "",
                "info",
                "logs",
                "refs",
                "refs/heads",
                "refs/remotes",
                "objects",
                "objects/info",
                "objects/pack",
            ):
                if not P.is_link(at := os.path.join(path, sub)) and os.path.isdir(at):
                    with os.scandir(at) as it:
                        if any(P.is_door(e) and P.leads_away(e.path) for e in it):
                            return True
            continue
        try:
            with open(path, "rb") as f:
                text = f.read(1 << 20).decode("latin-1")  # each byte a sign of its own, so nothing is lost
        except OSError:
            continue
        if len(text) == 1 << 20:
            return True
        if kind == "config":
            if _setting_away(text):
                return True
            continue
        if _says_away(text):
            return True
        here = os.path.dirname(path)
        for line in filter(None, map(str.strip, os.fsdecode(text.encode("latin-1")).split("\n"))):
            if line.startswith('"'):  # written in a code of its own
                return True
            line = line.removeprefix("gitdir:").strip()
            todo.append(
                ("git", os.path.join(here, line))
                if kind == "git"
                else ("store", os.path.join(here, "..", line, "info/alternates"))
            )
    return False


def refused(repo: str) -> str | None:
    """Why git is not started on this repository, if it is not. On Windows a path to another computer hands over the name and password hash of the person."""
    if P.WINDOWS and not P.is_away(repo) and _points_away(repo):
        return f"{repo} has settings that lead git to another computer or another file, so it is left alone."
    return None


def _start(repo: str, ask: str, *rest: str, **how) -> subprocess.Popen:
    if ask not in ASKS:
        raise ValueError(f"git {ask} is not a question")
    exe = program()
    if not exe:
        raise ValueError("This needs git, and it was not found on this computer.")
    if why := refused(repo):
        raise ValueError(why)
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")} | {
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_NO_LAZY_FETCH": "1",
        "LC_ALL": "C",
        "GIT_ALLOW_PROTOCOL": "none",
    }  # a list of what may be used to fetch. The settings of a repository cannot add to it
    return subprocess.Popen(
        [exe, *CALM, "-C", repo, ask, *rest],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env=env,
        creationflags=0x08000000 if P.WINDOWS else 0,
        **how,
    )  # no black window for each question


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
        if (
            got
            and got.strip().startswith("origin/")
            and got.strip() != "origin/HEAD"
            and ask(repo, "rev-parse", "--verify", "-q", got.strip() + "^{commit}")
        ):
            return [*out, got.strip()]
    return out


def commit(repo: str, version: str) -> str:
    """The commit that this version is at now, or nothing. What is in the folder gets a name like one."""
    if version == NOW:
        return now(repo)
    if version in _SEEN:
        return version
    return (ask(repo, "rev-parse", "--verify", "-q", _named(version) + "^{commit}") or "").strip()


def _own(path: str) -> bool:
    """Git puts no links among its notes. One that is there was put there by someone, and could lead to another computer."""
    return not P.is_link(os.path.dirname(path)) and not P.is_link(
        path
    )  # in this order, as asking about the file goes through the folder


def _line(path: str) -> str:
    """The first line of one of git's own small files."""
    try:
        if _own(path):
            with open(path, encoding="utf-8", errors="replace") as f:
                return "".join(c if c.isprintable() else "\ufffd" for c in f.readline(5000).strip())
    except OSError:
        pass
    return ""


def _there(folder: str) -> bool | None:
    """Whether a worktree is at its place. None: that cannot be told, such as without its drive."""
    if P.WINDOWS and P.leads_away(folder):
        return None
    try:
        os.lstat(folder)
    except (FileNotFoundError, NotADirectoryError):
        return False if os.path.isdir(Path(folder).anchor if P.WINDOWS else os.path.dirname(folder)) else None
    except (OSError, ValueError):
        return None
    return True if os.path.lexists(os.path.join(folder, ".git")) else None


def worktrees(repo: str) -> list[dict] | None:
    """The other folders this repository is checked out in: path, branch, commit, locked, busy (something such as a rebase was
    not finished), when git last did something there, and whether the folder is there. None when git does not answer."""
    common, refs = (
        ask(repo, "rev-parse", "--git-common-dir"),
        ask(repo, "for-each-ref", "--format=%(refname) %(objectname)", "refs/heads"),
    )
    if not common or refs is None:
        return None
    base = os.path.join(repo, common.strip(), "worktrees")
    if P.WINDOWS and P.leads_away(base):
        return None
    if not os.path.isdir(base):
        return []
    heads = dict(h.split(" ", 1) for h in refs.splitlines() if " " in h)
    with os.scandir(base) as it:
        notes = sorted(e.path for e in it if e.is_dir(follow_symlinks=False) and not P.is_door(e))
    out = []
    for note in notes:
        to, head = _line(os.path.join(note, "gitdir")), _line(os.path.join(note, "HEAD"))
        if not to or not head:
            continue
        # Made by a git on Linux, which names the drives in another way, or in letters that cannot be read here.
        odd = P.WINDOWS and to.startswith("/") and not to.startswith("//") or "\ufffd" in to
        folder = to if odd else os.path.dirname(os.path.normpath(os.path.join(note, to)))
        touched = 0.0
        for name in ("index", "HEAD", "logs/HEAD"):
            try:
                if _own(at := os.path.join(note, name)):
                    touched = max(touched, os.lstat(at).st_mtime)
            except OSError:
                pass
        ref = head.removeprefix("ref:").strip() if head.startswith("ref:") else ""
        commit = heads.get(ref, "") if ref else head
        out.append(
            {
                "path": folder,
                "branch": ref.removeprefix("refs/heads/"),
                "commit": commit if re.fullmatch(r"[0-9a-f]{40,64}", commit) else "",
                "locked": os.path.lexists(os.path.join(note, "locked")),
                "touched": int(touched),
                "there": None if odd else _there(folder),
                "busy": any(
                    os.path.lexists(os.path.join(note, n))
                    for n in (
                        "rebase-merge",
                        "rebase-apply",
                        "MERGE_HEAD",
                        "CHERRY_PICK_HEAD",
                        "REVERT_HEAD",
                        "BISECT_LOG",
                    )
                ),
            }
        )
    return out


def _parts(ids: list[str]) -> Iterator[list[str]]:
    for i in range(0, len(ids), 300):  # Windows takes only so many letters in one command
        yield ids[i : i + 300]


def dates(repo: str, ids: list[str]) -> dict[str, int]:
    """When these commits were made. One that is not there takes no other one with it."""
    out = {}
    for part in _parts(ids):
        got = ask(repo, "log", "--no-walk", "--ignore-missing", "--format=%H %ct", *part, "--")
        out |= {h: int(t) for h, t in (line.split() for line in (got or "").splitlines())}
    return out


def main_line(repo: str) -> str:
    """The branch that everyone's work ends up in, by its whole name, as a branch here can be called origin/main too. Empty when there is none."""
    shared = versions(repo)[-1:]
    for ref in ([f"refs/remotes/{shared[0]}"] if shared and shared[0].startswith("origin/") else []) + [
        "refs/heads/main",
        "refs/heads/master",
    ]:
        if ask(repo, "rev-parse", "--verify", "-q", ref + "^{commit}"):
            return ref
    return ""


def within(repo: str, ids: list[str], where: str) -> set[str]:
    """Which of these commits are also in that version, or, with --remotes, in any that came from a server."""
    out: set[str] = set()
    for part in _parts(ids):
        got = ask(
            repo,
            "log",
            "--ignore-missing",
            "--format=%H",
            *part,
            "--not",
            where if where == "--remotes" else _named(where),
            "--",
        )
        if got is not None:  # what git did not say is not known to be there
            out |= set(part) - set(got.split())
    return out


def _named(version: str) -> str:
    if version.startswith("-") or not version:
        raise ValueError("There is no such version.")
    return version


_SEEN: dict[str, list[tuple[str, str, int]]] = {}  # what was in the folder when somebody asked: as files() gives it
_HELD: dict[str, bytes] = {}  # and what is in those files that git does not have
_ENTRY = re.compile(
    r"(\d{6}) ([0-9a-f]{40,64}) (\d)\t([^\0]+)\0  ctime: \d+:\d+\n  mtime: (\d+):(\d+)\n[^\0]*?  size: (\d+)\tflags: \w+\n"
)
LONGEST = 8_000_000  # bytes of a file that is read from the folder


def now(repo: str) -> str:
    """What is in the folder at this moment, as if it were committed: a name for it that files() and read() know.

    Git is not asked what changed, as it may start a program of the repository for that. It gives its list, and each file whose
    time or size is another one is read here."""
    root = _folder_of(repo)
    listed = ask(repo, "ls-files", "-z", "-s", "--debug", "--full-name", ":/")  # this reads git's list, and no folder
    entries = _ENTRY.findall(listed or "")
    own = _Inside(root, {posixpath.dirname(e[3]) for e in entries})
    new, gone = (
        ask(repo, "ls-files", "-z", "-o", "--exclude-standard", "--full-name", ":/"),
        ask(repo, "ls-files", "-z", "-d", "--full-name", ":/"),
    )
    if listed is None or new is None or gone is None:
        raise ValueError(f"{repo} cannot be read with git as it is now.")
    out, away = [], set(gone.split("\0"))
    for mode, blob, _, path, sec, nano, size in entries:
        if mode in ("120000", "160000") or path in away:
            continue
        try:
            at = os.lstat(os.path.join(root, path)) if own.has(path) else None
        except (OSError, ValueError):
            at = None
        if at is None:  # left out of this folder on purpose, or behind a link: git knows what was in it
            out.append((path, blob, int(size)))
            continue
        if at.st_size % (1 << 32) == int(size) and at.st_mtime_ns // 100 == (int(sec) * 10**9 + int(nano)) // 100:
            out.append((path, blob, at.st_size))
        elif (got := _from_disk(root, path, at.st_size, blob)) is not None:
            out.append(got)
    for path in filter(None, new.split("\0")):
        if not path.endswith("/") and own.has(path) and (got := _from_disk(root, path, -1, "")) is not None:
            out.append(got)
    out = sorted(dict.fromkeys(out))
    name = "now-" + hashlib.sha1("\0".join(f"{p}\0{b}" for p, b, _ in out).encode("utf-8", "replace")).hexdigest()
    _SEEN[name] = out
    return name


def _folder_of(repo: str) -> str:
    """The folder that has the .git of this repository in it. A setting of the repository can name another one, such as the whole drive: that is not followed."""
    here = Path(os.path.realpath(repo))
    root = next((d for d in (here, *here.parents) if os.path.lexists(d / ".git")), None)
    said = top(repo)
    if not root or not said or os.path.normcase(os.path.realpath(said)) != os.path.normcase(str(root)):
        raise ValueError(f"{repo} is no folder that a repository is checked out in.")
    return str(root)


_ODD = re.compile(r"[:\\]|^/")


def _up(folder: str) -> list[str]:
    """This folder and each one above it, up to the top, which has no name."""
    parts = folder.split("/") if folder else []
    return ["/".join(parts[:n]) for n in range(len(parts) + 1)]


def _points_away_in(folder: str) -> bool:
    return os.path.lexists(os.path.join(folder, ".git")) and _points_away(folder)


class _Inside:
    """Which paths of git's list are really inside of this folder: not behind a link, and not out of it by their name."""

    def __init__(self, root: str, folders: set[str]) -> None:
        self.root, self.known = root, {"": True}
        if P.WINDOWS:  # git looks through these folders itself, and a door to another computer would hand over the name of the person
            for d in {a for f in folders for a in _up(f)}:
                if _ODD.search(d) or {"", ".", ".."} & set(d.split("/")) - ({""} if not d else set()):
                    raise ValueError(
                        f"{root} has files with a name that Windows has no place for, so it is left alone."
                    )
                try:
                    with os.scandir(os.path.join(root, d)) as it:
                        for e in it:
                            if P.is_door(e):
                                away = P.leads_away(e.path, root)
                            else:  # a repository inside this one: git reads where its notes are
                                away = e.name != ".git" and e.is_dir() and _points_away_in(e.path)
                            if away:
                                raise ValueError(
                                    f"{root} has something in it that leads to another computer, so it is left alone."
                                )
                except OSError:
                    continue

    def _is_plain(self, folder: str) -> bool:
        if folder not in self.known:
            name = posixpath.basename(folder)
            self.known[folder] = (
                name not in ("", ".", "..")
                and not (P.WINDOWS and _ODD.search(name))
                and self._is_plain(posixpath.dirname(folder))
                and not P.is_link(os.path.join(self.root, folder))
            )
        return self.known[folder]

    def has(self, path: str) -> bool:
        name = posixpath.basename(path)
        return (
            not path.startswith("/")
            and name not in ("", ".", "..")
            and not (P.WINDOWS and _ODD.search(name))
            and self._is_plain(posixpath.dirname(path))
        )


def _from_disk(root: str, path: str, size: int, blob: str) -> tuple[str, str, int] | None:
    """(path, id, bytes) of a file as it is in the folder. The id is that of git when nothing in it changed."""
    full = os.path.join(root, path)
    try:
        if P.is_link(full) or not os.path.isfile(full) or (size := os.path.getsize(full)) > LONGEST:
            return (path, blob or "now:" + path, size) if size > LONGEST else None
        with open(full, "rb") as f:
            raw = f.read(LONGEST + 1)
    except (OSError, ValueError):
        return None
    made = hashlib.sha256 if len(blob) == 64 else hashlib.sha1
    for data in (raw, raw.replace(b"\r\n", b"\n")):  # on Windows git may keep it with other line ends
        name = made(b"blob %d\0" % len(data) + data).hexdigest()
        if name == blob:
            return path, blob, len(data)
    _HELD["now:" + name] = data
    return path, "now:" + name, len(data)


def files(repo: str, version: str) -> list[tuple[str, str, int]]:
    """(path, id of its content, bytes) of every file. Links and repositories inside this one are left out."""
    if version == NOW or version in _SEEN:
        return list(_SEEN[commit(repo, version)])
    got = ask(repo, "ls-tree", "-r", "-l", "-z", "--full-tree", _named(version))
    if got is None:
        raise ValueError(f"{repo} cannot be read with git at {version}.")
    out = []
    for line in got.split("\0"):
        head, _, path = line.partition("\t")
        if path and (h := head.split())[1] == "blob" and h[0] != "120000":
            out.append((path, h[2], int(h[3])))
    return out


def elsewhere(repo: str, version: str) -> list[str]:
    """The links in it, and the places of the repositories inside it: what files() leaves out."""
    got = ask(repo, "ls-tree", "-r", "-z", "--full-tree", _named(version)) or ""
    return [line.partition("\t")[2] for line in got.split("\0") if line.startswith(("120000 ", "160000 "))]


def read(repo: str, ids: list[str]) -> Iterator[bytes]:
    """What is in these files, in that order."""
    with _start(repo, "cat-file", "--batch", stdin=subprocess.PIPE) as p:
        try:
            for start in range(0, len(ids), 100):  # so that neither side waits for the other with a full pipe
                part = ids[start : start + 100]
                p.stdin.write("".join(i + "\n" for i in part if not i.startswith("now:")).encode())
                p.stdin.flush()
                for i in part:
                    if i.startswith("now:"):
                        yield _HELD.get(i, b"")
                        continue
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
    with _start(
        repo,
        "log",
        "--format=%x01%ct",
        "--name-only",
        "--no-renames",
        "-z",
        _named(version),
        "--",
        stdin=subprocess.DEVNULL,
    ) as p:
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


def story(repo: str, version: str) -> dict[str, list]:
    """For each path: when it last changed, in how many commits, what was said when it was made and when it last changed,
    and how many commits of the last year changed it. One that touched very many files was not about this one, and does not count there.
    What it was called before counts as well."""
    out: dict[str, list] = {}
    now, together, called = time.time(), [], {}

    def year() -> None:
        if len(together) <= 60 and now - 365 * 86_400 < when < now + 86_400:
            for path in together:
                out[path][4] += 1
        together.clear()

    with _start(
        repo, "log", "--format=%x01%ct %s", "--name-status", "-M", "-z", _named(version), "--", stdin=subprocess.DEVNULL
    ) as p:
        when, said, rest, how, was = (
            0,
            "",
            b"",
            "",
            "",
        )  # how: what happened to the path that comes next. was: its old name
        while chunk := p.stdout.read(1 << 20):
            *whole, rest = (rest + chunk).split(b"\0")
            for part in whole:
                if not how:
                    part = part.strip(b"\n")
                    if part.startswith(b"\x01"):
                        year()
                        head, _, part = part[1:].partition(b"\n")
                        at, _, words = head.decode("utf-8", "replace").partition(" ")
                        when, said = int(at or 0), words[:160]
                    how = part.decode("utf-8", "replace")
                    continue
                path = part.decode("utf-8", "replace")
                if how[0] == "R" and not was:
                    was = path
                    continue
                path = called.get(path, path)
                if was and was not in out:  # what comes now is older, and there it still has that name
                    called[was] = path
                row = out.setdefault(path, [when, 0, said, said, 0])
                row[1], row[2] = row[1] + 1, said
                together.append(path)
                how = was = ""
        year()
    return out


def shallow(repo: str) -> bool:
    """Whether only the last part of its history is here. Then no date and no count can be trusted."""
    return (ask(repo, "rev-parse", "--is-shallow-repository") or "").strip() != "false"
