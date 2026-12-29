"""What must stay: folders left alone, projects, and files that a program finds by path."""

import os
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest

from gmst import dupes, hold, mover, plan, scan
from gmst import paths as P
from gmst.cli import main
from gmst.store import Store


def look(root):
    s = Store(root)
    scan.scan(s)
    dupes.find(s)
    plan.make(s)
    out = {r["src"]: r["dst"] for r in s.rows("SELECT src,dst FROM moves")}, plan.alone(s)
    s.close()
    return out


def test_left_alone_holds_from_any_root_and_any_drive_letter(drive, tmp_path):
    drive.put("Vault/Dad/Downloads/invoice.pdf", "1")
    plan.leave_alone(drive.store, "Vault/Dad")
    assert look(drive.root / "Vault") == ({}, ["Dad"])
    assert look(drive.root / "Vault/Dad") == ({}, ["."])
    assert look(drive.root / "Vault/Dad/Downloads") == ({}, ["."])
    drive.store.close()
    moved = tmp_path / "other letter"
    os.rename(drive.root, moved)
    assert look(moved) == ({}, ["Vault/Dad"])
    s = Store(moved)
    plan.leave_alone(s, "Vault/Dad", False)
    s.close()
    assert look(moved)[0]


def test_a_plan_is_out_of_date_when_a_folder_was_left_alone_from_elsewhere(drive):
    drive.put("Dad/Downloads/invoice.pdf", "1")
    drive.look()
    assert not plan.is_stale(drive.store)
    above = Store(drive.root.parent)
    plan.leave_alone(above, "drive/Dad")
    above.close()
    assert plan.is_stale(drive.store)


def test_a_broken_list_stops_the_plan(drive):
    drive.put("Downloads/invoice.pdf", "1")
    (P.home() / "alone.sqlite").write_text("not a database" * 100, "utf-8")
    with pytest.raises(ValueError, match="cannot be read"):
        drive.look()


def test_nothing_goes_into_a_second_folder_left_alone(drive):
    drive.put("invoice 1.pdf", "1")
    drive.put("Documents/a.docx", "2")
    drive.put("Documents (sorted)/b.docx", "3")
    for f in ("Documents", "Documents (sorted)"):
        plan.leave_alone(drive.store, f)
    assert drive.look() == {"invoice 1.pdf": "Documents (sorted) (sorted)/Finance/Invoices/2020/invoice 1.pdf"}


@pytest.mark.parametrize(
    "files",
    [
        [
            "Clients/Acme/New folder/edit.prproj",
            "Clients/Acme/New folder/clip.mp4",
            "Clients/Acme/New folder/footage/b.mp4",
        ],
        ["Downloads/New folder (2)/package.json", "Downloads/New folder (2)/logo.png"],
        ["Downloads/MyFilm/New folder/edit.prproj", "Downloads/MyFilm/footage/a.mp4"],
        ["Downloads/Site/tmp/repo/.git/HEAD", "Downloads/Site/shots/b.png"],
        ["PortableTool/tool.exe", "PortableTool/data.bin", "PortableTool/temp/skin.png"],
        ["Downloads/Backup Ann/p.jpg", "Downloads/Backup Ann/Users/ann/z.jpg"],
    ],
)
def test_projects_and_apps_are_not_split(drive, files):
    for n, f in enumerate(files):
        drive.put(f, str(n))
    assert drive.look() == {}


def test_a_new_folder_in_an_album_goes_with_it(drive):
    drive.put("Downloads/Rome 2019/a.jpg", "1")
    drive.put("Downloads/Rome 2019/New folder/b.jpg", "2")
    assert set(drive.look().values()) == {
        "Media/Photos/2019/Rome 2019/a.jpg",
        "Media/Photos/2019/Rome 2019/New folder/b.jpg",
    }


def test_a_copy_of_a_computer_loses_no_duplicates(drive):
    drive.put("Rome/pic.jpg", b"J" * 500)
    drive.put("Old Mac/Users/ann/Downloads/pic.jpg", b"J" * 500)
    assert not any(p.startswith("Old Mac") for p in drive.look())


def test_songs_that_a_playlist_names_stay(drive):
    drive.put("Music/Playlists/party.m3u", "#EXTM3U\n../a.mp3\n../Abba/b.mp3\n")
    drive.put("Music/a.mp3", b"a" * 50)
    drive.put("Music/Abba/b.mp3", b"b" * 50)
    drive.put("Live/disc/a.mp3", b"a" * 50)
    drive.put("Live/notes.docx", "n")
    assert drive.look() == {}


@pytest.mark.parametrize(
    "playlist,line",
    [
        ("Playlists/party.m3u", "../Music/Abba/b.mp3"),
        ("Desktop/party.m3u8", "{root}/Music/Abba/b.mp3"),
        ("party.pls", "File1=Music\\Abba\\b.mp3"),
        ("Playlists/old.m3u", "Q:/gone/Abba/b.mp3"),
    ],
)
def test_a_playlist_anywhere_holds_its_songs(drive, playlist, line):
    drive.put("Music/Abba/b.mp3", "b")
    drive.put("Music/Blur/c.mp3", "c")
    drive.put(playlist, line.format(root=drive.root))
    p = drive.look()
    assert "Music/Abba/b.mp3" not in p and ("Music/Blur/c.mp3" in p) == ("gone" not in line)


@pytest.mark.parametrize("line", ["{root}/Music/Abba/b.mp3", "../Queen/q.mp3"])
def test_an_album_stays_when_its_playlist_would_break(drive, line):
    drive.put("Music/Abba/b.mp3", "b")
    drive.put("Music/Abba/mix.m3u", line.format(root=drive.root))
    drive.put("Music/Queen/q.mp3", "q")
    assert not any(p.startswith("Music/Abba") for p in drive.look())


@pytest.mark.skipif(not P.WINDOWS, reason="drive letters")
def test_a_playlist_half_from_an_old_drive_letter_holds_all_music(drive):
    drive.put("Music/Abba/b.mp3", "b")
    drive.put("Music/Blur/c.mp3", "c")
    drive.put("Playlists/mix.m3u", "../Music/Abba/b.mp3\nQ:/Music/Blur/c.mp3\n")
    assert drive.look() == {}


def test_a_year_inside_a_folder_name_is_left_out_cleanly(drive):
    from gmst import recipe

    drive.store.set(
        "recipe", recipe.validate({"folder": [{"id": "p", "path": "Media/Photos {year}", "kinds": ["photo"]}]})
    )
    for n, when in enumerate((1_400_000_000, 1_500_000_000, 1_600_000_000)):
        drive.put(f"Downloads/WhatsApp/{n}.jpg", str(n), when=when)
    assert set(drive.look().values()) == {f"Media/Photos/WhatsApp/{n}.jpg" for n in range(3)}


def test_an_album_with_its_own_playlist_still_moves(drive):
    drive.put("Music/Abba/b.mp3", "b")
    drive.put("Music/Abba/abba.m3u", "b.mp3\n")
    assert drive.look()["Music/Abba/b.mp3"] == "Media/Audio/Abba/b.mp3"


@pytest.mark.parametrize(
    "library", ["Music/Music/Music Library.musiclibrary/Library.musicdb", "Music/iTunes/iTunes Library.itl"]
)
def test_a_music_library_stays(drive, library):
    drive.put(library, "x")
    drive.put(library.rsplit("/", library.count("/") - 1)[0] + "/Media/Abba/b.mp3", "b")
    assert drive.look() == {}


def test_photos_in_a_lightroom_catalogue_stay(drive):
    drive.put("Lightroom/x.txt", "x")
    db = sqlite3.connect(drive.root / "Lightroom/My.lrcat")
    db.execute("CREATE TABLE AgLibraryRootFolder(absolutePath TEXT)")
    db.execute("INSERT INTO AgLibraryRootFolder VALUES(?)", ((drive.root / "Pictures/Shoots").as_posix() + "/",))
    db.commit()
    db.close()
    drive.put("Pictures/Shoots/2019/a.cr2", "1")
    drive.put("Pictures/Other/b.jpg", "2")
    assert set(drive.look()) == {"Pictures/Other/b.jpg"}


@pytest.mark.parametrize("where", ["Desktop", "", "Pictures/Work"])
def test_a_catalogue_anywhere_holds_its_photos(drive, where):
    drive.put(f"{where}/film.aep".lstrip("/") if where == "Pictures/Work" else "x.txt", "x")
    (drive.root / where).mkdir(exist_ok=True)
    db = sqlite3.connect(drive.root / where / "My.lrcat")
    db.execute("CREATE TABLE AgLibraryRootFolder(absolutePath TEXT)")
    db.execute("INSERT INTO AgLibraryRootFolder VALUES(?)", ((drive.root / "Pictures/2019").as_posix() + "/",))
    db.commit()
    db.close()
    drive.put("Pictures/2019/a.cr2", "1")
    drive.put("Pictures/b.jpg", "2")
    p = drive.look()
    assert "Pictures/2019/a.cr2" not in p and "Pictures/b.jpg" in p


@pytest.mark.skipif(not P.WINDOWS, reason="elsewhere the path is the last clue to a disk")
def test_a_second_drive_with_the_same_letter_gets_its_own_mark(drive):
    from gmst import hold

    drive.put("Dad/a.jpg", "1")
    plan.leave_alone(drive.store, "Dad")
    e = hold._list()[0]
    hold._change([e], [other := e | {"root": "1:1", "disk": 1}])
    assert plan.alone(drive.store) == []
    plan.leave_alone(drive.store, "Dad")
    assert plan.alone(drive.store) == ["Dad"] and other in hold._list() and len(hold._list()) == 2


def test_an_old_plan_is_not_carried_out_after_a_stopped_scan(drive):
    drive.put("Dad/Downloads/invoice.pdf", "1")
    drive.look()
    drive.store.set("plan", None)  # what a scan does first; stopped, it leaves the old moves
    assert main(["leave", str(drive.root), "Dad"]) == 0
    assert main(["apply", str(drive.root), "--plan", "x"]) == 2
    assert "Dad/Downloads/invoice.pdf" in drive.files()


def test_a_collection_of_many_years_has_no_year(drive):
    for n, when in enumerate((1_400_000_000, 1_500_000_000, 1_600_000_000)):
        drive.put(f"Downloads/WhatsApp/{n}.jpg", str(n), when=when)
    assert set(drive.look().values()) == {f"Media/Photos/WhatsApp/{n}.jpg" for n in range(3)}


def test_a_catalogue_that_says_nothing_holds_the_pictures_around_it(drive):
    drive.put("Pictures/Lightroom/My.lrcat", "x")
    drive.put("Pictures/2019/a.cr2", "1")
    drive.put("Desktop/b.jpg", "2")
    assert set(drive.look()) == {"Desktop/b.jpg"}


@pytest.mark.skipif(not P.WINDOWS, reason="only Windows has the limit")
def test_a_path_that_would_be_too_long_stays_and_holds_its_album(drive):
    name = "x" * (240 - len(str(drive.root)) - len("Downloads/Rome 2019/d1/")) + ".jpg"
    for d in ("d1", "d2"):
        folder = P.native(drive.root / "Downloads/Rome 2019" / d)
        os.makedirs(folder)
        with open(os.path.join(folder, name), "wb") as f:
            f.write(d.encode())
    drive.put("Downloads/Rome 2019/d1/a.jpg", "a")
    assert drive.look() == {}


def test_undo_finds_a_move_that_could_not_be_noted(drive, monkeypatch):
    drive.put("invoice.pdf", "1")
    before = drive.files()
    drive.look()
    real = mover.Journal.write

    def full_disk(self, sync=True, **r):
        if r["op"] == "done":
            raise OSError(28, "No space left on device")
        real(self, sync, **r)

    monkeypatch.setattr(mover.Journal, "write", full_disk)
    run = mover.apply(drive.store)
    assert run["moved"] == 1 and mover.runs(drive.store)[0]["undoable"] == 1
    assert mover.undo(drive.store, run["run"])["moved"] == 1 and drive.files() == before


def test_undo_finds_a_rename_that_wrongly_reported_a_failure(drive, monkeypatch):
    drive.put("invoice.pdf", "1")
    before = drive.files()
    drive.look()
    real = mover._rename

    def liar(a, b):
        real(a, b)
        raise OSError(59, "network error")

    monkeypatch.setattr(mover, "_rename", liar)
    run = mover.apply(drive.store)["run"]
    monkeypatch.setattr(mover, "_rename", real)
    assert mover.undo(drive.store, run)["moved"] == 1 and drive.files() == before


def test_a_mac_document_made_of_many_files_is_never_opened(drive):
    for place in ("Downloads", "Stuff"):
        for p in (
            "Essay.pages/Data/photo.jpg",
            "Deck.key/Data/photo.jpg",
            "Song.logicx/Media/take.wav",
            "Foo.app/Contents/a.png",
        ):
            drive.put(f"{place}/{p}", "the same bytes")
    drive.put("Downloads/holiday.jpg", "the same bytes")
    drive.look()
    assert list(drive.moves()) == ["Downloads/holiday.jpg"]
    assert not [d for d in drive.moves().values() if d.startswith(P.DUPES)]


def test_another_drive_inside_this_one_is_not_entered(drive, monkeypatch):
    if P.WINDOWS:
        pytest.skip("drives have letters there")
    drive.put("Downloads/a.jpg", "1")
    drive.put("usb/Downloads/b.jpg", "2")
    real = os.DirEntry.stat

    class Entry:
        def __init__(self, e):
            self.e, self.name, self.path = e, e.name, e.path

        def __getattr__(self, name):
            return getattr(self.e, name)

        def stat(self, follow_symlinks=True):
            st = real(self.e, follow_symlinks=follow_symlinks)
            return os.stat_result((*st[:2], st.st_dev + 1, *st[3:])) if self.name == "usb" else st

    listing = scan._entries
    monkeypatch.setattr(scan, "_entries", lambda folder: [Entry(e) for e in listing(folder)])
    drive.look()
    assert list(drive.moves()) == ["Downloads/a.jpg"]


def test_a_desktop_in_icloud_is_a_synced_folder(tmp_path, monkeypatch):
    if sys.platform != "darwin":
        pytest.skip("only a Mac has it")
    monkeypatch.setenv("HOME", str(tmp_path))
    for n in ("Desktop", "Documents", "Library/Mobile Documents/com~apple~CloudDocs/Desktop"):
        (tmp_path / n).mkdir(parents=True)
    P.synced_dirs.cache_clear()
    assert P.is_synced(str(tmp_path / "Desktop/a")) and not P.is_synced(str(tmp_path / "Documents/a"))


def test_a_new_index_can_be_opened_by_several_at_once(tmp_path):
    for i in range(15):
        root = tmp_path / str(i)
        root.mkdir()
        with ThreadPoolExecutor(6) as pool:
            for s in pool.map(lambda _: Store(root), range(6)):
                s.close()


def test_two_sticks_on_one_place_are_not_one(tmp_path, monkeypatch):
    """A Mac and Linux give a stick the number that the last one had, and the top folder has the same one on both."""
    if P.WINDOWS:
        assert P.identity(tmp_path) == P.identity(tmp_path) != ""
        return
    ids = iter(["AAAA", "BBBB", ""])
    monkeypatch.setattr(P, "_disk_id", lambda *_: next(ids))
    one, two, unknown = (P.identity(tmp_path) for _ in range(3))
    assert one != two and one.startswith("AAAA:")
    assert unknown == ""  # nobody can tell, so it is never taken for another one


def test_a_disk_has_the_number_it_was_formatted_with(tmp_path):
    if P.WINDOWS:
        pytest.skip("its drives have one of their own")
    st = os.stat(tmp_path)
    P._disk_id.cache_clear()
    disk = P._disk_id(os.path.realpath(tmp_path))
    assert disk == "" or len(disk) >= 8 and str(st.st_dev) != disk
    if sys.platform == "darwin":
        assert len(disk) == 36, "a Mac knows this for every disk"


FAR = "stranger.example"


def no_calls(monkeypatch):
    """Fails as soon as anything asks for something on the other computer."""
    for name in ("lexists", "isdir", "isfile", "exists", "realpath"):
        real = getattr(os.path, name)
        monkeypatch.setattr(
            os.path,
            name,
            lambda p, *a, real=real, **k: pytest.fail(f"asked for {p}") if FAR in str(p) else real(p, *a, **k),
        )
    for name in ("stat", "lstat", "listdir", "scandir"):
        real_ = getattr(os, name)
        monkeypatch.setattr(
            os,
            name,
            lambda *a, real=real_, **k: pytest.fail(f"asked for {a}") if a and FAR in str(a[0]) else real(*a, **k),
        )


@pytest.mark.parametrize(
    "line",
    [
        rf"\\{FAR}\share\a.mp3",
        f"//{FAR}/share/a.mp3",
        rf"\\?\UNC\{FAR}\share\a.mp3",
        rf"\\?\GLOBALROOT\Device\Mup\{FAR}\share\a.mp3",
        rf"\\.\UNC\{FAR}\share\a.mp3",
    ],
    ids=range(5),
)
def test_a_playlist_never_takes_us_to_another_computer(drive, monkeypatch, line):
    drive.put("Music/list.m3u", line + "\n")
    drive.put("Music/Album/a.mp3", "1")
    db = sqlite3.connect(drive.put("Lightroom/c.lrcat"))
    db.execute("CREATE TABLE AgLibraryRootFolder(absolutePath)")
    db.execute("INSERT INTO AgLibraryRootFolder VALUES(?)", (f"//{FAR}/photos/",))
    db.commit()
    db.close()
    scan.scan(drive.store)
    no_calls(monkeypatch)
    stays = hold.held(drive.store)
    assert stays("Music/Album/a.mp3", "audio")  # the songs are somewhere else, so nobody can say which ones it means


def test_a_link_on_the_way_to_another_computer_is_seen_and_not_followed(tmp_path, monkeypatch):
    (tmp_path / "real/deeper").mkdir(parents=True)
    try:
        os.symlink(tmp_path / "real", tmp_path / "near", target_is_directory=True)
        os.symlink(f"//{FAR}/share", tmp_path / "real/far", target_is_directory=True)
        os.symlink(tmp_path / "round", tmp_path / "round", target_is_directory=True)
    except OSError:
        pytest.skip("this account may not make links")
    no_calls(monkeypatch)
    assert (
        P.leads_away(str(tmp_path / "near/far/x"))
        and P.leads_away(str(tmp_path / "round/x"))
        and P.leads_away(f"//{FAR}/share")
    )
    assert not P.leads_away(str(tmp_path / "near/deeper")) and not P.leads_away(str(tmp_path / "nothing/here"))
    monkeypatch.setattr(P, "is_link", lambda p: False)
    assert not P.leads_away(f"//{FAR}/share/Music", f"//{FAR}/share")  # the folder that the person opened
