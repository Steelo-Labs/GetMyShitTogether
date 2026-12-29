"""Finds what means the same in other words: "is my disk nearly full" finds the script that measures free space.

A small language model (bge-small-en-v1.5, MIT licence) turns each piece of text into 384 numbers, and texts that mean
much the same get much the same numbers. It runs on this computer with onnxruntime, which reads scans too, and it is a
part of the downloads. Without it the search goes by words alone.
"""

from __future__ import annotations

import base64
import hashlib
import os
import re
import unicodedata
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

MODEL = "bge-small-en-v1.5"
FILES = ("model_quantized.onnx", "vocab.txt")  # packaging/model.py gets them
LONG = 96  # tokens of a piece of text that are read. A sentence or two
SIZE = 384  # numbers for each piece
ASKED = "Represent this sentence for searching relevant passages: "  # the model was taught with these words before each question


def folder() -> Path | None:
    from .paths import home

    for at in (Path(__file__).parent / "model", home() / "model"):
        if all((at / f).is_file() for f in FILES):
            return at
    return None


@lru_cache
def _engine():
    """(the model, its words), or None where it is not there or does not start."""
    at = folder()
    if not at:
        return None
    try:
        from . import scans

        scans.quiet()
        import onnxruntime

        how = onnxruntime.SessionOptions()
        how.log_severity_level = 3
        how.intra_op_num_threads = (
            1  # a text is short, so many texts next to each other go eight times as fast as one text in many parts
        )
        how.enable_cpu_mem_arena = False  # else it keeps the most it ever used
        words = {w: i for i, w in enumerate((at / "vocab.txt").read_text("utf-8").splitlines())}
        return onnxruntime.InferenceSession(
            str(at / "model_quantized.onnx"), how, providers=["CPUExecutionProvider"]
        ), words
    except (
        Exception
    ):  # a broken model or runtime: the words alone do the job, and the page says that the model is not there
        return None


def ready() -> bool:
    return _engine() is not None


def _words(text: str) -> list[str]:
    out, word = [], []
    for c in unicodedata.normalize("NFD", text.lower()):
        kind = unicodedata.category(c)
        if kind == "Mn" or kind == "Cc" and not c.isspace() or kind == "Cf":
            continue
        alone = kind[0] == "P" or c in "$+<=>^`|~" or "\u3400" <= c <= "\u9fff"
        if (alone or c.isspace()) and word:
            out.append("".join(word))
            word = []
        if alone:
            out.append(c)
        elif not c.isspace():
            word.append(c)
    return [*out, "".join(word)] if word else out


def tokens(text: str, known: dict[str, int]) -> list[int]:
    """The text in the numbers that the model reads: whole words where it knows them, else the longest parts that it knows."""
    out = [known["[CLS]"]]
    for word in _words(text):
        parts, at = [], 0
        while at < len(word):
            end = len(word)
            while end > at and ("##" if at else "") + word[at:end] not in known:
                end -= 1
            if end == at or len(word) > 100:
                parts = [known["[UNK]"]]
                break
            parts.append(known[("##" if at else "") + word[at:end]])
            at = end
        out += parts
        if len(out) >= LONG:
            break
    return [*out[: LONG - 1], known["[SEP]"]]


def read(
    texts: list[str],
    progress: Callable[[int, int], None] = lambda *_: None,
    cancelled: Callable[[], bool] = lambda: False,
):
    """One row of 384 numbers for each text, or None: stopped, or no model."""
    engine = _engine()
    if not engine:
        return None
    import numpy as np

    model, known = engine
    out = np.zeros((len(texts), SIZE), "f4")

    def one(at: int) -> None:  # each text by itself: what it means never hangs on the others
        ids = np.array([tokens(texts[at], known)], "i8")
        got = model.run(
            None, {"input_ids": ids, "attention_mask": np.ones_like(ids), "token_type_ids": np.zeros_like(ids)}
        )[0][0, 0]
        out[at] = got / np.linalg.norm(got)

    with ThreadPoolExecutor(max(1, min(8, (os.cpu_count() or 4) // 2))) as many:
        for at in range(0, len(texts), 256):
            if cancelled():
                return None
            progress(at, len(texts))
            list(many.map(one, range(at, min(at + 256, len(texts)))))
    return out


def small(rows):
    """Each number in one byte. The answers stay the same, and four times as much fits."""
    import numpy as np

    return np.round(rows * 127).astype("i1")


def pack(rows: list) -> str:
    import numpy as np

    return base64.b64encode(np.array(rows, "i1").tobytes()).decode()


def unpack(text: str):
    import numpy as np

    return np.frombuffer(base64.b64decode(text), "i1").reshape(-1, SIZE).astype("f4")


def noted(
    texts: list[str], old: dict | None, progress: Callable[[int, int], None], cancelled: Callable[[], bool]
) -> dict | None:
    """What each text means, to be kept: {"model", "sums", "rows"}. What is in the old note is not read again. None: stopped, or no model."""
    sums = [hashlib.sha1(t.encode("utf-8", "replace")).hexdigest()[:16] for t in texts]
    known: dict = {}
    if old and old.get("rows") and old.get("model") == MODEL:
        known = dict(zip(old["sums"], unpack(old["rows"])))
    new = {s: t for s, t in zip(sums, texts) if s not in known}
    if new:
        if (got := read(list(new.values()), progress, cancelled)) is None:
            return None
        known.update(zip(new, small(got)))
    return {"model": MODEL, "sums": sums, "rows": pack([known[s] for s in sums]) if sums else ""}


@lru_cache(256)
def question(text: str):
    got = read([ASKED + text])
    return None if got is None else got[0]


def pieces(name: str, does: str, words: dict[str, str]) -> list[str]:
    """A tool in at most eight short texts, each with its name in front: what it says it does, what others say of it, its parts and what it prints."""

    def plain(s: str) -> str:
        return " ".join(re.sub(r"[-_.]+", " ", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", s)).split())

    title = plain(name)
    out, now = [f"{title}. {does}"[:300]], ""
    for part in re.split(r"(?<=[.!?])\s+", " ".join(words.get("more", "").split())):
        if len(now) + len(part) > 260 and now:
            out.append(f"{title}: {now}")
            now = ""
        now = f"{now} {part}".strip()[:300]
        if len(out) >= 4:
            break
    if now and len(out) < 5:
        out.append(f"{title}: {now}")
    out += [" ".join(words[k].split())[:300] for k in ("told", "made") if words.get(k)]
    out += [f"{title}: {s}"[:300] for s in (plain(words.get("parts", "")), words.get("prints", "")) if s.strip()]
    return out
