"""Photos that look the same: found, asked about, and never decided by the tool."""

import io
import json
import os
import random
import shutil
import struct
import subprocess

import pytest
from test_server import page  # noqa: F401

from gmst import alike, cli, films, mover, plan, preview
from gmst import paths as P

Image = pytest.importorskip("PIL.Image")
from PIL import ImageChops, ImageDraw, ImageEnhance  # noqa: E402


def scene(seed: int, side: int = 900):
    """A made-up photo: soft shapes, different for every seed."""
    rnd = random.Random(seed)
    im = Image.new("RGB", (side, side * 3 // 4), tuple(rnd.randrange(256) for _ in range(3)))
    draw = ImageDraw.Draw(im)
    for _ in range(40):
        x, y, r = rnd.randrange(side), rnd.randrange(side), rnd.randrange(40, 200)
        draw.ellipse((x - r, y - r, x + r, y + r), fill=tuple(rnd.randrange(256) for _ in range(3)))
    noise = Image.frombytes("L", im.size, rnd.randbytes(im.size[0] * im.size[1])).convert("RGB")
    # Not Image.blend: it rounds from Pillow 13.1 on, and then these are other photos. This gives the same ones with each.
    return ImageChops.add(im.point(lambda v: int(v * 0.85 + 0.5)), noise.point(lambda v: int(v * 0.15)))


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
    drive.put(
        "Downloads/turned.jpg", jpeg(im.rotate(90, expand=True), 85, turn=6)
    )  # its own note says how to turn it back
    for i in range(2, 22):
        drive.put(f"Downloads/{i}.jpg", jpeg(scene(i)))
    sets = search(drive)
    assert [sorted(i["path"] for i in g["items"]) for g in sets] == [
        ["Downloads/bright.jpg", "Downloads/small.jpg", "Downloads/turned.jpg", "Trips/Rome/a.jpg"]
    ]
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
    assert {k: v for k, v in drive.moves().items() if v.startswith(P.CLEAR)} == {
        "Downloads/small.jpg": "_SetAside/Downloads/small.jpg"
    }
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
    monkeypatch.setattr(alike, "look", lambda *_: pytest.fail("read twice"))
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


def test_a_cropped_and_a_black_and_white_copy_are_found_and_a_crop_of_a_crop_is_in_the_same_set(drive):
    for n in (1, 2):
        im = scene(n)
        drive.put(f"Trips/Rome/{n}.jpg", jpeg(im))
        drive.put(f"Downloads/square {n}.jpg", jpeg(im.crop((112, 0, 787, 675)), 82))
        drive.put(f"Downloads/grey {n}.jpg", jpeg(im.convert("L"), 82))
        drive.put(f"Downloads/part {n}.jpg", jpeg(im.crop((112, 0, 787, 675)).crop((67, 67, 608, 608)), 82))
    for i in range(3, 23):
        drive.put(f"Downloads/{i}.jpg", jpeg(scene(i)))
    sets = search(drive)
    assert sorted(sorted(i["path"] for i in g["items"]) for g in sets) == [
        [f"Downloads/grey {n}.jpg", f"Downloads/part {n}.jpg", f"Downloads/square {n}.jpg", f"Trips/Rome/{n}.jpg"]
        for n in (1, 2)
    ]
    assert {i["path"][10:-6] for g in sets for i in g["items"] if i["crop"]} == {"square", "part"}


def film(seconds: float, w=1280, h=720, late=False) -> bytes:
    """The first lines of an MP4: how long it is and how big. There is no picture in it."""
    box = lambda name, body: struct.pack(">I4s", 8 + len(body), name) + body  # noqa: E731
    head = (
        bytes([1, 0, 0, 0]) + struct.pack(">QQIQ", 0, 0, 1000, int(seconds * 1000))
        if late
        else bytes(4) + struct.pack(">IIII", 0, 0, 1000, int(seconds * 1000))
    )
    track = (
        bytes(4)
        + bytes(36)
        + struct.pack(">9i", 65536, 0, 0, 0, 65536, 0, 0, 0, 1 << 30)
        + struct.pack(">II", w << 16, h << 16)
    )
    return (
        box(b"ftyp", b"isom")
        + box(b"mdat", random.Random(seconds + w).randbytes(30000))
        + box(b"moov", box(b"mvhd", head + bytes(80)) + box(b"trak", box(b"tkhd", track)))
    )


@pytest.mark.parametrize("much", [0.7, 1.3])
def test_a_much_brighter_or_darker_copy_is_found_and_another_photo_is_not(drive, much):
    from PIL import ImageEnhance

    drive.put("Pictures/a.jpg", jpeg(scene(1)))
    drive.put("Pictures/b.jpg", jpeg(ImageEnhance.Brightness(scene(1)).enhance(much)))
    for other in range(2, 9):
        drive.put(f"Pictures/other {other}.jpg", jpeg(ImageEnhance.Brightness(scene(other)).enhance(much)))
    [g] = search(drive)
    assert {i["path"] for i in g["items"]} == {"Pictures/a.jpg", "Pictures/b.jpg"}


def test_a_crop_is_found_when_the_first_of_the_set_is_a_brighter_copy(drive):
    from PIL import ImageEnhance

    whole = scene(1)
    w, h = whole.size
    drive.put("Pictures/a.jpg", jpeg(whole))
    drive.put(
        "Pictures/bright.jpg", jpeg(ImageEnhance.Brightness(whole).enhance(1.3), 97)
    )  # the biggest file, so it comes first
    drive.put("Pictures/cut.jpg", jpeg(whole.crop((w // 8, 0, w - w // 8, h))))
    [g] = search(drive)
    assert g["items"][0]["path"] == "Pictures/bright.jpg" and {i["path"] for i in g["items"]} == {
        "Pictures/a.jpg",
        "Pictures/bright.jpg",
        "Pictures/cut.jpg",
    }


def test_a_black_picture_is_no_print_of_everything():
    ramp, black = bytes(range(256)) * 4, bytes(1024)
    assert alike._printed(ramp, black)[0] == 0 and alike._printed(black, ramp)[0] > 50


def test_films_are_compared_only_when_asked_and_only_those_of_one_length_are_opened(drive, monkeypatch):
    opened = []

    def shows(path, side, asked):
        opened.append(os.path.basename(path))
        return scene(1 if "party" in path else 9, 256)

    if not P.WINDOWS:  # as if it were Windows, but with the paths of this system
        monkeypatch.setattr(P, "native", lambda path: os.path.abspath(str(path)))
        monkeypatch.setattr(P, "WINDOWS", True)
        drive.store.disk = P.identity(drive.root)  # Windows writes down which disk it is in another way
    monkeypatch.setattr(preview, "explorer", shows)
    drive.put("Downloads/party.mp4", film(61.2))
    drive.put("Downloads/party small.mp4", film(61.1, 640, 360, late=True))
    drive.put("Downloads/other.mp4", film(61.15))  # as long, but another film
    drive.put("Downloads/party long.mp4", film(95))  # nothing is as long as this one
    drive.put("Downloads/broken.mp4", b"\0\0\0\x18ftypisom" + b"\xff" * 40000)
    drive.look()
    assert alike.waiting(drive.store)["newFilms"] == 5
    assert alike.find(drive.store)["films"] == 0 and not opened
    alike.find(drive.store, films=True)
    assert sorted(opened) == ["other.mp4", "party small.mp4", "party.mp4"]
    [g] = alike.groups(drive.store)
    assert g["film"] and [i["path"] for i in g["items"]] == ["Downloads/party.mp4", "Downloads/party small.mp4"]
    alike.find(drive.store, films=True)
    assert len(opened) == 3 and alike.waiting(drive.store)["newFilms"] == 0


@pytest.mark.parametrize("name, how", [("a.mp4", []), ("a.webm", []), ("up.mov", ["-metadata:s:v:0", "rotate=0"])])
def test_real_films_say_how_long_they_are(tmp_path, name, how):
    if not shutil.which("ffmpeg"):
        pytest.skip("needs ffmpeg to make a film")
    f = tmp_path / name
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=320x240:d=2:r=10", *how, str(f)], check=True
    )
    w, h, ms = films.measure(str(f))
    assert (w, h) == (320, 240) and abs(ms - 2000) < 120


def test_a_broken_film_never_stops_the_search(tmp_path):
    f, nest = tmp_path / "x.mp4", b""
    for _ in range(3000):
        nest = struct.pack(">I4s", 8 + len(nest), b"trak") + nest
    whole, rnd = film(3), random.Random(4)
    web = b"\x1a\x45\xdf\xa3\x80\x18\x53\x80\x67\xff\x16\x54\xae\x6b\x88\xae\x86\xe0\x84\xb0\x82\x01\x40"
    bad = [nest, b"\x1a\x45\xdf\xa3", *(web[:n] for n in range(4, len(web))), *(whole[-n:] for n in range(1, 260, 7))]
    for _ in range(300):
        b = bytearray(rnd.choice((whole[-230:], web)))
        b[rnd.randrange(len(b))] = rnd.randrange(256)
        bad.append(bytes(b))
    for b in bad:
        f.write_bytes(b)
        got = films.measure(str(f))
        assert got is None or 0 < got[0] < 10**5 and 0 < got[1] < 10**5


def test_the_choice_on_the_command_line(drive, capsys):
    drive.put("Trips/Rome/a.jpg", jpeg(scene(1)))
    drive.put("Downloads/small.jpg", jpeg(scene(1).resize((600, 450)), 75))
    root = str(drive.root)
    drive.store.close()
    choices = lambda: {i["path"]: i["choice"] for i in json.loads(capsys.readouterr().out)[0]["items"]}  # noqa: E731
    assert cli.main(["scan", root]) == 0 and cli.main(["alike", root, "--json"]) == 0
    capsys.readouterr()
    assert cli.main(["alike", root, "--keep", str(drive.root / "Trips/Rome/a.jpg"), "--json"]) == 0
    assert choices() == {"Trips/Rome/a.jpg": "keep", "Downloads/small.jpg": "discard"}
    assert cli.main(["alike", root, "--back", "Trips/Rome/a.jpg", "--json"]) == 0
    assert set(choices().values()) == {None}
    assert cli.main(["alike", root, "--keep", "Downloads/other.jpg"]) == 2
    assert "Downloads/other.jpg is in no set" in capsys.readouterr().err
