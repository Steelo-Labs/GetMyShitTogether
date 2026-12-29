"""Before and after: the same counts for two versions. All code here is made up."""

import json
import subprocess

import pytest

from gmst import cli, compare, work

GIT = ["git", "-c", "user.name=a", "-c", "user.email=a@b.c", "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false"]
LONG = "export function rowsOf(report) {\n  const out = [];\n  for (const line of report.split('\\n')) {\n    if (!line.trim() || line.startsWith('#')) continue;\n    const [name, count, place] = line.split(';');\n    out.push({ name: name.trim(), count: Number(count), place: place ?? 'garden' });\n  }\n  return out.sort((a, b) => a.count - b.count || a.name.localeCompare(b.name));\n}\n"
MESSY = {"src/index.ts": "import { rowsOf } from './report';\nimport { water } from './water';\nwater(rowsOf('x'));\n", "src/report.ts": LONG + "export function old() {\n  return 1;\n}\n",
         "src/water.ts": LONG.replace("export ", "") + "export function water(beds) {\n  try {\n    beds.forEach((b) => b.pour());\n  } catch {}\n  return rowsOf(beds);\n}\n", "package.json": '{"name": "garden", "private": true}'}
CLEAN = {"src/report.ts": LONG, "src/water.ts": "import { rowsOf } from './report';\nexport function water(beds) {\n  beds.forEach((b) => b.pour());\n  return rowsOf(beds);\n}\n"}


def run(path, *words):
    return subprocess.run([*GIT, *words], cwd=path, check=True, capture_output=True, text=True).stdout.strip()


def write(path, files, said):
    for name, text in files.items():
        (path / name).parent.mkdir(parents=True, exist_ok=True)
        (path / name).write_bytes(text.encode())
    run(path, "add", "-A")
    run(path, "commit", "-qm", said)


@pytest.fixture
def garden(tmp_path, monkeypatch):
    monkeypatch.setenv("GMST_HOME", str(tmp_path / "home"))
    path = tmp_path / "garden"
    path.mkdir()
    run(path, "init", "-q", "-b", "main")
    write(path, MESSY, "messy")
    run(path, "checkout", "-q", "-b", "clean")
    write(path, CLEAN, "clean")
    return path


def test_a_clean_up_shows_in_every_count_it_touched(garden):
    got = compare.look(str(garden))
    was, now = got["before"], got["after"]
    assert (was["unused"], now["unused"]) == (3, 0) and was["copied"] >= 9 and now["copied"] == 0 and (was["silent"], now["silent"]) == (1, 0)
    assert now["lines"] < was["lines"] and now["read"] < was["read"] and was["files"] == now["files"] == 3
    assert "Worse in none." in compare.verdict(got)


def test_what_became_worse_is_said(garden):
    run(garden, "checkout", "-q", "main")
    got = compare.look(str(garden), "clean", "main")
    assert "Worse: " in compare.verdict(got) and "lines that nobody uses" in compare.verdict(got) and "Better in 0" in compare.verdict(got)


def test_it_leaves_the_last_look_as_it_was(garden):
    work.find([{"path": str(garden), "version": "main"}], True)
    before = work.load("found")
    compare.look(str(garden))
    assert work.load("found") == before


def test_on_the_command_line(garden, capsys):
    assert cli.main(["compare", str(garden)]) == 0
    said = capsys.readouterr().out
    assert "garden, before and after" in said and "lines that nobody uses" in said and "-100%" in said
    assert cli.main(["compare", str(garden), "--md"]) == 0 and "| lines that nobody uses | 3 | 0 | -100% |" in capsys.readouterr().out
    assert cli.main(["compare", str(garden), "--from", "main", "--to", "clean", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["before"]["unused"] == 3


@pytest.mark.parametrize("words, says", [(["--from", "clean"], "the same version"), (["--from", "nowhere"], "no version nowhere")])
def test_two_versions_are_needed(garden, words, says):
    with pytest.raises(ValueError, match=says):
        compare.look(str(garden), words[1])


def test_how_a_count_changed():
    assert [compare._change(*x) for x in ((0, 0), (0, 3), (200, 100), (1000, 999), (10, 12))] == ["the same", "3 more", "-50%", "-0.1%", "+20%"]
