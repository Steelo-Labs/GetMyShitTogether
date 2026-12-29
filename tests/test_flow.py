"""What the page draws while files move: it must show what happened, not what was planned."""

from test_server import page  # noqa: F401

from gmst import flow, plan, scan


def test_files_are_gathered_into_lanes():
    f = flow.Flow(
        [
            ("Downloads/a.jpg", "_Duplicates/Downloads/a.jpg", 5, 1),
            ("Downloads/b.jpg", "Media/Photos/2020/b.jpg", 9, 1),
            ("Desktop/c.jpg", "Media/Photos/2021/c.jpg", 1, 1),
            ("Downloads/d.jpg", "Media/Photos/2021/d.jpg", 2, 1),
        ]
    )
    assert [(x["from"], x["to"], x["kind"], x["n"], x["bytes"]) for x in f.lanes] == [
        ("Downloads", "_Duplicates", "photo", 1, 5),
        ("Downloads", "Media/Photos", "photo", 2, 11),
        ("Desktop", "Media/Photos", "photo", 1, 1),
    ]
    f.went("Downloads/b.jpg", True)
    f.went("Downloads/d.jpg", False)
    assert f.done == [0, 1, 0] and f.stayed == [0, 1, 0]


def test_hundreds_of_folders_still_make_a_short_list():
    f = flow.Flow((f"client {i}/a{i}.jpg", f"Media/Photos/{i}.jpg", 1, 1) for i in range(300))
    assert len({x["from"] for x in f.lanes}) == 10 and sum(x["n"] for x in f.lanes) == 300


def test_a_file_that_stays_does_not_arrive(drive, page):
    drive.put("Downloads/IMG_20200101_1.jpg", b"1" * 300)
    drive.put("Downloads/IMG_20200102_2.jpg", b"2" * 300)
    before = drive.files()
    page("/api/open", {"path": str(drive.root)})
    assert page.job("scan")["state"] == "done"
    drive.put("Downloads/IMG_20200101_1.jpg", b"changed")
    done = page.yes()
    assert done["result"]["moved"] == 1
    assert sum(done["arrived"]) == 1 and sum(done["stayed"]) == 1
    run = page("/api/runs")[1]["runs"][0]["run"]
    back = page.job("undo", {"run": run, "files": 1})
    trip = page("/api/trip")[1]
    assert sum(back["arrived"]) == 1 and trip["back"] and trip["tiles"] is None
    assert [(x["from"], x["to"]) for x in trip["lanes"]] == [("Media/Photos", "Downloads")]
    assert set(drive.files()) == set(before)


def test_a_move_is_not_called_a_failure_when_the_check_after_it_breaks(drive, page, monkeypatch):
    drive.put("Downloads/IMG_20200101_1.jpg", b"1" * 300)
    page("/api/open", {"path": str(drive.root)})
    page.job("scan")

    def broken(*_):
        raise OSError("gone")

    monkeypatch.setattr(scan, "follow", broken)
    done = page.yes()
    assert done["state"] == "done" and done["result"]["moved"] == 1
    assert page("/api/state")[1]["scan"] is None  # so the page asks for a new scan


def test_a_block_tells_what_is_in_it_and_where_it_goes(drive):
    drive.put("Downloads/IMG_20200101_1.jpg", b"1" * 300)
    drive.put("Downloads/old/IMG_20210101_2.jpg", b"2" * 500)
    drive.put("Downloads/song.mp3", b"3" * 100)
    drive.look()
    d = plan.peek(drive.store, "Downloads", kind="photo")
    assert d["n"] == 2 and d["bytes"] == 800 and d["files"][0]["path"].endswith("_2.jpg")
    assert {g["place"] for g in d["goes"]} == {"Media/Photos"}
    assert plan.peek(drive.store, "Downloads", kind="photo", direct=True)["n"] == 1
    there = plan.peek(drive.store, "Media/Photos", mode="after", kind="photo")
    assert there["n"] == 2 and there["goes"][0]["place"].startswith("Downloads")


def test_the_scan_reports_the_map_while_it_grows(drive):
    drive.put("Downloads/a.jpg", b"1" * 300)
    drive.put("Music/b.mp3", b"2" * 100)
    told = []
    scan.scan(drive.store, lambda **kw: told.append(kw))
    assert all(set(t) >= {"now", "kind", "bytes", "n"} for kw in told for t in kw.get("found", []))
    assert any("found" in kw for kw in told)
