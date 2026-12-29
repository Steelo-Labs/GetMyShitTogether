"""What could go: only a question, until a person says so."""

import os
import time
import zipfile

import pytest
from test_server import page  # noqa: F401

from gmst import clear, mover, plan, scan
from gmst import paths as P

OLD = 1_300_000_000  # 2011
BIG = b"x" * (2 << 20)


def offers(drive) -> dict[str, str]:
    return {i["path"]: g["id"] for g in clear.offers(drive.store)["groups"] for i in g["items"]}


def attic(drive):
    """A project with its modules, an old installer, a stuck download, and things that only look like rubbish."""
    drive.put("code/shop/package.json", "{}", OLD)
    drive.put("code/shop/index.js", "mine", OLD)
    drive.put("code/shop/node_modules/big/a.js", BIG * 3, OLD)
    drive.put("Downloads/setup.exe", BIG, OLD)
    drive.put("Downloads/film.mkv.part", b"half", OLD)
    drive.put("Downloads/granny.jpg", b"picture", OLD)
    drive.put("Downloads/will.pdf", b"letter", OLD)
    return drive


def test_only_rubbish_is_offered_and_nothing_goes_without_a_yes(drive):
    attic(drive).look()
    assert offers(drive) == {
        "code/shop/node_modules": "rebuilt",
        "Downloads/setup.exe": "installer",
        "Downloads/film.mkv.part": "leftover",
    }
    assert not [d for d in drive.moves().values() if d.startswith(P.CLEAR)]
    clear.choose(drive.store, ["Downloads/setup.exe"], "keep")
    plan.make(drive.store)
    assert not [d for d in drive.moves().values() if d.startswith(P.CLEAR)]


def test_a_discard_moves_whole_and_comes_back(drive):
    before = attic(drive).files()
    drive.look()
    clear.choose(drive.store, list(offers(drive)), "discard")
    plan.make(drive.store)
    assert drive.moves()["code/shop/node_modules"] == "_SetAside/code/shop/node_modules"
    r = mover.apply(drive.store, parts=("clear",))
    after = drive.files()
    assert r["moved"] == 3 and not r["skipped"] and sorted(after.values()) == sorted(before.values())
    assert "_SetAside/code/shop/node_modules/big/a.js" in after and "code/shop/index.js" in after
    assert "Downloads/granny.jpg" in after  # only the approved part went
    assert mover.runs(drive.store)[0]["undoable"] == 3
    assert mover.undo(drive.store, r["run"])["moved"] == 3
    assert drive.files() == before


def test_a_drive_from_before_the_folder_had_another_name(drive, monkeypatch):
    """Up to 0.5 the folder was _ToDelete. It stays as it is, nothing in it is sorted again, and both moves can be put back."""
    before = attic(drive).files()
    drive.look()
    clear.choose(drive.store, ["Downloads/setup.exe", "Downloads/film.mkv.part"], "discard")
    with monkeypatch.context() as old:
        old.setattr(P, "CLEAR", "_ToDelete")
        plan.make(drive.store)
        assert drive.moves()["Downloads/setup.exe"] == "_ToDelete/Downloads/setup.exe"
        first = mover.apply(drive.store, parts=("clear",))
    assert first["moved"] == 2
    drive.put("Desktop/setup.exe", BIG, OLD)  # the same file once more
    drive.look()
    middle = drive.files()
    assert "_ToDelete/Downloads/setup.exe" in middle and not [k for k in drive.moves() if k.startswith("_ToDelete")]
    assert not [k for k in offers(drive) if k.startswith("_ToDelete")]
    clear.choose(drive.store, ["code/shop/node_modules"], "discard")
    plan.make(drive.store)
    second = mover.apply(drive.store, parts=("clear", "tidy", "review", "dupe"))
    after = drive.files()
    assert "_SetAside/code/shop/node_modules/big/a.js" in after and "_ToDelete/Downloads/setup.exe" in after
    assert not second["skipped"] and mover.undo(drive.store, second["run"])["moved"] == second["moved"]
    assert drive.files() == middle
    assert mover.undo(drive.store, first["run"])["moved"] == 2
    assert drive.files() == before | {"Desktop/setup.exe": BIG}


def test_a_plan_that_names_the_old_folder_is_made_again(drive, monkeypatch):
    attic(drive).look()
    clear.choose(drive.store, ["Downloads/setup.exe"], "discard")
    with monkeypatch.context() as old:
        old.setattr(P, "CLEAR", "_ToDelete")
        plan.make(drive.store)
    assert plan.is_stale(drive.store)
    plan.make(drive.store)
    assert not plan.is_stale(drive.store) and drive.moves()["Downloads/setup.exe"] == "_SetAside/Downloads/setup.exe"


def test_a_folder_that_changed_since_the_scan_stays(drive):
    attic(drive).look()
    clear.choose(drive.store, ["code/shop/node_modules"], "discard")
    plan.make(drive.store)
    p = drive.put("code/shop/node_modules/big/new.js", "work")
    os.utime(p)
    assert "changed" in mover.apply(drive.store, parts=("clear",))["skipped"][0]["why"]
    assert "code/shop/node_modules/big/new.js" in drive.files()


def test_a_live_project_keeps_its_parts(drive):
    attic(drive).put("code/shop/index.js", "mine", int(scan.time.time()) - 86_400)
    drive.look()
    assert "code/shop/node_modules" not in offers(drive)


def test_never_both_copies(drive):
    """The kept copy of a set may not be thrown out while the other one goes to _Duplicates."""
    drive.put("setup.exe", BIG, OLD)
    drive.put("Downloads/setup (1).exe", BIG, OLD)
    moves = drive.look()
    (kept,) = {"setup.exe", "Downloads/setup (1).exe"} - {s for s, d in moves.items() if d.startswith(P.DUPES)}
    clear.choose(drive.store, [kept], "discard")
    plan.make(drive.store)
    assert not [d for d in drive.moves().values() if d.startswith(P.DUPES)]
    mover.apply(drive.store)
    assert [k for k in drive.files() if k.endswith(".exe") and not k.startswith("_")]


def test_the_last_copy_outside_duplicates_is_not_offered(drive):
    drive.put("Downloads/setup.exe", BIG, OLD)
    drive.put("_Duplicates/Desktop/setup.exe", BIG, OLD)
    drive.look()
    assert not offers(drive)


def test_a_folder_left_alone_is_not_offered(drive):
    attic(drive)
    plan.leave_alone(drive.store, "code")
    plan.leave_alone(drive.store, "Downloads")
    drive.look()
    assert not offers(drive)


def test_a_zip_is_offered_only_when_all_of_it_is_there(drive):
    for name in ("whole", "part"):
        drive.put(f"Stuff/{name}/a.bin", BIG)
        drive.put(f"Stuff/{name}/b.bin", b"b")
        with zipfile.ZipFile(drive.root / "Stuff" / f"{name}.zip", "w") as z:
            for f in ("a.bin", "b.bin"):
                z.write(drive.root / "Stuff" / name / f, f)
    (drive.root / "Stuff/part/b.bin").write_bytes(b"other size")
    drive.look()
    assert offers(drive) == {"Stuff/whole.zip": "unpacked"}


def test_old_memories_are_not_rubbish(drive):
    drive.put("Attic/Rome/a.jpg", b"1" * (60 << 20), OLD)
    drive.put("Attic/letters.doc", b"2", OLD)
    drive.put("Attic/game/data.pak", b"3" * (60 << 20), OLD)
    drive.look()
    assert offers(drive) == {"Attic/game": "old"}


def test_the_index_after_a_move_is_what_a_new_scan_would_find(drive):
    attic(drive)
    drive.put("Downloads/Rome 2019/a.jpg", b"1" * 300)
    drive.put("Desktop/copy.jpg", b"1" * 300)
    drive.look()
    clear.choose(drive.store, list(offers(drive)), "discard")
    plan.make(drive.store)

    def index():
        return {
            tuple(r)
            for r in drive.store.rows(
                "SELECT path,name,kind,size,mtime,state FROM files WHERE name NOT LIKE 'manifest%'"
            )
        }

    r = mover.apply(drive.store)
    scan.follow(drive.store, r["went"], [s["path"] for s in r["skipped"]])
    followed = index()
    scan.scan(drive.store)
    assert {f for f in index() if "node_modules" not in f[0]} == followed
    back = mover.undo(drive.store, r["run"])
    scan.follow(drive.store, back["went"])
    followed = index()
    scan.scan(drive.store)
    assert index() == followed


def test_the_page_asks_and_only_a_discard_changes_the_plan(drive, page):
    attic(drive)
    page("/api/open", {"path": str(drive.root)})
    page.job("scan")
    ids = [i["path"] for g in page("/api/clear")[1]["groups"] for i in g["items"]]
    assert "Downloads/setup.exe" in ids
    assert page("/api/choose", {"paths": ["Downloads/setup.exe"], "choice": "keep"})[1]["stale"] is False
    group = next(
        g for g in page("/api/clear")[1]["groups"] if any(i["path"] == "Downloads/setup.exe" for i in g["items"])
    )
    was = {i["path"]: i["choice"] for i in group["items"]}
    before = page("/api/choose", {"group": group["id"], "choice": "keep"})[1]["before"]
    page("/api/choose", {"restore": before})
    assert {
        i["path"]: i["choice"] for g in page("/api/clear")[1]["groups"] if g["id"] == group["id"] for i in g["items"]
    } == was
    page("/api/choose", {"paths": ["Downloads/setup.exe"], "choice": "keep"})
    assert page("/api/choose", {"paths": ["Downloads/setup.exe"], "choice": "discard"})[1]["stale"] is True
    assert page("/api/choose", {"paths": ["Downloads/granny.jpg"], "choice": "discard"})[0] == 400
    assert page.yes()["state"] == "failed"  # not until it is in the plan that was read
    page.job("replan")
    done = page.yes(parts=["clear"], files=1)
    assert done["result"]["moved"] == 1 and "_SetAside/Downloads/setup.exe" in drive.files()
    run = page("/api/runs")[1]["runs"][0]
    assert page.job("undo", {"run": run["run"], "files": 1})["state"] == "done"
    assert page("/api/clear")[1]["discard"]["n"] == 0  # put back is not thrown out again by the next plan


def test_age_says_nothing_about_programs_and_sound_libraries(drive):
    """Nobody changes a sample library or a program, so “unchanged for years” does not mean unused. No part of one either."""
    drive.put("Studio/Strings/Samples/a.nkx", b"1" * (60 << 20), OLD)
    drive.put("Studio/Strings/Pictures of it/a.bin", b"2" * (60 << 20), OLD)
    drive.put("Studio/Strings/Pictures of it/more/b.bin", b"3" * (60 << 20), OLD)
    drive.look()
    assert not offers(drive)


def test_a_film_from_a_camera_is_not_offered(drive, monkeypatch):
    monkeypatch.setattr(clear, "MB", 1 << 10)
    drive.put("Films/C0034.MP4", b"1" * (600 << 10), OLD)
    drive.put("Films/VID_20191206_214901.mp4", b"2" * (600 << 10), OLD)
    drive.put("Films/Some Film 1080p.mp4", b"3" * (600 << 10), OLD)
    drive.look()
    assert offers(drive) == {"Films/Some Film 1080p.mp4": "big"}


def test_working_files_of_this_month_are_not_offered(drive, monkeypatch):
    monkeypatch.setattr(clear, "MB", 1 << 10)
    day = 86_400
    for name, age in (("build-cache", 5), ("old-cache", 40)):
        for i in range(3):
            drive.put(f"Work/{name}/{i}.bin", str(i) * (400 << 10), int(scan.time.time()) - age * day)
    monkeypatch.setattr(clear, "PILE", (1 << 20, 5000))
    drive.look()
    assert offers(drive) == {"Work/old-cache": "pile"}


def test_many_folders_side_by_side_are_one_question(drive, monkeypatch):
    monkeypatch.setattr(clear, "MB", 1 << 10)
    drive.put("Player/Store/list.txt", "mine", OLD)
    for i in range(20):
        drive.put(f"Player/Store/k{i:02}/a.file", f"{i:02}" * (30 << 10), OLD)
    drive.look()
    (g,) = clear.offers(drive.store)["groups"]
    (x,) = g["items"]
    assert (x["path"], x["n"], len(x["paths"]), g["n"]) == ("Player/Store", 20, 20, 1)
    clear.choose(drive.store, ["Player/Store"], "discard")
    assert clear.offers(drive.store)["discard"]["n"] == 1
    plan.make(drive.store)
    mover.apply(drive.store, parts=("clear",))
    assert "Player/Store/list.txt" in drive.files() and "_SetAside/Player/Store/k07/a.file" in drive.files()


def test_only_the_safe_groups_take_one_answer_for_all(drive):
    attic(drive).look()
    assert clear.of_group(drive.store, "installer", "discard") == ["Downloads/setup.exe"]
    for g in ("pile", "project", "old", "big"):
        assert clear.of_group(drive.store, g, "keep") == []
        try:
            clear.of_group(drive.store, g, "discard")
        except ValueError:
            continue
        raise AssertionError(g)


def test_an_old_phone_backup_is_never_offered(drive, monkeypatch):
    """Its photos have no type and lie in folders called 00 to ff, so nothing shows that they are photos."""
    monkeypatch.setattr(clear, "MB", 1 << 10)
    for i in range(16):
        drive.put(f"Phone/3f2a/{i:02x}/{i:02x}77aa", f"{i:02}" * (30 << 10), OLD)
        drive.put(f"Player/{i:02x}/{i:02x}77aa.file", f"{i:03}" * (30 << 10), OLD)
    drive.put("Older phone/77ab/99aa", "x" * (60 << 10), OLD)
    drive.look()
    assert not offers(drive)


def test_an_answer_is_about_that_file_and_not_the_next_one_in_its_place(drive):
    drive.put("DCIM/IMG_0001.jpg", "old" * 200)
    drive.look()
    with drive.store.db as db:
        db.execute("INSERT INTO overrides VALUES('DCIM/IMG_0001.jpg','clear')")
    plan.make(drive.store)
    done = mover.apply(drive.store)
    scan.follow(drive.store, done["went"])
    assert "_SetAside/DCIM/IMG_0001.jpg" in drive.files()
    drive.put("DCIM/IMG_0001.jpg", "another photo" * 200)
    assert not drive.look().get("DCIM/IMG_0001.jpg", "").startswith("_SetAside")
    # and one that was put over it before anything moved
    with drive.store.db as db:
        db.execute("INSERT INTO overrides VALUES('DCIM/IMG_0001.jpg','clear')")
    assert drive.look()["DCIM/IMG_0001.jpg"].startswith("_SetAside")
    drive.put("DCIM/IMG_0001.jpg", "a third photo" * 300)
    assert not drive.look().get("DCIM/IMG_0001.jpg", "").startswith("_SetAside")


@pytest.mark.parametrize("moved", [True, False])
def test_what_changed_since_the_answer_is_asked_about_again(drive, moved):
    drive.put("Downloads/setup.exe", BIG, OLD)
    drive.look()
    clear.choose(drive.store, ["Downloads/setup.exe"], "discard")
    plan.make(drive.store)
    assert drive.moves()["Downloads/setup.exe"].startswith("_SetAside")
    if moved:
        scan.follow(drive.store, mover.apply(drive.store)["went"])
    drive.put("Downloads/setup.exe", b"y" * (len(BIG) + (0 if moved else 9)), OLD)
    assert not drive.look().get("Downloads/setup.exe", "").startswith("_SetAside")
    assert [i["choice"] for g in clear.offers(drive.store)["groups"] for i in g["items"]] == [None]


def test_an_old_file_put_in_a_folder_after_the_answer_keeps_it_there(drive):
    folder = drive.put("Work/scratch-old/a.bin", "1" * 100).parent
    drive.look()
    at = drive.store.get("at")
    assert mover._untouched(str(folder), at, lambda: False)
    time.sleep(0.05)
    drive.put("Work/scratch-old/precious.doc", "the only copy", when=1_500_000_000)
    assert not mover._untouched(str(folder), at, lambda: False)
