"""What happens to real files on a real disk."""

import json
import os
import subprocess
import sys

import pytest
from conftest import Drive

from gmst import clear, dupes, mover, plan, scan
from gmst import paths as P
from gmst import store as store_file
from gmst.store import Store

windows = pytest.mark.skipif(not P.WINDOWS, reason="Windows only")


def messy(drive):
    drive.put("Downloads/invoice 2023-04-01.pdf", "a")
    drive.put("Downloads/holiday.jpg", b"picture" * 50_000)
    drive.put("Desktop/holiday (1).jpg", b"picture" * 50_000)
    drive.put("Media/Photos/2019/Rome 2019/holiday.jpg", b"picture" * 50_000)
    drive.put("Desktop/zzz.txt", "nothing to go on")
    drive.put("song.mp3", "la")
    drive.put("code/app/.git/HEAD", "ref")
    drive.put("code/app/main.py", "print()")


def test_apply_then_undo_gives_back_the_same_drive(drive):
    messy(drive)
    before = drive.files()
    plan = drive.look()
    assert drive.files() == before  # looking and planning change nothing
    result = mover.apply(drive.store)
    after = drive.files()
    assert result["moved"] == len(plan) and not result["skipped"]
    for src, dst in plan.items():
        assert src not in after and after[dst] == before[src]
    assert sorted(v for k, v in after.items() if "manifest" not in k) == sorted(before.values())
    undone = mover.undo(drive.store, result["run"])
    assert undone["moved"] == len(plan) and not undone["skipped"]
    assert {k: v for k, v in drive.files().items() if "manifest" not in k} == before
    assert mover.undo(drive.store, result["run"])["moved"] == 0  # safe to repeat


def test_one_copy_always_stays_and_the_best_home_wins(drive):
    messy(drive)
    plan = drive.look()
    (group,) = dupes.groups(drive.store)
    assert group["keep"] == "Media/Photos/2019/Rome 2019/holiday.jpg"
    assert plan["Desktop/holiday (1).jpg"] == "_Duplicates/Desktop/holiday (1).jpg"
    assert "Media/Photos/2019/Rome 2019/holiday.jpg" not in plan


def test_a_name_that_appears_later_is_never_overwritten(drive):
    drive.put("Downloads/song.mp3", "mine")
    dst = drive.look()["Downloads/song.mp3"]
    drive.put(dst, "someone else's")
    result = mover.apply(drive.store)
    assert result["moved"] == 0 and "already there" in result["skipped"][0]["why"]
    assert drive.files() == {"Downloads/song.mp3": b"mine", dst: b"someone else's"}


def test_undo_does_not_overwrite_a_new_file_in_the_old_place(drive):
    drive.put("Downloads/song.mp3", "mine")
    dst = drive.look()["Downloads/song.mp3"]
    run = mover.apply(drive.store)["run"]
    drive.put("Downloads/song.mp3", "new")
    assert mover.undo(drive.store, run)["skipped"]
    assert drive.files() == {"Downloads/song.mp3": b"new", dst: b"mine"}


def test_undo_returns_a_file_that_was_edited_since(drive):
    drive.put("Downloads/song.mp3", "mine")
    dst = drive.look()["Downloads/song.mp3"]
    run = mover.apply(drive.store)["run"]
    drive.put(dst, "edited", when=1_700_000_000)
    assert mover.undo(drive.store, run)["moved"] == 1
    assert drive.files() == {"Downloads/song.mp3": b"edited"}


def test_a_file_changed_since_the_scan_stays(drive):
    drive.put("Downloads/song.mp3", "mine")
    drive.look()
    drive.put("Downloads/song.mp3", "newer", when=1_700_000_000)
    assert mover.apply(drive.store)["moved"] == 0


@pytest.mark.parametrize("change", ["edited", "gone"])
def test_a_duplicate_stays_when_its_keeper_changed(drive, change):
    drive.put("Media/Photos/Rome/a.png", b"x" * 500)
    drive.put("Downloads/a.png", b"x" * 500)
    assert drive.look()["Downloads/a.png"].startswith(P.DUPES)
    keeper = drive.root / "Media/Photos/Rome/a.png"
    keeper.write_bytes(b"y" * 500) if change == "edited" else keeper.unlink()
    mover.apply(drive.store)
    assert "Downloads/a.png" in drive.files()


def test_a_twin_that_changed_behind_its_date_is_not_moved(drive):
    """Same size, same date, old hash: only the bytes tell. Some tag editors do this."""
    drive.put("Media/Photos/Rome/a.png", b"x" * 500)
    drive.put("Downloads/a.png", b"x" * 500)
    drive.look()
    drive.put("Downloads/a.png", b"y" * 500)
    drive.look()
    assert drive.moves()["Downloads/a.png"].startswith(P.DUPES)
    r = mover.apply(drive.store)
    assert "Downloads/a.png" in drive.files() and "identical" in r["skipped"][0]["why"]


def test_the_kept_copy_never_ends_in_a_holding_folder(drive):
    drive.put("Downloads/scan0001.pdf", b"q" * 500)
    drive.put("Desktop/scan0001.pdf", b"q" * 500)
    drive.look()
    mover.apply(drive.store)
    drive.look()  # nor on a second run
    mover.apply(drive.store)
    assert sum(not k.startswith("_") for k in drive.files()) == 1


def test_the_manifest_says_where_the_kept_copy_is_now(drive):
    drive.put("Downloads/a.png", b"q" * 500)
    drive.put("Desktop/a.png", b"q" * 500)
    drive.look()
    mover.apply(drive.store)
    files = drive.files()
    listed = next(v for k, v in files.items() if "manifest" in k).decode("utf-8-sig").splitlines()[1].split(",")
    assert files[listed[0]] == files[listed[2]] and not listed[2].startswith("_")


def test_copies_in_older_holding_folders_are_not_touched_or_kept(drive):
    drive.put("Stuff/_duplicates/Reports/a.png", b"q" * 500)
    drive.put("Downloads/a.png", b"q" * 500)
    assert drive.look() == {"Downloads/a.png": "Media/Photos/2020/a.png"}


def test_the_last_twin_of_a_gathered_copy_never_goes_to_review(drive):
    drive.put("Stuff/_Duplicates/Desktop/scan.pdf", b"q" * 500)
    drive.put("Stuff/Downloads/scan.pdf", b"q" * 500)
    drive.put("Stuff/Downloads/other.pdf", b"z" * 500)
    assert list(drive.look()) == ["Stuff/Downloads/other.pdf"]


def test_copies_in_named_folders_stay_unless_a_person_picks(drive):
    for c in ("Acme", "Beta"):
        drive.put(f"Clients/{c}/logo.png", b"q" * 500)
    drive.put("Downloads/logo.png", b"q" * 500)
    assert list(drive.look()) == ["Downloads/logo.png"]
    with drive.store.db:
        drive.store.db.execute("INSERT INTO keepers VALUES('Clients/Beta/logo.png')")
    assert set(drive.look()) == {"Downloads/logo.png", "Clients/Acme/logo.png"}


def test_undo_works_after_the_drive_got_another_name(drive, tmp_path):
    from gmst.store import Store

    drive.put("Downloads/a.mp3", "x")
    before = drive.files()
    drive.look()
    run = mover.apply(drive.store)
    moved = drive.root.rename(tmp_path / "F")
    store = Store(moved)
    assert [r["run"] for r in mover.runs(store)] == [run["run"]]
    assert mover.undo(store, run["run"])["moved"] == 1
    assert {
        p.relative_to(moved).as_posix(): p.read_bytes()
        for p in moved.rglob("*")
        if p.is_file() and "_Moved" not in p.parts
    } == before
    store.close()


def test_empty_folders_are_named_not_removed(drive):
    drive.put("Downloads/a.mp3", "x")
    drive.look()
    assert mover.apply(drive.store)["empty"] == ["Downloads"]
    assert (drive.root / "Downloads").is_dir()


def test_same_size_and_same_ends_is_not_a_duplicate(drive):
    big = b"a" * 100_000
    drive.put("Downloads/1.bin", big + b"1" + big)
    drive.put("Downloads/2.bin", big + b"2" + big)
    drive.look()
    assert dupes.groups(drive.store) == []


def test_a_hard_link_is_not_a_copy(drive):
    a = drive.put("Downloads/a.png", b"x" * 500)
    os.link(a, drive.root / "Downloads/b.png")
    drive.look()
    assert dupes.groups(drive.store) == []


def test_undo_after_power_loss_mid_run(drive):
    for n in range(3):
        drive.put(f"Downloads/{n}.mp3", str(n))
    before = drive.files()
    drive.look()
    run = mover.apply(drive.store)["run"]
    path = drive.store.dir / "runs" / f"{run}.jsonl"
    lines = path.read_text("utf-8").splitlines()
    last = max(i for i, line in enumerate(lines) if json.loads(line)["op"] == "move")
    path.write_text("\n".join(lines[: last + 1]) + '\n{"op":"do', "utf-8")  # moved, but never marked done
    assert mover.undo(drive.store, run)["moved"] == 3
    assert drive.files() == before


@pytest.mark.parametrize("dst", ["../out.mp3", "a/../../out.mp3", "/out.mp3", "a//b.mp3"])
def test_a_tampered_plan_cannot_leave_the_folder(drive, dst):
    drive.put("Downloads/a.mp3", "x")
    drive.look()
    with drive.store.db:
        drive.store.db.execute("UPDATE moves SET dst=?", (dst,))
    assert mover.apply(drive.store)["moved"] == 0
    assert drive.files() == {"Downloads/a.mp3": b"x"}


@windows
def test_a_junction_is_neither_followed_nor_moved_through(drive, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "private.mp3").write_text("x")
    drive.put("Downloads/a.mp3", "x1")
    subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(drive.root / "link"), str(outside)], check=True, capture_output=True
    )
    plan = drive.look()
    assert list(plan) == ["Downloads/a.mp3"]
    subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(drive.root / "Media"), str(outside)], check=True, capture_output=True
    )
    assert "link" in mover.apply(drive.store)["skipped"][0]["why"]
    assert [p.name for p in outside.iterdir()] == ["private.mp3"]


@windows
def test_a_locked_file_is_skipped_and_the_rest_goes_on(drive):
    drive.put("Downloads/a.mp3", "1")
    drive.put("Downloads/b.mp3", "2")
    drive.look()
    with open(drive.root / "Downloads/a.mp3", "rb"):
        r = mover.apply(drive.store)
    assert r["moved"] == 1 and "another program" in r["skipped"][0]["why"]


def test_long_paths_and_odd_names(drive):
    deep = "Downloads/" + "/".join([f"new folder with a long name {n}" for n in range(9)])
    full = P.native(drive.root / deep)
    os.makedirs(full)
    for name in ("søng 🎵.mp3", "it's 100% (final) [v2].mp3"):
        with open(os.path.join(full, name), "w", encoding="utf-8") as f:
            f.write(name)
    drive.look()
    r = mover.apply(drive.store)
    assert r["moved"] == 2 and not r["skipped"]
    assert mover.undo(drive.store, r["run"])["moved"] == 2


def test_projects_system_and_pinned_files_are_left_alone(drive):
    for p in (
        "app/package.json",
        "app/logo.png",
        "film/cut.prproj",
        "film/clip.mp4",
        "Program Files/x/a.mp3",
        "ProgramData/b.mp3",
        "$RECYCLE.BIN/c.mp3",
        ".hidden/d.mp3",
        "Desktop/Game.lnk",
        "Downloads/half.crdownload",
        "Downloads/page.html",
        "Downloads/page_files/pic.png",
    ):
        drive.put(p, p)
    drive.put("Downloads/stray.dll", "x")
    drive.put("Downloads/ok.mp3", "x")
    assert list(drive.look()) == ["Downloads/ok.mp3"]


def test_data_two_programs_share_is_not_a_duplicate(drive):
    for p in ("Modded/a/core.dat", "Modded/b/core.dat", "Modded/a/set.json", "Modded/b/set.json"):
        drive.put(p, p[-8:])
    assert drive.look() == {}


def test_roots_that_must_be_refused(drive, tmp_path, monkeypatch):
    drive.put("repo/.git/HEAD", "x")
    (drive.root / "repo/sub").mkdir()
    (drive.root / "Program Files/x").mkdir(parents=True)
    assert scan.check_root(str(drive.root)) == drive.root
    for bad, why in (
        ("", "Choose"),
        (tmp_path / "none", "no folder"),
        (drive.root / "repo", "code project"),
        (drive.root / "repo/sub", "code project"),
    ):
        with pytest.raises(scan.RootRefused, match=why):
            scan.check_root(str(bad))
    if P.WINDOWS:
        with pytest.raises(scan.RootRefused, match="system"):
            scan.check_root(str(drive.root / "Program Files/x"))
    monkeypatch.setenv("OneDrive", str(drive.root))
    P.synced_dirs.cache_clear()
    with pytest.raises(scan.RootRefused, match="synced"):
        scan.check_root(str(drive.root))


def test_a_root_that_is_a_project_is_refused(drive):
    drive.put("wedding/cut.prproj", "x")
    drive.put("site/package.json", "x")
    (drive.root / "site/public/img").mkdir(parents=True)
    for bad in ("wedding", "site", "site/public/img"):
        with pytest.raises(scan.RootRefused, match="project"):
            scan.check_root(str(drive.root / bad))


def test_projects_with_a_dull_folder_name_and_programs_stay(drive):
    for p in (
        "backup/package.json",
        "backup/img/logo.png",
        "2023/site.csproj",
        "Tools/rclone/rclone.exe",
        "Minecraft server/server.jar",
        "Dropbox/Camera Uploads/p.jpg",
        "Cloudy/.stfolder/x",
        "Cloudy/b.jpg",
    ):
        drive.put(p, p)
    drive.put("2024/site.sln", "s")
    drive.put("2024/assets/hero.jpg", "h")
    drive.put("Pictures/cat.lrcat", "c")
    drive.put("Pictures/Wedding/a.jpg", "w")
    drive.put("Pictures/b.jpg", "bb")
    drive.put("Downloads/requirements.txt", "x")
    drive.put("Downloads/ok.mp3", "y")
    assert list(drive.look()) == ["Downloads/ok.mp3"]


def test_synced_folder_inside_the_root_is_left_alone(drive, monkeypatch):
    drive.put("OneDrive - Me/a.mp3", "x")
    monkeypatch.setenv("OneDrive", str(drive.root / "OneDrive - Me"))
    P.synced_dirs.cache_clear()
    assert drive.look() == {}


def test_a_second_scan_reuses_hashes_and_sees_changes(drive, monkeypatch):
    drive.put("Downloads/a.png", b"x" * 500)
    drive.put("Downloads/b.png", b"x" * 500)
    drive.look()
    real, read = dupes._digest, []
    monkeypatch.setattr(dupes, "_digest", lambda p, *a: (read.append(p), real(p, *a))[1])
    drive.look()
    assert read == [] and len(dupes.groups(drive.store)) == 1
    drive.put("Downloads/b.png", b"y" * 500, when=1_700_000_000)
    drive.look()
    assert dupes.groups(drive.store) == []


def test_a_rule_for_all_copies_never_lets_go_of_one_chosen_by_hand(drive):
    for f in ("Clients/Acme", "Downloads", "Desktop"):
        drive.put(f"{f}/logo.png", b"logo" * 99)
    drive.put("Downloads/x.png", b"x" * 500)
    drive.put("Desktop/x.png", b"x" * 500)
    drive.look()
    one = lambda name: next(g for g in dupes.groups(drive.store) if g["keep"].endswith(name))  # noqa: E731
    dupes.keep(drive.store, ["Clients/Acme/logo.png", "Downloads/logo.png", "Desktop/logo.png"], ["Desktop/logo.png"])
    dupes.keep_in(drive.store, "Downloads")
    assert one("logo.png")["keep"] == "Downloads/logo.png"
    plan.make(drive.store)
    assert not {"Clients/Acme/logo.png", "Desktop/logo.png", "Downloads/logo.png"} & {
        s for s, d in drive.moves().items() if d.startswith("_Dup")
    }
    # what a rule chose is not a choice by hand: the next rule takes it over
    assert one("x.png")["keep"] == "Downloads/x.png"
    before = dupes.keep_in(drive.store, "Desktop")
    plan.make(drive.store)
    assert one("x.png")["keep"] == "Desktop/x.png" and drive.moves()["Downloads/x.png"].startswith("_Dup")
    dupes.restore(drive.store, before)
    assert one("x.png")["keep"] == "Downloads/x.png"


OLD = 1_400_000_000


def go(drive):
    r = mover.apply(drive.store)
    scan.follow(drive.store, r["went"], [s["path"] for s in r["skipped"]])
    return r["run"]


@pytest.fixture
def sticks(tmp_path, monkeypatch):
    """Two sticks that get the same drive letter, one after the other."""
    now = {"in": "stick-a:5"}
    for where in (P, store_file):
        monkeypatch.setattr(where, "identity", lambda root: now["in"])
    drive = Drive(tmp_path / "E")

    def swap():
        os.rename(drive.root, tmp_path / now["in"][:7])
        drive.root.mkdir()
        now["in"] = "stick-b:5"

    yield drive, swap
    drive.store.close()


def test_a_run_of_another_stick_is_not_undone_on_this_one(sticks, tmp_path):
    drive, swap = sticks
    drive.put("DCIM/IMG_20190504_101010.jpg", "of stick a")
    drive.look()
    run = go(drive)
    old, there = drive.store, os.listdir(tmp_path / "home")
    old.close()
    swap()
    drive.put("Media/Photos/2019/IMG_20190504_101010.jpg", "of stick b")
    before = drive.files()
    drive.store = Store(drive.root)
    assert mover.runs(drive.store) == [] and drive.store.rows("SELECT 1 FROM files") == []
    with pytest.raises(mover.Refused):
        mover.undo(drive.store, run)
    assert drive.files() == before and len(os.listdir(tmp_path / "home")) == len(there) + 1
    assert P.workspace(drive.root, "stick-a:5") == old.dir and P.workspace(drive.root, "stick-b:5") == drive.store.dir


def test_a_stick_swapped_while_the_page_is_open_is_left_alone(sticks):
    drive, swap = sticks
    drive.put("Downloads/invoice.pdf", "1")
    drive.look()
    drive.store.db.execute("PRAGMA wal_checkpoint")
    swap()
    drive.put("Downloads/invoice.pdf", "1")  # the same name, size and date
    for act in (mover.apply, mover.rehearse, scan.scan, lambda s: mover.undo(s, "x")):
        with pytest.raises(ValueError, match="Another drive"):
            act(drive.store)
    assert list(drive.files()) == ["Downloads/invoice.pdf"]


def test_what_is_surely_another_place(monkeypatch):
    monkeypatch.setattr(P, "WINDOWS", False)
    assert P.another("AB-12:5", "CD-34:5") and not P.another("AB-12:5", "AB-12:9")
    assert not P.another("", "AB-12:5") and not P.another("2049:5", "AB-12:5")  # unknown, and how 0.5 wrote it
    monkeypatch.setattr(P, "WINDOWS", True)
    assert P.another("77:5", "78:5") and P.another("77:5", "77:6") and not P.another("77:5", "77:5")


def test_undo_leaves_a_file_that_a_later_run_put_in_the_same_place(drive):
    drive.put("DCIM/IMG_20190504_101010.jpg", "first")
    drive.look()
    first = go(drive)
    place = "Media/Photos/2019/IMG_20190504_101010.jpg"
    os.remove(drive.root / place)  # by the person
    drive.put("Downloads/IMG_20190504_101010.jpg", "second")
    drive.look()
    second = go(drive)
    assert drive.files() == {place: b"second"}
    assert {r["run"]: r["undoable"] for r in mover.runs(drive.store)} == {first: 0, second: 1}
    assert mover.to_undo(drive.store, first) == []
    r = mover.undo(drive.store, first)
    assert r["moved"] == 0 and [s["why"] for s in r["skipped"]] == ["it is no longer where it was put"]
    assert mover.undo(drive.store, second)["moved"] == 1 and list(drive.files()) == [
        "Downloads/IMG_20190504_101010.jpg"
    ]


def test_runs_that_follow_each_other_can_all_be_undone():
    def run(*moves):
        return [
            {"op": "move", "n": n, "src": a, "dst": b, **({"whole": 2} if whole else {})}
            for n, (a, b, whole) in enumerate(moves)
        ]

    first, on = run(("a/x", "b/x", 0), ("a/y", "b/y", 0)), run(("b", "c", 1))
    assert mover._in_place([first]) == {(0, 0), (0, 1)}
    assert mover._in_place([first, on]) == {(1, 0)}  # they went on in a folder
    assert mover._in_place([first, on, run(("c", "b", 1))]) == {(0, 0), (0, 1), (2, 0)}  # and came back
    assert mover._in_place([run(("a", "b", 1), ("b2", "a", 1)), run(("b", "t", 1)), run(("a", "b", 1))]) == {
        (1, 0),
        (2, 0),
    }
    skipped = [*on, {"op": "skip", "n": 0}]
    assert mover._in_place([first, skipped]) >= {(0, 0), (0, 1)}


def test_the_name_of_a_folder_that_goes_whole_is_not_used_again(drive):
    drive.put("Software/old.iso", b"z" * (60 << 20), OLD)
    drive.put("Downloads/setup_new.exe", "new")
    before = drive.files()
    drive.look()
    clear.choose(drive.store, [r[0] for r in drive.store.rows("SELECT path FROM offers WHERE whole")], "discard")
    plan.make(drive.store)
    moves = drive.moves()
    assert moves["Software"] == "_SetAside/Software" and "Downloads/setup_new.exe" in moves
    assert mover.undo(drive.store, go(drive))["skipped"] == [] and drive.files() == before


@pytest.mark.parametrize("junk", [False, True])
def test_a_folder_with_more_files_than_shown_stays(drive, junk):
    folder = drive.put("Software/old.iso", b"z" * (60 << 20), OLD).parent
    drive.look()
    clear.choose(drive.store, [r[0] for r in drive.store.rows("SELECT path FROM offers WHERE whole")], "discard")
    plan.make(drive.store)
    drive.put("Software/Thumbs.db" if junk else "Software/thesis.doc", "came in later", OLD)
    os.utime(folder, (OLD, OLD))  # a stick does not always change the date of the folder
    assert mover.apply(drive.store)["moved"] == int(junk)


def test_an_answer_does_not_pass_to_the_next_file_in_that_place(drive):
    drive.put("Downloads/logo.png", "one" * 99)
    drive.put("Desktop/logo.png", "one" * 99)
    drive.put("Downloads/scan.pdf", "a" * 50)
    drive.look()
    dupes.keep(drive.store, ["Downloads/logo.png", "Desktop/logo.png"], ["Downloads/logo.png"])
    with drive.store.db as db:
        db.execute("INSERT INTO overrides VALUES('Downloads/scan.pdf','health')")
    plan.make(drive.store)
    go(drive)
    said = [tuple(r) for r in drive.store.rows("SELECT path,folder FROM lessons")]
    assert drive.store.rows("SELECT * FROM keepers") == [] == drive.store.rows("SELECT * FROM overrides")
    assert [tuple(r) for r in drive.store.rows("SELECT * FROM spent")] == [("Downloads/scan.pdf", "health")]
    drive.put("Downloads/scan.pdf", "b" * 70)
    drive.put("Downloads/logo.png", "two" * 150)
    for client in ("Acme", "Beta"):
        drive.put(f"Clients/{client}/logo.png", "two" * 150)
    moves = drive.look()
    assert moves["Downloads/logo.png"].startswith(P.DUPES) and not any(m.startswith("Clients/") for m in moves)
    assert not drive.store.rows("SELECT 1 FROM moves WHERE src='Downloads/scan.pdf' AND conf=1")
    assert said == [tuple(r) for r in drive.store.rows("SELECT path,folder FROM lessons")] != []  # what it taught stays


def test_a_file_that_changed_is_asked_about_again(drive):
    drive.put("Downloads/a.png", "one" * 99)
    drive.put("Desktop/a.png", "one" * 99)
    drive.look()
    dupes.keep(drive.store, ["Downloads/a.png", "Desktop/a.png"], ["Downloads/a.png"])
    drive.put("Downloads/a.png", "other" * 99)
    scan.scan(drive.store)
    assert drive.store.rows("SELECT * FROM keepers") == []


FAMILY = {"Downloads/IMG_1.CR2": "photo", "Downloads/IMG_1.CR2.xmp": "edits", "Downloads/._IMG_1.CR2": "colour"}


@pytest.mark.parametrize("changed", FAMILY)
def test_a_photo_and_its_edits_go_together_or_stay_together(drive, changed):
    for path, what in FAMILY.items():
        drive.put(path, what)
    drive.put("Downloads/song.mp3", "la")
    assert FAMILY.keys() <= drive.look().keys()
    drive.put(changed, "changed since", when=1_700_000_000)
    before = drive.files()
    told = mover.rehearse(drive.store)
    done = mover.apply(drive.store)
    assert {s["path"] for s in told["skipped"]} == {s["path"] for s in done["skipped"]} == set(FAMILY)
    assert (told["ready"], done["moved"]) == (1, 1)
    assert all(drive.files()[p] == before[p] for p in FAMILY)


def test_extra_copies_of_a_live_photo_go_together_or_stay_together(drive):
    drive.put("Media/Photos/2020/Rome/b.jpg", b"b" * 400)
    for folder in ("Media/Photos/2020/Rome", "Downloads"):
        drive.put(f"{folder}/IMG_1.jpg", b"1" * 300)
        drive.put(f"{folder}/IMG_1.MOV", b"2" * 200)  # comes before its photo in the alphabet
    p = drive.look()
    assert len(p) == 2 and all(to.startswith(P.DUPES) for to in p.values())
    drive.put("Media/Photos/2020/Rome/IMG_1.jpg", b"3" * 300, when=1_700_000_000)
    assert mover.apply(drive.store)["moved"] == 0


def test_a_live_photo_stays_whole_when_the_kept_film_changed(drive):
    drive.put("Media/Photos/2020/Rome/b.jpg", b"b" * 400)
    for folder in ("Media/Photos/2020/Rome", "Downloads"):
        drive.put(f"{folder}/IMG_1.jpg", b"1" * 300)
        drive.put(f"{folder}/IMG_1.MOV", b"2" * 200)
    drive.look()
    drive.put("Media/Photos/2020/Rome/IMG_1.MOV", b"3" * 200, when=1_700_000_000)
    assert len(mover.rehearse(drive.store)["skipped"]) == len(mover.apply(drive.store)["skipped"]) == 2


LIVE = ("IMG_1.jpg", "IMG_1.MOV", "._IMG_1.MOV", "._IMG_1.jpg", "IMG_1.MOV.xmp")
MORE = (*LIVE, "IMG_2.jpg", "IMG_3.jpg", "IMG_4.jpg", "IMG_5.jpg", "IMG_6.jpg")  # enough for an album


@pytest.mark.parametrize("folder", ["Downloads", "Downloads/Rome 2019"])
def test_all_of_a_live_photo_goes_and_comes_back(drive, folder):
    names = [
        n for n in MORE if folder == "Downloads" or not n.endswith(".xmp")
    ]  # an album with edits in it is left alone
    for name in names:
        drive.put(f"{folder}/{name}", name)
    before = drive.files()
    drive.look()
    order = [m["src"].rpartition("/")[2] for m in mover.planned(drive.store)]
    assert sorted(order) == sorted(names) and all(n.startswith("._") for n in order[-2:])
    done = mover.apply(drive.store)
    assert done["moved"] == len(names)
    assert mover.undo(drive.store, done["run"])["moved"] == len(names) and drive.files() == before


def test_a_film_stays_with_its_extras_when_the_photo_was_told_to_stay(drive):
    for name in LIVE:
        drive.put(f"Downloads/{name}", name)
    drive.look()
    where = drive.store.rows("SELECT folder FROM moves LIMIT 1")[0][0]
    with drive.store.db as db:
        db.executemany(
            "INSERT INTO overrides VALUES(?,?)", [("Downloads/IMG_1.jpg", "stay"), ("Downloads/IMG_1.MOV", where)]
        )
    plan.make(drive.store)
    assert {m["src"][10:]: m["lead"] and m["lead"][10:] for m in mover.planned(drive.store)} == {
        "IMG_1.MOV": None,
        "IMG_1.MOV.xmp": "IMG_1.MOV",
        "._IMG_1.MOV": "IMG_1.MOV",
    }


@windows
@pytest.mark.parametrize("busy", FAMILY)
def test_a_photo_and_its_edits_stay_when_one_is_open(drive, busy):
    for path, what in FAMILY.items():
        drive.put(path, what)
    drive.look()
    with open(drive.root / busy, "rb"):
        assert mover.apply(drive.store)["moved"] == 0
    assert mover.apply(drive.store)["moved"] == 3


@pytest.mark.skipif(sys.platform != "darwin", reason="Mac only")
def test_a_mac_loses_nothing_on_a_stick(tmp_path):
    """exFAT has no room for a Mac's extras, so macOS moves or clears away ._files by itself."""
    disk, at = tmp_path / "stick.dmg", tmp_path / "stick"
    subprocess.run(["hdiutil", "create", "-size", "40m", "-fs", "ExFAT", "-volname", "STICK", str(disk)], check=True)
    subprocess.run(["hdiutil", "attach", "-nobrowse", "-mountpoint", str(at), str(disk)], check=True)
    try:
        drive = Drive(at / "Old")
        for folder in ("Downloads", "Downloads/Rome 2019"):
            for name in MORE if folder == "Downloads" else MORE[:4] + MORE[5:]:
                drive.put(f"{folder}/{name}", folder + name)
        drive.put("Downloads/song.mp3", "la")

        def real():
            return sorted(v for k, v in drive.files().items() if "manifest" not in k and not k.startswith("."))

        before = real()
        drive.look()
        done = mover.apply(drive.store)
        if not done["moved"]:  # as on macOS 26
            assert any("never to overwrite" in s["why"] for s in done["skipped"])
        assert real() == before
        mover.undo(drive.store, done["run"])
        assert real() == before
        (at / "x").write_text("x")
        (at / "new").mkdir()
        (at / "new/._x").write_text("someone else's")
        with pytest.raises((OSError, mover.Refused)):
            mover._rename(str(at / "x"), str(at / "new/x"))
        assert (at / "new/._x").read_text() == "someone else's"
        drive.store.close()
    finally:
        subprocess.run(["hdiutil", "detach", "-force", str(at)], check=False)
