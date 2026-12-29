"""The quick way to list a Windows drive: read the list the drive keeps of all its files.

Walking a hard disk with a million files takes a quarter of an hour, as its folders lie all over
it. NTFS also keeps one table with every name, size and date, mostly in one piece. Reading that
takes a minute, but Windows only lets an administrator do it. So a small helper asks for that
right, reads the table, hands the names, sizes and dates to the tool and ends. It opens the drive
for reading only, writes nothing, and passes on nothing of what is in a file. The tool itself
never runs as administrator.

The helper runs this file on its own, so there is nothing here from the rest of the tool.
"""

from __future__ import annotations

import heapq
import json
import os
import secrets
import socket
import struct
import sys
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

ROW = struct.Struct(
    "<QQqqIIIH"
)  # which file, size, changed, first cluster, attributes, link tag, rights, length of the name
HEAD, CHUNK = struct.Struct("<QI"), 4 << 20
_LONG, _QUAD, _SHORT = struct.Struct("<I"), struct.Struct("<Q"), struct.Struct("<H")
_RECORD = struct.Struct(
    "<4s12xH2xHH8xQ"
)  # mark, how often it was used, first attribute, state, the record it belongs to
_ATTR, _HELD, _TIMES = struct.Struct("<IIBB"), struct.Struct("<IH"), struct.Struct("<Q16xI")
_NUMBER = (1 << 48) - 1
_EPOCH = 116444736000000000  # 1970, in the tenths of a millionth of a second that Windows counts since 1601
SYMLINK, JUNCTION, CLOUD = (
    0xA000000C,
    0xA0000003,
    0x9000001A,
)  # the last one in many versions. Its attributes say if a file is here
COMMAND = "read-drive-index"
LIST = 1 << 18  # NTFS keeps no longer list than this of the parts of one file
TWICE = "a folder is in two places"  # only on a damaged drive. It could be inside itself, and a scan would never end


# ---- what the rest of the tool uses too, as the helper runs alone ----

KINDS = {
    "photo": "jpg jpeg png gif webp heic heif tif tiff bmp raw cr2 cr3 nef arw dng orf rw2 raf svg psd ai xcf avif "
    "fig sketch xd eps afdesign afphoto afpub cdr procreate kra",
    "video": "mp4 mov mkv avi wmv m4v webm mpg mpeg 3gp mts m2ts flv",
    "audio": "mp3 wav flac aac m4a ogg opus wma aiff aif mid midi amr 3ga awb",
    "document": "pdf doc docx odt rtf txt md pages xls xlsx ods csv tsv numbers ppt pptx odp key epub mobi azw3 "
    "azw kfx fb2 lit cbz cbr "
    "html htm eml msg ics vcf json xml yaml yml log",
    "archive": "zip rar 7z tar gz bz2 xz tgz iso dmg exe msi msix apk pkg deb rpm appimage jar",
}
KIND_OF = {"." + e: kind for kind, exts in KINDS.items() for e in exts.split()}

SYSTEM_DIRS = {
    "windows",
    "windows.old",
    "program files",
    "program files (x86)",
    "programdata",
    "$recycle.bin",
    "system volume information",
    "recovery",
    "perflogs",
    "appdata",
    "application data",
    "local settings",
    "msocache",
    "windowsapps",
    "wpsystem",
    "xboxgames",
    "steamlibrary",
    "steamapps",
    "epic games",
    "gog games",
    "my games",
    "saved games",
    "windowspowershell",
    "powershell",
    "outlook files",
    "lost+found",
    "node_modules",
    "__pycache__",
    "site-packages",
}

# A folder with one of these in it is a project. For the first map only: the scan knows many more signs.
MARKS = {".git", ".hg", ".svn", "node_modules"}


DEEP = 3  # how many folders down the map can look into a project or the system


class Unreadable(Exception):
    """This drive cannot be read this way. The usual way still works."""


# ---- a map of what was found so far ----


def blocks(found: dict[tuple[str, str, str], list[int]], most: int = 150) -> list[dict]:
    """The biggest blocks so far, in the shape the page draws. found: (folder, folder in it, kind): bytes, files."""
    big = heapq.nlargest(most, found.items(), key=lambda f: f[1][0])
    tops, shown, rest = {k[0] for k, _ in big}, {k for k, _ in big}, {}
    for key, (size, n) in found.items():
        if key not in shown:
            cell = rest.setdefault(key[0] if key[0] in tops else "…", [0, 0])
            cell[0] += size
            cell[1] += n
    return [
        {"now": [top, second, ""], "kind": kind, "dupe": False, "bytes": size, "n": n}
        for (top, second, kind), (size, n) in big
        if size
    ] + [
        {"now": [top, "…", ""], "kind": "other", "dupe": False, "bytes": size, "n": n}
        for top, (size, n) in rest.items()
        if size
    ]


class Sketch:
    """The map while the table is still being read. A file only names the folder it is in, and that folder may
    come much later, so files wait here until their folders are known. A sketch: the scan itself decides."""

    def __init__(self):
        self.place: dict[
            int, tuple[str, str, str] | None
        ] = {}  # folder: (top folder, folder in it, “project”, “system” or nothing)
        self.later: dict[int, list] = {}  # folders that wait for the one above them
        self.sums: dict[tuple[int, str], list[int]] = {}  # files that wait for theirs
        self.found: dict[tuple[str, str, str], list[int]] = {}
        self.bytes = self.files = 0

    def folder(self, ref: int, above: int, name: bytes, flags: int) -> None:
        todo = [(ref, above, name, flags)]
        while todo:
            ref, above, name, flags = todo.pop()
            up = ("", "", "") if above & _NUMBER == 5 else self.place.get(above, 0)
            if up == 0:
                self.later.setdefault(above, []).append((ref, above, name, flags))
                continue
            self.place[ref] = self._in(
                up, above, name.decode("utf-16-le", "replace") if up and not (up[2] and up[1]) else "", flags
            )
            todo += self.later.pop(ref, ())

    def file(self, folder: int, kind: str, size: int) -> None:
        cell = self.sums.setdefault((folder, kind), [0, 0])
        cell[0] += size
        cell[1] += 1

    def _in(self, up, above: int, name: str, flags: int):
        if up is None or up[1] and up[2]:
            return up
        low = name.lower()
        if low in MARKS and up[0] and not up[2]:
            up = self.place[above] = (up[0], up[1], "project")
        what = up[2] or (
            "system" if low in SYSTEM_DIRS or low[0] in ".$" or flags & 6 else ""
        )  # 6: hidden, or the system's
        return (name, "", what) if not up[0] else (up[0], name, what) if not up[1] else (up[0], up[1], what)

    def blocks(self) -> list[dict]:
        wait = {}
        for (folder, kind), (size, n) in self.sums.items():
            at = ("", "", "") if folder & _NUMBER == 5 else self.place.get(folder, 0)
            if at == 0:
                wait[folder, kind] = [size, n]
            elif at:
                cell = self.found.setdefault((at[0], at[1], at[2] or kind), [0, 0])
                cell[0] += size
                cell[1] += n
                self.bytes += size
                self.files += n
        self.sums = wait
        unplaced: dict[tuple[str, str, str], list[int]] = {}
        for (_, kind), (size, n) in wait.items():  # their folder was not read yet
            cell = unplaced.setdefault(("…", "", kind), [0, 0])
            cell[0] += size
            cell[1] += n
        return blocks(self.found | unplaced)


# ---- reading the table ----


def _runs(rec, at: int, end: int, most: int = 1 << 30) -> list[tuple[int, int]]:
    """Where the parts of a file lie: (first cluster, how many). -1 for a hole."""
    out, place = [], 0
    while at < end and rec[at] and len(out) < most:
        n, o = rec[at] & 15, rec[at] >> 4
        long = int.from_bytes(rec[at + 1 : at + 1 + n], "little")
        place += int.from_bytes(rec[at + 1 + n : at + 1 + n + o], "little", signed=True)
        out.append((place if o else -1, long))
        at += 1 + n + o
    return out


def _mend(buf: bytearray, size: int, sector: int) -> None:
    """The last two bytes of every sector are kept elsewhere in its record. Put them back."""
    for o in range(0, len(buf) - size + 1, size) if buf[4:6] != b"\x30\x00" else ():
        at, n = struct.unpack_from("<HH", buf, o + 4)
        if buf[o : o + 4] == b"FILE" and at + 2 * n <= size and (n - 1) * sector == size:
            _mend_one(buf, o, at, n, sector)
    if buf[4:6] == b"\x30\x00":  # as on every drive since Windows XP: all records in one go
        parts = size // sector
        odd = [
            o
            for o in range(0, len(buf), size)
            if buf[o : o + 4] == b"FILE"
            and (
                buf[o + 4 : o + 8] != b"\x30\x00" + _SHORT.pack(parts + 1)
                or any(buf[o + s * sector - 2 : o + s * sector] != buf[o + 48 : o + 50] for s in range(1, parts + 1))
            )
        ]
        kept = {o: bytes(buf[o : o + size]) for o in odd}
        for s in range(1, parts + 1):
            for b in (0, 1):
                buf[s * sector - 2 + b :: size] = buf[48 + 2 * s + b :: size]
        for o, was in kept.items():
            buf[o : o + size] = was
            at, n = struct.unpack_from("<HH", was, 4)
            if at + 2 * n > size or (n - 1) * sector != size or not _mend_one(buf, o, at, n, sector):
                buf[o : o + 4] = b"BAAD"


def _mend_one(buf: bytearray, o: int, at: int, n: int, sector: int) -> bool:
    mark = buf[o + at : o + at + 2]
    if any(buf[o + s * sector - 2 : o + s * sector] != mark for s in range(1, n)):
        buf[o : o + 4] = b"BAAD"  # half written: not to be trusted
        return False
    for s in range(1, n):
        buf[o + s * sector - 2 : o + s * sector] = buf[o + at + 2 * s : o + at + 2 * s + 2]
    return True


class Drive:
    """An NTFS drive, or a picture of one: anything with seek and read."""

    def __init__(self, f):
        self.f = f
        boot = f.read(4096)
        if boot[3:11] != b"NTFS    ":
            raise Unreadable("not an NTFS drive")
        self.sector = _SHORT.unpack_from(boot, 11)[0]
        per = boot[13]
        self.cluster = self.sector * (per if per <= 128 else 1 << (256 - per))
        self.clusters = _QUAD.unpack_from(boot, 40)[0] * self.sector // (self.cluster or 1)
        size = boot[64]
        self.size = size * self.cluster if size < 128 else 1 << (256 - size)
        start = _QUAD.unpack_from(boot, 48)[0]
        if self.sector not in (512, 1024, 2048, 4096) or not self.cluster or not self.sector <= self.size <= 65536:
            raise Unreadable("an unusual NTFS drive")
        self.step = max(self.size, 4096)
        self.runs = [(start, -(-self.step // self.cluster))]
        first = self._record(0)
        self.runs, more = self._table_runs(first)
        for number in more:  # a table in very many pieces has the rest of their list in other records
            self.runs += self._table_runs(self._record(number))[0]
        self._check(self.runs)
        self.total = sum(n for _, n in self.runs) * self.cluster

    def _check(self, runs: list[tuple[int, int]]) -> None:
        """A damaged drive can say that its list is longer than the drive itself, or goes round in a circle."""
        end = 0
        for place, n in sorted(runs):
            if place < end or place + n > self.clusters:
                raise Unreadable("the list of files is damaged")
            end = place + n

    def _read(self, at: int, n: int) -> bytearray:
        self.f.seek(at)
        out = bytearray()
        while len(out) < n:
            got = self.f.read(n - len(out))
            if not got:
                raise Unreadable("the drive ended too soon")
            out += got
        return out

    def _record(self, number: int) -> bytearray:
        want = number * self.size
        for place, n in self.runs:
            if want < n * self.cluster:
                at = place * self.cluster + want
                whole = self._read(at - at % self.step, self.step)
                rec = whole[at % self.step : at % self.step + self.size]
                _mend(rec, self.size, self.sector)
                if rec[:4] != b"FILE":
                    break
                return rec
            want -= n * self.cluster
        raise Unreadable("the list of files is damaged")

    def _table_runs(self, rec: bytearray) -> tuple[list, list[int]]:
        runs, more, a = [], [], _SHORT.unpack_from(rec, 20)[0]
        while a + 24 <= self.size:
            kind, long = _ATTR.unpack_from(rec, a)[:2]
            if kind == 0xFFFFFFFF or not long:
                break
            if kind == 0x80 and rec[a + 8] and not rec[a + 9]:
                runs = _runs(rec, a + _SHORT.unpack_from(rec, a + 32)[0], a + long)
            elif kind == 0x20:
                if rec[a + 8]:
                    size = _QUAD.unpack_from(rec, a + 48)[0]
                    parts = _runs(rec, a + _SHORT.unpack_from(rec, a + 32)[0], a + long)
                    self._check(parts)
                    if size > LIST or sum(n for _, n in parts) * self.cluster > LIST + (4 << 20):
                        raise Unreadable("the list of files is damaged")
                    data = b"".join(self._read(p * self.cluster, n * self.cluster) for p, n in parts)[:size]
                else:
                    o = a + _SHORT.unpack_from(rec, a + 20)[0]
                    data = rec[o : o + _LONG.unpack_from(rec, a + 16)[0]]
                i = 0
                while i + 26 <= len(data):
                    kind, step = struct.unpack_from("<IH", data, i)
                    number = _QUAD.unpack_from(data, i + 16)[0] & _NUMBER
                    if kind == 0x80 and not data[i + 6] and number and number not in more:
                        more.append(number)
                    if not step:
                        break
                    i += step
            a += long
        return runs, more

    def _chunks(self):
        """The table, piece by piece, each one read while the last is looked at."""
        places = (
            (p * self.cluster + o, min(CHUNK, n * self.cluster - o))
            for p, n in self.runs
            for o in range(0, n * self.cluster, CHUNK)
        )
        with ThreadPoolExecutor(1) as pool:
            ahead = None
            for place in places:
                buf, ahead = ahead and ahead.result(), pool.submit(self._read, *place)
                if buf:
                    yield buf
            if ahead:
                yield ahead.result()

    def pieces(self, tell: Callable[[int, int], None] = lambda done, total: None, sketch: Sketch | None = None):
        """For every folder what lies in it, bit by bit: one ROW and a name for each file and folder."""
        split: dict[int, dict] = {}  # what is known so far of files whose record did not fit in one
        size, number, left, done = self.size, 0, b"", 0
        sums, kind_of = (
            sketch.sums if sketch else None,
            {ext.encode("utf-16-le"): kind for ext, kind in KIND_OF.items()},
        )
        record, attr, resident, quad, short, pack = (
            _RECORD.unpack_from,
            _ATTR.unpack_from,
            _HELD.unpack_from,
            _QUAD.unpack_from,
            _SHORT.unpack_from,
            ROW.pack,
        )
        for buf in self._chunks():
            kids: dict[int, list[bytes]] = {}
            done += len(buf)
            if left:
                buf, left = left + buf, b""
            if extra := len(buf) % size:  # records bigger than a cluster may lie across two pieces
                buf, left = buf[:-extra], buf[-extra:]
            _mend(buf, size, self.sector)
            for o in range(0, len(buf), size):
                me, number = number, number + 1
                mark, turn, a, state, base = record(buf, o)
                if (
                    mark != b"FILE" or not state & 1 or me < 16 and not base
                ):  # the first ones are the drive's own, such as this table
                    continue
                names, bytes_, start, changed, flags, rights, tag, parts, known = (
                    [],
                    0,
                    0,
                    0,
                    0,
                    0,
                    0,
                    bool(base),
                    False,
                )
                a, end = o + a, o + size - 24
                while a <= end:
                    kind, long, apart, named = attr(buf, a)
                    if kind > 0xC0 or long < 24:  # the end, or a damaged record
                        break
                    if kind == 0x30:
                        c = a + short(buf, a + 20)[0]
                        n, space = buf[c + 64], buf[c + 65]
                        if space != 2 and c + 66 + 2 * n <= a + long:  # 2: the short name for DOS
                            names.append((quad(buf, c)[0], bytes(buf[c + 66 : c + 66 + 2 * n])))
                    elif kind == 0x10:
                        n, c = resident(buf, a + 16)
                        changed, flags = _TIMES.unpack_from(buf, a + c + 8)
                        if n >= 72:
                            rights = _LONG.unpack_from(buf, a + c + 52)[0]
                    elif kind == 0x80:
                        if not named:  # with a name it is something kept beside the file, such as where it came from
                            if not apart:
                                bytes_, known = _LONG.unpack_from(buf, a + 16)[0], True
                            elif not quad(buf, a + 16)[0]:  # its first part; the later ones do not say how big it is
                                bytes_, known = quad(buf, a + 48)[0], True
                                run = _runs(buf, a + short(buf, a + 32)[0], a + long, 1)
                                start = max(run[0][0], 0) if run else 0
                    elif kind == 0xC0:
                        if not apart:
                            tag = _LONG.unpack_from(buf, a + short(buf, a + 20)[0])[0]
                    elif kind == 0x20:
                        parts = True
                    a += long
                ref = base or turn << 48 | me
                if state & 2 and not base:
                    flags |= 0x10
                if flags & 0x10 and len(names) > 1:
                    raise Unreadable(TWICE)
                if parts:
                    s = split.setdefault(ref, {"names": [], "size": 0, "start": 0, "first": None, "tag": 0})
                    s["names"] += names
                    if known:
                        s["size"], s["start"] = bytes_, start
                    s["tag"] = tag or s["tag"]
                    if not base:
                        s["first"] = changed, flags, rights
                    continue
                for parent, name in names:
                    row = pack(ref, bytes_, changed, start, flags, tag, rights, len(name)) + name
                    if parent in kids:
                        kids[parent].append(row)
                    else:
                        kids[parent] = [row]
                    if sums is None or tag in (SYMLINK, JUNCTION):
                        continue
                    if flags & 0x10:
                        sketch.folder(ref, parent, name, flags)
                        continue
                    key = (
                        parent,
                        kind_of.get(name[name.rfind(b".\0") :].lower(), "other"),
                    )  # as in Sketch.file, but without a call for each of millions
                    cell = sums.get(key)
                    if cell:
                        cell[0] += bytes_
                        cell[1] += 1
                    else:
                        sums[key] = [bytes_, 1]
            yield {folder: b"".join(rows) for folder, rows in kids.items()}
            tell(done, self.total)
            sums = sketch.sums if sketch else None  # telling may have sorted them into the map
        kids = {}
        for ref, s in split.items():
            if s["first"]:
                changed, flags, rights = s["first"]
                if flags & 0x10 and len(s["names"]) > 1:
                    raise Unreadable(TWICE)
                for parent, name in s["names"]:
                    kids.setdefault(parent, []).append(
                        pack(ref, s["size"], changed, s["start"], flags, s["tag"], rights, len(name)) + name
                    )
                    if sketch and s["tag"] not in (SYMLINK, JUNCTION):
                        if flags & 0x10:
                            sketch.folder(ref, parent, name, flags)
                        else:
                            sketch.file(parent, kind_of.get(name[name.rfind(b".\0") :].lower(), "other"), s["size"])
        yield {folder: b"".join(rows) for folder, rows in kids.items()}
        tell(
            self.total, self.total
        )  # with those in more than one record: folders with many files, big files in many pieces


# ---- the helper ----


def helper(drive: str, port: str, token: str) -> int:
    """Runs as administrator. Reads the table of one drive, tells the tool on this computer, ends."""
    try:
        with socket.create_connection(("127.0.0.1", int(port)), 20) as s:
            s.settimeout(300)
            return _tell(s, drive, token)
    except OSError:  # the tool stopped listening, as the person pressed Stop
        return 1


def _tell(s: socket.socket, drive: str, token: str) -> int:
    s.sendall(token.encode())
    try:
        if len(drive) != 2 or not drive[0].isalpha() or drive[1] != ":":
            raise Unreadable("not a drive")
        with open("\\\\.\\" + drive, "rb", buffering=0) as f:
            sketch, drawn = Sketch(), [0.0]

            def tell(done: int, total: int) -> None:
                s.sendall(b"P" + struct.pack("<QQ", done, total))
                if time.monotonic() > drawn[0] or done >= total:
                    began = time.monotonic()
                    text = json.dumps({"found": sketch.blocks(), "files": sketch.files, "bytes": sketch.bytes}).encode()
                    s.sendall(b"M" + _LONG.pack(len(text)) + text)
                    drawn[0] = time.monotonic() + max(
                        0.6, 10 * (time.monotonic() - began)
                    )  # drawing must not slow the reading down

            for kids in Drive(f).pieces(tell, sketch):
                rows = b"".join(HEAD.pack(folder, len(r)) + r for folder, r in kids.items())
                s.sendall(b"F" + _LONG.pack(len(rows)) + rows)
    except (Unreadable, OSError, struct.error, IndexError, ValueError, OverflowError) as e:
        s.sendall(b"X" + str(e).encode()[:500])
        return 1
    s.sendall(b"E")
    return 0


# ---- the tool's side ----


def gather(kids: dict[int, bytes], rows: bytes) -> None:
    """Add what the helper sent: for each folder its number, how much follows, and that."""
    i = 0
    while i < len(rows):
        folder, n = HEAD.unpack_from(rows, i)
        i += HEAD.size + n
        more = rows[i - n : i]
        if folder not in kids:
            kids[folder] = more
        elif isinstance(kids[folder], bytearray):
            kids[folder] += more
        else:
            kids[folder] = bytearray(kids[folder] + more)


class Entry:
    """Looks like what os.scandir gives, and is its own stat."""

    __slots__ = ("name", "path", "st_ino", "st_size", "st_mtime_ns", "st_file_attributes", "st_reparse_tag", "begins")

    def is_symlink(self) -> bool:
        return self.st_reparse_tag == SYMLINK

    def is_junction(self) -> bool:
        return self.st_reparse_tag == JUNCTION

    def is_dir(self, follow_symlinks: bool = True) -> bool:
        return bool(self.st_file_attributes & 0x10)

    def stat(self, follow_symlinks: bool = True) -> Entry:
        return self


class Table:
    """Lists the folders of a drive from memory. Whatever it cannot be sure of, it looks up on the drive."""

    def __init__(self, root: str, number: int, kids: dict[int, bytes], walk: Callable[[str], list], files: int = 0):
        self.kids, self.walk, self.files = kids, walk, files
        self.top = number
        self.at = {root: (number, 0)}  # which file on the disk each folder is, and who may see it
        self.may: dict[int, bool] = {}

    def list(self, folder: str, next_up=()) -> list:
        number, rights = self.at.get(folder, (None, 0))
        if number is None or not rights:
            there = self.walk(
                folder
            )  # the root, or a folder that does not say who may see it: this fails if they may not
            if number is None:
                return there
        elif not self._may(rights, folder):
            raise PermissionError(folder)
        out, rows, i, above = [], self.kids.get(number, b""), 0, os.path.join(folder, "")
        while i < len(rows):
            e = Entry()
            e.st_ino, e.st_size, changed, e.begins, e.st_file_attributes, e.st_reparse_tag, rights, n = ROW.unpack_from(
                rows, i
            )
            i += ROW.size + n
            if e.st_ino == self.top:  # a folder inside itself: the list is damaged
                return self.walk(folder)
            if (
                e.st_reparse_tag not in (0, SYMLINK, JUNCTION) and e.st_reparse_tag & 0xFFFF0FFF != CLOUD
            ):  # packed in some way: only Windows can tell what it is
                return self.walk(folder)
            e.st_mtime_ns = (changed - _EPOCH) * 100
            e.name = rows[i - n : i].decode("utf-16-le", "surrogatepass")
            e.path = above + e.name
            if e.st_file_attributes & 0x10:
                self.at[e.path] = e.st_ino, rights
            out.append(e)
        return out

    def weigh(
        self,
        folder: str,
        rel: str,
        rebuilt: dict[str, tuple],
        tick: Callable[[int, int], None],
        rooms: dict[str, list[int]] | None = None,
    ) -> tuple[int, int, int, list]:
        """All that is in a folder: bytes, files, last change, and the same for each part that its tools can make again.
        rooms gets the bytes and files of each folder in it, DEEP folders down; what is deeper counts for the last of them."""
        rooms = {} if rooms is None else rooms
        total, again = [0, 0, 0], []
        todo = [(self.at[folder][0], self.at[folder][1], folder, rel, None, rel, 0)] if folder in self.at else []
        unpack, base, kids, looked = ROW.unpack_from, ROW.size, self.kids, 0
        while todo:
            number, rights, full, here, part, room, deep = todo.pop()
            if (part is None or deep < DEEP) and not self._may(rights, full):
                part, deep = (
                    part or ["", 0, 0, 0],
                    DEEP,
                )  # closed to this person: only how big it is, and no name of what is in it
            rows, i, size, count, newest = kids.get(number, b""), 0, 0, 0, 0
            while i < len(rows):
                ref, bytes_, changed, _, flags, tag, rights, n = unpack(rows, i)
                i += base + n
                if tag in (SYMLINK, JUNCTION) or ref == self.top:
                    continue
                if not flags & 0x10:
                    size, count = size + bytes_, count + 1
                    newest = max(newest, changed)
                elif part is not None:
                    name = rows[i - n : i].decode("utf-16-le", "replace") if deep < DEEP else ""
                    todo.append(
                        (
                            ref,
                            rights,
                            os.path.join(full, name) if name else "",
                            "",
                            part,
                            f"{room}/{name}" if name else room,
                            deep + 1,
                        )
                    )
                else:
                    name = rows[i - n : i].decode("utf-16-le", "replace")
                    beside, mine = rebuilt.get(name.lower()), None
                    if beside is not None and (not beside or self._names(rows) & set(beside)):
                        mine = [f"{here}/{name}", 0, 0, 0]
                        again.append(mine)
                    todo.append(
                        (
                            ref,
                            rights,
                            os.path.join(full, name),
                            f"{here}/{name}",
                            mine,
                            f"{room}/{name}" if deep < DEEP else room,
                            deep + 1,
                        )
                    )
            total[0], total[1] = total[0] + size, total[1] + count
            if count:
                cell = rooms.setdefault(room, [0, 0])
                cell[0], cell[1] = cell[0] + size, cell[1] + count
            if part is None:
                total[2] = max(total[2], newest)
            else:
                part[1:] = part[1] + size, part[2] + count, max(part[3], newest)
            looked += 1
            if looked % 2000 == 0:
                tick(total[0], total[1])
        for x in (total, *again):
            x[-1] = (x[-1] - _EPOCH) * 100 if x[-1] else 0
        return *total, again

    @staticmethod
    def _names(rows: bytes) -> set[str]:
        out, i = set(), 0
        while i < len(rows):
            n = ROW.unpack_from(rows, i)[7]
            i += ROW.size + n
            out.add(rows[i - n : i].decode("utf-16-le", "replace").lower())
        return out

    def _may(self, rights: int, folder: str) -> bool:
        """The helper sees every folder, this person perhaps not. Folders with the same rights are the same in that."""
        if rights not in self.may:
            try:
                with os.scandir(folder):
                    self.may[rights] = True
            except PermissionError:
                self.may[rights] = False
            except OSError:  # gone since the list was read, so it says nothing about the others
                return True
        return self.may[rights]


def can(root) -> bool:
    """Is this a drive with such a table, on this computer?"""
    if os.name != "nt" or len(root.drive) != 2:
        return False
    import ctypes

    k, kind = ctypes.WinDLL("kernel32"), ctypes.create_unicode_buffer(32)
    return (
        k.GetDriveTypeW(root.drive + "\\") in (2, 3)
        and bool(k.GetVolumeInformationW(root.drive + "\\", None, 0, None, None, None, kind, 32))
        and kind.value == "NTFS"
    )


def _start(args: str) -> bool:
    """Ask Windows to run the helper as administrator. False when the person says no."""
    import ctypes
    from ctypes import wintypes as w

    class Info(ctypes.Structure):
        _fields_ = [
            ("cbSize", w.DWORD),
            ("fMask", w.ULONG),
            ("hwnd", w.HWND),
            ("lpVerb", w.LPCWSTR),
            ("lpFile", w.LPCWSTR),
            ("lpParameters", w.LPCWSTR),
            ("lpDirectory", w.LPCWSTR),
            ("nShow", ctypes.c_int),
            ("hInstApp", w.HINSTANCE),
            ("lpIDList", ctypes.c_void_p),
            ("lpClass", w.LPCWSTR),
            ("hkeyClass", w.HKEY),
            ("dwHotKey", w.DWORD),
            ("hIcon", w.HANDLE),
            ("hProcess", w.HANDLE),
        ]

    if getattr(sys, "frozen", False):
        args = f"{COMMAND} {args}"
    else:
        args = f'-I "{os.path.abspath(__file__)}" {args}'
    info = Info(
        cbSize=ctypes.sizeof(Info), fMask=0x100, lpVerb="runas", lpFile=sys.executable, lpParameters=args, nShow=0
    )
    return bool(ctypes.WinDLL("shell32", use_last_error=True).ShellExecuteExW(ctypes.byref(info)))


def read(
    root,
    native: str,
    walk: Callable[[str], list],
    progress: Callable[..., None] = lambda **_: None,
    cancelled: Callable[[], bool] = lambda: False,
    start: Callable[[str], bool] = _start,
) -> Table | None:
    """The table of the drive that root is on. None when the person said no or it did not work out."""
    token = secrets.token_hex(16)
    with socket.create_server(("127.0.0.1", 0)) as door:
        progress(stage="Waiting for your yes in the Windows window")
        if not start(f"{root.drive} {door.getsockname()[1]} {token}"):
            return None
        door.settimeout(1)
        until, line = time.monotonic() + 40, None
        while line is None:
            if cancelled() or time.monotonic() > until:
                return None
            try:
                line = door.accept()[0]
            except TimeoutError:
                continue
            line.settimeout(5)
            try:
                said = b""
                while len(said) < 32 and (more := line.recv(32 - len(said))):
                    said += more
                if not secrets.compare_digest(said, token.encode()):
                    raise OSError
            except OSError:
                line.close()
                line = None
        kids: dict[int, bytes] = {}
        files = 0
        with line, line.makefile("rb", 1 << 20) as f:
            line.settimeout(120)
            try:
                while (what := f.read(1)) != b"E":
                    if cancelled():
                        return None
                    if what == b"P":
                        done, total = struct.unpack("<QQ", _take(f, 16))
                        progress(stage="Reading the drive's own list", done=done, total=total)
                    elif what == b"M":
                        so_far = json.loads(_take(f, _LONG.unpack(_take(f, 4))[0]))
                        files = so_far["files"]
                        progress(stage="Reading the drive's own list", done=done, total=total, **so_far)
                    elif what == b"F":
                        gather(kids, _take(f, _LONG.unpack(_take(f, 4))[0]))
                    else:
                        return None
            except OSError:
                return None
    return Table(native, os.stat(native).st_ino, kids, walk, files)


def _take(f, n: int) -> bytes:
    got = f.read(n)
    if len(got) < n:
        raise OSError("cut off")
    return got


if __name__ == "__main__":
    raise SystemExit(helper(*sys.argv[1:4]))
