"""Photos that look the same: found, asked about, and never decided by the tool."""

import io
import random

import pytest

from gmst import alike, mover, plan
from gmst import paths as P
from test_server import page  # noqa: F401

Image = pytest.importorskip("PIL.Image")
from PIL import ImageDraw, ImageEnhance  # noqa: E402


def scene(seed: int, side: int = 900):
    """A made-up photo: soft shapes, different for every seed."""
    rnd = random.Random(seed)
    im = Image.new("RGB", (side, side * 3 // 4), tuple(rnd.randrange(256) for _ in range(3)))
    draw = ImageDraw.Draw(im)
    for _ in range(40):
        x, y, r = rnd.randrange(side), rnd.randrange(side), rnd.randrange(40, 200)
        draw.ellipse((x - r, y - r, x + r, y + r), fill=tuple(rnd.randrange(256) for _ in range(3)))
    noise = Image.frombytes("L", im.size, rnd.randbytes(im.size[0] * im.size[1])).convert("RGB")
    return Image.blend(im, noise, .15)


def jpeg(im, quality=90, taken=None, turn=None) -> bytes:
    out, exif = io.BytesIO(), Image.Exif()
    if taken:
        exif[0x0132] = taken
    if turn:
        exif[0x0112] = turn
    im.save(out, "JPEG", quality=quality, exif=exif)
    return out.getvalue()


def search(drive) -> list[dict]:
    drive.look()
    alike.find(drive.store)
    return alike.groups(drive.store)


def test_a_smaller_a_brighter_and_a_turned_copy_are_found_and_other_photos_are_not(drive):
    im = scene(1)
    drive.put("Trips/Rome/a.jpg", jpeg(im))
    drive.put("Downloads/small.jpg", jpeg(im.resize((600, 450)), 75))
    drive.put("Downloads/bright.jpg", jpeg(ImageEnhance.Brightness(im).enhance(1.1), 85))
    drive.put("Downloads/turned.jpg", jpeg(im.rotate(90, expand=True), 85, turn=6))  # its own note says how to turn it back
    for i in range(2, 22):
        drive.put(f"Downloads/{i}.jpg", jpeg(scene(i)))
    sets = search(drive)
    assert [sorted(i["path"] for i in g["items"]) for g in sets] == [["Downloads/bright.jpg", "Downloads/small.jpg", "Downloads/turned.jpg", "Trips/Rome/a.jpg"]]
    assert not sets[0]["moment"] and all(i["choice"] is None for i in sets[0]["items"])
    assert not [d for d in drive.moves().values() if d.startswith((P.CLEAR, P.DUPES))]


def test_only_the_ones_a_person_let_go_move_and_they_come_back(drive):
    drive.put("Trips/Rome/a.jpg", jpeg(scene(1)))
    drive.put("Downloads/small.jpg", jpeg(scene(1).resize((600, 450)), 75))
    before = drive.files()
    both = [i["path"] for i in search(drive)[0]["items"]]
    assert both[0] == "Trips/Rome/a.jpg"  # the biggest is named first
    with pytest.raises(ValueError, match="at least one"):
        alike.choose(drive.store, both, [])
    with pytest.raises(ValueError, match="not a set"):
        alike.choose(drive.store, both[:1], both[:1])
    alike.choose(drive.store, both, both[:1])
    plan.make(drive.store)
    assert {k: v for k, v in drive.moves().items() if v.startswith(P.CLEAR)} == {"Downloads/small.jpg": "_ToDelete/Downloads/small.jpg"}
    alike.choose(drive.store, both, None)
    plan.make(drive.store)
    assert not [d for d in drive.moves().values() if d.startswith(P.CLEAR)]
    alike.choose(drive.store, both, both[:1])
    plan.make(drive.store)
    r = mover.apply(drive.store, parts=("clear",))
    assert sorted(drive.files().values()) == sorted(before.values())
    mover.undo(drive.store, r["run"])
    assert drive.files() == before


def test_shots_of_one_moment_are_named_as_such(drive):
    drive.put("Downloads/1.jpg", jpeg(scene(1), 92, "2024:05:01 10:00:00"))
    drive.put("Downloads/2.jpg", jpeg(scene(1), 88, "2024:05:01 10:00:03"))
    g = search(drive)[0]
    assert g["moment"] and g["apart"] == 3


def test_what_must_stay_is_not_asked_about(drive):
    drive.put("Trips/a.jpg", jpeg(scene(1)))
    drive.put("Dad/Downloads/small.jpg", jpeg(scene(1).resize((450, 337))))
    drive.put("Downloads/same.jpg", jpeg(scene(1)))  # byte for byte the same: that is for _Duplicates
    plan.leave_alone(drive.store, "Dad", True)
    assert search(drive) == []


def test_a_stopped_search_goes_on_and_a_changed_photo_is_looked_at_again(drive, monkeypatch):
    for i in range(3):
        drive.put(f"Downloads/{i}.jpg", jpeg(scene(i)))
    drive.put("Downloads/broken.jpg", b"\xff\xd8 not a picture" * 3000)
    drive.look()
    assert alike.waiting(drive.store)["new"] == 4
    alike.find(drive.store)
    assert alike.waiting(drive.store)["new"] == 0
    monkeypatch.setattr(alike, "look", lambda path: pytest.fail("read twice"))
    alike.find(drive.store)
    drive.put("Downloads/1.jpg", jpeg(scene(9)), 1_700_000_000)
    drive.look()
    assert alike.waiting(drive.store)["new"] == 1


def test_a_file_that_only_pretends_to_be_a_photo_is_not_opened(tmp_path, monkeypatch):
    """Pillow would hand an EPS file to another program to draw it."""
    from PIL import EpsImagePlugin
    monkeypatch.setattr(EpsImagePlugin, "Ghostscript", lambda *a, **k: pytest.fail("another program was started"))
    fake = tmp_path / "holiday.jpg"
    scene(1).save(fake, "EPS")
    with Image.open(fake) as im:
        assert im.format == "EPS"  # so without the limit it would be opened
    with pytest.raises(OSError):
        alike.open_picture(str(fake), 128)
    assert alike.look(str(fake)) is None


def test_the_page_shows_photos_that_are_in_the_index_and_no_others(drive, page):
    drive.put("Trips/a.jpg", jpeg(scene(1)))
    drive.put("Downloads/small.jpg", jpeg(scene(1).resize((450, 337))))
    drive.put("Downloads/other.jpg", jpeg(scene(2)))
    page("/api/open", {"path": str(drive.root)})
    page.job("scan")
    assert page("/api/alike")[1]["new"] == 3
    page.job("alike")
    d = page("/api/alike")[1]
    group = [i["path"] for i in d["groups"][0]["items"]]
    assert d["total"] == 1 and group == ["Trips/a.jpg", "Downloads/small.jpg"]
    assert page("/api/picture?path=Trips/a.jpg")[1]["src"].startswith("data:image/jpeg;base64,")
    for bad in ("Downloads/gone.jpg", "../x.jpg", "C:/x.jpg"):
        assert page(f"/api/picture?path={bad}")[0] == 400
    assert page("/api/pick", {"group": group, "keep": []})[0] == 400
    assert page("/api/pick", {"group": group, "keep": group[:1]})[0] == 200
    d = page("/api/alike")[1]
    assert d["discard"]["n"] == 1 and d["open"] == 0 and page("/api/plan")[1]["stale"]
