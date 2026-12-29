"""Where does a change go? All repositories here are made up."""

import json
import subprocess

import pytest
from made import run, write

from gmst import context, git, meaning
from gmst.cli import main

pytestmark = pytest.mark.skipif(not git.there(), reason="git is not here")

BEDS = """/** Opens the valve of one bed for so many minutes. */
export function water(bed: string, minutes: number) {
  return open(bed, minutes);
}
"""


@pytest.fixture(params=[True, False], ids=["with the model", "without it"])
def garden(tmp_path, monkeypatch, request):
    monkeypatch.setenv("GMST_HOME", str(tmp_path / "home"))
    if not request.param:
        monkeypatch.setattr(meaning, "ready", lambda: False)
    path = tmp_path / "garden"
    path.mkdir()
    run(path, "init", "-q", "-b", "main")
    others = {
        f"src/{w}.ts": f"export const {w}Price = {n};\n" for n, w in enumerate("rose tulip fern moss oak pine".split())
    }
    write(path, {"src/beds.ts": BEDS, "src/old/tap.ts": "export const a = 1;\n", **others}, "First version")
    write(path, {"src/tap.ts": "export const a = 1;\n"}, "Copy the tap")
    run(path, "rm", "-q", "src/old/tap.ts")
    run(path, "commit", "-qm", "Take the old tap out")
    for n in (2, 3, 4):  # nothing in this file says that it is about frost
        write(
            path,
            {"src/tap.ts": f"export const a = {n};\n", "src/tap.test.ts": f"it('works', () => {n});\n"},
            f"fix(night): keep the hose from freezing in frost, step {n} (#{n})",
        )
    return path


def names(path, question, **kw):
    return [f["path"] for f in context.ask(str(path), question, **kw)["files"]]


def test_by_what_stands_in_the_code(garden):
    got = context.ask(str(garden), "Let people water a bed for ten more minutes")
    first = got["files"][0]
    assert first["path"] == "src/beds.ts" and "minutes" in first["words"]
    assert [(e["name"], e["line"]) for e in first["makes"]] == [("water", 2)]
    assert got["of"] == 9 and not got["shallow"]


def test_by_what_was_changed_before_for_something_like_it(garden):
    got = context.ask(str(garden), "The hose breaks when there is frost")
    assert {f["path"] for f in got["files"][:2]} == {"src/tap.ts", "src/tap.test.ts"}
    one = next(f for f in got["files"] if f["path"] == "src/tap.ts")
    assert one["changes"][0]["said"].startswith("night keep the hose from freezing") and one["along"] == [
        "src/tap.test.ts"
    ]
    assert next(f for f in got["files"] if f["path"] == "src/tap.test.ts")["role"] == "test"


def test_after_a_commit_only_what_is_new_is_read(garden, monkeypatch):
    names(garden, "frost")
    read, asked = git.read, []
    monkeypatch.setattr(context.git, "read", lambda repo, ids: asked.extend(ids) or read(repo, ids))
    assert names(garden, "frost") and not asked
    write(garden, {"src/shed.ts": "export const snowShovel = 1;\n"}, "A shed")
    assert names(garden, "Where is the snow shovel?")[0] == "src/shed.ts"


def test_a_file_that_got_another_name_keeps_its_history(garden):
    run(garden, "mv", "src/tap.ts", "src/pipe.ts")
    run(garden, "commit", "-qm", "Another name")
    assert "src/pipe.ts" in names(garden, "frost in the hose")[:2]
    assert next(p for id_, _, text, p in context.past(str(garden), "HEAD") if "step 2" in text) == [
        "src/tap.test.ts",
        "src/pipe.ts",
    ]


def test_on_the_command_line(garden, capsys, tmp_path):
    assert main(["context", "water", "a", "bed", "--in", str(garden), "--most", "2"]) == 0
    said = capsys.readouterr().out
    assert "1. src/beds.ts" in said and "2-4  water: Opens the valve of one bed" in said and "\n  3. " not in said
    assert "\ufffd" not in said and "DO NOT STOP HERE" in said.split("1. src")[0]  # an agent reads the top, and goes on
    assert main(["context", "water a bed", "--in", str(garden), "--json"]) == 0
    got = json.loads(capsys.readouterr().out)
    assert got["files"][0]["path"] == "src/beds.ts" and "DO NOT STOP HERE" in got["next"]
    assert main(["context", "...", "--in", str(garden)]) == 2
    subprocess.run(["git", "clone", "-q", "--depth", "1", garden.as_uri(), str(tmp_path / "part")], check=True)
    assert main(["context", "water a bed", "--in", str(tmp_path / "part")]) == 0
    assert "git fetch --unshallow" in capsys.readouterr().out


def test_what_a_change_says_about_itself():
    text = (
        "feat(beds)!: water at night (#12)\n\nSee https://a.example/1 for #11\nCloses: #3\nCo-authored-by: A <a@b.c>\n"
    )
    assert context.said(text).split() == "beds water at night See for".split()
    for text in ("Fixes the login timeout on slow networks", "Ref counting for textures", "Closes the menu"):
        assert context.said(text) == text


def test_what_nobody_ever_spoke_of_has_no_answer(garden, capsys, monkeypatch):
    monkeypatch.setattr(meaning, "ready", lambda: False)
    assert not names(garden, "xylophone quux")
    assert main(["context", "xylophone quux", "--in", str(garden)]) == 1
    assert "Nothing here speaks of this" in capsys.readouterr().out
    main(["context", "xylophone quux", "--in", str(garden), "--json"])
    assert json.loads(capsys.readouterr().out)["next"] == context.NOTHING
    for f in context.ask(str(garden), "frost")["files"]:  # and each file in an answer has its reason
        assert f["words"] or f["makes"] or f["changes"] or f["along"], f["path"]


def test_another_folder_of_the_same_repository_reads_nothing_again(garden, tmp_path, monkeypatch):
    names(garden, "frost")
    run(garden, "worktree", "add", "-q", str(tmp_path / "other"))
    read, asked = git.read, []
    monkeypatch.setattr(context.git, "read", lambda repo, ids: asked.extend(ids) or read(repo, ids))
    assert names(tmp_path / "other", "frost") and not asked
