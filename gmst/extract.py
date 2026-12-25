"""Stage 2a: the first words of a file, whatever its format. Reads only.

To support a new format, write a function (path) -> str and add it to READERS.
A reader may raise: the file then simply has no text.
"""

from __future__ import annotations

import datetime as dt
import re
import zipfile
from collections.abc import Callable
from functools import lru_cache
from html import unescape

LIMIT = 4000          # characters kept per file
MAX_BYTES = 80 << 20  # larger documents are judged by name

_TAG = re.compile(r"<(script|style)\b.*?</\1>|<[^>]+>", re.S | re.I)


def _decode(data: bytes) -> str:
    """UTF-8, or what Windows wrote before that: else every accent would be lost."""
    for cut in range(4):  # the read may have stopped halfway through a letter
        try:
            return data[:len(data) - cut].decode("utf-8-sig")
        except UnicodeDecodeError:
            continue
    return data.decode("cp1252", "replace")


def _plain(path: str) -> str:
    with open(path, "rb") as f:
        data = f.read(LIMIT * 4)
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", "replace")
    if b"\0" in data:
        return ""
    return _decode(data)


def _html(path: str) -> str:
    with open(path, "rb") as f:
        return unescape(_TAG.sub(" ", _decode(f.read(200_000))))


def _email(path: str) -> str:
    """Who, what about, and the words. Not the coded lines of the attachments."""
    from email import policy
    from email.parser import BytesParser
    with open(path, "rb") as f:
        m = BytesParser(policy=policy.default).parsebytes(f.read(2 << 20))
    body = m.get_body(("plain", "html"))
    words = body.get_content() if body else ""
    return " ".join([str(m["subject"] or ""), *(a.get_filename() or "" for a in m.iter_attachments()),
                     str(m["from"] or ""), unescape(_TAG.sub(" ", words))])


def _rtf(path: str) -> str:
    return re.sub(r"\\[a-z]+-?\d* ?|[{}]|\\'..", " ", _plain(path))


def _zipped_xml(*members: str) -> Callable[[str], str]:
    """Office files are zip files of XML. A bounded read keeps a zip bomb harmless."""
    def read(path: str) -> str:
        out = []
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            for name in [n for m in members for n in names if re.fullmatch(m, n)][:4]:
                with z.open(name) as f:
                    out.append(unescape(_TAG.sub(" ", f.read(400_000).decode("utf-8", "replace"))))
        return " ".join(out)
    return read


def _zip_names(path: str) -> str:
    with zipfile.ZipFile(path) as z:
        return " ".join(z.namelist()[:80])


def _pdf(path: str) -> str:
    import logging

    from pypdf import PdfReader
    logging.getLogger("pypdf").setLevel(logging.CRITICAL)
    reader = PdfReader(path)
    title = str((reader.metadata or {}).get("/Title") or "")
    return title + " " + " ".join(page.extract_text() or "" for page in reader.pages[:2])


READERS: dict[str, Callable[[str], str]] = {
    **{e: _plain for e in (".txt", ".md", ".csv", ".tsv", ".ics", ".vcf", ".log", ".json", ".xml", ".yaml", ".yml")},
    ".html": _html, ".htm": _html, ".rtf": _rtf, ".eml": _email, ".pdf": _pdf,
    ".docx": _zipped_xml(r"word/document\.xml"),
    ".xlsx": _zipped_xml(r"xl/sharedStrings\.xml", r"xl/workbook\.xml"),
    ".pptx": _zipped_xml(r"ppt/slides/slide[123]\.xml"),
    **{e: _zipped_xml(r"content\.xml") for e in (".odt", ".ods", ".odp")},
    ".zip": _zip_names,
}
# Read in no time, so also when the name seems clear: “Letter re unpaid invoice” comes from a lawyer.
QUICK = {".txt", ".md", ".rtf", ".eml", ".html", ".htm", ".docx", ".odt"}
OCR_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}


@lru_cache
def _ocr_engine():
    import easyocr
    return easyocr.Reader(["en"], gpu=False, verbose=False)


def _ocr(path: str, ext: str) -> str:
    source: object
    if ext == ".pdf":
        from pypdf import PdfReader
        images = PdfReader(path).pages[0].images
        if not images:
            return ""
        source = images[0].data
    else:
        with open(path, "rb") as f:
            source = f.read(MAX_BYTES)
    return " ".join(_ocr_engine().readtext(source, detail=0))


def available() -> dict:
    from importlib.util import find_spec
    return {"pdf": find_spec("pypdf") is not None, "ocr": find_spec("easyocr") is not None}


def text(path: str, ext: str, size: int, ocr: bool = False) -> str:
    """The first words of a file, or an empty string. Never raises."""
    if size > MAX_BYTES or not size:
        return ""
    out = ""
    try:
        if ext in READERS:
            out = READERS[ext](path)
        if ocr and len(out.strip()) < 40 and (ext in OCR_EXTS or ext == ".pdf"):
            out = _ocr(path, ext)
    except Exception:  # a broken or odd file must not stop a scan of a million
        out = ""
    return re.sub(r"\s+", " ", out).strip()[:LIMIT]


_NAME_DATE = re.compile(r"(?<!\d)((?:19[89]|20[0-9])\d)(?:(?=[-_. ]?(?:0[1-9]|1[0-2])[-_. ]?(?:0[1-9]|[12]\d|3[01])(?!\d))|(?!\d))")
_EXIF_DATE = re.compile(rb"((?:19|20)\d\d):([01]\d):([0-3]\d) ([0-2]\d):([0-5]\d):([0-5]\d)")


def camera_time(path: str) -> int | None:
    """When a camera says it took the picture: its own clock, in seconds since 1970."""
    try:
        with open(path, "rb") as f:
            # A camera writes it up to three times. An editor changes one of them, to a later moment.
            found = _EXIF_DATE.findall(f.read(128 * 1024))
    except OSError:
        return None
    hits = []
    for m in found:
        try:
            hits.append(dt.datetime(*map(int, m)))
        except ValueError:  # the thirteenth month
            continue
    hits = [h for h in hits if h.year <= dt.date.today().year]
    return int((min(hits) - dt.datetime(1970, 1, 1)).total_seconds()) if hits else None


def camera_year(path: str) -> int | None:
    """The year a camera wrote into the picture, if it did."""
    t = camera_time(path)
    return None if t is None else (dt.datetime(1970, 1, 1) + dt.timedelta(seconds=t)).year


def name_year(name: str) -> int | None:
    years = [int(y) for y in _NAME_DATE.findall(name) if int(y) <= dt.date.today().year]
    return years[0] if years else None
