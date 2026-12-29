"""The quick way to list a drive finds what the usual way finds. small.ntfs is a real, tiny NTFS drive made on
Linux, and small.json what Linux itself lists on it: hard links, files in pieces, deleted ones, a junction, odd names."""

import gzip
import io
import json
import os
import threading
from pathlib import Path

import pytest

from gmst import scan, table
from gmst.scan import _entries

HERE = Path(__file__).parent
maps = []  # those the last reading showed on the way


@pytest.fixture(scope="module")
def picture():
    return gzip.decompress((HERE / "small.ntfs.gz").read_bytes())


def folders(data):
    kids = {}
    for piece in table.Drive(io.BytesIO(data)).pieces():
        table.gather(kids, b"".join(table.HEAD.pack(k, len(r)) + r for k, r in piece.items()))
    return kids


def walk_all(t, root):
    out, todo = {}, [root]
    while todo:
        for e in t.list(todo.pop()):
            out[os.path.relpath(e.path, root).replace("\\", "/")] = e
            if e.is_dir() and not e.is_junction():
                todo.append(e.path)
    return out


def test_it_finds_what_the_drive_has(picture):
    want = json.loads((HERE / "small.json").read_text("utf-8"))
    kids = folders(picture)
    top = next(k for k in kids if k & table._NUMBER == 5)
    got = walk_all(table.Table("R", top, kids, lambda folder: []), "R")
    assert got.keys() == want.keys()
    assert got["door"].is_junction() and got["hidden.txt"].st_file_attributes & 2
    for path, (size, changed, number) in want.items():
        e = got[path]
        assert (e.st_mtime_ns, e.st_ino & table._NUMBER) == (changed, number), path
        assert path == "door" or size == (-1 if e.is_dir() else e.st_size), path
    # Where a file begins is right too: that place on the drive holds its first bytes.
    assert got["big.bin"].begins and picture[got["big.bin"].begins * 4096 :][:4096] == b"b" * 4096


def test_the_early_map_misses_nothing_that_the_drive_has(picture):
    """Also what is kept in several records: a file in very many pieces, a folder with very many files."""
    want = {}
    paths = json.loads((HERE / "small.json").read_text("utf-8"))
    for path, (size, _, _) in paths.items():
        if size >= 0 and path != "door":
            top, _, below = path.rpartition("/")[0].partition("/")
            cell = want.setdefault((top, below.partition("/")[0]), [0, 0])
            cell[0] += size
            cell[1] += 1
    seen, sketch = [], table.Sketch()
    for _ in table.Drive(io.BytesIO(picture)).pieces(lambda done, total: seen.append(sketch.blocks()), sketch):
        pass
    got = {}
    for b in seen[-1]:
        cell = got.setdefault(tuple(b["now"][:2]), [0, 0])
        cell[0] += b["bytes"]
        cell[1] += b["n"]
    assert got == {k: v for k, v in want.items() if v[0]}
    assert not any(size for size, _ in sketch.sums.values())  # only empty files of the drive itself have no folder


def test_a_damaged_record_is_left_out(picture):
    bad = bytearray(picture)
    at = next(
        i
        for i in range(4 * 4096, len(bad), 1024)
        if bad[i : i + 4] == b"FILE" and "named.txt".encode("utf-16-le") in bad[i : i + 1024]
    )
    bad[at + 510] ^= 255  # as if the power went while it was written
    kids = folders(bad)
    names = b"".join(kids.values())
    assert "named.txt".encode("utf-16-le") not in names and "hidden.txt".encode("utf-16-le") in names


def test_other_drives_are_refused():
    with pytest.raises(table.Unreadable):
        table.Drive(io.BytesIO(b"\0" * 8192))


def the_table(data):
    """Where the first record of the list is, and in it what says where the parts of the list lie."""
    at = int.from_bytes(data[48:56], "little") * int.from_bytes(data[11:13], "little") * data[13]
    a = at + int.from_bytes(data[at + 20 : at + 22], "little")
    while data[a] != 0x80:
        a += int.from_bytes(data[a + 4 : a + 8], "little")
    return a + int.from_bytes(data[a + 32 : a + 34], "little")


@pytest.mark.parametrize(
    "runs",
    [
        b"\x44" + (1 << 30).to_bytes(4, "little") + (4).to_bytes(4, "little"),  # terabytes, on a drive of 12 MB
        b"\x41\x04" + (1 << 30).to_bytes(4, "little"),  # begins far behind the end
        b"\x11\x04\x04\x11\x04\x00",  # the same part twice
        b"\x11\x04\xfc",  # before the beginning
        b"\x01\x04",  # a hole
    ],
)
def test_a_list_that_cannot_be_right_is_refused_before_it_is_read(picture, runs):
    bad = bytearray(picture)
    at = the_table(bad)
    bad[at : at + len(runs) + 1] = runs + b"\0"
    with pytest.raises(table.Unreadable):
        table.Drive(io.BytesIO(bad))


def test_a_drive_that_lies_about_its_size_takes_no_memory(picture):
    bad = bytearray(picture)
    bad[40:48] = (1 << 60).to_bytes(8, "little")
    at = the_table(bad)
    runs = b"\x16" + (1 << 44).to_bytes(6, "little") + b"\x04"
    bad[at : at + len(runs) + 1] = runs + b"\0"
    with pytest.raises(table.Unreadable):
        for _ in table.Drive(io.BytesIO(bad)).pieces():
            pass


def test_a_folder_in_two_places_is_a_damaged_list(picture):
    """A folder has one place. With a second one it could be inside itself, and a scan would never end."""
    want = json.loads((HERE / "small.json").read_text("utf-8"))
    folder = next(p for p, (size, _, _) in want.items() if size < 0 and "/" not in p and p != "door")
    number = want[folder][2]
    bad, size = bytearray(picture), 1024
    start = int.from_bytes(bad[48:56], "little") * int.from_bytes(bad[11:13], "little") * bad[13]
    drive = table.Drive(io.BytesIO(picture))
    place, left = start, number * size
    for first, n in drive.runs:
        if left < n * drive.cluster:
            place = first * drive.cluster + left
            break
        left -= n * drive.cluster
    rec = drive._record(number)
    a = int.from_bytes(rec[20:22], "little")
    while rec[a] != 0x30:
        a += int.from_bytes(rec[a + 4 : a + 8], "little")
    long, used = int.from_bytes(rec[a + 4 : a + 8], "little"), int.from_bytes(rec[24:28], "little")
    twin = bytearray(rec[a : a + long])
    twin[24:32] = number.to_bytes(6, "little") + rec[16:18]  # in itself
    assert used + long <= size
    rec[a + long : used + long] = twin + rec[a + long : used]
    rec[24:28] = (used + long).to_bytes(4, "little")
    for end in (512, 1024):  # the last two bytes of each sector are kept at the front
        kept = 48 + end // 256
        rec[kept : kept + 2], rec[end - 2 : end] = rec[end - 2 : end], rec[48:50]
    assert folders(bad)
    bad[place : place + size] = rec
    with pytest.raises(table.Unreadable):
        folders(bad)


@pytest.mark.parametrize("kind", [0x10, 0x30, 0x80])
@pytest.mark.parametrize("long", [0, 1, 8])
def test_a_part_of_no_length_does_not_go_on_forever(picture, kind, long):
    bad, start = bytearray(picture), 4 * 4096
    for at in range(start + 24 * 1024, start + 95 * 4096, 1024):
        a = at + int.from_bytes(bad[at + 20 : at + 22], "little")
        while bad[at : at + 4] == b"FILE" and bad[a] not in (kind, 0xFF):
            a += int.from_bytes(bad[a + 4 : a + 8], "little")
        if bad[a] == kind and bad[at : at + 4] == b"FILE":
            bad[a + 4 : a + 8] = long.to_bytes(4, "little")
    folders(bad)


def test_a_ring_of_folders_ends_also_from_within():
    def row(ref, name):
        return table.ROW.pack(ref, 0, 0, 0, 0x10, 0, 0, len(name.encode("utf-16-le"))) + name.encode("utf-16-le")

    kids = {40: row(41, "in"), 41: row(42, "in"), 42: row(40, "in")}
    t = table.Table("R", 40, kids, lambda folder: [])
    todo, seen = ["R"], 0
    while todo and seen < 50:
        seen += 1
        todo += [e.path for e in t.list(todo.pop())]
    assert seen < 50 and t.weigh("R", "R", {}, lambda *a: None)[1] == 0


def ask(monkeypatch, tmp_path, picture, token=None, drive="C:"):
    """The whole conversation, with a picture in place of the drive and a thread in place of the administrator."""
    monkeypatch.setattr(table, "open", lambda *a, **k: io.BytesIO(picture), raising=False)

    def start(args):
        d, port, good = args.split()
        threading.Thread(target=lambda: table.helper(drive or d, port, token or good), daemon=True).start()
        return True

    class Root:
        drive = "C:"

    stages, maps[:] = [], []
    t = table.read(
        Root,
        str(tmp_path),
        lambda folder: [],
        lambda **k: stages.append(k["stage"]) or maps.extend([k["found"]] if "found" in k else []),
        start=start,
    )
    return t, stages


def test_the_helper_hands_everything_over(monkeypatch, tmp_path, picture):
    t, stages = ask(monkeypatch, tmp_path, picture)
    assert sum(len(r) for r in t.kids.values()) > 10000 and stages[-1].startswith("Reading")
    assert maps[-1] and t.files > 10 and sum(b["n"] for b in maps[-1]) == t.files  # the map was there while it was read


def test_without_a_yes_or_a_drive_there_is_no_table(monkeypatch, tmp_path, picture):
    class Root:
        drive = "C:"

    assert table.read(Root, str(tmp_path), None, start=lambda args: False) is None
    assert ask(monkeypatch, tmp_path, b"\0" * 9000)[0] is None  # not an NTFS drive: the helper says so
    assert ask(monkeypatch, tmp_path, picture, drive="C:\\x")[0] is None


def test_a_stranger_at_the_door_is_not_let_in(monkeypatch, tmp_path, picture):
    calls = iter([False] * 8 + [True] * 9)
    monkeypatch.setattr(table, "open", lambda *a, **k: io.BytesIO(picture), raising=False)

    def start(args):
        threading.Thread(target=lambda: table.helper("C:", args.split()[1], "x" * 32), daemon=True).start()
        return True

    class Root:
        drive = "C:"

    assert table.read(Root, str(tmp_path), None, cancelled=lambda: next(calls, True), start=start) is None


def as_table(root: Path, rights: int = 7, closed: str | None = None) -> table.Table:
    """What the drive's own list would say about a folder made here."""
    kids, number = {}, lambda st: st.st_ino % (2**61 - 1)  # a ReFS drive has longer numbers than NTFS
    for folder, dirs, files in os.walk(root):
        rows = b""
        for name in dirs + files:
            st = os.lstat(os.path.join(folder, name))
            raw = name.encode("utf-16-le")
            flags = getattr(st, "st_file_attributes", 0) & ~0x400 | 0x10 * (name in dirs)
            rows += (
                table.ROW.pack(
                    number(st),
                    st.st_size,
                    st.st_mtime_ns // 100 + 116444736000000000,
                    5,
                    flags,
                    0,
                    9 if name == closed else rights,
                    len(raw),
                )
                + raw
            )
        kids[number(os.stat(folder))] = rows
    t = table.Table(scan.P.native(root), number(os.stat(root)), kids, _entries)
    t.root = scan.P.native(root)
    return t


def test_a_scan_is_the_same_either_way(drive, monkeypatch):
    drive.put("Downloads/a.jpg", "1")
    drive.put("Downloads/desktop.ini", "x")
    drive.put("Code/app/package.json", "{}")
    drive.put("Code/app/node_modules/x/y.js", "abc")
    drive.put("Code/app/src/deep/z.js", "abcd")
    drive.put("OneDrive/b.txt", "b")
    drive.put("Pages/p.html", "h")
    drive.put("Pages/p_files/q.css", "q")
    drive.put(".secret/c.txt", "c")
    drive.put("_SetAside/d.txt", "d")
    drive.put("_ToDelete/e.txt", "e")

    def all_of():
        return [
            [tuple(r) for r in drive.store.rows(q)]
            for q in (
                "SELECT path,name,ext,kind,size,mtime,state FROM files ORDER BY path",
                "SELECT path,why,size,count,newest FROM units ORDER BY path",
                "SELECT path,why,size,count,newest FROM spare ORDER BY path",
                "SELECT * FROM totals",
            )
        ] + [drive.store.get("held")]

    assert not scan.scan(drive.store)["quick"]
    slow = all_of()
    monkeypatch.setattr(table, "can", lambda root: True)
    monkeypatch.setattr(table, "read", lambda root, *a, **k: as_table(root))
    assert scan.scan(drive.store, quick=True)["quick"]
    assert all_of() == slow
    assert drive.store.rows("SELECT DISTINCT begins FROM files")[0][0] == 5
    monkeypatch.setattr(table, "read", lambda *a, **k: None)  # the person said no
    assert not scan.scan(drive.store, quick=True)["quick"]
    assert all_of() == slow


def test_a_folder_the_person_may_not_open_stays_closed(drive):
    drive.put("Mine/a.txt", "a")
    drive.put("Theirs/b.txt", "b")
    t = as_table(drive.root, closed="Theirs")
    t.may[9] = False  # what Windows says when the tool itself tries
    base = scan.P.native(drive.root)
    assert {e.name for e in t.list(base)} == {"Mine", "Theirs"}
    assert [e.name for e in t.list(os.path.join(base, "Mine"))] == ["a.txt"]
    with pytest.raises(PermissionError):
        t.list(os.path.join(base, "Theirs"))


def swap(t, folder, name, size, flags, tag):
    raw = name.encode("utf-16-le")
    t.list(t.root)
    t.kids[t.at[os.path.join(t.root, folder)][0]] = table.ROW.pack(1, size, 0, 0, flags, tag, 7, len(raw)) + raw
    return t.list(os.path.join(t.root, folder))[0].stat()


def test_what_the_list_cannot_tell_is_looked_up_on_the_drive(drive):
    drive.put("Packed/a.txt", "a")
    t = as_table(drive.root)
    assert swap(t, "Packed", "a.txt", 999, 0x20, 0x80000017).st_size == 1  # packed by Windows
    here, gone = (
        swap(t, "Packed", "a.txt", 999, flags, 0x9000601A) for flags in (0xC20, 0x401620)
    )  # from a real OneDrive
    assert here.st_size == gone.st_size == 999
    assert not scan.P.is_cloud_only(here) and scan.P.is_cloud_only(gone)


def test_a_folder_that_went_away_does_not_stop_the_scan(drive):
    drive.put("Code/app/package.json", "{}")
    t = as_table(drive.root)
    t.list(t.root)
    (drive.root / "Code").rename(drive.root / "Moved")
    size, files, _, _ = t.weigh(os.path.join(t.root, "Code"), "Code", {}, lambda *n: None)
    assert (size, files) == (2, 1) and not t.may
