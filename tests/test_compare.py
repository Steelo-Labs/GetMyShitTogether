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


def _sized(counts: dict) -> dict:
    """With the lines that each count is made in, as if all of it were TypeScript."""
    size = {"all": counts["lines"], "tests": counts["tests"], "product": counts["lines"] - counts["tests"]}
    return counts | {
        "in": {k: size[part] for k, (part, _) in compare._COUNTED_IN.items()},
        "product": {".ts": size["product"]},
    }


COUNTS = dict.fromkeys(compare.ROWS, 0) | {"lines": 10_000, "tests": 4_000, "open": 5_000, "twice": None}


def _judged(before: dict, after: dict) -> tuple[str, str]:
    got = {
        "before": _sized(COUNTS | before),
        "after": _sized(COUNTS | before | after),
        "name": "garden",
        "from": "a" * 40,
        "to": "b" * 40,
    }
    return compare.verdict(got), compare.text(got)


def _row(table: str, what: str) -> list[str]:
    return next(x for x in table.split("\n") if x.strip().startswith(f"{compare.ROWS[what]}, for each")).split()


def test_code_that_grew_is_judged_for_each_thousand_lines():
    said, table = _judged({"tests": 0, "tangle": 40, "hush": 10}, {"lines": 50_000, "tangle": 150, "hush": 60})
    assert "Better in 1 of" in said and f"Worse: {compare.ROWS['hush']}." in said and "goes by each 1,000 lines" in said
    assert _row(table, "tangle")[-3:] == ["4.00", "3.00", "-25%"]


def test_what_shrank_goes_by_the_bare_count_though_its_tests_grew():
    said, table = _judged({"unused": 100, "tangle": 20}, {"lines": 11_500, "tests": 7_000, "unused": 80, "tangle": 16})
    assert "Better in 2 of" in said and "Worse in none." in said
    assert f"{compare.ROWS['tangle']}, for each" not in table


def test_tests_that_are_off_are_weighed_against_the_tests():
    said, _ = _judged({"off": 10}, {"lines": 13_000, "off": 12})  # the program grew, its tests did not
    assert "Better in 0 of" in said and f"Worse: {compare.ROWS['off']}." in said


@pytest.mark.parametrize("lines, errors", [((100_000, 111_000), (0, 4)), ((30_000, 33_100), (3, 4))])
def test_a_small_rise_is_not_rounded_away(lines, errors):
    said, table = _judged(
        {"lines": lines[0], "tests": 0, "silent": errors[0]}, {"lines": lines[1], "silent": errors[1]}
    )
    assert f"Worse: {compare.ROWS['silent']}." in said
    assert _row(table, "silent")[-1] == ("new" if not errors[0] else "+21%")


def test_a_project_without_tests_or_code_can_be_compared():
    assert "Worse in none." not in _judged({"lines": 0, "tests": 0}, {"lines": 100, "silent": 1})[0]
    assert _judged({"tests": 0}, {"tests": 500, "off": 1})[0].count("switched off") == 1


def test_what_only_tests_use_is_a_row_of_its_own(garden):
    run(garden, "checkout", "-q", "main")
    write(garden, {"tests/old.test.ts": "import { old } from '../src/report';\ntest('old', () => old());\n"}, "a test")
    now = compare.look(str(garden), "main~1", "main")["after"]
    assert (now["unused"], now["tested"]) == (0, 3)


def test_beside_public_projects_each_count_by_itself(garden, capsys):
    run(garden, "checkout", "-q", "main")
    got = compare.beside(str(garden))
    rows = {x["what"]: x for x in got["rows"]}
    assert list(rows) == list(compare.BESIDE) and all(x["small"] for x in rows.values()) and not got["unread"]
    # 3 unused lines and an error that nobody hears of in some 30 lines: worse than all of them. Its files are tiny: better than all
    assert rows["silent"]["better"] == 0 and rows["open"]["better"] == rows["open"]["of"] == 39
    assert cli.main(["compare", str(garden), "--public"]) == 0
    said = capsys.readouterr().out
    assert "0 of 39" in said and "39 of 39" in said and "Begin with: " in said and "It is small" in said
    assert cli.main(["compare", str(garden), "--public", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["rows"][0]["of"] == 39


def test_beside_looks_at_one_version(garden, capsys):
    assert cli.main(["compare", str(garden), "--public", "--from", "main"]) == 2
    assert "leave out --from" in capsys.readouterr().err


def test_the_public_counts_are_whole():
    kept = compare._others()
    assert list(kept["rates"]) == list(compare.BESIDE)
    assert all(len(v) == 39 and v == sorted(v) and v[0] >= 0 for v in kept["rates"].values())


GO = "package main\n" + "".join(
    f"\nfunc step{i}(a int) error {{\n\tif err := pour(a); err != nil {{\n\t}}\n\treturn nil\n}}\n" for i in range(12)
)
PYTHON = (
    "def pour(beds):\n    try:\n        beds.wet()\n    except Exception:\n        pass\n\n\ndef old():\n    return 1\n"
)


@pytest.fixture
def shed(tmp_path, monkeypatch):
    monkeypatch.setenv("GMST_HOME", str(tmp_path / "home"))
    path = tmp_path / "shed"
    path.mkdir()
    run(path, "init", "-q", "-b", "main")
    return path


def test_what_a_language_cannot_say_is_left_out_and_named(shed):
    write(shed, {"main.go": GO}, "go")
    got = compare.beside(str(shed))
    assert [x["what"] for x in got["rows"]] == ["copied", "tangle", "hush"]
    said = compare.beside_text(got)
    assert "Not in it: .go, 100% of the code outside of tests." in said
    assert all(compare.ROWS[k] in said for k in ("unused", "tested", "silent", "open"))


def test_code_that_is_not_read_does_not_thin_a_count(shed):
    write(shed, {"water.py": PYTHON, "run.py": "from water import pour\n\npour([])\n"}, "python")
    alone = {x["what"]: x["mine"] for x in compare.beside(str(shed))["rows"]}
    write(shed, {"main.go": GO, "more.go": GO.replace("step", "walk"), "go.sh": "echo 1\n"}, "and go")
    got = compare.beside(str(shed))
    mixed = {x["what"]: x["mine"] for x in got["rows"]}
    assert alone["unused"] > 0 and alone["silent"] > 0
    assert [mixed[k] for k in ("unused", "tested", "silent", "open")] == [
        alone[k] for k in ("unused", "tested", "silent", "open")
    ]
    assert [x["in"] for x in got["unread"]] == [[".go"]]  # one line of shell is not worth a word


def _beside(monkeypatch, counts: dict) -> dict:
    monkeypatch.setattr(compare.git, "commit", lambda *_: "a" * 40)
    monkeypatch.setattr(compare, "_counts", lambda *_: _sized(COUNTS | counts))
    monkeypatch.setattr(compare.drop, "Version", lambda *_: None)
    return compare.beside("garden")


def test_little_code_beside_many_tests_is_said(monkeypatch):
    said = compare.beside_text(_beside(monkeypatch, {"lines": 9_000, "tests": 8_500, "silent": 1}))
    where = next(x for x in said.split("\n") if "a long way" in x)
    assert "There is little code to count these in" in where and compare.ROWS["silent"] in where
    assert compare.ROWS["copied"] not in where  # that one is counted in the tests too
    assert "a long way" not in compare.beside_text(_beside(monkeypatch, {}))


def test_the_place_beside_the_others(monkeypatch):
    others = {k: [float(x) for x in range(1, 40)] for k in compare.BESIDE}
    monkeypatch.setattr(compare, "_others", lambda: {"at": "1 May 2026", "rates": others})
    # 6,000 lines outside of tests: 60 are 10 for each 1,000, and 186 are 31
    got = _beside(monkeypatch, {"unused": 60, "tangle": 186, "open": 0})
    rows = {x["what"]: x for x in got["rows"]}
    assert "open" not in rows and rows["unused"]["middle"] == 20
    assert (rows["unused"]["better"], rows["unused"]["same"]) == (29, 1) and rows["tangle"]["better"] == 8
    said = compare.beside_text(got, md=True)
    assert f"| {compare.ROWS['unused']}, for each 1,000 lines | 29 of 39, level with 1 | 10.00 | 20.00 |" in said
    assert f"Begin with: {compare.ROWS['tangle']}." in said and said.startswith("`garden`, beside 39")
    assert "in the last quarter in none of them" in compare.beside_text(
        _beside(monkeypatch, {"tangle": 180, "open": 0})
    )
