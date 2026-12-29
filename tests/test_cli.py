"""The command line, start to finish."""

import json
import re
from pathlib import Path

import pytest

from gmst import options, tools
from gmst.cli import main


def test_scan_plan_apply_undo(drive, capsys, monkeypatch):
    drive.put("Downloads/a.jpg", b"1" * 300)
    drive.put("Desktop/a (1).jpg", b"1" * 300)
    before, root = drive.files(), str(drive.root)
    assert main(["plan", root]) == 2 and "Scan first" in capsys.readouterr().err
    assert main(["scan", root]) == 0 and "1 extra copies" in capsys.readouterr().out
    assert main(["leave", root, "Desktop"]) == 0 and "  Desktop" in capsys.readouterr().out
    assert main(["apply", root, "--plan", "x"]) == 2  # the plan is out of date
    assert main(["leave", root, "Desktop", "--forget"]) == 0 and "No folder" in capsys.readouterr().out
    assert main(["plan", root, "--full"]) == 0 and "_Duplicates/Desktop/a (1).jpg" in capsys.readouterr().out
    assert main(["apply", root]) == 2 and "Nobody is here" in capsys.readouterr().err  # no terminal, no yes
    monkeypatch.setattr("sys.stdin", type("Terminal", (), {"isatty": lambda self: True})())
    for answer in ("no", "", "y", "yes", "3"):
        monkeypatch.setattr("builtins.input", lambda _, a=answer: a)
        assert main(["apply", root]) == 0 and drive.files() == before
    assert main(["apply", root, "--plan", "another"]) == 2 and drive.files() == before
    assert main(["apply", root, "--dry-run"]) == 0 and "Ready to move 2 files" in capsys.readouterr().out
    assert drive.files() == before and not (drive.root / "_Moved").exists()
    monkeypatch.setattr("builtins.input", lambda _: "2")
    assert main(["apply", root]) == 0 and drive.files() != before
    assert main(["runs", root]) == 0
    monkeypatch.setattr("builtins.input", lambda _: "")
    after = drive.files()
    assert main(["undo", root]) == 0 and drive.files() == after
    monkeypatch.setattr("builtins.input", lambda _: "2")
    assert main(["undo", root]) == 0
    assert {k: v for k, v in drive.files().items() if "manifest" not in k} == before
    assert main(["undo", root]) == 2


@pytest.mark.parametrize("cmd", ["scan", "plan", "apply", "undo"])
def test_a_wrong_folder_is_a_message_not_a_crash(cmd, tmp_path, capsys):
    assert main([cmd, str(tmp_path / "none")]) == 2
    assert "no folder" in capsys.readouterr().err


def test_no_answer_is_a_no(drive, monkeypatch, capsys):
    """On Windows an empty input says that it is a terminal, and then has nothing to read."""
    drive.put("Downloads/a.jpg", "x")
    before = drive.files()
    drive.look()

    class Nobody:
        def isatty(self):
            return True

        def readline(self, *_):
            return ""

    monkeypatch.setattr("sys.stdin", Nobody())
    assert main(["apply", str(drive.root)]) != 0
    assert "Nobody is here" in "".join(capsys.readouterr()) and drive.files() == before


def ask(capsys, *args, code=0):
    """The command for a program: what it answers is one JSON text and nothing else."""
    assert main([*args, "--json"]) == code
    return json.loads(capsys.readouterr().out)


@pytest.fixture
def shop(drive):
    for n in range(3):
        drive.put(f"Downloads/invoice-{n}.pdf", f"%PDF invoice {n}")
    drive.put("Downloads/odd.zzz", "odd")
    drive.put("Work/logo.png", b"L" * 500)
    drive.put("Clients/logo.png", b"L" * 500)
    drive.put("Downloads/logo (1).png", b"L" * 500)
    return drive


def test_a_whole_job_for_a_program(shop, capsys):
    """An agent helps somebody: it reads, decides, asks for a new plan, says yes to that very one, and puts it back."""
    root, before = str(shop.root), shop.files()
    assert ask(capsys, "scan", root)["files"] == 7
    got = ask(capsys, "show", root)
    assert [r["name"] for r in got["in_it"]][0] in ("Work", "Clients", "Downloads") and got["files"] == 7
    assert ask(capsys, "show", root, "Downloads")["in_it"][0]["files"] == 5
    ask(capsys, "plan", root)
    [g] = ask(capsys, "dupes", root)["sets"]
    assert g["set_aside"] == ["Downloads/logo (1).png"] and {g["keep"], *g["stay_too"]} == {
        "Work/logo.png",
        "Clients/logo.png",
    }
    assert ask(capsys, "place", root, "Downloads/odd.zzz", "--in", "archives") == {"files": 1}
    assert ask(capsys, "place", root)["files"] == [{"path": "Downloads/odd.zzz", "folder": "Archives"}]
    main(["plan", root])
    capsys.readouterr()
    assert main(["apply", root, "--json"]) == 2 and "--plan ID" in capsys.readouterr().err
    p = ask(capsys, "plan", root, "--full")
    to = {m["src"]: m["dst"] for m in p["every_move"]}
    assert to["Downloads/odd.zzz"] == "Archives/odd.zzz" and shop.files() == before
    assert ask(capsys, "apply", root, "--plan", p["id"], "--dry-run")["ready"] == p["moves"]
    r = ask(capsys, "apply", root, "--plan", p["id"])
    assert r["moved"] == p["moves"] and shop.files()["Archives/odd.zzz"] == b"odd"
    assert main(["undo", root, "--json"]) == 2 and r["run"] in capsys.readouterr().err
    assert (
        ask(capsys, "runs", root)[0]["run"] == r["run"] and ask(capsys, "undo", root, r["run"])["moved"] == p["moves"]
    )
    assert {k: v for k, v in shop.files().items() if "manifest" not in k} == before


def test_which_copy_stays(shop, capsys):
    root = str(shop.root)
    main(["scan", root])
    main(["dupes", root, "--keep", "Downloads/logo (1).png"])
    capsys.readouterr()
    [g] = ask(capsys, "dupes", root)["sets"]
    assert g["keep"] == "Downloads/logo (1).png" and set(g["set_aside"]) == {"Work/logo.png", "Clients/logo.png"}
    assert ask(capsys, "dupes", root, "--keep", "Work/logo.png", "--keep", str(shop.root / "Clients" / "logo.png"))[
        "sets"
    ][0]["set_aside"] == ["Downloads/logo (1).png"]  # a whole path will do
    was = ask(capsys, "dupes", root)
    assert ask(capsys, "dupes", root, "--keep-in", "Downloads")["sets"][0]["keep"] == "Downloads/logo (1).png"
    assert ask(capsys, "dupes", root, "--back") == was
    assert (
        main(["dupes", root, "--back"]) == 2
        and main(["dupes", root, "--keep", "Work/none.png"]) == 2
        and main(["dupes", root, "--keep-in", "Nowhere"]) == 2
    )
    assert ask(capsys, "dupes", root, "--find", "nothing")["sets"] == []


def test_back_leaves_what_was_chosen_since(drive, capsys):
    """Taking back a rule for a folder is not taking back what a person said about one file after it."""
    for n in range(3):
        drive.put(f"Desktop/a{n}.txt", f"text {n}" * 40)
        drive.put(f"Downloads/a{n}.txt", f"text {n}" * 40)
    root = str(drive.root)
    main(["scan", root])
    main(["plan", root])
    first = main(["dupes", root, "--keep", "Downloads/a2.txt"])
    capsys.readouterr()
    was = ask(capsys, "dupes", root)["sets"]
    assert first == 0 and main(["dupes", root, "--keep-in", "Desktop"]) == 0
    assert main(["plan", root]) == 0
    capsys.readouterr()
    plan = ask(capsys, "plan", root)["id"]
    assert main(["place", root, "Downloads/a0.txt", "--stay"]) == 0
    assert main(["apply", root, "--plan", plan]) == 2  # that was another plan
    main(["plan", root])
    capsys.readouterr()
    plan = ask(capsys, "plan", root)["id"]
    assert main(["dupes", root, "--keep", "Downloads/a1.txt"]) == 0 and main(["apply", root, "--plan", plan]) == 2
    assert main(["dupes", root, "--back"]) == 0 and "2 sets stay as now" in capsys.readouterr().err
    now = {s["keep"]: s for s in ask(capsys, "dupes", root)["sets"]}
    assert now["Desktop/a0.txt"]["stay_too"] == ["Downloads/a0.txt"] and "Downloads/a1.txt" in now
    assert now["Downloads/a2.txt"] == next(s for s in was if s["keep"] == "Downloads/a2.txt")


def test_a_program_gets_all_of_it(drive, capsys):
    for n in range(25):
        drive.put(f"Downloads/setup{n}.exe", f"{n}" * 300)
    drive.put("Downloads/notes.txt", "about the garden")
    root = str(drive.root)
    main(["scan", root])
    main(["plan", root])
    capsys.readouterr()
    for g in ask(capsys, "clear", root)["groups"]:
        assert len(g["items"]) == g["n"] > 20
    capsys.readouterr()
    assert main(["apply", root, "--dry-run"]) == 0
    drive.put("Downloads/notes.txt", "about the garden and the pond")
    assert main(["apply", root, "--dry-run"]) == 1 and main(["apply", root, "--dry-run", "--json"]) == 1


def test_a_whole_drive_in_a_command_to_copy():
    """The Command Prompt knows no single quotes, and takes a \\ before the last quote as a part of the word."""
    assert tools.quoted("E:\\") == "E:/" and tools.quoted("E:\\my files\\") == '"E:\\my files/"'


def test_where_a_file_goes(shop, capsys):
    root = str(shop.root)
    main(["scan", root])
    assert main(["place", root]) == 2 and "Make a plan first" in capsys.readouterr().err
    main(["plan", root])
    assert main(["place", root, "Downloads/odd.zzz"]) == 2 and "Say where it goes" in capsys.readouterr().err
    assert (
        main(["place", root, "Downloads/odd.zzz", "--in", "Tax and pay"]) == 0
        and main(["place", root, "Downloads/odd.zzz", "--back"]) == 0
    )  # its path ends in the year
    capsys.readouterr()
    assert (
        main(["place", root, "Downloads/odd.zzz", "--in", "Nowhere"]) == 2
        and "It has: Documents" in capsys.readouterr().err
    )
    assert (
        main(["place", root, "Downloads/gone.zzz", "--stay"]) == 2
        and main(["place", root, str(shop.root.parent / "x"), "--stay"]) == 2
    )
    capsys.readouterr()
    assert ask(capsys, "place", root, "Downloads", "--stay")["files"] >= 3  # all in it that would move
    main(["plan", root])
    capsys.readouterr()
    assert "Downloads/odd.zzz" not in shop.moves()
    assert ask(capsys, "place", root, "Downloads", "--back")["files"] >= 3 and ask(capsys, "place", root)["files"] == []


def test_how_to_sort(shop, capsys):
    root = str(shop.root)
    assert ask(capsys, "settings", root)["scans"] is True
    got = ask(capsys, "settings", root, "scans=off", "scope=loose")
    assert (got["scans"], got["scope"], got["split"]) == (False, "loose", True)
    for bad in ("scans=maybe", "scope=some", "colour=red", "scans", "model_url=http://example.org/v1"):
        assert main(["settings", root, bad]) == 2, bad
    assert main(["settings", root]) == 0 and "scans=off" in capsys.readouterr().out


def test_the_folders_that_it_made_up(drive, capsys):
    for n in range(45):
        drive.put(f"Downloads/WhatsApp Image 2024-07-12 at 14.{n:02}.11.jpeg", f"photo {n}", when=1_780_000_000)
    root = str(drive.root)
    main(["scan", root])
    main(["plan", root])
    capsys.readouterr()
    d = ask(capsys, "folders", root)
    groups = [g for f in d["folders"] for g in f["groups"]]
    assert groups and {r["id"] for r in d["recipes"]} == {"everyday", "photographer"}
    ask(capsys, "folders", root, "--name", f"{groups[0]['key']}=By the sea")
    main(["plan", root])
    assert any("By the sea" in to for to in drive.moves().values())
    capsys.readouterr()
    ask(capsys, "folders", root, "--flat", groups[0]["key"])
    main(["plan", root])
    assert not any("By the sea" in to for to in drive.moves().values())
    assert main(["folders", root, "--name", "x"]) == 2 and main(["folders", root, "--flat", "nothing"]) == 2


def test_the_help_knows_every_command(capsys):
    with pytest.raises(SystemExit) as e:
        main(["--help"])
    out = capsys.readouterr().out
    assert e.value.code == 0 and max(map(len, out.split("\n"))) < 140
    named = {name for some in options.HELP.values() for name in some}
    with pytest.raises(SystemExit):
        main(["scann"])
    assert "Do you mean scan?" in capsys.readouterr().err
    for name in named:
        with pytest.raises(SystemExit) as e:
            main([name, "--help"])
        assert e.value.code == 0 and f"usage: gmst {name}" in capsys.readouterr().out
    source = Path(options.__file__).read_text(encoding="utf-8")
    assert set(re.findall(r'add_parser\(\s*"([a-z]+)"', source)) == named


@pytest.mark.parametrize("name", [n for title, some in options.HELP.items() for n in some if n not in ("ui", "keep")])
def test_every_command_speaks_to_programs(name, capsys):
    with pytest.raises(SystemExit):
        main([name, "--help"])
    assert "--json" in capsys.readouterr().out
