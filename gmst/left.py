"""What a change leaves behind: the check for an agent that says it is done.

An agent that writes a new function for a job often leaves the old one where it was, writes one that nothing calls yet, or writes again what
the repository has. Each of these is cheap to mend while the change is fresh, and nobody finds it a month later. So this compares what is in
the folder now, with what was not committed, with the place where the work left the main line, and says only what is new since then:

  unused  something new that nothing uses, or only a test
  idle    something that was in use before this change, and is not any more
  twice   something new that is here already, word for word or nearly
  same    something new that seems to do the job of something that was here, in other words. This is a question, and no finding

It changes nothing. It can be wrong, so it always says where to look.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable

from . import added, before, git, keep, twice, work
from .say import clean
from .scan import Progress

CODE = {"function", "class", "method", "extension"}


def _start(repo: str, against: str) -> str:
    """Where the work began: where it left the main line, or the last commit when there is no such line."""
    against = against or git.main_line(repo)
    if against:
        try:
            return added.base(repo, against, "HEAD")
        except ValueError:
            pass
    if not (head := git.commit(repo, "HEAD")):
        raise ValueError(f"{repo} has no commit yet, so there is nothing to compare with.")
    return head


def ahead(repo: str) -> None:
    """What was there before the work, read now and kept, so that whoever asks at the end of it does not wait for that."""
    before.look(repo, _start(repo, ""), slot=" before")


class _Was:
    """What was there before, for the question whether something is new."""

    def __init__(self, look: dict, here: dict, files: dict[str, str], now: dict[str, str]) -> None:
        """look, files: what was there before. here, now: what is there now."""
        self.files, self.now, self.has, self.here = files, now, _has(look), _has(here)
        self.idle = {(w[0], w[2]) for x in look["idle"] for w in _rows(x)}
        self.unasked = {(w[0], w[2]) for x in look["unasked"] for w in _rows(x)} | self.idle
        self.changed = [p for p, b in files.items() if now.get(p) != b and _ext(p) in work.CODE]
        gone = [p for p in self.changed if p not in now]
        self.place = {p: self._before(p, gone) for p in now if p not in files and _ext(p) in work.CODE}

    def _before(self, path: str, gone: list[str]) -> str:
        """Where a new file was before, when it only moved."""
        names = self.here.get(path, set())
        for p in gone:
            if self.files[p] == self.now[path].removeprefix("now:"):
                return p
            if names and _ext(p) == _ext(path) and len(names & self.has.get(p, set())) >= 0.6 * len(names):
                return p
        return path

    def at(self, path: str, name: str) -> str:
        """Where this was before, or nothing: in this file, or in one that had it and has it no more."""
        path = self.place.get(path, path)
        if not name:  # a whole file
            return path if path in self.files else ""
        if name in self.has.get(path, ()):
            return path
        family = work.family(_ext(path))
        return next(
            (
                p
                for p in self.changed
                if name in self.has.get(p, ()) and name not in self.here.get(p, ()) and work.family(_ext(p)) == family
            ),
            "",
        )

    def was_idle(self, path: str, name: str) -> bool:
        return self._is_in(self.idle, path, name)

    def was_unasked(self, path: str, name: str) -> bool:
        """Did nobody in here use it, whoever else may?"""
        return self._is_in(self.unasked, path, name)

    def _is_in(self, some: set[tuple[str, str]], path: str, name: str) -> bool:
        at = self.at(path, name)
        return bool(at) and ((at, name) in some or (at, "") in some)


def _has(look: dict) -> dict[str, set[str]]:
    """What is made in each file, by name."""
    out = {p: set(some) for p, some in look["has"].items()}
    for e in look["items"]:
        if e["kind"] in CODE:
            out.setdefault(e["path"], set()).add(e["name"])
    return out


def _ext(path: str) -> str:
    return os.path.splitext(path)[1].lower()


def _rows(x: dict) -> list[list]:
    return [[x["path"], x["line"], x["name"], x["lines"]], *x["with"]]


def look(
    repo: str,
    against: str = "",
    progress: Progress = lambda **_: None,
    cancelled: Callable[[], bool] = lambda: False,
) -> dict:
    """What is new since the work began, and should not stay as it is."""
    began, start = time.time(), _start(repo, against)
    version = git.now(repo)
    now = {p: b for p, b, _ in git.files(repo, version)}
    old = {p: b for p, b, _ in git.files(repo, start)}
    code = [p for p in now if now[p] != old.get(p) and _ext(p) in work.CODE]
    gone = [p for p in old if p not in now and _ext(p) in work.CODE]
    out: dict = {"repo": repo, "base": start, "version": version, "changed": code, "gone": len(gone)}
    out |= {"unused": [], "idle": [], "offered": [], "twice": [], "same": [], "kept": [], "took": 0.0}
    if not code and not gone:
        return out
    # The one before first: it is the same for the whole of the work, and the folder is looked at again and again.
    first = before.look(repo, start, progress, cancelled, " before")
    here = before.look(repo, version, progress, cancelled)
    was, stays = _Was(first, here, old, now), keep.read(repo, version)
    for x in here["idle"]:
        rows = [w for w in _rows(x) if not was.was_idle(w[0], w[2])]
        if was.was_idle(x["path"], x["name"]):  # old, and not of this change. What only it still uses may be
            some = [
                dict(zip(("path", "line", "name", "lines"), w)) | {"by": x["by"], "all": w[3], "with": []} for w in rows
            ]
        else:
            some = [x | {"with": rows[1:]}]
        for y in some:
            why = keep.why(stays, y["path"], y["name"])
            out["kept" if why is not None else "idle" if was.at(y["path"], y["name"]) else "unused"].append(y)
    out["offered"] = _offered(here, was, stays)
    copies = [
        x for x in added.look(repo, start, version, progress, cancelled)["found"] if work.role(x["path"]) != "test"
    ]  # tests that are set up alike are no reason to go back to work. gmst new tells them
    out["twice"] = copies
    told = {(x["path"], x["name"]) for x in copies}
    mine = {
        (e["path"], e["name"])
        for e in here["items"]
        if e["kind"] in CODE
        and e["path"] in code
        and (e["path"], e["name"]) not in told
        and not was.at(e["path"], e["name"])
        and keep.why(stays, e["path"], e["name"]) is None
    }
    if mine and here.get("rows"):
        read = lambda _, some: (  # noqa: E731
            raw.decode("utf-8", "replace").replace("\r\n", "\n") for raw in git.read(repo, [now[p] for p in some])
        )
        for pair in twice.find([here], read, True, progress, cancelled, only=mine):
            one, two = (e for _, e in pair["items"])
            if (one["path"], one["name"]) not in mine:
                one, two = two, one
            new = (two["path"], two["name"]) in mine
            out["same"].append(
                {"sure": pair["sure"], "new": new}
                | {k: one[k] for k in ("path", "line", "name")}
                | {"like": {k: two[k] for k in ("path", "line", "name", "n", "does")}}
            )
    out["took"] = round(time.time() - began, 1)
    return out


def _offered(here: dict, was: _Was, stays: list) -> list[dict]:
    """In a package for others: what nobody in here uses any more, and what is new and not even a test uses. Somebody outside might, so it is a question."""
    told = {(w[0], w[2]) for x in here["idle"] for w in _rows(x)}
    out = []
    for x in here["unasked"]:
        rows = [
            w
            for w in _rows(x)
            if (w[0], w[2]) not in told and keep.why(stays, w[0], w[2]) is None and not was.was_unasked(w[0], w[2])
        ]
        if not rows:
            continue
        new = not was.at(rows[0][0], rows[0][2])
        # A value that nothing reads yet, such as a logger or one more number of a list, is no question by itself.
        if new and (x["by"] != "nobody" or x["kind"] == "value" or rows[0][2] != x["name"]):
            continue
        one = dict(zip(("path", "line", "name", "lines"), rows[0]))
        out.append(one | {"with": rows[1:], "all": sum(w[3] for w in rows), "by": x["by"], "new": new})
    return out


def many(got: dict) -> int:
    """How much there is to mend. What only might be the same, or only somebody outside might use, does not count."""
    return len(got["unused"]) + len(got["idle"]) + len(got["twice"])


# ---- in words ----


def _plain(name: str) -> str:
    """A name from the repository, on one line and not too long: whoever reads this may be an agent, and a name is no place to tell it something."""
    return clean(name)[:160]


def _at(x: dict, between: str = "  ") -> str:
    return (
        _plain(x["path"])
        + (f":{x['line']}" if x["line"] else "")
        + between
        + (_plain(x["name"]) if x["name"] else "the whole file")
    )


def _size(x: dict) -> str:
    more = f", and {len(x['with'])} more that only this uses" if x["with"] else ""
    return f"{x['all']:,} {'line' if x['all'] == 1 else 'lines'}{more}"


def findings(got: dict) -> list[tuple[str, list[tuple[str, str]]]]:
    """[(what to do, [(a name for it, one line)])]. The name is the same as long as the thing is there, so that nobody hears of it twice."""

    def rows(some: list[dict], kind: str) -> list[tuple[str, str]]:
        return [(f"{kind} {x['path']}:{x['name']}", f"{_at(x)}, {_size(x)}") for x in some]

    nobody = [x for x in got["unused"] if x["by"] == "nobody"]
    tests = [x for x in got["unused"] if x["by"] != "nobody"]
    parts = [
        ("New, and nothing uses it. Use it where it was meant to go, or take it out:", rows(nobody, "unused")),
        ("New, and only a test uses it. Is it still to be connected?", rows(tests, "unused")),
        (
            "In use before this change, and not any more. Take it out, if the change was meant to replace it:",
            rows(got["idle"], "idle"),
        ),
        (
            "In use here before this change, and now only somebody who installs this could use it. If nobody is to, take it out:",
            rows([x for x in got["offered"] if not x["new"]], "offered"),
        ),
        (
            "New, for whoever installs this, and nothing in here uses it, no test either. Is it meant to be there?",
            rows([x for x in got["offered"] if x["new"]], "offered"),
        ),
        (
            "New, and here already. Use the one that is there, or move it to a place that both can reach:",
            [
                (
                    f"twice {x['path']}:{x['name']}",
                    f"{_at(x)}, {x['lines']} lines, like " + ", ".join(_at(y, " ") for y in x["also"][:3]),
                )
                for x in got["twice"]
            ],
        ),
        (
            "New, and it may do the job of one that is there. Read both, and keep one if they do:",
            [
                (
                    f"same {x['path']}:{x['name']}",
                    f"{_at(x)}, and {_at(x['like'], ' ')}",
                )
                for x in got["same"]
            ],
        ),
    ]
    return [(say, some) for say, some in parts if some]


def text(got: dict, most: int = 10, told: set[str] | frozenset[str] = frozenset()) -> str:
    """told: names of findings that were said before."""
    out = []
    for say, some in findings(got):
        if fresh := [line for name, line in some if name not in told]:
            out += [say, *(f"  {x}" for x in fresh[:most])]
            out += [f"  and {len(fresh) - most:,} more: gmst check --all"] if len(fresh) > most else []
            out.append("")
    return "\n".join(out)
