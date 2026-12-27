"""How the computer is doing. The computers here are made up, but for one test that asks the real one."""

import json
import os
import sys
import time

import pytest
from test_server import page  # noqa: F401

from gmst import cli, health, work

GB, DAY = health.GB, health.DAY
WELL = {"at": 1e9, "system": "win32", "drives": [{"path": "C:\\", "free": 400 * GB, "total": 1000 * GB, "main": True}],
        "disks": [{"name": "Quick SSD", "failing": False, "used": 3, "spare": 100, "least": 10, "errors": 0, "heat": 41, "hours": 1200}],
        "memory": {"total": 32 * GB, "free": 16 * GB, "promised": 20 * GB, "limit": 48 * GB}, "programs": [{"pid": 4, "name": "browser", "memory": GB, "age": 90}],
        "starts": [{"name": "Clock", "on": True, "gone": False}], "restart": {"up": 3 * DAY, "wanted": False}, "guards": {"Virus protection": "good", "The firewall": "good"},
        "path": {"gone": [], "several": {}}, "before": []}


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


@pytest.mark.parametrize("other, says", [({"failing": True}, "act"), ({"spare": 5}, "act"), ({"errors": 2}, "act"), ({"used": 85}, "look"), ({"heat": 80}, "look"), ({"used": 60}, "good")])
def test_a_drive_that_wears_out(other, says):
    assert disk(**other) == says


def test_a_drive_that_says_nothing_is_not_called_good():
    assert level(disks=[{"name": "Old one"}])["Drives"] == "unknown" and level(disks=None)["Drives"] == "unknown"


def test_the_health_page_of_a_drive():
    page_ = bytearray(512)
    page_[0], page_[1:3], page_[3], page_[4], page_[5] = 4, (273 + 50).to_bytes(2, "little"), 90, 10, 7
    page_[128:144], page_[160:176] = (5000).to_bytes(16, "little"), (3).to_bytes(16, "little")
    assert health.smart(bytes(page_)) == {"failing": True, "used": 7, "spare": 90, "least": 10, "errors": 3, "heat": 50, "hours": 5000}
    page_[0] = 2  # only warm
    assert not health.smart(bytes(page_))["failing"]


@pytest.mark.parametrize("free, total, main, says", [(30, 1000, False, "act"), (8, 60, True, "act"), (8, 60, False, "good"), (60, 1000, False, "look"), (300, 4000, False, "good"), (400, 1000, True, "good")])
def test_room(free, total, main, says):
    assert drive(free, total, main) == says


def test_a_drive_that_fills_up_fast_says_when():
    before = [{"day": "x", "at": 1e9 - 10 * DAY, "free": {"C:\\": 600 * GB}}]
    [x] = [x for x in health.judge(WELL | {"before": before}) if x["area"] == "Room"]
    assert x["level"] == "look" and "in the last 10 days, it is full in about 20 days" in x["says"]
    for calm in ([{"day": "x", "at": 1e9 - 2 * DAY, "free": {"C:\\": 600 * GB}}], [{"day": "x", "at": 1e9 - 10 * DAY, "free": {"C:\\": 300 * GB}}], [{"day": "x", "at": 1e9 - 10 * DAY, "free": {}}]):
        assert drive(400, before=calm) == "good"


def test_memory():
    assert level(memory={"total": 32 * GB, "free": 20 * GB, "promised": 47 * GB, "limit": 48 * GB})["Memory"] == "act"  # much is free, and still nothing can start
    assert level(memory={"total": 32 * GB, "free": 2 * GB})["Memory"] == "look" and level(memory={"total": 32 * GB, "free": GB})["Memory"] == "act"
    assert level(memory=None)["Memory"] == "unknown"


def test_what_was_left_running():
    left = [{"pid": n, "name": "node", "memory": 90 << 20, "age": 2 * DAY, "alone": True, "folder": "C:\\code\\shop"} for n in range(6)]
    [x] = [x for x in health.judge(WELL | {"programs": left}) if x["area"] == "Programs"]
    assert x["level"] == "look" and x["title"].startswith("6 developer programs still run") and "node (0), 2 days, 90 MB, in C:\\code\\shop" in x["more"]
    assert level(programs=left[:1])["Programs"] == "good" and level(programs=None)["Programs"] == "unknown"


def test_startup():
    many = [{"name": f"Helper {n}", "on": True, "gone": False} for n in range(14)]
    assert level(starts=many)["Start"] == "look" and level(starts=[x | {"on": False} for x in many])["Start"] == "good"
    found = health.judge(WELL | {"starts": [{"name": "Old printer", "on": True, "gone": True}, {"name": "Older", "on": False, "gone": True}]})
    assert [x["more"] for x in found if x["area"] == "Start" and x["level"] == "look"] == [["Old printer"]]


def test_restart_and_protection():
    assert level(restart={"up": DAY, "wanted": True})["Updates"] == "look" and level(restart={"up": 40 * DAY})["Updates"] == "look" and level(restart=None)["Updates"] == "unknown"
    assert level(guards={"Virus protection": "poor"})["Protection"] == "act" and "Protection" not in level(guards=None)


def test_what_needs_doing_comes_first():
    found = health.judge(WELL | {"disks": [WELL["disks"][0] | {"failing": True}], "restart": {"up": DAY, "wanted": True}, "memory": None})
    assert [x["level"] for x in found][:2] == ["act", "look"] and found[-1]["level"] == "unknown"


def test_where_commands_come_from(tmp_path):
    one, two, end = tmp_path / "one", tmp_path / "two", ".exe" if os.name == "nt" else ""
    for d in (one, two):
        d.mkdir()
        (d / f"node{end}").write_bytes(b"x")
    (one / f"git{end}").write_bytes(b"x")
    got = health._path({"PATH": os.pathsep.join(map(str, (one, two, one, tmp_path / "gone")))})
    assert got == {"gone": [str(tmp_path / "gone")], "several": {"node": [str(one), str(two)]}}


@pytest.mark.parametrize("line, program", [('"C:\\Program Files\\A b\\a.exe" --quiet', "C:\\Program Files\\A b\\a.exe"), ("C:\\Program Files\\A b\\a.exe /x", "C:\\Program Files\\A b\\a.exe"), ("rundll32 something", "")])
def test_the_program_in_a_startup_line(line, program):
    assert health._target(line) == program


def test_one_that_cannot_be_reached_is_not_called_gone(tmp_path):
    assert health._gone(str(tmp_path / "old.exe")) and not health._gone(str(tmp_path)) and not health._gone("") and not health._gone("tool.exe")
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
    assert {x["area"] for x in found if x["level"] == "unknown"} == {"Memory", "Room"} and any(x["area"] == "Drives" and x["level"] == "good" for x in found)


def test_it_notes_the_room_once_a_day(pc):
    old = [{"day": "2001-01-01", "at": 1.0, "free": {}}, {"day": "x", "at": time.time() - 9 * DAY, "free": {"C:\\": 900 * GB}}]
    work.save("health-past", old)
    health.look()
    found = health.look()["found"]
    past = work.load("health-past")
    assert [x["day"] for x in past] == ["x", time.strftime("%Y-%m-%d")] and "it is full in about" in next(x for x in found if x["area"] == "Room")["says"]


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
