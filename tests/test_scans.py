"""Reading what is on scans and photos of papers. The papers are drawn here, and the pages of a real one are never needed."""

import io
import os
import random
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from gmst import cli, extract, judge, plan, scan, scans

pytest.importorskip("rapidocr")
from make_demo import INVOICE, page
from PIL import Image


def data(im, kind="JPEG", **more) -> bytes:
    out = io.BytesIO()
    im.save(out, kind, **more)
    return out.getvalue()


def landscape(seed=1):
    """Sky, a hill and some grain: a photo with nothing to read."""
    rnd, im = random.Random(seed), Image.linear_gradient("L").resize((900, 1200)).convert("RGB")
    im.paste((40, 90, 30), (0, 700, 900, 1200))
    for _ in range(4000):
        im.putpixel((rnd.randrange(900), rnd.randrange(1200)), tuple(rnd.randrange(256) for _ in "rgb"))
    return im


@pytest.fixture(autouse=True)
def no_internet(monkeypatch):
    def refuse(*a):
        raise AssertionError("it wanted to go online")

    monkeypatch.setattr(socket.socket, "connect", refuse)


def clear_paper():
    """Black letters on nothing at all."""
    im = Image.new("RGBA", (900, 1200), (0, 0, 0, 0))
    im.paste((0, 0, 0, 255), mask=page(INVOICE).convert("L").point(lambda v: 255 - v))
    return im


TURNED = Image.Exif()
TURNED[0x0112] = 6
PAPERS = {
    "photo.jpg": lambda: data(page(INVOICE), quality=60),
    "scan.png": lambda: data(page(INVOICE).convert("L"), "PNG"),
    "clear.png": lambda: data(clear_paper(), "PNG"),
    "scan.pdf": lambda: data(page(INVOICE), "PDF"),
    "sideways.jpg": lambda: data(page(INVOICE).rotate(90, expand=True), exif=TURNED),
    "upside.jpg": lambda: data(page(INVOICE).rotate(180)),
    "fax.tif": lambda: data(page(INVOICE).convert("1"), "TIFF"),
    "receipt.jpg": lambda: data(page(INVOICE * 4, (760, 2400))),
    "large.jpg": lambda: data(page(INVOICE).resize((3600, 4800))),
}


@pytest.mark.parametrize("name", PAPERS)
def test_it_reads_a_paper_however_it_was_saved(tmp_path, name):
    (tmp_path / name).write_bytes(PAPERS[name]())
    text = extract.text(str(tmp_path / name), "." + name.split(".")[1], 5000, True)
    assert "Invoice 3307" in text and "842.00" in text and "business" in text


def test_a_photo_a_sign_and_a_broken_file_have_nothing_to_read(tmp_path):
    for name, d in (
        ("hill.jpg", data(landscape())),
        ("sign.jpg", data(page(["Harbour Street"]))),
        ("broken.jpg", data(page(INVOICE))[:900]),
        ("tiny.png", data(Image.new("RGB", (9, 9)), "PNG")),
        ("no.pdf", b"%PDF-1.4 no"),
    ):
        (tmp_path / name).write_bytes(d)
        assert extract.text(str(tmp_path / name), "." + name.split(".")[1], 5000, True) == scans.LOOKED, name


def test_a_paper_goes_where_its_words_say_and_a_photo_stays_a_photo(drive):
    drive.put("Downloads/IMG_4001.jpg", data(page(INVOICE)))
    drive.put("Downloads/Scan0002.pdf", data(page(INVOICE[:-1]), "PDF"))
    drive.put("Downloads/IMG_4003.jpg", data(landscape()))
    drive.put("Downloads/IMG_4004.jpg", data(page(["Invoice"])))  # one word on a picture is not a paper
    before = drive.files()
    p = drive.look()
    assert p["Downloads/IMG_4001.jpg"].startswith("Documents/Finance/Invoices/") and p[
        "Downloads/Scan0002.pdf"
    ].startswith("Documents/Finance/Invoices/")
    assert p["Downloads/IMG_4003.jpg"].startswith("Media/Photos/") and not p.get(
        "Downloads/IMG_4004.jpg", ""
    ).startswith("Documents")
    assert drive.files() == before


TILL = (
    "UNICORN FOODS LTD",
    "12 March 2018  18:22",
    "1 Meat and rice   7.90",
    "2 Tea with milk   4.40",
    "Total   12.30",
    "Cash   20.00",
    "Change   7.70",
    "Please come again",
)


def test_a_receipt_from_a_till_never_says_that_it_is_one(drive):
    drive.put("Downloads/IMG_4001.jpg", data(page(TILL)))
    assert drive.look()["Downloads/IMG_4001.jpg"].startswith("Documents/Finance/Invoices/")
    for other in (
        "Room 1 is 3.20 by 4.10 and room 2 is 2.80 by 3.00, 21.52 in total",
        "the total tax on cash",
        "Lunch menu Soup 6.50 Fish and chips 14.90 Apple pie 5.20 Prices include VAT Cash only please",
        "Watchlist ACME 101.25 Change 1.40 Globex 88.10 Change 2.30 Total value of my list is up",
    ):
        assert not scans.is_receipt(other), other


def test_it_can_be_turned_off_and_the_first_plan_never_waits_for_it(drive, monkeypatch):
    drive.put("Downloads/IMG_4001.jpg", data(page(INVOICE)))
    monkeypatch.setattr(scans, "read", lambda *a: pytest.fail("it read a scan"))
    assert not drive.look(scans=False)["Downloads/IMG_4001.jpg"].startswith("Documents")
    drive.store.set("settings", {})
    plan.make(drive.store, quick=True)
    assert not drive.moves()["Downloads/IMG_4001.jpg"].startswith("Documents")


def many(drive, n=12):
    for i in range(n):
        drive.put(f"Downloads/IMG_{4000 + i}.jpg", b"%d" % i)
    scan.scan(drive.store)


def test_nothing_is_read_twice(drive, monkeypatch):
    seen = []
    monkeypatch.setattr(scans, "read", lambda path, ext: seen.append(path) or "")
    many(drive)
    plan.make(drive.store)
    drive.store.set("stale", True)
    plan.make(drive.store)
    assert len(seen) == len(set(seen)) == 12


def test_skipping_gives_a_whole_plan_with_what_was_read(drive, monkeypatch):
    def read(path, ext):
        if len(seen) >= 3:
            scans.ENOUGH.set()
        seen.append(path)
        return " ".join(INVOICE)

    seen = []
    monkeypatch.setattr(scans, "read", read)
    monkeypatch.setattr(scans, "AT_ONCE", 1)
    many(drive, 40)
    plan.make(drive.store)
    p = drive.moves()
    papers = [d for d in p.values() if d.startswith("Documents/Finance/Invoices/")]
    assert len(p) == 40 and 1 <= len(papers) < 40
    n = len(seen)
    plan.make(drive.store)  # and it does not start again by itself
    assert len(seen) == n and plan.settings(drive.store)["scans"] is False and drive.moves() == p


def test_a_first_plan_before_and_a_change_after_a_skip_lose_nothing(drive, monkeypatch):
    def read(path, ext):
        seen.append(path)
        if len(seen) >= 6:
            scans.ENOUGH.set()
        return " ".join(INVOICE)

    seen = []
    monkeypatch.setattr(scans, "read", read)
    monkeypatch.setattr(scans, "AT_ONCE", 1)
    many(drive, 30)
    papers = lambda: sum(d.startswith("Documents/Finance/Invoices/") for d in drive.moves().values())  # noqa: E731
    plan.make(drive.store, quick=True)
    assert not papers() and not seen
    plan.make(drive.store)
    kept = drive.store.rows("SELECT COUNT(*) n FROM files WHERE length(text)>5")[0]["n"]
    assert papers() == kept >= 5
    r = plan.current_recipe(drive.store)
    r["folders"][-1]["about"] = "something else"
    drive.store.set("recipe", r)
    plan.make(drive.store)
    assert papers() == kept


def test_a_scan_with_a_title_is_read_after_the_first_plan(drive):
    drive.put("Downloads/Scan0007.pdf", data(page(INVOICE), "PDF", title="Scanned document"))
    scan.scan(drive.store)
    plan.make(drive.store, quick=True)
    plan.make(drive.store)
    assert drive.moves()["Downloads/Scan0007.pdf"].startswith("Documents/Finance/Invoices/")


def test_a_file_in_use_is_read_the_next_time(drive, monkeypatch):
    def used(path, ext):
        raise PermissionError("in use")

    monkeypatch.setattr(scans, "read", used)
    many(drive, 3)
    plan.make(drive.store)
    monkeypatch.setattr(scans, "read", lambda path, ext: " ".join(INVOICE))
    plan.make(drive.store)
    assert all(d.startswith("Documents/Finance/Invoices/") for d in drive.moves().values()) and len(drive.moves()) == 3


def test_it_says_so_when_the_reader_does_not_start(drive, monkeypatch):
    def broken():
        raise OSError("no such library")

    monkeypatch.setattr(scans, "_start", broken)
    monkeypatch.setattr(scans, "_OWN", type("New", (), {})())
    drive.put("Downloads/IMG_4001.jpg", data(page(INVOICE)))
    drive.look()
    assert "does not start" in plan.summary(drive.store)["problem"] and plan.settings(drive.store)["scans"]
    monkeypatch.undo()
    plan.make(drive.store)
    assert drive.moves()["Downloads/IMG_4001.jpg"].startswith("Documents/Finance/Invoices/")


def test_it_tells_nobody_how_it_is_used():
    code = "import os, sys; from gmst import scans; assert 'onnxruntime' not in sys.modules; scans._start(); assert os.environ['ORT_DISABLE_TELEMETRY'] == '1'"
    subprocess.run(
        [sys.executable, "-c", code],
        check=True,
        timeout=100,
        env=os.environ | {"ORT_DISABLE_TELEMETRY": "0", "PYTHONPATH": str(Path(scans.__file__).parents[1])},
    )


def test_a_model_that_sees_is_asked_about_pictures_and_the_photos_of_a_camera_are_read(drive, monkeypatch):
    class Model:
        sees, BATCH = True, 4

        def judge(self, files, recipe):
            asked.extend(f["path"] for f in files)
            return [None for _ in files]

    asked, seen = [], []
    monkeypatch.setattr(judge, "connect", lambda url, name: Model())
    monkeypatch.setattr(scans, "read", lambda path, ext: seen.append(Path(path).name) or "")
    taken = Image.Exif()
    taken[0x0132] = "2021:05:06 10:11:12"
    drive.put("Downloads/IMG_1.jpg", data(landscape(), exif=taken))
    drive.put("Downloads/IMG_2.jpg", data(landscape(2)))
    drive.look(model_url="http://127.0.0.1:1", model="x")
    assert seen == ["IMG_1.jpg"] and asked == ["Downloads/IMG_2.jpg"]


def test_stopping_keeps_what_was_read(drive, monkeypatch):
    seen = []
    monkeypatch.setattr(scans, "read", lambda path, ext: seen.append(path) or " ".join(INVOICE))
    monkeypatch.setattr(scans, "AT_ONCE", 1)
    many(drive, 40)
    with pytest.raises(scan.Cancelled):
        plan.make(drive.store, cancelled=lambda: len(seen) >= 3)
    kept = drive.store.rows("SELECT COUNT(*) n FROM files WHERE text<>''")[0]["n"]
    n = len(seen)
    assert 1 <= kept < 40
    plan.make(drive.store)
    assert len(seen) - n <= 40 - kept


def test_a_library_of_photos_does_not_take_all_day(tmp_path):
    (tmp_path / "a.jpg").write_bytes(data(landscape().resize((3000, 4000))))
    scans.has_text(str(tmp_path / "a.jpg"))
    began = time.perf_counter()
    for _ in range(5):
        assert not scans.has_text(str(tmp_path / "a.jpg"))
    assert (time.perf_counter() - began) / 5 < 1  # about .1 s each on an ordinary computer


def test_the_command_line_can_leave_it_out(drive, monkeypatch, capsys):
    drive.put("Downloads/IMG_4001.jpg", data(page(INVOICE)))
    scan.scan(drive.store)
    assert (
        cli.main(["plan", str(drive.root), "--no-scans", "--full"]) in (0, None)
        and "Invoices" not in capsys.readouterr().out
    )
    assert (
        cli.main(["plan", str(drive.root), "--scans", "--full"]) in (0, None) and "Invoices" in capsys.readouterr().out
    )
