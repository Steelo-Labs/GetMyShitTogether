"""How the computer is doing. The computers here are made up, but for one test that asks the real one."""

import json
import os
import sqlite3
import subprocess
import sys
import time

import pytest
from test_server import page  # noqa: F401

from gmst import cli, health, work

GB, DAY = health.GB, health.DAY
WELL = {
    "at": 1e9,
    "system": "win32",
    "drives": [{"path": "C:\\", "free": 400 * GB, "total": 1000 * GB, "main": True}],
    "disks": [
        {
            "name": "Quick SSD",
            "failing": False,
            "used": 3,
            "spare": 100,
            "least": 10,
            "errors": 0,
            "heat": 41,
            "hours": 1200,
        }
    ],
    "memory": {"total": 32 * GB, "free": 16 * GB, "promised": 20 * GB, "limit": 48 * GB},
    "programs": [{"pid": 4, "name": "browser", "memory": GB, "age": 90}],
    "starts": [{"name": "Clock", "on": True, "gone": False}],
    "restart": {"up": 3 * DAY, "wanted": False},
    "guards": {"Virus protection": "good", "The firewall": "good"},
    "path": {"gone": [], "several": {}},
    "before": [],
}


def level(**other) -> dict[str, str]:
    """The worst level of each area."""
    out = {}
    for x in reversed(health.judge(WELL | other)):
        out[x["area"]] = x["level"]
    return out


def disk(**other) -> str:
    return level(disks=[WELL["disks"][0] | other])["Drives"]


def drive(free, total=1000, main=False, **more) -> str:
    return level(drives=[{"path": "C:\\", "free": free * GB, "total": total * GB, "main": main}], **more)["Room"]


def test_a_computer_that_is_well():
    assert set(level().values()) == {"good"}


@pytest.mark.parametrize(
    "other, says",
    [
        ({"failing": True}, "act"),
        ({"spare": 5}, "act"),
        ({"errors": 2}, "look"),
        ({"used": 85}, "look"),
        ({"heat": 80}, "look"),
        ({"used": 60}, "good"),
    ],
)
def test_a_drive_that_wears_out(other, says):
    assert disk(**other) == says


def test_a_drive_that_says_nothing_is_not_called_good():
    assert level(disks=[{"name": "Old one"}])["Drives"] == "unknown" and level(disks=None)["Drives"] == "unknown"


def test_the_health_page_of_a_drive():
    page_ = bytearray(512)
    page_[0], page_[1:3], page_[3], page_[4], page_[5] = 4, (273 + 50).to_bytes(2, "little"), 90, 10, 7
    page_[128:144], page_[160:176] = (5000).to_bytes(16, "little"), (3).to_bytes(16, "little")
    assert health.smart(bytes(page_)) == {
        "failing": True,
        "used": 7,
        "spare": 90,
        "least": 10,
        "errors": 3,
        "heat": 50,
        "hours": 5000,
    }
    page_[0] = 2  # only warm
    assert not health.smart(bytes(page_))["failing"]


@pytest.mark.parametrize(
    "free, total, main, says",
    [
        (30, 1000, False, "act"),
        (8, 60, True, "act"),
        (9, 20, True, "good"),
        (8, 60, False, "good"),
        (60, 1000, False, "look"),
        (300, 4000, False, "good"),
        (400, 1000, True, "good"),
    ],
)
def test_room(free, total, main, says):
    assert drive(free, total, main) == says


def notes(*free, total=1000) -> list[dict]:
    """One note every other day, the last one two days ago."""
    return [
        {"day": str(n), "at": 1e9 - 2 * DAY * n, "free": {f"C:\\ {total * GB}": x * GB}}
        for n, x in zip(range(len(free), 0, -1), free)
    ]


def test_a_drive_that_fills_up_fast_says_when():
    before = notes(650, 600, 550, 500, 450)
    [x] = [x for x in health.judge(WELL | {"before": before}) if x["area"] == "Room"]
    assert x["level"] == "look" and "in the last 10 days, it is full in about 20 days" in x["says"]
    calm = (
        notes(400, 400, 400, 700, 700),
        notes(600, 500),
        notes(650, 600, 550, 500, 450, total=4000),
        notes(300, 300, 350, 400, 400),
    )  # one big copy, too few notes, another drive, more room
    assert [drive(400, before=b) for b in calm] == ["good"] * 4
    assert drive(800, before=notes(990, 950, 910, 870, 830)) == "good"  # much is free


def test_memory():
    assert (
        level(memory={"total": 32 * GB, "free": 20 * GB, "promised": 47 * GB, "limit": 48 * GB})["Memory"] == "act"
    )  # much is free, and still nothing can start
    assert (
        level(memory={"total": 32 * GB, "free": 2 * GB})["Memory"] == "look"
        and level(memory={"total": 32 * GB, "free": GB})["Memory"] == "act"
    )
    assert level(memory=None)["Memory"] == "unknown"


def test_what_was_left_running():
    left = [
        {"pid": n, "name": "node", "memory": 90 << 20, "age": 2 * DAY, "alone": True, "folder": "C:\\code\\shop"}
        for n in range(6)
    ]
    [x] = [x for x in health.judge(WELL | {"programs": left}) if x["area"] == "Programs"]
    assert (
        x["level"] == "look"
        and x["title"].startswith("6 developer programs still run")
        and "node (0), 2 days, 90 MB, in C:\\code\\shop" in x["more"]
    )
    assert level(programs=left[:1])["Programs"] == "good" and level(programs=None)["Programs"] == "unknown"


def test_startup():
    many = [{"name": f"Helper {n}", "on": True, "gone": False} for n in range(14)]
    assert level(starts=many)["Start"] == "look" and level(starts=[x | {"on": False} for x in many])["Start"] == "good"
    found = health.judge(
        WELL
        | {"starts": [{"name": "Old printer", "on": True, "gone": True}, {"name": "Older", "on": False, "gone": True}]}
    )
    assert [x["more"] for x in found if x["area"] == "Start" and x["level"] == "look"] == [["Old printer"]]


def test_restart_and_protection():
    assert (
        level(restart={"up": DAY, "wanted": True})["Updates"] == "look"
        and level(restart={"up": 40 * DAY})["Updates"] == "look"
        and level(restart=None)["Updates"] == "unknown"
    )
    assert level(guards={"Virus protection": "poor"})["Protection"] == "act"
    for silent in (None, {"Virus protection": "unknown", "The firewall": "good"}):
        assert "unknown" in [x["level"] for x in health.judge(WELL | {"guards": silent}) if x["area"] == "Protection"]
    assert "Protection" not in level(guards=None, system="linux")


def test_what_needs_doing_comes_first():
    found = health.judge(
        WELL | {"disks": [WELL["disks"][0] | {"failing": True}], "restart": {"up": DAY, "wanted": True}, "memory": None}
    )
    assert [x["level"] for x in found][:2] == ["act", "look"] and found[-1]["level"] == "unknown"


def test_where_commands_come_from(tmp_path):
    one, two, end = tmp_path / "one", tmp_path / "two", ".exe" if os.name == "nt" else ""
    for d in (one, two):
        d.mkdir()
        (d / f"node{end}").write_bytes(b"x")
    (one / f"git{end}").write_bytes(b"x")
    got = health._path({"PATH": os.pathsep.join(map(str, (one, two, one, tmp_path / "gone")))})
    assert got == {"gone": [str(tmp_path / "gone")], "several": {"node": [str(one), str(two)]}}


@pytest.mark.parametrize(
    "line, program",
    [
        ('"C:\\Program Files\\A b\\a.exe" --quiet', "C:\\Program Files\\A b\\a.exe"),
        ("C:\\Program Files\\A b\\a.exe /x", "C:\\Program Files\\A b\\a.exe"),
        ("rundll32 something", ""),
    ],
)
def test_the_program_in_a_startup_line(line, program):
    assert health._target(line) == program


def test_one_that_cannot_be_reached_is_not_called_gone(tmp_path):
    assert (
        health._gone(str(tmp_path / "old.exe"))
        and not health._gone(str(tmp_path))
        and not health._gone("")
        and not health._gone("tool.exe")
    )
    assert not health._gone("\\\\server\\share\\a.exe")
    if os.name == "nt":
        assert not health._gone("Q:\\stick\\a.exe")  # its drive is not there now


@pytest.fixture
def pc(tmp_path, monkeypatch):
    monkeypatch.setenv("GMST_HOME", str(tmp_path / "home"))
    for name in ("drives", "disks", "memory", "programs", "starts", "restart", "guards", "path"):
        monkeypatch.setattr(health, f"_{name}", lambda name=name: WELL[name])


def test_a_question_that_fails_does_not_hide_the_others(pc, monkeypatch):
    def broken():
        raise RuntimeError("no such thing here")

    monkeypatch.setattr(health, "_memory", broken)
    monkeypatch.setattr(health, "_drives", broken)
    found = health.look()["found"]
    assert {x["area"] for x in found if x["level"] == "unknown"} == {"Memory", "Room"} and any(
        x["area"] == "Drives" and x["level"] == "good" for x in found
    )


def test_it_notes_the_room_once_a_day(pc):
    old = [
        {"day": "2001-01-01", "at": 1.0, "free": {}},
        *(
            {"day": f"x{n}", "at": time.time() - n * DAY, "free": {f"C:\\ {1000 * GB}": (400 + 40 * n) * GB}}
            for n in (9, 6, 3)
        ),
    ]
    work.save("health-past", old)
    health.look()
    found = health.look()["found"]
    past = work.load("health-past")
    assert [x["day"] for x in past] == ["x9", "x6", "x3", time.strftime("%Y-%m-%d")] and "it is full in about" in next(
        x for x in found if x["area"] == "Room"
    )["says"]


@pytest.mark.parametrize("error", [OSError, sqlite3.OperationalError])
def test_a_full_drive_still_gets_its_answer(pc, monkeypatch, capsys, error):
    def full(*_):
        raise error("database or disk is full")

    monkeypatch.setattr(work, "save", full)
    assert cli.main(["pc"]) == 0 and "Quick SSD reports no problem" in capsys.readouterr().out


def test_an_old_read_error_is_no_news():
    disks = [WELL["disks"][0] | {"errors": 3}]
    assert level(disks=disks, before=[{"at": 1, "free": {}, "errors": {"Quick SSD": 3}}])["Drives"] == "look"
    assert level(disks=disks, before=[{"at": 1, "free": {}, "errors": {"Quick SSD": 1}}])["Drives"] == "act"


@pytest.mark.parametrize(
    "line, gb",
    [
        ("C:\\pagefile.sys 8192 40960", 40),
        ("?:\\pagefile.sys", 24),
        ("C:\\pagefile.sys 0 0", 24),
        ("C:\\pagefile.sys 1024 999999", 101),
        ("", 0),
    ],
)
def test_the_page_file_grows(line, gb):
    room = type("Room", (), {"total": 1000 * GB, "free": 100 * GB})
    assert round(health._grows(line, 8 * GB, lambda _: room) / GB) == gb


@pytest.mark.parametrize(
    "mounts, sealed",
    [
        ("/dev/sda2 / ext4 rw,relatime 0 0", False),
        ("composefs / overlay ro,relatime 0 0", True),
        ("none / composefs ro 0 0", True),
        ("rootfs / rootfs rw 0 0\n/dev/sda2 / btrfs rw 0 0", False),
        ("/dev/sda2 / btrfs ro 0 0", True),
        ("", False),
    ],
)
def test_a_system_that_runs_from_a_picture(tmp_path, mounts, sealed):
    (tmp_path / "mounts").write_text(mounts + "\n/dev/sdb1 /home ext4 ro 0 0\n")
    assert health._sealed(str(tmp_path / "mounts")) is sealed and not health._sealed(str(tmp_path / "none"))


@pytest.mark.parametrize(
    "group, wanted",
    [
        ("0::/system.slice/shop.service", True),
        ("0::/user.slice/user-1000.slice/user@1000.service/app.slice/shop.service", True),
        ("0::/user.slice/user-1000.slice/session-2.scope", False),
        (
            "0::/user.slice/user-1000.slice/user@1000.service/app.slice/app-org.gnome.Terminal.slice/vte-spawn-1.scope",
            False,
        ),
        ("0::/user.slice/user-1000.slice/user@1000.service/app.slice/app-code@1.service", False),
        ("0::/", False),
    ],
)
def test_a_service_was_not_forgotten(group, wanted):
    assert health._service(group) is wanted


def test_a_mac_helper_was_not_forgotten():
    assert health._agent("org.example.shop") and not any(
        map(health._agent, ("", "0", "application.com.apple.Terminal.1.2"))
    )


@pytest.mark.skipif(sys.platform == "win32", reason="Windows starts and ends programs another way")
def test_one_whose_starter_ended_is_found(monkeypatch):
    psutil = pytest.importorskip("psutil")
    pid = int(subprocess.run(["sh", "-c", "sleep 60 >/dev/null 2>&1 & echo $!"], capture_output=True, text=True).stdout)
    p = psutil.Process(pid)
    try:
        for service in (False, True):  # the test itself may run in a service
            for ask in ("_service", "_agent"):
                monkeypatch.setattr(health, ask, lambda _, service=service: service)
            assert health._alone(p) is not service
        assert not health._alone(psutil.Process())  # what started this one is still there
    finally:
        p.kill()


def test_a_mac_says_what_it_does_not_count():
    [x] = [x for x in health.judge(WELL | {"system": "darwin"}) if x["area"] == "Start"]
    assert x["title"] == "1 background helper starts with the computer" and "are not counted" in x["says"]


def test_the_command(pc, capsys):
    assert cli.main(["pc"]) == 0
    assert "FINE" in (out := capsys.readouterr().out) and "Quick SSD reports no problem" in out
    assert cli.main(["pc", "--json"]) == 0 and json.loads(capsys.readouterr().out)["found"]


def test_the_page(pc, page):
    assert page("/api/health") == (200, {"found": None})
    assert page.job("health")["state"] == "done"
    assert {x["level"] for x in page("/api/health")[1]["found"]} == {"good"}


def test_this_very_computer(tmp_path, monkeypatch):
    """Whatever it is, every question gets an answer or an honest “could not be told”, and no command of a program is kept."""
    pytest.importorskip("psutil")
    monkeypatch.setenv("GMST_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(health, "FORGOTTEN", 0)
    found = health.look()["found"]
    assert {"Room", "Drives", "Memory", "Programs", "Start", "Updates"} <= {x["area"] for x in found}
    assert not [x for x in found if x["area"] in ("Room", "Memory", "Programs", "Updates") and x["level"] == "unknown"]
    assert all(set(p) <= {"pid", "name", "memory", "age", "alone", "folder"} for p in health._programs())
    if sys.platform == "win32":
        assert health._memory()["limit"] >= health._memory()["promised"] > 0
