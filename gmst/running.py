"""Which programs run now, and in which folder. Only looks. psutil does the asking, as each system has its own way."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from functools import lru_cache

from . import paths as P

# A window that only stands in a folder does not use what is in it.
IDLE = {
    "bash",
    "zsh",
    "sh",
    "fish",
    "dash",
    "tmux",
    "screen",
    "cmd",
    "powershell",
    "pwsh",
    "conhost",
    "windowsterminal",
    "openconsole",
    "explorer",
    "finder",
    "terminal",
    "iterm2",
    "login",
}


@dataclass(frozen=True)
class Program:
    pid: int
    name: str
    text: str  # its folder, its own place and its command, in one form, to look for a path in


@lru_cache(1 << 14)
def plain(path: str) -> str:
    """One way to write a path, as programs use several."""
    p = path.removeprefix("\\\\?\\").replace("\\", "/").rstrip("/")
    return p.lower() if P.WINDOWS or sys.platform == "darwin" else p


def programs() -> list[Program] | None:
    """None when nobody can tell."""
    try:
        import psutil
    except ImportError:
        return None
    mine, out = {os.getpid()}, []
    try:
        mine |= {p.pid for p in psutil.Process().parents()}
    except psutil.Error:
        pass
    for p in psutil.process_iter(["name", "cwd", "exe", "cmdline"]):
        i, name = p.info, os.path.splitext(p.info["name"] or "")[0]
        if p.pid in mine or name.lower().lstrip("-") in IDLE:
            continue
        # A line break between them: a path must not begin in one and end in the next.
        out.append(
            Program(
                p.pid, name, "\n".join(plain(x) + "/" for x in (i["cwd"] or "", i["exe"] or "", *(i["cmdline"] or ())))
            )
        )
    return out


def user(running: list[Program], folder: str) -> str:
    """The name of a program that works in this folder or was started with something in it. Empty when none does."""
    want = plain(folder) + "/"
    return next((p.name for p in running if want in p.text), "")
