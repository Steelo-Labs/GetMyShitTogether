"""Folders within folders: which there are, what they are called, and what must never happen."""

import json
import time

import pytest
from test_plan import model  # noqa: F401  (a stand-in for a local model server)

from gmst import group, mover, plan
from gmst import paths as P


def photos(drive, day, n, start=0, name="WhatsApp Image {day} at 14.{m:02}.11.jpeg"):
    for i in range(start, start + n):
        drive.put("Downloads/" + name.format(day=day, m=i), f"{day}{i}", when=1_780_000_000)


def places(moves):
    return {d.rpartition("/")[0] for d in moves.values()}


@pytest.mark.parametrize(
    "name,when",
    [
        ("IMG_20190704_101500.jpg", "2019-07-04 10:15:00"),
        ("PXL_20230101_123456789.jpg", "2023-01-01 12:34:56"),
        ("WhatsApp Image 2024-07-12 at 9.32.17 PM (2).jpeg", "2024-07-12 21:32:17"),
        ("WhatsApp Image 2024-07-12 at 12.05.00 AM.jpeg", "2024-07-12 00:05:00"),
        ("ChatGPT Image Jul 13, 2024, 01_49_15 AM (3).png", "2024-07-13 01:49:15"),
        ("IMG-20190704-WA0001.jpg", "2019-07-04 12:00:00"),
        ("2024-02-31 party.jpg", None),
        ("20243105.jpg", None),
        ("invoice 1234567890.jpg", None),
        ("holiday 2019.jpg", None),
    ],
)
def test_the_moment_in_a_name(name, when):
    t = group.named_time(name)
    assert (time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(t)) if t is not None else None) == when


def test_a_pile_of_photos_becomes_days_and_months(drive):
    photos(drive, "2024-07-12", 20)
    photos(drive, "2024-07-13", 10, name="IMG_{day}_08{m:02}00.jpg")
    photos(drive, "2024-03-05", 6)
    photos(drive, "2024-03-20", 6)
    photos(drive, "2024-11-02", 2)
    p = drive.look()
    assert places(p) == {f"Media/Photos/2024{x}" for x in ("/2024-07-12 to 13", "")}  # what is left is no pile
    assert sum("/2024-07-12 to 13/" in d for d in p.values()) == 30
    assert "2024-11" not in str(places(p))  # two photos make no folder


def test_a_few_photos_stay_together(drive):
    photos(drive, "2024-07-12", 20)
    assert places(drive.look()) == {"Media/Photos/2024"}


def test_the_day_of_a_download_is_not_an_event(drive):
    for i in range(60):
        drive.put(f"Downloads/{i * 7919:x}.jpg", f"{i}", when=1_594_550_000)
    assert places(drive.look()) == {"Media/Photos/2020/2020-07"}


def test_the_clock_of_the_camera_counts(drive):
    for i in range(45):
        drive.put(f"Downloads/DSC{i:04}.jpg", b"\xff\xd8 2019:07:04 10:%02d:12 " % i, when=1_780_000_000)
    assert places(drive.look()) == {"Media/Photos/2019/2019-07-04"}


def test_pictures_on_every_day_are_no_event_of_a_month(drive):
    for d in range(1, 29):
        photos(drive, f"2024-02-{d:02}", 2)
    assert places(drive.look()) == {"Media/Photos/2024/2024-02"}


def test_made_pictures_and_series_get_their_own_folder(drive):
    photos(drive, "2024-07-12", 30)
    for i in range(12):
        drive.put(f"Downloads/ChatGPT Image Jul 12, 2024, 01_{i:02}_15 AM.png", f"c{i}", when=1_720_000_000)
        drive.put(f"Downloads/moodcard {i}.png", f"m{i}", when=1_720_000_000)
    assert places(drive.look()) == {f"Media/Photos/2024/{x}" for x in ("2024-07-12", "AI pictures", "moodcard")}


def test_late_photos_join_their_day_and_a_second_run_has_nothing_to_do(drive):
    photos(drive, "2024-07-12", 45)
    first = drive.look()
    mover.apply(drive.store)
    assert first and drive.look() == {}
    photos(drive, "2024-07-12", 2, start=50)
    assert places(drive.look()) == {"Media/Photos/2024/2024-07-12"}


def test_two_plans_are_the_same(drive):
    photos(drive, "2024-07-12", 45)
    for i in range(20):
        drive.put(f"Downloads/{'Brightwell' if i % 2 else 'Oakhurst'} invoice {i}.txt", f"{i}")
    a = drive.look()
    plan.make(drive.store)
    assert drive.moves() == a


def test_what_belongs_to_a_photo_goes_along(drive):
    photos(drive, "2024-07-12", 45)
    drive.put("Downloads/WhatsApp Image 2024-07-12 at 14.03.11.xmp", "edits")
    p = drive.look()
    assert p["Downloads/WhatsApp Image 2024-07-12 at 14.03.11.xmp"].startswith("Media/Photos/2024/2024-07-12/")


def test_a_pile_of_papers_is_split_by_who_they_are_from(drive):
    for i in range(7):
        drive.put(f"Downloads/Brightwell invoice {i}.txt", f"{i}")
        drive.put(f"Downloads/invoice 77{i}.txt", f"Invoice {i} questions: billing@oakhurst.co.uk")
    for i in range(6):
        drive.put(f"Downloads/invoice 88{i}.txt", f"Invoice, other {i}")
    assert places(drive.look()) == {f"Documents/Finance/Invoices/2020{x}" for x in ("", "/Brightwell", "/Oakhurst")}


def test_the_owner_is_not_a_client(drive):
    for i in range(24):
        drive.put(f"Downloads/Zebulon invoice {i}.txt", f"{i} Invoice me@zebulon.com")
    assert places(drive.look()) == {"Documents/Finance/Invoices/2020"}


def test_a_case_number_in_the_text_is_enough(drive):
    for i in range(3):
        drive.put(f"Downloads/Claim AB123456 defence {i}.txt", f"claimant and defendant {i}")
    drive.put("Downloads/exhibit one.txt", "In the county court. Claim no. AB123456. Exhibit")
    assert drive.look()["Downloads/exhibit one.txt"] == "Documents/Legal/AB123456/exhibit one.txt"


# ---- the folders a person already has ----


def own(drive, folder="Clients/Brightwell", n=3):
    for i in range(n):
        drive.put(f"{folder}/old {i}.txt", f"{folder}{i}")


def test_a_paper_goes_to_the_folder_that_is_there_for_it(drive):
    own(drive)
    own(drive, "Clients/Brightwell/Invoices")
    drive.put("Downloads/Brightwell invoice.txt", "a")
    drive.put("Downloads/minutes brightwell june.txt", "b")
    drive.put("Downloads/other invoice.txt", "c")
    p = drive.look()
    assert p["Downloads/Brightwell invoice.txt"] == "Clients/Brightwell/Invoices/Brightwell invoice.txt"
    assert p["Downloads/minutes brightwell june.txt"] == "Clients/Brightwell/minutes brightwell june.txt"
    assert p["Downloads/other invoice.txt"].startswith("Documents/Finance/Invoices/") and len(p) == 3


def test_a_number_that_is_in_one_folder_leads_there(drive):
    for i in range(2):
        drive.put(f"Affairs/Bridge dispute/AB123456 letter {i}.txt", f"{i}")
    drive.put("Downloads/AB123456 answer.txt", "x")
    assert drive.look()["Downloads/AB123456 answer.txt"] == "Affairs/Bridge dispute/AB123456 answer.txt"


def test_when_in_doubt_the_plain_folder(drive):
    own(drive)
    own(drive, "Partners/Brightwell")  # two with one name
    own(drive, "Clients/Oakhurst", 1)  # hardly a folder for papers
    own(drive, "Clients/Work")  # says nothing
    for w in ("Brightwell", "Oakhurst", "Work"):
        drive.put(f"Downloads/{w} invoice.txt", w)
    assert places(drive.look()) == {"Documents/Finance/Invoices/2020"}


def test_nothing_goes_into_a_project_a_synced_folder_or_one_left_alone(drive, monkeypatch):
    own(drive, "Clients/Brightwell")
    drive.put("Clients/Brightwell/package.json", "{}")
    own(drive, "Dropbox/Oakhurst")
    own(drive, "Clients/Fernhill")
    drive.look()
    plan.leave_alone(drive.store, "Clients/Fernhill")
    for w in ("Brightwell", "Oakhurst", "Fernhill"):
        drive.put(f"Downloads/{w} invoice.txt", w)
    assert places(drive.look()) == {"Documents/Finance/Invoices/2020"}


def test_a_folder_that_moves_takes_the_paper_along(drive):
    for i in range(4):
        drive.put(f"Downloads/Brightwell/invoice {i}.txt", f"{i}")
    drive.put("Downloads/Brightwell letter.txt", "x")
    p = drive.look()
    there = p["Downloads/Brightwell/invoice 0.txt"].rpartition("/")[0]
    assert there.endswith("/Brightwell") and p["Downloads/Brightwell letter.txt"].rpartition("/")[0] == there


def test_your_choice_beats_what_was_learned(drive):
    own(drive)
    drive.put("Downloads/Brightwell invoice.txt", "a")
    drive.look()
    with drive.store.db:
        drive.store.db.execute("INSERT INTO overrides VALUES('Downloads/Brightwell invoice.txt','health')")
    plan.make(drive.store)
    assert places(drive.moves()) == {"Documents/Personal/Health"}


def test_it_can_be_switched_off(drive):
    own(drive)
    photos(drive, "2024-07-12", 45)
    drive.put("Downloads/Brightwell invoice.txt", "a")
    assert places(drive.look(split=False)) == {"Media/Photos/2024", "Documents/Finance/Invoices/2020"}


# ---- names ----


def test_you_name_a_group_or_keep_it_flat(drive):
    photos(drive, "2024-07-12", 45)
    drive.look()
    key = "Media/Photos/2024/2024-07-12"
    plan.name_group(drive.store, key, "../Anna's / party")
    plan.make(drive.store)
    assert places(drive.moves()) == {key + " Anna's party"}
    assert plan.groups(drive.store, "photos")[0]["by"] == "you"
    plan.name_group(drive.store, key, None, flat=True)
    plan.make(drive.store)
    assert places(drive.moves()) == {"Media/Photos/2024"} and plan.groups(drive.store, "photos")[0]["key"] == key
    plan.name_group(drive.store, key, None)
    plan.make(drive.store)
    assert places(drive.moves()) == {key}
    with pytest.raises(ValueError):
        plan.name_group(drive.store, "Windows", "x")


def test_a_named_group_keeps_its_name_after_the_move(drive):
    photos(drive, "2024-07-12", 45)
    drive.look()
    plan.name_group(drive.store, "Media/Photos/2024/2024-07-12", "Party")
    plan.make(drive.store)
    mover.apply(drive.store)
    photos(drive, "2024-07-12", 1, start=55)
    assert places(drive.look()) == {"Media/Photos/2024/2024-07-12 Party"}


@pytest.mark.parametrize("bad", ["", "..", "../..", "///", "Photos", "...", "\u202e", "???"])
def test_a_name_that_says_nothing_is_none(bad):
    assert group.label(bad) == ""


@pytest.mark.parametrize("name", ["a/../../b", "C:\\Windows", "CON", "x" * 300, "a\nb", "party. "])
def test_a_name_is_one_safe_folder(name):
    out = group.label(name)
    assert (
        out and "/" not in out and "\\" not in out and ":" not in out and len(out) <= 49 and out == P.clean_folder(out)
    )


def test_a_model_names_groups_and_is_asked_once(drive, model):
    photos(drive, "2024-07-12", 45)
    model.answer = lambda files: (200, json.dumps({"name": "../Garden party"}))
    at = {"model_url": f"http://127.0.0.1:{model.server_port}", "model": "m"}
    assert places(drive.look(**at)) == {"Media/Photos/2024/2024-07-12 Garden party"}
    assert places(drive.look(**at)) == {"Media/Photos/2024/2024-07-12 Garden party"} and len(model.asked) == 1
    plan.name_group(drive.store, "Media/Photos/2024/2024-07-12", "Mine")
    assert places(drive.look(**at)) == {"Media/Photos/2024/2024-07-12 Mine"} and len(model.asked) == 1


def test_a_case_is_called_after_its_parties(drive):
    for i, w in enumerate(("claim form", "defence", "hearing")):
        drive.put(f"Downloads/AB123456 Hollis v Pryce - {w}.txt", f"claimant, defendant; {i}")
        drive.put(f"Downloads/Re_ CD778899 - ROOF DISPUTE ({i}).txt", f"claimant, defendant {i}")
        drive.put(f"Downloads/EF445566 {w}.txt", f"claimant, defendant, {i}")
    assert places(drive.look()) == {
        f"Documents/Legal/{x}" for x in ("AB123456 Hollis v Pryce", "CD778899 Roof Dispute", "EF445566")
    }
    mover.apply(drive.store)
    drive.put("Downloads/AB123456 judgment.txt", "x")
    assert places(drive.look()) == {"Documents/Legal/AB123456 Hollis v Pryce"}


@pytest.mark.parametrize("chance,name", [(0.9, " Birthday"), (0.4, "")])
def test_a_model_that_only_decides_picks_a_subject(drive, model, monkeypatch, chance, name):
    model.models = [
        {"id": "m", "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["decisions"]}}
    ]
    monkeypatch.setattr(group, "thumb", lambda p: "data:image/jpeg;base64,AA")
    photos(drive, "2024-07-12", 45)
    model.decide = lambda b: {
        "answers": {"subject": {"choice": "Birthday", "probabilities": {"Birthday": chance, "unsure": 1 - chance}}}
    }
    assert places(drive.look(model_url=f"http://127.0.0.1:{model.server_port}", model="m")) == {
        "Media/Photos/2024/2024-07-12" + name
    }


@pytest.mark.parametrize(
    "status,reply", [(500, ""), (200, "I would rather chat"), (200, '{"name": 7}'), (200, '{"name": "Photos"}')]
)
def test_a_failing_model_leaves_the_plain_name(drive, model, status, reply):
    photos(drive, "2024-07-12", 45)
    model.answer = lambda files: (status, reply)
    assert places(drive.look(model_url=f"http://127.0.0.1:{model.server_port}", model="m")) == {
        "Media/Photos/2024/2024-07-12"
    }


def test_long_odd_names_do_not_hold_up_the_plan():
    began = time.monotonic()
    odd = ["x/" + s * 60 + ".png" for s in ("1 2-3.4_", "0", "A1_", "a.b", "() ", "Ab ", "A_", "A v ", "Aa.-&")] * 9
    group.series(odd)
    for p in odd:
        group.named_time(p)
        group._terms(p[2:], p * 5, set())
        group.case_name("AB123456", [p[2:]] * 3, [p * 9] * 3)
    assert time.monotonic() - began < 2
