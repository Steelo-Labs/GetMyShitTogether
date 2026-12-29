"""How long a film is and how big its picture is, from the first lines of the file. No film is played for it."""

from __future__ import annotations

import struct
from collections.abc import Iterator
from typing import BinaryIO

EXTS = {".mp4", ".mov", ".m4v", ".mkv", ".webm"}
_IN = {b"moov", b"trak"}
_MOST = 5000  # boxes. A broken file may go round in circles


def measure(path: str) -> tuple[int, int, int] | None:
    """(width, height, thousandths of a second), or None when the file does not say."""
    try:
        with open(path, "rb") as f:
            head = f.read(4)
            f.seek(0, 2)
            end = f.tell()
            f.seek(0)
            w, h, ms = _matroska(f, end) if head == b"\x1a\x45\xdf\xa3" else _mp4(f, end)
    except (OSError, ValueError, IndexError, struct.error, ZeroDivisionError, OverflowError):
        return None
    return (w, h, ms) if 0 < w < 10**5 and 0 < h < 10**5 and 0 < ms < 10**9 else None


def _boxes(f: BinaryIO, at: int, end: int, left: list[int], deep: int = 0) -> Iterator[tuple[bytes, int, int]]:
    while at + 8 <= end and left[0] > 0:
        left[0] -= 1
        f.seek(at)
        size, name = struct.unpack(">I4s", f.read(8))
        body = at + 8
        if size == 1:
            size, body = struct.unpack(">Q", f.read(8))[0], at + 16
        stop = at + size if size else end
        if stop < body or stop > end:
            return
        if name in _IN and deep < 2:  # a track lies in “moov”, and nothing deeper is needed
            yield from _boxes(f, body, stop, left, deep + 1)
        else:
            yield name, body, stop
        at = stop


def _mp4(f: BinaryIO, end: int) -> tuple[int, int, int]:
    w = h = ms = 0
    for name, at, stop in _boxes(f, 0, end, [_MOST]):
        if name in (b"mvhd", b"tkhd"):
            f.seek(at)
            b = f.read(min(stop - at, 128))
            late = 12 if b[0] == 1 else 0  # the newer kind has room for longer films
            if name == b"mvhd":
                each, long = struct.unpack(">IQ" if late else ">II", b[20:32] if late else b[12:20])
                ms = long * 1000 // each
            else:
                turn, (tw, th) = (
                    struct.unpack(">4i", b[40 + late : 56 + late]),
                    struct.unpack(">II", b[76 + late : 84 + late]),
                )
                tw, th = tw >> 16, th >> 16
                if turn[0] == 0 and turn[1]:  # filmed upright: the picture lies on its side in the file
                    tw, th = th, tw
                if tw * th > w * h:
                    w, h = tw, th
    return w, h, ms


def _number(f: BinaryIO, keep: bool) -> tuple[int, bool]:
    """A number that says itself how many bytes it takes. The second answer: is it the one that means “unknown”?"""
    first = f.read(1)[0]
    n = 9 - first.bit_length()
    if n > 8:
        raise ValueError("not a number")
    value = int.from_bytes(bytes([first if keep else first & (0xFF >> n)]) + f.read(n - 1), "big")
    return value, not keep and value == (1 << 7 * n) - 1


def _matroska(f: BinaryIO, end: int) -> tuple[int, int, int]:
    w = h = 0
    long, each, at = 0.0, 1_000_000, 0
    for _ in range(_MOST):
        if at >= end or (w and h and long):
            break
        f.seek(at)
        name, size = _number(f, True)[0], _number(f, False)
        body = f.tell()
        if name in (
            0x18538067,
            0x1549A966,
            0x1654AE6B,
            0xAE,
            0xE0,
        ):  # go in: segment, info, tracks, one track, its picture
            at = body
            continue
        if name == 0x1F43B675 or size[1]:  # the film itself begins
            break
        if name in (0x2AD7B1, 0x4489, 0xB0, 0xBA) and size[0] <= 8:
            b = f.read(size[0])
            if name == 0x4489:
                long = struct.unpack(">d" if len(b) == 8 else ">f", b)[0]
            elif name == 0x2AD7B1:
                each = int.from_bytes(b, "big")
            elif name == 0xB0:
                w = w or int.from_bytes(b, "big")
            else:
                h = h or int.from_bytes(b, "big")
        at = body + size[0]
    if not h and w:  # the height comes right after the width
        raise ValueError("no height")
    return w, h, int(long * each / 1_000_000)
