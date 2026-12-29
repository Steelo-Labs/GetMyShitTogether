"""Reads what is on a scan or a photo of a paper, on this computer. Nothing is sent anywhere, and nothing has to be fetched: the models come with the library.

RapidOCR does the reading, and PDFium draws the pages of a PDF. A photo library can hold a hundred thousand pictures, so
each one gets a quick look first, at a small size: are there lines of text on it at all?
"""

from __future__ import annotations

import os
import re
import threading
from functools import lru_cache
from importlib.util import find_spec

from . import alike

PICTURES = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".heic", ".heif"}
SIDE = 1800  # points along the longest side. Small print can still be read at that, and more only takes longer
SMALL, MIDDLE = (
    180_000,
    500_000,
)  # points of a picture in the quick look, and in the second one if the first is not sure
PAGES = 2
LOOKED = " "  # at the end of a text: it was looked at as a picture too. Alone, it stands for: nothing to read
ENOUGH_TEXT = 40  # letters. A scanner writes a title into a PDF, and no more
AT_ONCE = max(1, min(4, (os.cpu_count() or 2) // 3))
_OWN = threading.local()  # an engine for each thread
ENOUGH = threading.Event()  # the person does not want to wait for the rest
_PDF = threading.Lock()  # PDFium does one thing at a time


class NoReader(Exception):
    """The reader does not start on this computer."""


@lru_cache
def ready() -> bool:
    return all(find_spec(x) for x in ("rapidocr", "onnxruntime", "pypdfium2", "PIL"))


def unread(ext: str, text: str | None) -> bool:
    """Is it still to be looked at? A PDF that has text needs no such look."""
    return (
        (ext == ".pdf" or ext in PICTURES and ext in alike.readable())
        and not (text or "").endswith(LOOKED)
        and len((text or "").strip()) < ENOUGH_TEXT
    )


def _open(path: str, points: int):
    """The picture with about so many points."""
    from PIL import Image

    im = alike.open_picture(path, round(points**0.5))[0]
    scale = min(1.0, (points / (im.width * im.height)) ** 0.5, SIDE / max(im.size))
    return im.resize(
        (max(1, round(im.width * scale)), max(1, round(im.height * scale))), Image.Resampling.BILINEAR, reducing_gap=2
    )


def _engine():
    if not hasattr(_OWN, "engine"):
        try:
            _OWN.engine = _start()
        except Exception as e:
            raise NoReader from e
    return _OWN.engine


def quiet() -> None:
    """onnxruntime tells Microsoft how it is used, unless this is set before it wakes up. This tool tells nobody anything."""
    os.environ["ORT_DISABLE_TELEMETRY"] = "1"
    import onnxruntime

    onnxruntime.disable_telemetry_events()


def _start():
    quiet()
    from rapidocr import RapidOCR

    return RapidOCR(
        params={
            "Global.log_level": "critical",
            "Det.limit_type": "max",
            "Det.limit_side_len": 4000,  # the size is chosen here
            "EngineConfig.onnxruntime.intra_op_num_threads": 2,
            "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        }
    )


_SUM = re.compile(r"(?<![\d.,])\d{1,5}[.,]\d\d(?![\d.,]*\d)")
_TOTAL, _REST = (
    re.compile(rf"\b({words})(?![a-z])[^\d\n]{{0,24}}\d{{1,5}}[.,]\d\d(?!\d)", re.I)
    for words in (
        r"(?:sub ?|grand ?|net ?)?total[ei]?|totaal|gesamt\w*|summe|somma|suma|razem|summa|i alt|amount due",
        r"cash|change|visa|mastercard|card|tax|vat|gst|rounding|bar|rückgeld|ec|mwst|tva|espèces|iva|contanti|resto|efectivo|cambio|btw|contant|wisselgeld|moms|mva|ptu|gotówka|reszta",
    )
)


def is_receipt(text: str) -> bool:
    """Sums, with a total and how it was paid or taxed. Many a receipt from a till never says that it is one. A menu has no total."""
    return len(_SUM.findall(text)) >= 3 and bool(_TOTAL.search(text) and _REST.search(text))


def _lines(im) -> list[float]:
    """How high each line of text is, as a part of the picture."""
    import numpy as np

    if min(im.size) < 24:
        return []
    found = _engine()(np.asarray(im)[:, :, ::-1], use_det=True, use_cls=False, use_rec=False).boxes
    return [] if found is None else [float(np.linalg.norm(b[3] - b[0])) / im.height for b in found]


def has_text(path: str) -> bool:
    """Several lines of text, as on a paper or a screenshot. A shop sign or a number plate is not enough."""
    lines = _lines(_open(path, SMALL))
    # One or two thin lines can be all that shows of a long receipt. One thick “line” is a dog or a tree.
    return len(lines) >= 3 or any(x < 0.06 for x in lines) and len(_lines(_open(path, MIDDLE))) >= 4


def _words(im) -> str:
    import numpy as np

    if min(im.size) < 24:
        return ""
    if (up := min(736 / min(im.size), SIDE / max(im.size))) > 1:
        im = im.resize((round(im.width * up), round(im.height * up)))
    got = _engine()(np.asarray(im)[:, :, ::-1], use_det=True, use_cls=True, use_rec=True)
    return "\n".join(t for t, s in zip(got.txts or (), got.scores or ()) if s >= 0.6)


def read(path: str, ext: str) -> str:
    """What is written on it. It may raise."""
    if ext != ".pdf":
        return _words(_open(path, SIDE * SIDE)) if has_text(path) else ""
    import pypdfium2

    out = []
    for i in range(PAGES):
        with _PDF:
            doc = pypdfium2.PdfDocument(path)
            try:
                if i >= len(doc):
                    break
                page = doc[i]
                im = page.render(scale=min(4.0, SIDE / max(1.0, *page.get_size()))).to_pil().convert("RGB")
            finally:
                doc.close()
        out.append(_words(im))
    return "\n".join(out)
