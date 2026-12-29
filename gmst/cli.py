"""The command line. With no command it opens the app.

What it understands is in options.py, the commands about files in files_cli.py, and those about code in code_cli.py."""

from __future__ import annotations

import os
import sys

from . import code_cli, files_cli, mover, options, table, tools, tried
from . import scan as scanner
from .say import Line
from .store import Store


def _open(a) -> int:
    """The app, in a window of its own if it can."""
    from . import window
    from .server import serve

    path = getattr(a, "path", None)
    browser, quiet = getattr(a, "browser", False), getattr(a, "no_browser", False)
    try:
        if not browser and not quiet and window.can():
            window.run(path)
            return 0
        if (
            sys.stdout is None and window.missing()
        ):  # the app without a terminal: a page in a browser could not be closed
            return 1
        serve(path, getattr(a, "port", 0), not quiet)
    except scanner.RootRefused as e:
        print(e, file=sys.stderr)
        return 2
    return 0


def _in_a_place(a, line) -> int:
    """A command about one drive or folder, with what is known of it."""
    store = Store(scanner.check_root(a.path))
    try:
        if a.cmd in ("show", "dupes", "place", "folders", "plan", "alike") and not store.get("scan"):
            raise ValueError(f"Scan first: gmst scan {tools.quoted(a.path)}")
        if a.cmd in ("place", "folders") and store.get("plan") is None:
            raise ValueError(f"Make a plan first: gmst plan {tools.quoted(a.path)}")
        return files_cli.COMMANDS[a.cmd](a, store, line)
    finally:
        store.close()


def main(argv: list[str] | None = None) -> int:
    if (told := sys.argv[1:] if argv is None else argv)[:1] == [
        table.COMMAND
    ]:  # gmst.exe, started again as administrator
        return table.helper(*told[1:4])
    if told[:1] == [tried.COMMAND]:
        return tried.helper(told)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = options.parser()
    a = ap.parse_args(argv)
    if a.home:
        os.environ["GMST_HOME"] = a.home
    if a.cmd in ("tidy", "fix") and a.yes and not a.attempt:
        ap.error("--yes ID goes with --try")
    if a.cmd in (None, "ui"):
        return _open(a)
    line = Line()
    try:
        return (files_cli.ANYWHERE | code_cli.COMMANDS).get(a.cmd, _in_a_place)(a, line)
    except (ValueError, mover.Refused, OSError) as e:
        line.end()
        print(e, file=sys.stderr)
        return 2
