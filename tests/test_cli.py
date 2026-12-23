"""The command line, start to finish."""

import pytest

from gmst.cli import main


def test_scan_plan_apply_undo(drive, capsys, monkeypatch):
    drive.put("Downloads/a.jpg", b"1" * 300)
    drive.put("Desktop/a (1).jpg", b"1" * 300)
    before, root = drive.files(), str(drive.root)
    assert main(["plan", root]) == 2 and "Scan first" in capsys.readouterr().err
    assert main(["scan", root]) == 0 and "1 extra copies" in capsys.readouterr().out
    assert main(["leave", root, "Desktop"]) == 0 and "  Desktop" in capsys.readouterr().out
    assert main(["apply", root, "--yes"]) == 2  # the plan is out of date
    assert main(["leave", root, "Desktop", "--forget"]) == 0 and "No folder" in capsys.readouterr().out
    assert main(["plan", root, "--full"]) == 0 and "_Duplicates/Desktop/a (1).jpg" in capsys.readouterr().out
    monkeypatch.setattr("builtins.input", lambda _: "no")
    assert main(["apply", root]) == 0 and drive.files() == before
    assert main(["apply", root, "--yes"]) == 0 and drive.files() != before
    assert main(["runs", root]) == 0
    assert main(["undo", root]) == 0
    assert {k: v for k, v in drive.files().items() if "manifest" not in k} == before
    assert main(["undo", root]) == 2


@pytest.mark.parametrize("cmd", ["scan", "plan", "apply", "undo"])
def test_a_wrong_folder_is_a_message_not_a_crash(cmd, tmp_path, capsys):
    assert main([cmd, str(tmp_path / "none")]) == 2
    assert "no folder" in capsys.readouterr().err
