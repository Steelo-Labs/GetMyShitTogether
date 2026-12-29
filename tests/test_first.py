"""Where to begin: what stands out at a first glance, and what to do first about the code."""

import json
import os
import subprocess
import time
from collections import namedtuple

import pytest

from gmst import cli, first, server, work

Usage = namedtuple("Usage", "total used free")
SAME = "def total(items):\n    out = 0\n    for item in items:\n        if item.price > 0 and item.count > 0:\n            out += item.price * item.count\n        elif item.gift:\n            out += 1\n    return round(out, 2)\n\n\ndef names(items):\n    found = []\n    for item in items:\n        if item.name and item.name not in found:\n            found.append(item.name.strip().lower())\n    return sorted(found)\n"


def repo(path, files=None, days=0):
    path.mkdir(parents=True)
    git = ["git", "-c", "user.name=a", "-c", "user.email=a@b.c", "-c", "commit.gpgsign=false"]
    subprocess.run([*git, "init", "-q"], cwd=path, check=True)
    for name, text in (files or {"a.py": "print(1)\n"}).items():
        (path / name).parent.mkdir(parents=True, exist_ok=True)
        (path / name).write_text(text, encoding="utf-8")
    subprocess.run([*git, "add", "."], cwd=path, check=True)
    subprocess.run([*git, "commit", "-qm", "x"], cwd=path, check=True)
    at = time.time() - days * 86_400
    for name in ("logs/HEAD", "HEAD"):
        os.utime(path / ".git" / name, (at, at))
    return path


@pytest.fixture
def computer(tmp_path, monkeypatch):
    """A made-up computer, so that nothing of the real one is looked at."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("GMST_HOME", str(tmp_path / "gmst"))
    monkeypatch.setattr(first.Path, "home", classmethod(lambda c: home))
    monkeypatch.setattr(first.P, "drives", lambda: [])
    look = first.near
    monkeypatch.setattr(first, "near", lambda places=None, long=60: look(places or [str(home)], long))
    return home


def test_it_finds_the_repositories_the_last_used_first(computer):
    repo(computer / "code" / "old", days=400)
    repo(computer / "code" / "new", days=1)
    repo(computer / "node_modules" / "not-mine")
    repo(computer / ".hidden" / "not-mine")
    repo(computer / "a" / "b" / "c" / "too-deep")
    assert [r["name"] for r in first.near()] == ["new", "old"]


def test_it_stops_when_it_takes_too_long(computer):
    repo(computer / "code")
    assert first.near(long=-1) == []


def test_a_glance_says_what_stands_out(computer, monkeypatch):
    use = {
        "E:\\": Usage(1000 * 2**30, 960 * 2**30, 40 * 2**30),
        "F:\\": Usage(8000 * 2**30, 7400 * 2**30, 600 * 2**30),
        "G:\\": Usage(1000 * 2**30, 500 * 2**30, 500 * 2**30),
    }
    monkeypatch.setattr(first.P, "drives", lambda: list(use))
    monkeypatch.setattr(first.shutil, "disk_usage", use.get)
    (computer / "Downloads").mkdir()
    for i in range(first.MESSY):
        (computer / "Downloads" / f"{i}.pdf").write_bytes(b"x")
    (computer / "Desktop").mkdir()
    (computer / "Desktop" / "one.txt").write_bytes(b"x")
    repo(computer / "shop")
    found = first.glance()
    assert [(x["number"], x["go"]["to"]) for x in found] == [
        ("1", "code"),
        ("96%", "place"),
        (str(first.MESSY), "place"),
        ("?", "pc"),
    ]
    assert (
        found[1]["go"]["path"] == "E:\\" and "40 GB left" in found[1]["says"]
    )  # F: has room enough, whatever its share


def test_a_calm_computer_is_not_made_to_look_bad(computer):
    work.save("health", {"at": time.time(), "found": [{"level": "good", "title": "All well"}]})
    assert first.glance() == []


def test_what_needs_somebody_now_comes_first(computer):
    repo(computer / "shop")
    work.save("health", {"at": time.time(), "found": [{"level": "act", "title": "A drive may fail"}]})
    assert [x["go"]["to"] for x in first.glance()] == ["pc", "code"]
    assert first.glance()[0]["says"] == "A drive may fail."


def messy(computer):
    return repo(
        computer / "shop",
        {
            "scripts/one.py": SAME + "\n\nprint(total([]), names([]))\n",
            "scripts/two.py": SAME + "\n\nprint(names([]), total([]))\n",
            "web/cart.test.js": "test.only('adds', () => { expect(1).toBe(1); });\ntest('takes', () => { expect(2).toBe(2); });\n",
            "web/cart.js": "export function read(a) {\n  try {\n    return JSON.parse(a);\n  } catch (e) {}\n}\n",
        },
    )


def test_one_look_fills_every_area_and_says_what_is_first(computer):
    path = messy(computer)
    first.everything([{"path": str(path), "version": "HEAD"}], False)
    d = first.code()
    assert all(work.load(k) for k in ("found", "debt", "tools")) and d["missing"] == []
    assert [c["kind"] for c in d["cards"]][:3] == ["off", "silent", "same"]
    assert d["cards"][0]["number"] == "1" and d["cards"][0]["go"] == ["debt", "off"]
    assert first.glance()[0]["title"] == d["cards"][0]["title"]


def test_it_says_what_was_not_looked_for_yet(computer):
    path = messy(computer)
    assert first.code() == {"repos": [], "at": 0, "cards": [], "missing": ["same", "debt"], "files": 0}
    work.find([{"path": str(path), "version": "HEAD"}], False)
    assert first.code()["missing"] == ["debt"]


def test_every_command_it_names_is_there(computer, capsys):
    path = messy(computer)
    assert cli.main(["first", str(path), "--json"]) == 0
    cards = json.loads(capsys.readouterr().out)["cards"]
    assert cards
    for c in cards:
        with pytest.raises(SystemExit) as end:
            cli.main([c["run"].split()[1], "--help"])
        assert end.value.code == 0
    capsys.readouterr()
    assert cli.main(["first"]) == 0
    said = capsys.readouterr().out
    assert "YOUR CODE: shop" in said and "gmst job same" in said and "\ufffd" not in said


def test_without_a_look_the_command_names_the_repositories(computer, capsys):
    path = repo(computer / "shop")
    assert cli.main(["first"]) == 0
    said = capsys.readouterr().out
    assert str(path) in said and "gmst first PATH" in said
    assert cli.main(["first", str(computer / "nothing")]) == 2


def test_only_the_repository_that_was_ticked_is_added(computer):
    out = repo(computer / "out")
    repo(out / "in")
    app = server.App()
    assert [r["path"] for r in app.post_repos({"add": str(out), "only": True})["repos"]] == [str(out)]
    assert len(app.post_repos({"add": str(out)})["repos"]) == 2
    assert "found" not in app.get_repos({})


def test_two_looks_at_other_code_are_not_mixed(computer):
    a, b = (
        repo(computer / "a", {"one.py": SAME, "two.py": SAME}),
        repo(computer / "b", {"main.py": "print(1)\n", "src/x.py": "def rust():\n    return 1\n"}),
    )
    from gmst import tools

    work.find([{"path": str(a), "version": "HEAD"}])
    assert [r["name"] for r in first.code()["repos"]] == ["a"]
    tools.look([{"path": str(b), "version": "HEAD"}])
    d = first.code()
    assert (
        [r["name"] for r in d["repos"]] == ["b"]
        and d["missing"] == ["same"]
        and "same" not in {c["kind"] for c in d["cards"]}
    )


def test_one_version_under_two_names_is_the_same_code(computer):
    a = repo(computer / "a", {"one.py": SAME, "two.py": SAME})
    from gmst import tools

    subprocess.run(["git", "branch", "-M", "main"], cwd=a, check=True)
    work.find([{"path": str(a), "version": "main"}])
    tools.look([{"path": str(a), "version": "refs/heads/main"}])
    assert first.code()["missing"] == []


def test_a_repository_that_has_gone_does_not_ask_for_a_new_look_for_ever(computer):
    a, b = repo(computer / "a", {"one.py": SAME, "two.py": SAME}), repo(computer / "b")
    work.save("repos", [{"path": str(p), "version": "HEAD", "versions": ["HEAD"], "on": True} for p in (a, b)])
    b.rename(computer.parent / "moved")
    work.find([{"path": str(a), "version": "HEAD"}])
    assert server.App.get_work(None, {})["old"] is False
