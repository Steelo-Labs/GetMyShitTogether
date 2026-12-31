"""Before and after: the same counts for two versions. All code here is made up."""

import json

import pytest
from made import run, write

from gmst import cli, compare, meaning, work

LONG = "export function rowsOf(report) {\n  const out = [];\n  for (const line of report.split('\\n')) {\n    if (!line.trim() || line.startsWith('#')) continue;\n    const [name, count, place] = line.split(';');\n    out.push({ name: name.trim(), count: Number(count), place: place ?? 'garden' });\n  }\n  return out.sort((a, b) => a.count - b.count || a.name.localeCompare(b.name));\n}\n"
MESSY = {
    "src/index.ts": "import { rowsOf } from './report';\nimport { water } from './water';\nwater(rowsOf('x'));\n",
    "src/report.ts": LONG + "export function old() {\n  return 1;\n}\n",
    "src/water.ts": LONG.replace("export ", "")
    + "export function water(beds) {\n  try {\n    beds.forEach((b) => b.pour());\n  } catch {}\n  return rowsOf(beds);\n}\n",
    "package.json": '{"name": "garden", "private": true}',
}
CLEAN = {
    "src/report.ts": LONG,
    "src/water.ts": "import { rowsOf } from './report';\nexport function water(beds) {\n  beds.forEach((b) => b.pour());\n  return rowsOf(beds);\n}\n",
}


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
    assert (
        (was["unused"], now["unused"]) == (3, 0)
        and was["copied"] >= 9
        and now["copied"] == 0
        and (was["silent"], now["silent"]) == (1, 0)
    )
    assert now["lines"] < was["lines"] and now["read"] < was["read"] and was["files"] == now["files"] == 3
    assert "Worse in none." in compare.verdict(got)


def test_what_became_worse_is_said(garden):
    run(garden, "checkout", "-q", "main")
    got = compare.look(str(garden), "clean", "main")
    assert (
        "Worse: " in compare.verdict(got)
        and "lines that nobody uses" in compare.verdict(got)
        and "Better in 0" in compare.verdict(got)
    )


def test_it_leaves_the_last_look_as_it_was(garden):
    work.find([{"path": str(garden), "version": "main"}], True)
    before = work.load("found")
    compare.look(str(garden))
    assert work.load("found") == before


def test_on_the_command_line(garden, capsys):
    assert cli.main(["compare", str(garden)]) == 0
    said = capsys.readouterr().out
    assert "garden, before and after" in said and "lines that nobody uses" in said and "-100%" in said
    assert (
        cli.main(["compare", str(garden), "--md"]) == 0
        and "| lines that nobody uses | 3 | 0 | -100% |" in capsys.readouterr().out
    )
    assert cli.main(["compare", str(garden), "--from", "main", "--to", "clean", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["before"]["unused"] == 3


@pytest.mark.parametrize(
    "words, says", [(["--from", "clean"], "the same version"), (["--from", "nowhere"], "no version nowhere")]
)
def test_two_versions_are_needed(garden, words, says):
    with pytest.raises(ValueError, match=says):
        compare.look(str(garden), words[1])


def test_how_a_count_changed():
    assert [compare._change(*x) for x in ((0, 0), (0, 3), (200, 100), (1000, 999), (10, 12))] == [
        "the same",
        "3 more",
        "-50%",
        "-0.1%",
        "+20%",
    ]


def test_it_counts_all_of_them_and_not_only_what_a_list_shows(garden, monkeypatch):
    rest = [
        "for (const {0} of beds) {{ if ({0}.dry) pump({0}, {1}); }}",
        "while (tins.length > {1}) {{ tins.pop().{0}(); }}",
    ]  # so that only the function is the same, and not the files
    write(
        garden,
        {
            f"tools/{name}.js": LONG.replace("export ", "")
            + "rowsOf('x');\n"
            + "".join(line.format(f"x{i}", i) + "\n" for i in range(40))
            for name, line in zip("ab", rest)
        },
        "two more",
    )
    whole = compare.look(str(garden))
    assert len(work.find([{"path": str(garden), "version": "HEAD"}], True, remember=False)["helpers"]) == 1
    monkeypatch.setattr(work, "MANY_HELPERS", 0)
    monkeypatch.setattr(work, "MANY_JOBS", 0)
    cut = compare.look(str(garden))
    assert (cut["before"], cut["after"]) == (whole["before"], whole["after"])


def test_it_begins_where_the_branch_left_and_not_where_the_main_line_is_now(garden):
    left = run(garden, "rev-parse", "main")
    run(garden, "checkout", "-q", "main")
    write(garden, {"src/later.ts": LONG}, "later")
    run(garden, "checkout", "-q", "clean")
    assert compare.look(str(garden))["from"] == left


def test_what_was_not_looked_for_is_said(garden, monkeypatch):
    monkeypatch.setattr(meaning, "ready", lambda: False)
    got = compare.look(str(garden))
    assert got["before"]["twice"] is None and "were not looked for" in compare.text(got)


def test_the_name_of_a_folder_is_no_link_on_a_page(garden):
    got = compare.look(str(garden)) | {"name": "shop @team #1 [x](y)"}
    assert compare.text(got, True).startswith("`shop @team #1 [x](y)`")


def test_versions_that_cannot_be_compared_say_what_to_do(garden, tmp_path):
    with pytest.raises(ValueError, match="no version nope"):
        compare.look(str(garden), after="nope")
    run(garden, "checkout", "-q", "--orphan", "other")
    write(garden, {"x.md": "x"}, "x")
    with pytest.raises(ValueError, match="--from VERSION"):
        compare.look(str(garden))
    run(tmp_path, "clone", "-q", "--depth", "1", garden.as_uri(), "part")
    with pytest.raises(ValueError, match="last part of"):
        compare.look(str(tmp_path / "part"))


def test_code_that_grew_is_judged_for_each_thousand_lines():
    counts = dict.fromkeys(compare.ROWS, 0) | {"lines": 10_000, "open": 5_000, "tangle": 40, "hush": 10, "twice": None}
    got = {"before": counts, "after": counts | {"lines": 50_000, "tangle": 150, "hush": 60}, "name": "garden"}
    said = compare.verdict(got)
    assert "It grew by 400%" in said and "Better in 1 of" in said and f"Worse: {compare.ROWS['hush']}." in said
    table = compare.text(got | {"from": "a" * 40, "to": "b" * 40})
    row = next(x for x in table.split("\n") if x.strip().startswith(f"{compare.ROWS['tangle']}, for each"))
    assert row.split()[-3:] == ["4.0", "3.0", "-25%"]
    tested = compare.rates(counts | {"tests": 5_000})
    assert (tested["tangle"], tested["hush"]) == (
        8.0,
        1.0,
    )  # half of it is tests, and no hard function is ever counted there
    # what shrank, or stayed about as big, is judged by the bare counts
    smaller = got | {"after": counts | {"lines": 9_000, "tangle": 39}}
    assert "grew" not in compare.verdict(smaller) and "Worse in none." in compare.verdict(smaller)
