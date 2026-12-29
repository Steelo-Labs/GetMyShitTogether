"""What a person, a music player or Lightroom needs to stay where it is."""

from __future__ import annotations

import json
import os
import re
import sqlite3
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

from . import paths as P
from .store import Store

# ---- folders the person said to leave alone ----
#
# One list for all roots, as “Dad” must stay alone whether the person opens E:\, E:\Dad
# or the same drive as F:\. "root" and "rel" find it after the root was renamed or got a
# new letter; "disk" and "on" from another root on that disk; "path" when all else changed.


def _db() -> sqlite3.Connection:
    db = sqlite3.connect(P.home() / "alone.sqlite", timeout=30)
    db.execute("CREATE TABLE IF NOT EXISTS alone(entry TEXT PRIMARY KEY)")
    return db


def _list() -> list[dict]:
    try:
        with closing(_db()) as db:
            return [json.loads(r[0]) for r in db.execute("SELECT entry FROM alone")]
    except (sqlite3.Error, ValueError) as e:  # never plan as if the list were empty
        raise ValueError(f"The list of folders to leave alone cannot be read: {P.home() / 'alone.sqlite'}.") from e


def _change(off: list[dict], add: list[dict]) -> None:
    with closing(_db()) as db, db:
        db.executemany("DELETE FROM alone WHERE entry=?", [(json.dumps(e, sort_keys=True),) for e in off])
        db.executemany("INSERT OR REPLACE INTO alone VALUES(?)", [(json.dumps(e, sort_keys=True),) for e in add])


def _on_disk(path: str) -> tuple[int, str]:
    """The disk, and the path on it."""
    top = Path(path)
    while not os.path.ismount(top) and top.parent != top:
        top = top.parent
    return os.stat(P.native(path)).st_dev, os.path.relpath(path, top).replace(os.sep, "/")


def _from(here: str, there: str) -> str | None:
    """Where `there` is, seen from `here`: a path, “.” when it holds or is `here`, None when apart."""
    a, b = here.replace("\\", "/").strip("/").lower(), there.replace("\\", "/").strip("/")
    a = "" if a == "." else a
    b = "" if b == "." else b
    if not b or a == b.lower() or a.startswith(b.lower() + "/"):
        return "."
    if not a or b.lower().startswith(a + "/"):
        return b[len(a) :].lstrip("/")
    return None


def _seen_from(root: Path, entries: list[dict]) -> list[tuple[str, dict]]:
    me = P.identity(root)
    disk, on = _on_disk(str(root))
    out = []
    for e in entries:
        rel = e["rel"] if me and e["root"] == me else None
        if rel is None and e["disk"] == disk:
            rel = _from(on, e["on"])
        if rel is None and not P.WINDOWS:  # Linux may number a disk anew each time; Windows does not
            rel = _from(str(root), e["path"])
        if rel is not None:
            out.append((rel, e))
    return out


def alone(store: Store) -> list[str]:
    """Folders to leave alone, from this root; “.” is all of it. Nothing in them moves,
    nothing moves into them, and a copy in there does not make a file elsewhere an extra copy."""
    return sorted({rel for rel, _ in _seen_from(store.root, _list())}, key=str.lower)


def leave_alone(store: Store, path: str, on: bool = True) -> None:
    """Add a folder to that list or take it off. Takes a full path or one from the root."""
    given = path.strip().strip('"')
    if not given:
        raise ValueError("Choose a folder first.")
    seen = _seen_from(store.root, _list())
    full = os.path.realpath(os.path.join(store.root, given)).removeprefix("\\\\?\\")
    if not on:  # by name first: the folder itself may be gone
        names = {given.replace("\\", "/").strip("/").lower(), (_from(str(store.root), full) or "").lower()}
        off = [e for rel, e in seen if rel.lower() in names]
        if not off:
            raise ValueError(f"“{given}” is not on the list of folders to leave alone.")
        _change(off, [])
        return
    rel = _from(str(store.root), full)
    if rel in (None, ".") or not os.path.isdir(full):
        raise ValueError(f"There is no folder “{given}” inside {store.root}.")
    if P.holds([r for r, _ in seen])(rel):
        return
    inner = [e for r, e in seen if P.holds([rel])(r)]
    disk, where = _on_disk(full)
    _change(inner, [{"root": P.identity(store.root), "rel": rel, "disk": disk, "on": where, "path": full}])


# ---- songs in a playlist, photos in a Lightroom catalogue ----


def _place(folder: str) -> str:
    """The place with media that holds this folder, “Music/iTunes” → “Music”; else everything."""
    parts = folder.split("/")
    first = next((i for i, f in enumerate(parts) if P.is_media_place(f)), None)
    return "/".join(parts[: first + 1]) if first is not None else "."


def _songs(root: Path, playlist: str) -> set[str]:
    """The folders with the songs that a playlist lists. A list in an album
    holds that album too, unless it names only files beside it: then they can move together."""
    folder = playlist.rpartition("/")[0]
    if not playlist.lower().endswith((".m3u", ".m3u8", ".pls")):  # a player's own library
        return {_place(folder)}
    here = os.path.join(root, *folder.split("/"))
    try:
        with open(P.native(os.path.join(root, *playlist.split("/"))), "rb") as f:
            data = f.read(4 << 20)
    except OSError:
        return {_place(folder)}
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", "replace")
    found, lost, away, bare = set(), False, False, True
    far: dict[
        str, bool
    ] = {}  # folder → is it on another computer? A list may name any place, and to ask there is to sign in there
    for line in map(str.strip, text.splitlines()):
        if playlist.lower().endswith(".pls"):
            line = line.partition("=")[2] if line.lower().startswith("file") else ""
        if not line or line.startswith("#") or re.match(r"https?:", line, re.I):
            continue
        bare = bare and not re.search(r"[\\/]", line)
        song = os.path.normpath(os.path.join(here, line.replace("\\", "/")))
        folder_of = os.path.dirname(song)
        if folder_of not in far:
            far[folder_of] = P.leads_away(folder_of, str(root))
        if far[folder_of]:
            away = True
        elif not os.path.lexists(P.native(song)):
            lost = lost or bool(re.search(r"[\\/]", line))
            away = away or bool(re.match(r"[A-Za-z]:", line)) and line[0].lower() != str(root)[0].lower()
        elif rel := _from(str(root), os.path.dirname(song)):
            found.add(rel)
    # It names other folders, but not as they are now: the drive may have had another letter.
    if away or lost and not found:
        found.add(_place(folder))
    if P.is_loose(playlist):  # the list itself never moves
        return found
    return found - {folder} if bare else found | {folder}


def _catalogue(folder: str) -> list[str | None]:
    """The folders whose photos a Lightroom catalogue lists. None for one that does not say."""
    found = []
    for name in os.listdir(folder):
        if name.lower().endswith(".lrcat") and not P.is_link(os.path.join(folder, name)):
            db = sqlite3.connect(Path(folder, name).absolute().as_uri() + "?mode=ro&immutable=1", uri=True)
            try:
                found += [r[0] for r in db.execute("SELECT absolutePath FROM AgLibraryRootFolder")]
            except sqlite3.Error:
                found.append(None)
            finally:
                db.close()
    return found


def held(store: Store) -> Callable[[str, str], bool]:
    """(path, kind) → must this file stay, because a playlist or a catalogue finds it by path?
    Only for lists on this drive: one on another drive cannot be seen from here."""
    songs, photos = set(), set()
    marks = ",".join("?" * len(P.PLAYLISTS))
    for r in store.rows(f"SELECT path FROM files WHERE state<>'sorted' AND ext IN ({marks})", sorted(P.PLAYLISTS)):
        songs |= _songs(store.root, r["path"])
    # Projects are not indexed inside, so the scan notes the ones with a catalogue.
    places = {r[0].rpartition("/")[0] for r in store.rows("SELECT path FROM files WHERE ext='.lrcat'")}
    places |= set(store.get("catalogues") or [])
    for place in places:
        try:
            lists = _catalogue(os.path.join(str(store.root), *place.split("/")))
        except (OSError, ValueError, sqlite3.Error):
            lists = [None]
        for folder in lists:
            if folder and (rel := _from(str(store.root), folder)):
                photos.add(rel)
            elif (
                not folder or P.leads_away(folder, str(store.root)) or not os.path.isdir(folder)
            ):  # unreadable, or from when the drive had another letter
                photos.add(_place(place))
    in_songs, in_photos = P.holds(songs), P.holds(photos)
    lists = tuple(P.PLAYLISTS)
    return lambda path, kind: (
        (kind == "audio" or path.lower().endswith(lists))
        and in_songs(path)
        or kind in ("photo", "video")
        and in_photos(path)
    )
