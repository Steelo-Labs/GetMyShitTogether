"""Photos found again in any part of them, and what must not be taken for one."""

import random

import pytest
from test_alike import jpeg, scene, search

from gmst import alike, points

Image = pytest.importorskip("PIL.Image")
from PIL import ImageDraw, ImageEnhance, ImageFont  # noqa: E402

needs = pytest.mark.skipif(not points.ready(), reason="needs OpenCV")


def paper(number: str, total: str, side: int = 1000):
    """An invoice of one shop: all the same but its number and its total."""
    im = Image.new("RGB", (side, side * 4 // 3), "white")
    draw, font = ImageDraw.Draw(im), ImageFont.load_default(26)
    lines = ["Lantern Hardware Ltd", "12 Quay Street, Porthaven", "Invoice " + number, "", "Paint, white, 5 litres      24.00", "Brushes, set of three        9.50",
             "Masking tape                 3.20", "Sandpaper, fine              4.10", "", "Total " + total, "Thank you for your custom", "Please pay within thirty days"]
    draw.rectangle((620, 0, side, 320), "navy")  # their sign
    for n, line in enumerate(lines):
        draw.text((80, 80 + n * 90), line, "black", font)
    return im


def sets(drive) -> list[list[str]]:
    return sorted(sorted(i["path"].split("/")[-1] for i in g["items"]) for g in search(drive))


@needs
@pytest.mark.parametrize("seed", range(4))
def test_any_part_of_a_photo_is_found_whatever_its_shape(drive, seed):
    rnd = random.Random(seed)
    for n in range(6):
        im = scene(seed * 10 + n)
        drive.put(f"Trips/{n}.jpg", jpeg(im))
        w, h = im.size
        a, b = rnd.uniform(.5, .85), rnd.uniform(.5, .85)
        x, y = rnd.uniform(0, 1 - a) * w, rnd.uniform(0, 1 - b) * h
        part = im.crop((int(x), int(y), int(x + a * w), int(y + b * h)))
        drive.put(f"Downloads/part{n}.jpg", jpeg(ImageEnhance.Brightness(part).enhance(1.1) if n % 2 else part, 80))
    assert sets(drive) == [[f"{n}.jpg", f"part{n}.jpg"] for n in range(6)]
    assert all(i["crop"] == i["path"].startswith("Downloads") for g in alike.groups(drive.store) for i in g["items"])


@needs
def test_a_part_of_the_next_shot_is_not_the_same_photo(drive):
    """Two shots of one moment share nearly all of what is in them. Only the ball moved."""
    def shot(x):
        im = scene(3)
        ImageDraw.Draw(im).ellipse((x, 250, x + 130, 380), "white", "black", 6)
        return im
    drive.put("Trips/first.jpg", jpeg(shot(300)))
    drive.put("Downloads/part.jpg", jpeg(shot(520).crop((150, 80, 850, 600)), 85))
    assert sets(drive) == []
    drive.put("Downloads/other.jpg", jpeg(shot(300).crop((150, 80, 850, 600)), 85))
    assert sets(drive) == [["first.jpg", "other.jpg"]]


@needs
def test_a_copy_that_was_made_far_too_bright_is_found_whichever_is_the_better_one():
    """Real skies turn white. Here the bright half of the photo does."""
    ramp = Image.linear_gradient("L").rotate(90).resize((900, 675)).convert("RGB")
    im = Image.blend(scene(5), ramp, .5).convert("L").convert("RGB")
    bright = ImageEnhance.Brightness(im).enhance(1.8)
    assert points.lies_in(bright, im) > .97 and points.lies_in(im, bright) > .97


@needs
def test_a_copy_that_is_far_too_dark_is_the_whole_photo_and_not_a_part(drive):
    drive.put("Trips/a.jpg", jpeg(scene(4)))
    drive.put("Downloads/dark.jpg", jpeg(ImageEnhance.Brightness(scene(4)).enhance(.25), 80))
    assert sets(drive) == [["a.jpg", "dark.jpg"]]
    assert not any(i["crop"] for i in alike.groups(drive.store)[0]["items"])


@needs
def test_two_papers_of_one_shop_are_not_the_same_once_they_are_read(drive):
    drive.put("Downloads/a.jpg", jpeg(paper("4411-07", "40.80")))
    drive.put("Downloads/b.jpg", jpeg(paper("4938-26", "73.15"), 85))
    drive.put("Downloads/b small.jpg", jpeg(paper("4938-26", "73.15").resize((700, 933)), 80))
    drive.look()
    words = "Lantern Hardware Ltd Invoice {} Paint white 5 litres 24.00 Brushes 9.50 Total {}"
    for name, text in (("a", words.format("4411-07", "40.80")), ("b", words.format("4938-26", "73.15")), ("b small", words.format("4938-26", "78.15"))):
        with drive.store.db:  # the last one was misread in one place
            drive.store.db.execute("UPDATE files SET text=? WHERE path=?", (text, f"Downloads/{name}.jpg"))
    alike.find(drive.store)
    assert [sorted(i["path"] for i in g["items"]) for g in alike.groups(drive.store)] == [["Downloads/b small.jpg", "Downloads/b.jpg"]]


def test_without_opencv_it_works_as_before_and_with_it_every_photo_is_looked_at_again(drive, monkeypatch):
    drive.put("Trips/a.jpg", jpeg(scene(1)))
    drive.put("Downloads/square.jpg", jpeg(scene(1).crop((112, 0, 787, 675)), 80))
    monkeypatch.setattr(points, "ready", lambda: False)
    assert sets(drive) == [["a.jpg", "square.jpg"]]
    assert alike.waiting(drive.store)["new"] == 0
    monkeypatch.undo()
    if points.ready():
        assert alike.waiting(drive.store)["new"] == 2


@needs
def test_photos_without_corners_and_a_stop(drive):
    notes = [points.note(scene(n, 500)) for n in range(4)]
    flat = points.note(Image.new("RGB", (500, 400), "grey"))
    assert points.pairs([]) == points.pairs([flat, None, b""]) == []
    assert [(i, j) for _, i, j in points.pairs([notes[0], flat, None, notes[1], notes[0]])] == [(0, 4)]
    assert points.pairs([notes[0], notes[0]], cancelled=lambda: True) == []
    assert points.lies_in(Image.new("RGB", (500, 400), "grey"), scene(1, 500)) == 0


@needs
def test_with_very_many_photos_each_one_keeps_fewer_corners():
    assert len(points.note(scene(1), 80)) <= 80 * points._NOTE < len(points.note(scene(1)))
