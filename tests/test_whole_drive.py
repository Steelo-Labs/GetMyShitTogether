"""A drive as people really have them: the system, hidden folders and one giant project on it."""

import os

import pytest

from gmst import clear, dupes, plan, preview, scan, table
from gmst import paths as P


@pytest.fixture
def full(drive):
    for path, size in {
        "Windows/System32/a.dat": 5000,
        "Users/me/Local Settings/Some/Cache/x.bin": 3000,
        ".tools/deep/er/still/y.bin": 700,
        "Work/.git/HEAD": 20,
        "Work/app/src/main/one.py": 400,
        "Work/app/node_modules/m/i.js": 900,
        "Work/notes.txt": 50,
        "Letters/2020/logo.txt": 64,
        "Letters/2021/logo.txt": 64,
        "Work/package.json": 2,
    }.items():
        drive.put(path, bytes(size))
    scan.scan(drive.store)
    return drive


def total(tiles):
    return sum(t["bytes"] for t in tiles)


def of(tiles, kind):
    return {"/".join(x for x in t["now"] if x): t["bytes"] for t in tiles if t["kind"] == kind}


def test_the_map_is_as_big_as_the_drive(full):
    on_disk = sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(full.root) for f in fs)
    s = full.store.get("scan")
    assert total(plan.treemap(full.store)["tiles"]) == s["bytes"] == on_disk
    assert s["closedBytes"] == 8700 and s["closed"] == 3


def test_what_belongs_to_the_system_is_shown_and_never_offered(full):
    assert of(plan.treemap(full.store)["tiles"], "system") == {
        "Windows/System32": 5000,
        "Users/me/Local Settings": 3000,
        ".tools/deep/er": 700,
    }
    plan.make(full.store)
    for table_, column in (
        ("moves", "src"),
        ("offers", "path"),
        ("files", "path"),
        ("units", "path"),
        ("spare", "path"),
    ):
        assert not [
            r[0]
            for r in full.store.rows(f"SELECT {column} FROM {table_}")
            if r[0].startswith(("Windows", "Users/me/Local Settings", ".tools"))
        ]
    assert not any("Local Settings" in str(g) for g in clear.offers(full.store)["groups"])


def test_the_map_looks_into_a_project_and_the_plan_does_not(full):
    assert of(plan.treemap(full.store)["tiles"], "project") == {
        "Work": 52,
        "Work/.git": 20,
        "Work/app/src": 400,
        "Work/app/node_modules": 900,
    }
    inside = plan.treemap(full.store, at="Work")["tiles"]
    assert total(inside) == 1372 and total(plan.treemap(full.store, at="Work/app")["tiles"]) == 1300
    p = plan.peek(full.store, "Work/app", kind="project")
    assert p["bytes"] == 1300 and [f["path"] for f in p["files"]] == ["Work/app/node_modules", "Work/app/src"]
    plan.make(full.store)
    assert not full.store.rows("SELECT 1 FROM moves WHERE src LIKE 'Work/%' AND job<>'clear'")


def test_many_folders_in_a_project_still_add_up(drive, monkeypatch):
    monkeypatch.setattr(scan, "ROOMS", 5)
    for i in range(12):
        drive.put(f"P/a{i}/b/c/f.txt", bytes(100 + i))
    drive.put("P/.git/HEAD", b"x")
    scan.scan(drive.store)
    assert total(plan.treemap(drive.store)["tiles"]) == sum(100 + i for i in range(12)) + 1
    assert len(drive.store.rows("SELECT * FROM inside")) <= 6


def test_the_drives_own_list_gives_the_same_folders(full, monkeypatch):
    """The quick way and the usual way must draw the same map."""
    usual = sorted(tuple(r) for r in full.store.rows("SELECT path,unit,size,n FROM inside"))
    boxes = sorted(tuple(r) for r in full.store.rows("SELECT path,size,count FROM closed"))
    kids, numbers = {}, {str(full.root): 5}
    for here, dirs, files in os.walk(full.root):
        rows = b""
        for name in dirs + files:
            path = os.path.join(here, name)
            numbers[path] = len(numbers) + 100
            st, raw = os.lstat(path), name.encode("utf-16-le")
            rows += (
                table.ROW.pack(
                    numbers[path],
                    0 if name in dirs else st.st_size,
                    st.st_mtime_ns // 100 + table._EPOCH,
                    0,
                    0x10 if name in dirs else 0,
                    0,
                    1,
                    len(raw),
                )
                + raw
            )
        kids[numbers[here]] = rows
    t = table.Table(str(full.root), 5, kids, scan._entries, 10)
    t.may[1] = t.may[0] = True
    monkeypatch.setattr(scan.table, "can", lambda r: True)
    monkeypatch.setattr(scan.table, "read", lambda *a, **k: t)
    monkeypatch.setattr(scan.P, "native", lambda p: str(p))
    scan.scan(full.store, quick=True)
    assert sorted(tuple(r) for r in full.store.rows("SELECT path,unit,size,n FROM inside")) == usual
    assert sorted(tuple(r) for r in full.store.rows("SELECT path,size,count FROM closed")) == boxes


def test_a_preview_never_opens_a_file_that_is_only_in_the_cloud(drive, monkeypatch):
    drive.put("Trips/a.jpg", b"not really a picture")
    scan.scan(drive.store)
    with drive.store.db:
        drive.store.db.execute("UPDATE files SET state='cloud'")
    monkeypatch.setattr(preview.alike, "open_picture", lambda *a: pytest.fail("opened"))
    with pytest.raises(ValueError):
        preview.picture(drive.store, "Trips/a.jpg")


def test_copies_in_folders_with_a_name_are_listed_biggest_first(drive):
    for n, size in (("small", 300_000), ("large", 2_000_000)):
        for where in ("Clients/One", "Clients/Two"):
            drive.put(f"{where}/{n}.txt", n[0].encode() * size)
    scan.scan(drive.store)
    dupes.find(drive.store)
    got = dupes.groups(drive.store)
    assert [g["extra"] for g in got] == [[]] * len(got) and got[0]["size"] == 2_000_000


def test_a_giant_is_counted_with_the_time_that_the_small_ones_leave(drive, monkeypatch):
    """The first round has a time limit of its own. It once cut a giant short while most of the time was left."""
    for i in range(60):
        drive.put(f".s{i}/x.bin", b"1")
    for i in range(40):
        drive.put(f".giant/{i}/x.bin", b"1")
    now = [0.0]
    monkeypatch.setattr(scan.time, "monotonic", lambda: now.__setitem__(0, now[0] + 0.1) or now[0])
    scan.scan(drive.store)
    assert drive.store.rows("SELECT count,why FROM closed WHERE path='.giant'")[0][:] == (40, "hidden")
    assert drive.store.get("scan")["short"] == 0


def test_a_folder_that_is_closed_to_the_person_only_shows_its_size():
    def row(number, name, size=0, rights=1):
        raw = name.encode("utf-16-le")
        return table.ROW.pack(number, size, table._EPOCH, 0, 0 if size else 0x10, 0, rights, len(raw)) + raw

    t = table.Table(
        "X",
        5,
        {
            5: row(6, "Box"),
            6: row(7, "open") + row(8, "shut", rights=2),
            7: row(9, "a.txt", 10),
            8: row(10, "secret name", rights=2) + row(11, "b.txt", 5),
            10: row(12, "c.txt", 7),
        },
        lambda f: [],
    )
    t.at[os.path.join("X", "Box")], t.may[1], t.may[2] = (6, 1), True, False
    rooms = {}
    size, n, _, again = t.weigh(os.path.join("X", "Box"), "Box", {}, lambda *a: None, rooms)
    assert (size, n, again) == (22, 3, []) and rooms == {"Box/open": [10, 1], "Box/shut": [12, 2]}


def test_a_closed_folder_in_a_part_that_can_be_made_again_keeps_its_names_too():
    def row(number, name, size=0, rights=1):
        raw = name.encode("utf-16-le")
        return table.ROW.pack(number, size, table._EPOCH, 0, 0 if size else 0x10, 0, rights, len(raw)) + raw

    box = os.path.join("X", "Box")
    t = table.Table(
        "X",
        5,
        {
            6: row(7, "node_modules"),
            7: row(8, "shut", rights=2) + row(12, "open"),
            8: row(9, "secret name", rights=2),
            9: row(10, "b.txt", 5),
            12: row(13, "c.txt", 3),
        },
        lambda f: [],
    )
    t.at[box], t.may[1] = (6, 1), True
    asked = []
    t._may = lambda rights, full: asked.append(full) or rights == 1
    rooms = {}
    size, n, _, again = t.weigh(box, "Box", {"node_modules": ()}, lambda *a: None, rooms)
    assert (size, n) == (8, 2) and again[0][:3] == ["Box/node_modules", 8, 2]
    assert rooms == {"Box/node_modules/shut": [5, 1], "Box/node_modules/open": [3, 1]}
    assert os.path.join(box, "node_modules", "shut") in asked  # the real folder is asked, not an empty name


@pytest.mark.skipif(os.name != "nt", reason="only Windows is asked")
def test_windows_opens_a_film_only_after_a_click_and_never_an_odd_file(drive, monkeypatch):
    pytest.importorskip("PIL")
    for name in ("a.mp4", "b.eps", "c.svg"):
        drive.put(f"Trips/{name}", b"x")
    scan.scan(drive.store)
    seen = []
    monkeypatch.setattr(
        preview, "explorer", lambda path, side, asked: seen.append((os.path.basename(path), asked)) or 1 / 0
    )
    for name, asked in (("a.mp4", False), ("a.mp4", True), ("b.eps", True), ("c.svg", True)):
        with pytest.raises(ValueError):
            preview.picture(drive.store, f"Trips/{name}", 320, asked)
    assert seen == [("a.mp4", False), ("a.mp4", True)]


def test_a_developers_own_folder_is_not_the_systems(monkeypatch):
    monkeypatch.setattr(P, "WINDOWS", False)
    monkeypatch.setattr(P, "is_posix_system", lambda p: p.as_posix() in ("/dev", "/etc"))
    alone, old_disk = lambda: {"dev", "music"}, lambda: {"dev", "usr", "etc", "home"}
    assert not P.is_system("dev", alone, "/home/me/dev") and not P.is_system("var", alone, "/home/me/work/var")
    assert P.is_system("dev", alone, "/dev") and P.is_system("Dev", old_disk, "/media/old/Dev")
    assert not P.is_system("home", old_disk, "/media/old/home")


@pytest.mark.skipif(P.WINDOWS, reason="Windows has no such folders of its own")
def test_files_in_dev_are_sorted_and_an_old_system_is_not(drive):
    drive.put("dev/Downloads/invoice 2020.txt", "Invoice, amount due")
    for name in ("dev", "usr", "etc"):
        drive.put(f"Old disk/{name}/thing.txt", "x")
    moves = drive.look()
    assert "dev/Downloads/invoice 2020.txt" in moves and not any(m.startswith("Old disk") for m in moves)
    assert P.clean_folder("dev/Notes") == "dev/Notes"
