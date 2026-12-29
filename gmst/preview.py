"""A picture of a file for the page. Photos are opened here. For a film or a document Windows is asked for the picture
that the Explorer shows: one that it has already, or a new one only when the person clicks, as the file is opened by
other programs for that and may come from anywhere. Everything is made in memory."""

from __future__ import annotations

import base64
import io
import os

from . import alike
from . import paths as P
from .store import Store

SHELL = {".mp4", ".mov", ".m4v", ".mkv", ".avi", ".wmv", ".webm", ".pdf", ".docx", ".xlsx", ".pptx"}


def picture(store: Store, path: str, side: int = 320, asked: bool = False) -> str:
    """Only of files that are in the index and really on this computer: opening one that is in the cloud would fetch it."""
    row = store.rows("SELECT ext FROM files WHERE state IN ('ok','pinned','sorted') AND path=?", (path,))
    if not row:
        raise ValueError("That file is not on the list any more.")
    full = os.path.join(P.native(store.root), *path.split("/"))
    try:
        if row[0]["ext"] in alike.readable():
            im = alike.open_picture(full, side)[0]
            im.thumbnail((side, side))
        elif P.WINDOWS and alike.readable() and row[0]["ext"] in SHELL:
            im = explorer(full, side, asked)
        else:
            raise ValueError
        out = io.BytesIO()
        im.save(out, "JPEG", quality=82)
    except Exception as e:
        raise ValueError("There is no picture of this file.") from e
    return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode()


def explorer(path: str, side: int, asked: bool):
    import ctypes
    from ctypes import wintypes as w

    from PIL import Image

    class Head(ctypes.Structure):
        _fields_ = [
            ("size", w.DWORD),
            ("w", w.LONG),
            ("h", w.LONG),
            ("planes", w.WORD),
            ("bits", w.WORD),
            ("how", w.DWORD),
            ("bytes", w.DWORD),
            ("x", w.LONG),
            ("y", w.LONG),
            ("used", w.DWORD),
            ("major", w.DWORD),
        ]

    ole, shell, gdi, user = (ctypes.WinDLL(n) for n in ("ole32", "shell32", "gdi32", "user32"))
    ours = ole.CoInitializeEx(None, 2) in (0, 1)  # not when this thread was set up before, in another way
    item, bitmap, screen = ctypes.c_void_p(), w.HBITMAP(), None
    call = lambda n, *types: ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *types)(  # noqa: E731
        ctypes.cast(ctypes.cast(item, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))[n]
    )
    try:
        kind = (ctypes.c_byte * 16)()
        ole.CLSIDFromString(ctypes.c_wchar_p("{bcc18b79-ba16-442f-80c4-8a59c30c463b}"), kind)
        if (
            shell.SHCreateItemFromParsingName(
                ctypes.c_wchar_p(path.removeprefix("\\\\?\\")), None, kind, ctypes.byref(item)
            )
            or not item
        ):
            raise OSError("not known to the Explorer")
        if call(3, w.SIZE, ctypes.c_int, ctypes.POINTER(w.HBITMAP))(
            item, w.SIZE(side, side), 0x8 if asked else 0x18, ctypes.byref(bitmap)
        ):  # 8: no icon. 16: only if it is there already
            raise OSError("no picture")
        gdi.GetDIBits.argtypes = [w.HDC, w.HBITMAP, w.UINT, w.UINT, ctypes.c_void_p, ctypes.c_void_p, w.UINT]
        user.GetDC.restype = w.HDC
        screen, head = user.GetDC(None), Head(size=40)
        gdi.GetDIBits(screen, bitmap, 0, 0, None, ctypes.byref(head), 0)
        wide, tall = head.w, abs(head.h)
        head = Head(size=40, w=wide, h=-tall, planes=1, bits=32)
        bits = ctypes.create_string_buffer(wide * tall * 4)
        if not wide or gdi.GetDIBits(screen, bitmap, 0, tall, bits, ctypes.byref(head), 0) != tall:
            raise OSError("no picture")
        return Image.frombuffer("RGB", (wide, tall), bits, "raw", "BGRX", 0, 1).copy()
    finally:
        if screen:
            user.ReleaseDC(None, w.HDC(screen))
        if bitmap:
            gdi.DeleteObject(bitmap)
        if item:
            call(2)(item)
        if ours:
            ole.CoUninitialize()
