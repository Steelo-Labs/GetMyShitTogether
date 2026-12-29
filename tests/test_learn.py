"""A file that a person placed is an example for the next one like it, and for no other."""

import pytest

from gmst import dupes, learn, mover, plan, recipe, scan
from gmst import paths as P


def choose(drive, path, folder):
    with drive.store.db as db:
        db.execute("INSERT OR REPLACE INTO overrides VALUES(?,?)", (path, folder))


def again(drive):
    scan.scan(drive.store)
    dupes.find(drive.store)
    plan.make(drive.store)
    return drive.moves()


def why(drive, path):
    return drive.store.rows("SELECT why,conf FROM moves WHERE src=?", (path,))[0]


def test_the_next_one_goes_where_the_last_one_was_put_also_after_the_move(drive):
    drive.put("Downloads/Korvane Bescheid 2024-01.pdf")
    assert drive.look()["Downloads/Korvane Bescheid 2024-01.pdf"].startswith("_Review")
    choose(drive, "Downloads/Korvane Bescheid 2024-01.pdf", "health")
    plan.make(drive.store)
    mover.apply(drive.store)
    new = "Downloads/Korvane Bescheid März 2024 (2).pdf"
    drive.put(new)
    assert again(drive)[new] == "Documents/Personal/Health/Korvane Bescheid März 2024 (2).pdf"
    assert why(drive, new)["why"] == "like “Korvane Bescheid 2024-01.pdf”, which you put here"
    assert plan.summary(drive.store)["taught"] == 1
    drive.store.set("settings", {"learn": False})
    plan.make(drive.store)
    assert drive.moves()[new].startswith("_Review")


def test_one_correction_beats_the_rules_for_the_same_name(drive):
    drive.put("Downloads/Velmora contract killer 1.txt")
    drive.put("Downloads/Velmora contract killer 2.txt")
    drive.put("Downloads/Velmora contract 2024.txt")
    drive.look()
    choose(drive, "Downloads/Velmora contract killer 1.txt", "books")
    plan.make(drive.store)
    m = drive.moves()
    assert m["Downloads/Velmora contract killer 2.txt"].startswith("Documents/Books")
    assert m["Downloads/Velmora contract 2024.txt"].startswith("Documents/Work/Contracts")


def test_the_same_sender_with_another_kind_of_paper_is_not_the_same(drive):
    for kind in ("invoice", "contract", "Kündigung"):
        drive.put(f"Downloads/Norvane {kind} 1.txt")
    before = drive.look()
    choose(drive, "Downloads/Norvane invoice 1.txt", "home")
    plan.make(drive.store)
    assert {p: d for p, d in drive.moves().items() if "invoice" not in p} == {
        p: d for p, d in before.items() if "invoice" not in p
    }


def test_a_name_that_says_nothing_teaches_nothing(drive):
    for n in range(1, 4):
        drive.put(f"Downloads/scan_{n:04}.pdf", f"{n}")
        drive.put(f"Downloads/invoice {n}.txt", f"{n}")
    before = drive.look()
    choose(drive, "Downloads/scan_0001.pdf", "health")
    choose(drive, "Downloads/invoice 1.txt", "legal")
    plan.make(drive.store)
    assert {p: d for p, d in drive.moves().items() if "1" not in p} == {p: d for p, d in before.items() if "1" not in p}


def test_a_name_in_common_takes_two_and_is_marked_as_not_certain(drive):
    names = ["Brelthorn Übergabe", "Zaunplan Brelthorn", "Brelthorn Farbkarte"]
    for n in names:
        drive.put(f"Downloads/{n}.pdf", n)
    drive.look()
    choose(drive, f"Downloads/{names[0]}.pdf", "home")
    plan.make(drive.store)
    assert drive.moves()[f"Downloads/{names[2]}.pdf"].startswith("_Review")
    choose(drive, f"Downloads/{names[1]}.pdf", "home")
    plan.make(drive.store)
    assert drive.moves()[f"Downloads/{names[2]}.pdf"].startswith("Documents/Personal/Home")
    assert why(drive, f"Downloads/{names[2]}.pdf")["conf"] < 0.8
    choose(drive, f"Downloads/{names[1]}.pdf", "legal")  # now they disagree
    plan.make(drive.store)
    assert drive.moves()[f"Downloads/{names[2]}.pdf"].startswith("_Review")


def test_taking_a_choice_back_takes_the_lesson_back(drive):
    for n in (1, 2):
        drive.put(f"Downloads/Korvane Bescheid {n}.pdf", f"{n}")
    drive.look()
    choose(drive, "Downloads/Korvane Bescheid 1.pdf", "health")
    plan.make(drive.store)
    assert "Health" in drive.moves()["Downloads/Korvane Bescheid 2.pdf"]
    with drive.store.db as db:
        db.execute("DELETE FROM overrides")
    plan.make(drive.store)
    assert drive.moves()["Downloads/Korvane Bescheid 2.pdf"].startswith("_Review") and not drive.store.rows(
        "SELECT * FROM lessons"
    )


@pytest.mark.parametrize("name", ["Korvane 2.json", "Korvane 2.xyz", "Korvane 2.exe"])
def test_a_lesson_never_moves_what_may_belong_to_a_program(drive, name):
    drive.put("Downloads/Korvane 1.pdf")
    drive.put(f"Downloads/{name}", "x")
    before = drive.look().get(f"Downloads/{name}")
    choose(drive, "Downloads/Korvane 1.pdf", "health")
    plan.make(drive.store)
    assert drive.moves().get(f"Downloads/{name}") == before


def test_a_folder_with_a_name_is_not_moved_by_a_lesson(drive):
    drive.put("Downloads/Korvane Bescheid 1.pdf", "1")
    for n in (2, 3):
        drive.put(f"Clients/Korvane/Korvane Bescheid {n}.pdf", f"{n}")
    drive.look()
    choose(drive, "Downloads/Korvane Bescheid 1.pdf", "health")
    plan.make(drive.store)
    assert not any(p.startswith("Clients") for p in drive.moves())


# ---- between drives ----


@pytest.fixture
def two(drive, tmp_path):
    from conftest import Drive

    other = Drive(tmp_path / "other")
    yield drive, other
    other.store.close()


def teach(drive, name="Downloads/Korvane Bescheid 1.pdf", folder="health"):
    drive.put(name, name)
    drive.look()
    choose(drive, name, folder)
    plan.make(drive.store)


NEW = "Downloads/Korvane Bescheid 2.pdf"


def test_another_drive_knows_it_too_and_says_from_where(two):
    a, b = two
    b.put(NEW)
    assert b.look()[NEW].startswith("_Review")
    teach(a)
    assert plan.is_stale(b.store)
    plan.make(b.store)
    assert not plan.is_stale(b.store)
    assert b.moves()[NEW].startswith("Documents/Personal/Health")
    assert why(b, NEW)["why"] == f"like “Korvane Bescheid 1.pdf”, which you put here on {a.root}"
    b.store.set("settings", {"share": False})
    plan.make(b.store)
    assert b.moves()[NEW].startswith("_Review")


def test_what_was_chosen_here_comes_first(two):
    a, b = two
    teach(a)
    b.put(NEW)
    teach(b, "Downloads/Korvane Bescheid 7.pdf", "legal")
    assert b.moves()[NEW].startswith("Documents/Legal")
    assert a.root and not b.store.rows("SELECT 1 FROM lessons WHERE folder='health'")
    plan.make(a.store)  # and neither wipes what the other learned
    assert {x["folder"] for x in learn.elsewhere(a.store)} == {"legal"} and {
        x["folder"] for x in learn.elsewhere(b.store)
    } == {"health"}


def test_taken_back_on_one_drive_is_forgotten_on_all_at_once(two):
    a, b = two
    teach(a)
    learn.taken_back(a.store, ["Downloads/Korvane Bescheid 1.pdf"])
    b.put(NEW)
    assert b.look()[NEW].startswith("_Review")


def test_forgotten_from_another_drive_stays_forgotten_after_the_next_plan_there(two):
    a, b = two
    teach(a)
    b.put(NEW)
    b.look()
    (lesson,) = learn.elsewhere(b.store)
    learn.forget(lesson["root"], lesson["path"])
    plan.make(a.store)
    plan.make(b.store)
    assert b.moves()[NEW].startswith("_Review") and not learn.elsewhere(b.store)
    assert a.moves()["Downloads/Korvane Bescheid 1.pdf"].startswith(
        "Documents/Personal/Health"
    )  # the choice itself stands


def test_one_file_seen_from_two_roots_is_one_lesson(two):
    a, b = two
    from conftest import Drive

    from gmst.store import Store

    a.put("Downloads/Brelthorn Übergabe.pdf", "Brelthorn Übergabe")
    a.look()
    choose(a, "Downloads/Brelthorn Übergabe.pdf", "home")
    plan.make(a.store)
    inner = Drive.__new__(Drive)
    inner.root, inner.store = a.root / "Downloads", Store(a.root / "Downloads")
    inner.look()
    choose(inner, "Brelthorn Übergabe.pdf", "home")
    plan.make(inner.store)
    inner.store.close()
    b.put("Downloads/Brelthorn Farbkarte.pdf", "Farbkarte")
    assert b.look()["Downloads/Brelthorn Farbkarte.pdf"].startswith("_Review")  # a name in common takes two


def test_another_recipe_only_takes_what_has_the_same_folder(two):
    a, b = two
    teach(a)
    teach(a, "Downloads/Selmira Bogen 1.pdf", "contracts")
    b.store.set("recipe", recipe.load("photographer"))
    b.put(NEW)
    b.put("Downloads/Selmira Bogen 2.pdf", "x")
    m = b.look()
    assert m[NEW].startswith("_Review") and m["Downloads/Selmira Bogen 2.pdf"].startswith("_Review")


def test_a_broken_list_does_not_stop_a_plan(two):
    a, b = two
    (P.home() / "lessons.sqlite").write_bytes(b"not a database at all" * 100)
    teach(a)
    b.put(NEW)
    assert b.look()[NEW].startswith("_Review")
