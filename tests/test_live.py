"""What is shown while the tool is still busy, and the app in its own window."""

import random
import re
import threading
import time

import pytest

from gmst import dupes, scan, server, table, window


def sketch(rows, sizes, seed=None):
    """rows: (number, number above, name). sizes: (folder, kind, bytes). In any order."""
    s, all_ = table.Sketch(), [("d", *r) for r in rows] + [("f", *f) for f in sizes]
    if seed is not None:
        random.Random(seed).shuffle(all_)
    for what, a, b, c in all_:
        if what == "d":
            s.folder(a, b, c.encode("utf-16-le"), 0x10)
        else:
            cell = s.sums.setdefault((a, b), [0, 0])
            cell[0] += c
            cell[1] += 1
        if random.Random(a).random() < 0.3:
            s.blocks()
    return {(*b["now"][:2], b["kind"]): (b["bytes"], b["n"]) for b in s.blocks()}, s


@pytest.mark.parametrize("seed", [None, 1, 2, 3])
def test_the_early_map_is_right_in_whatever_order_the_drive_lists_things(seed):
    rows = [
        (20, 5, "Photos"),
        (21, 20, "Rome"),
        (22, 21, "Day 1"),
        (30, 5, "Windows"),
        (31, 30, "fonts"),
        (40, 5, ".secret"),
    ]
    got, s = sketch(
        rows,
        [
            (22, "photo", 100),
            (21, "photo", 10),
            (20, "video", 5),
            (31, "other", 999),
            (40, "other", 999),
            (5, "document", 1),
        ],
        seed,
    )
    assert got == {
        ("Photos", "Rome", "photo"): (110, 2),
        ("Photos", "", "video"): (5, 1),
        ("", "", "document"): (1, 1),
        ("Windows", "fonts", "system"): (999, 1),
        (".secret", "", "system"): (999, 1),
    }
    assert (s.files, s.bytes) == (6, 2114)


def test_a_project_is_seen_as_one_on_the_early_map():
    got, _ = sketch(
        [(20, 5, "Code"), (21, 20, "site"), (22, 21, ".git"), (23, 21, "src"), (24, 21, "node_modules")],
        [(23, "other", 7), (22, "other", 2), (24, "other", 3)],
    )
    assert got == {("Code", "site", "project"): (12, 3)}


def test_files_whose_folder_is_not_known_yet_are_shown_as_the_rest():
    got, s = sketch([], [(99, "photo", 50)])
    assert got == {("…", "", "photo"): (50, 1)} and s.files == 0


def test_no_bytes_are_lost_when_there_are_more_blocks_than_fit():
    found = {(f"t{i % 9}", f"s{i}", "photo"): [i + 1, 1] for i in range(500)}
    got = table.blocks(found, 40)
    assert sum(b["bytes"] for b in got) == sum(v[0] for v in found.values()) and len(got) <= 50


def test_copies_are_told_as_they_are_found_and_never_taken_back(drive, monkeypatch):
    for i in range(30):
        drive.put(f"Pictures/{i}.jpg", b"%d" % i * 500)
        drive.put(f"Downloads/{i}.jpg", b"%d" % i * 500)
        drive.put(f"Clients/A/{i}.pdf", b"c%d" % i * 500)  # copies in folders with a name stay, so they are not counted
        drive.put(f"Clients/B/{i}.pdf", b"c%d" % i * 500)
    drive.put("Desktop/film.mp4", b"x" * 300_000)
    drive.put("Videos/film.mp4", b"x" * 300_000)
    scan.scan(drive.store)
    monkeypatch.setattr(dupes.time, "monotonic", iter(range(0, 10**9, 100)).__next__)
    told = []
    dupes.find(drive.store, lambda **kw: told.append(kw) if "copies" in kw else None)
    counts = [t["same"] for t in told]
    assert counts == sorted(counts) and counts[-1] == 31 and 0 < counts[0]
    assert sum(b["n"] for b in told[-1]["hatched"]) == 31
    # “Videos” is a better home than “Desktop”.
    assert next(g for g in told[-1]["copies"] if g["kind"] == "video")["keep"] == "Videos/film.mp4"


def test_the_count_is_exact_once_everything_was_gone_through(drive, monkeypatch):
    """The drive's own list gives an estimate first. It may not stay on the screen while the copies are looked for."""
    for i in range(7):
        drive.put(f"Code/app/deep/{i}.js", "x")
    drive.put("Code/app/package.json", "{}")

    class Listed:
        files, list = 3, staticmethod(lambda folder, next_up=(): scan._entries(folder))
        weigh = staticmethod(lambda folder, rel, rebuilt, tick, rooms: (9, 8, 1, []))

    monkeypatch.setattr(scan.table, "can", lambda root: True)
    monkeypatch.setattr(scan.table, "read", lambda *a: Listed)
    job = {}
    out = scan.scan(drive.store, lambda **kw: job.update(kw), quick=True)
    assert (job["files"], job["bytes"]) == (out["files"], out["bytes"]) == (8, 9)


def test_a_first_plan_is_there_before_the_copies_are_looked_for(drive, monkeypatch):
    drive.put("Downloads/a.jpg", b"1" * 300)
    drive.put("Desktop/a (1).jpg", b"1" * 300)
    app, seen = server.App(), {}
    app.root = drive.root
    real = dupes.find

    def find(store, progress, stop):
        seen.update(app.job)
        seen["stale"] = store.get("stale")
        real(store, progress, stop)

    monkeypatch.setattr(server.dupes, "find", find)
    app.post_scan({})
    until = time.time() + 20
    while app.job["state"] == "running" and time.time() < until:
        time.sleep(0.02)
    assert app.job["state"] == "done"
    assert seen["step"] == 2 and seen["draft"]["moves"] == 2 and seen["draft"]["places"][0]["one"]["dst"]
    assert seen["stale"], "a first plan may not be carried out as it is"
    assert not drive.store.get("stale") and app.get_plan({})["dupes"]["n"] == 1


# ---- the window ----


def test_the_page_in_the_window_needs_and_may_reach_nothing_else():
    page = window.page()
    assert "default-src 'none'" in page and "connect-src" not in page
    assert not re.search(r'(?:src|href)="(?!#)[^"]', page) and "\nimport " not in page and "\nexport " not in page


def test_the_window_reaches_only_what_the_page_may_ask_for(drive):
    app = server.App()
    bridge = window.Bridge(app)
    assert bridge.call("get", "state", {})[0] == 200
    assert bridge.call("post", "open", {"path": str(drive.root)})[0] == 200 and app.root == drive.root
    assert bridge.call("get", "nothing", {})[0] == 404
    assert bridge.call("_", "read", {})[0] == 400 and bridge.call("get", "state", "x")[0] == 400
    assert [n for n in dir(bridge) if not n.startswith("_")] == ["call", "folder"]


class Fake:
    def __init__(self):
        self.gone, self.said = threading.Event(), []

    def evaluate_js(self, code):
        self.said.append(code)

    def destroy(self):
        self.gone.set()


def test_closing_during_a_move_finishes_the_file_first():
    app, w = server.App(), Fake()
    app.job = {"state": "running", "name": "apply"}
    assert window._hurry(app, w) is False and window._hurry(app, w) is False
    assert app.stop.is_set() and not w.gone.wait(0.3)
    app.job["state"] = "done"
    assert w.gone.wait(3) and len(w.said) == 1


def test_closing_during_a_scan_just_closes():
    app, w = server.App(), Fake()
    app.job = {"state": "running", "name": "scan"}
    assert window._hurry(app, w) is None and app.stop.is_set() and not w.said


def test_the_window_is_not_offered_without_its_parts(monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "webview", None)
    assert window.can() is False
