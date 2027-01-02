"""Photos found again in any part of them, and what must not be taken for one."""

import os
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
    lines = [
        "Lantern Hardware Ltd",
        "12 Quay Street, Porthaven",
        "Invoice " + number,
        "",
        "Paint, white, 5 litres      24.00",
        "Brushes, set of three        9.50",
        "Masking tape                 3.20",
        "Sandpaper, fine              4.10",
        "",
        "Total " + total,
        "Thank you for your custom",
        "Please pay within thirty days",
    ]
    draw.rectangle((620, 0, side, 320), "navy")  # their sign
    for n, line in enumerate(lines):
        draw.text((80, 80 + n * 90), line, "black", font)
    return im


def lies(part, whole):
    return points.lies_in(points.seen(part), points.seen(whole))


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
        a, b = rnd.uniform(0.5, 0.85), rnd.uniform(0.5, 0.85)
        x, y = rnd.uniform(0, 1 - a) * w, rnd.uniform(0, 1 - b) * h
        part = im.crop((int(x), int(y), int(x + a * w), int(y + b * h)))
        drive.put(f"Downloads/part{n}.jpg", jpeg(ImageEnhance.Brightness(part).enhance(1.1) if n % 2 else part, 80))
    assert sets(drive) == [[f"{n}.jpg", f"part{n}.jpg"] for n in range(6)]
    assert all(i["crop"] == i["path"].startswith("Downloads") for g in alike.groups(drive.store) for i in g["items"])


@needs
@pytest.mark.parametrize("moved, found", [(0, True), (3, True), (40, False)])
def test_a_part_that_was_laid_a_little_off_is_still_found(monkeypatch, moved, found):
    """With few corners in common the lay is a pixel or two off on some computers."""
    whole, real = scene(12), points._arranged

    def off(a, b):
        n, lay = real(a, b)
        lay[:, 2] += moved
        return n, lay

    monkeypatch.setattr(points, "_arranged", off)
    assert bool(lies(whole.crop((220, 140, 740, 500)), whole)) is found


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
    im = Image.blend(scene(5), ramp, 0.5).convert("L").convert("RGB")
    bright = ImageEnhance.Brightness(im).enhance(1.8)
    assert lies(bright, im) > 0.97 and lies(im, bright) > 0.97


@needs
def test_a_copy_that_is_far_too_dark_is_the_whole_photo_and_not_a_part(drive):
    drive.put("Trips/a.jpg", jpeg(scene(4)))
    drive.put("Downloads/dark.jpg", jpeg(ImageEnhance.Brightness(scene(4)).enhance(0.25), 80))
    assert sets(drive) == [["a.jpg", "dark.jpg"]]
    assert not any(i["crop"] for i in alike.groups(drive.store)[0]["items"])


@needs
def test_two_papers_of_one_shop_are_not_the_same_once_they_are_read(drive):
    drive.put("Downloads/a.jpg", jpeg(paper("4411-07", "40.80")))
    drive.put("Downloads/b.jpg", jpeg(paper("4938-26", "73.15"), 85))
    drive.put("Downloads/b small.jpg", jpeg(paper("4938-26", "73.15").resize((700, 933)), 80))
    drive.look()
    words = "Lantern Hardware Ltd Invoice {} Paint white 5 litres 24.00 Brushes 9.50 Total {}"
    for name, text in (
        ("a", words.format("4411-07", "40.80")),
        ("b", words.format("4938-26", "73.15")),
        ("b small", words.format("4938-26", "78.15")),
    ):
        with drive.store.db:  # the last one was misread in one place
            drive.store.db.execute("UPDATE files SET text=? WHERE path=?", (text, f"Downloads/{name}.jpg"))
    alike.find(drive.store)
    assert [sorted(i["path"] for i in g["items"]) for g in alike.groups(drive.store)] == [
        ["Downloads/b small.jpg", "Downloads/b.jpg"]
    ]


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
    assert lies(Image.new("RGB", (500, 400), "grey"), scene(1, 500)) is None


@needs
def test_with_very_many_photos_each_one_keeps_fewer_corners():
    assert len(points.note(scene(1), 80)) <= 80 * points._NOTE < len(points.note(scene(1)))


@needs
def test_a_photo_is_never_laid_on_a_single_point_of_another_one():
    """In screens of text many corners look like the same few of another one. Squeezed into a point, everything fits."""
    import numpy as np

    grey, corners = points.seen(scene(5, 500))
    point = (np.random.RandomState(1).rand(*corners[0].shape) / 100 + 200).astype("f4")
    assert points.lies_in((grey, corners), (points.seen(scene(6, 500))[0], (point, corners[1]))) is None


@needs
def test_a_dark_figure_that_moved_before_a_plain_sky_makes_another_photo(drive):
    def shot(x):
        im = scene(7)
        draw = ImageDraw.Draw(im)
        for y in range(330):
            draw.line((0, y, 900, y), (150 + y // 8, 180 + y // 8, 215 + y // 10))
        draw.ellipse((x, 90, x + 90, 230), (12, 12, 14))
        return im

    drive.put("Trips/first.jpg", jpeg(shot(180)))
    drive.put("Trips/second.jpg", jpeg(shot(600), 85))
    drive.put("Trips/none.jpg", jpeg(shot(2000), 85))
    assert sets(drive) == []


@needs
def test_what_was_laid_over_and_is_different_is_not_asked_about_in_another_way(monkeypatch):
    monkeypatch.setattr(alike, "is_part", lambda *_: True)
    assert (
        alike._covers("a", "b", lambda path: points.seen(scene(1 if path == "a" else 2, 500)), True) == 0.5
    )  # nothing to go by
    assert alike._covers("a", "b", lambda path: points.seen(scene(1 if path == "a" else 2, 500)), False) == 0
    monkeypatch.setattr(points, "lies_in", lambda *_: 0)
    assert alike._covers("a", "b", lambda path: None, True) == 0


@needs
@pytest.mark.parametrize("side", [1, 0.7])
def test_a_darker_copy_of_a_part_is_a_part_too(drive, side):
    im = scene(8)
    part = im.crop((100, 60, 760, 560))
    dark = ImageEnhance.Brightness(part).enhance(0.4)
    drive.put("Trips/a.jpg", jpeg(im))
    drive.put("Downloads/part.jpg", jpeg(part, 92))
    drive.put("Downloads/dark.jpg", jpeg(dark.resize((int(660 * side), int(500 * side))), 92))
    assert sets(drive) == [["a.jpg", "dark.jpg", "part.jpg"]]
    assert [i["crop"] for i in alike.groups(drive.store)[0]["items"]] == [False, True, True]


@needs
def test_what_fits_only_a_part_is_a_part_too(drive, monkeypatch):
    """The whole one may be too different by now to see that it holds this one."""
    share = {("a", "part"): 0.5, ("a", "dark"): 0, ("part", "dark"): 1}
    monkeypatch.setattr(alike, "same", lambda *_: False)
    monkeypatch.setattr(
        alike, "_covers", lambda whole, part, *_: share[tuple(os.path.basename(p)[:-4] for p in (whole, part))]
    )
    monkeypatch.setattr(alike, "_shared", lambda *_: [(20, 0, 2), (9, 0, 1)])
    for name, side in (("dark", 660), ("part", 640), ("a", 900)):
        drive.put(f"Trips/{name}.jpg", jpeg(scene(8, side)))
    assert sets(drive) == [["a.jpg", "dark.jpg", "part.jpg"]]
    assert [i["crop"] for i in alike.groups(drive.store)[0]["items"]] == [False, True, True]


def test_an_opencv_that_does_not_start_leaves_the_search_as_it_was(drive, monkeypatch):
    def broken():
        raise ImportError("a library is missing")

    drive.put("Trips/a.jpg", jpeg(scene(1)))
    drive.put("Downloads/small.jpg", jpeg(scene(1).resize((600, 450)), 80))
    monkeypatch.setattr(points, "_cv", broken)
    points.ready.cache_clear()
    try:
        assert sets(drive) == [["a.jpg", "small.jpg"]]
    finally:
        monkeypatch.undo()
        points.ready.cache_clear()


@needs
def test_a_picture_that_is_almost_a_line_is_no_trouble():
    assert points.note(Image.effect_noise((9000, 210), 90).crop((0, 0, 9000, 12))) == b""
