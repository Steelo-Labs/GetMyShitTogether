"""The same work on many files, by several processes at once. What comes back, and in which order, is as if one had done it all."""

from __future__ import annotations

import contextlib
import multiprocessing
import os
import threading
from collections.abc import Callable, Iterator
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool

from .scan import Cancelled

MOST = 8  # more of them wait for the disk, and the computer has other work too
WORTH = 4_000_000  # bytes of code. With less than this one is done before the others have begun: in the download each of them takes a second to start
PART = 24  # files at a time


_ONE = threading.Lock()


@contextlib.contextmanager
def _from_nowhere() -> Iterator[None]:
    """A new Python looks for its modules in the folder that we stand in first. That is the repository, and a pickle.py in there would be run. Only while ours are started: the tests of a project, which branch.py runs, may need it."""
    with _ONE:
        was = os.environ.get("PYTHONSAFEPATH")
        os.environ["PYTHONSAFEPATH"] = "1"
        try:
            yield
        finally:
            if was is None:
                del os.environ["PYTHONSAFEPATH"]
            else:
                os.environ["PYTHONSAFEPATH"] = was


def hands(size: int) -> int:
    """How many processes are worth it for this many bytes. 1: do it here."""
    return 1 if size < WORTH else min(MOST, max(1, (os.cpu_count() or 1) - 1), 1 + size // (WORTH // 4))


def share(
    work: Callable[[str, list], list], repo: str, jobs: list, size: int, cancelled: Callable[[], bool]
) -> Iterator[list]:
    """work(repo, some of the jobs) for all of them, in order. Where no second process is allowed to start, it is done here."""
    parts = [jobs[i : i + PART] for i in range(0, len(jobs), PART)]
    done, many = 0, min(hands(size), len(parts))
    if many > 1:
        try:
            # “spawn” everywhere: a copy of a process that has threads, as the app does, can wait for ever
            with _from_nowhere():  # each submit() may start one, and after the last they are all there
                pool = ProcessPoolExecutor(many, multiprocessing.get_context("spawn"))
                asked = [pool.submit(work, repo, part) for part in parts]
            with pool:
                try:
                    for x in asked:
                        if cancelled():
                            raise Cancelled
                        got = x.result()
                        done += 1
                        yield got
                finally:
                    pool.shutdown(wait=True, cancel_futures=True)
            return
        except (BrokenProcessPool, OSError, ImportError, NotImplementedError):
            if os.environ.get("GMST_STRICT"):  # our own check of the downloads: there it has to work
                raise
    for part in parts[done:]:
        if cancelled():
            raise Cancelled
        yield work(repo, part)
