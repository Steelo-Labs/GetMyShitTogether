"""“Keep this, because …”: what people decided about their code, in one small file that the project keeps itself.

It is called .gmst.toml and lies at the top of the repository, so everybody and every agent goes by the same answers:

    [[keep]]
    what = "scripts/sow.py:rows"
    because = "it has to work without the shared code"

what is a file, a file and a name in it, or a folder with a / at the end. A * stands for anything. gmst reads this file as it was committed. It never
writes it: it prints the lines to add.
"""

from __future__ import annotations

import json
import tomllib
from collections.abc import Callable

from . import git

FILE = ".gmst.toml"


def read(repo: str, version: str) -> list[dict]:
    """What was decided: [{"what": …, "because": …}]. A file that cannot be understood is an error, as a reason that is passed over in silence helps nobody."""
    blob = next((b for p, b, _ in git.files(repo, version) if p == FILE), None)
    if not blob:
        return []
    raw = next(git.read(repo, [blob]))
    if len(raw) > 200_000:
        raise ValueError(f"{FILE} is too big.")
    try:  # ">>" in Windows PowerShell writes UTF-16
        got = tomllib.loads(
            raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig").replace("\r\n", "\n")
        )
    except (tomllib.TOMLDecodeError, UnicodeDecodeError, RecursionError) as e:
        raise ValueError(f"{FILE} cannot be read: {e}") from None
    some = got.get("keep", [])
    if not isinstance(some, list) or not all(
        isinstance(x, dict) and isinstance(x.get("what"), str) and x["what"] for x in some
    ):
        raise ValueError(
            f'{FILE} cannot be understood: each entry begins with [[keep]], in double brackets, and says what = "…".'
        )
    return [{"what": x["what"].replace("\\", "/"), "because": str(x.get("because", ""))} for x in some]


def why(kept: list[dict], path: str, name: str = "") -> str | None:
    """Why this one stays, or None when nobody said that it does."""
    for x in kept:
        what = x["what"]
        if what.endswith("/") and path.startswith(what) or _fits(what, path) or name and _fits(what, f"{path}:{name}"):
            return x["because"] or "no reason was given"
    return None


def stays(repo: str, version: str) -> Callable[[str, str], bool]:
    """Did somebody say that this one stays? (path, name)"""
    kept = read(repo, version)
    return lambda path, name: why(kept, path, name) is not None


def _fits(what: str, one: str) -> bool:
    """Only the * means something: [id] is the name of a folder."""
    if what == one or "*" not in what:
        return what == one
    first, *between, last = what.split("*")
    if len(one) < len(first) + len(last) or not one.startswith(first) or not one.endswith(last):
        return False
    at, end = len(first), len(one) - len(last)
    for part in between:
        if (found := one.find(part, at, end)) < 0:
            return False
        at = found + len(part)
    return True


def line(path: str, name: str, because: str) -> str:
    """The lines to add to the file."""
    return f"[[keep]]\nwhat = {json.dumps(path + (':' + name if name else ''), ensure_ascii=False)}\nbecause = {json.dumps(because, ensure_ascii=False)}\n"
