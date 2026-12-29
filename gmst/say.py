"""What a command says in a terminal, and to a program."""

from __future__ import annotations

import json
import sys
import time


def size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {unit}" if unit == "B" or n >= 100 else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.2f} TB"


def clean(text: str) -> str:
    return "".join(c if c.isprintable() else "\ufffd" for c in text)


def sure(question: str, n: int, other: str = "Run it in a terminal.") -> bool:
    """Typing the number takes a person who read it. A key pressed by accident does not do it."""
    try:
        if not sys.stdin or not sys.stdin.isatty():
            raise EOFError
        answer = input(f"{question} Type {n} to go ahead: ")
    except EOFError:  # Windows calls an empty input a terminal too
        raise ValueError(f"Nobody is here to say yes, so nothing was moved. {other}") from None
    if answer.strip().replace(",", "") == str(n):
        return True
    print("Nothing was moved.")
    return False


def as_data(data) -> int:
    print(json.dumps(data, ensure_ascii=False, indent=1))
    return 0


class Line:
    """One line of progress, rewritten in place."""

    def __init__(self) -> None:
        self.last = 0.0
        self.on = sys.stderr.isatty()

    def __call__(self, stage: str = "", done=None, total=None, files=None, **_) -> None:
        if self.on and time.time() - self.last > 0.1:
            self.last = time.time()
            what = f"{100 * (done or 0) // total}%" if total else f"{files:,} files" if files else ""
            print(f"\r{stage} {what}".ljust(60), end="", file=sys.stderr, flush=True)

    def end(self) -> None:
        if self.on:
            print("\r" + " " * 60 + "\r", end="", file=sys.stderr, flush=True)
