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
from fnmatch import fnmatchcase

from . import git

FILE = ".gmst.toml"


def read(repo: str, version: str) -> list[dict]:
    """What was decided: [{"what": …, "because": …}]"""
    blob = next((b for p, b, size in git.files(repo, version) if p == FILE and size < 200_000), None)
    if not blob:
        return []
    try:
        some = tomllib.loads(next(git.read(repo, [blob])).decode("utf-8", "replace")).get("keep", [])
    except tomllib.TOMLDecodeError as e:
        raise ValueError(f"{FILE} cannot be read: {e}") from None
    return [{"what": x["what"].replace("\\", "/"), "because": str(x.get("because", ""))} for x in some if isinstance(x, dict) and isinstance(x.get("what"), str)] if isinstance(some, list) else []


def why(kept: list[dict], path: str, name: str = "") -> str | None:
    """Why this one stays, or None when nobody said that it does."""
    for x in kept:
        what = x["what"]
        if what.endswith("/") and path.startswith(what) or fnmatchcase(path, what) or name and fnmatchcase(f"{path}:{name}", what):
            return x["because"] or "no reason was given"
    return None


def line(path: str, name: str, because: str) -> str:
    """The lines to add to the file."""
    return f"[[keep]]\nwhat = {json.dumps(path + (':' + name if name else ''), ensure_ascii=False)}\nbecause = {json.dumps(because, ensure_ascii=False)}\n"
