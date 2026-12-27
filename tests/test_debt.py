"""Code debt: what was left for later. All repositories here are made up."""

import json
import time

import pytest
from test_server import page  # noqa: F401
from test_work import Repo

from gmst import cli, debt, git, tools, work

DAY = 86_400
ONE = '#!/usr/bin/env python\n"""{}"""\nimport sys\n\nprint("watering", sys.argv)\n'


@pytest.fixture
def repo(tmp_path):
    return Repo(tmp_path / "garden")


def look(*repos):
    tools.look([{"path": str(r.root), "version": "HEAD"} for r in repos])
    return work.load("debt")


def paths(some) -> list[str]:
    return [x["path"] for x in some]


# ---- scripts for one job ----

def test_a_script_for_one_job_is_found_until_something_starts_it(repo):
    repo.write({"scripts/backfill-beds.py": ONE.format("Give every bed a number."), "scripts/water.py": ONE.format("Water the beds."), "scripts/fix_labels.py": ONE.format("Mend the labels."),
                "scripts/moles.py": ONE.format("A one-off count of the moles."), "scripts/prefix.py": ONE.format("Put a word before each name."), "db/migrations/migrate-1.py": ONE.format("Make the table."),
                "ci.sh": "python scripts/fix_labels.py\n", "notes.md": "We ran scripts/backfill-beds.py in May.\n"})
    d = look(repo)
    assert paths(d["done"]) == ["scripts/backfill-beds.py", "scripts/moles.py"]
    assert d["done"][0]["why"] == "Its name has “backfill”" and d["done"][0]["docs"] == 1 and d["done"][1]["why"] == "It says “one-off”"


def test_a_new_script_is_left_alone(repo):
    repo.n = int(time.time()) - 1_700_000_000 - 3 * DAY  # made-up commits are of 2023 otherwise
    repo.write({"scripts/backfill-beds.py": ONE.format("Give every bed a number.")})
    assert not look(repo)["done"]


@pytest.mark.parametrize("name, one", [("fix_unawaited_v2", True), ("migrateUsers", True), ("report-2024-05-01", True), ("issue-120", True), ("prefix", False), ("fixtures", False), ("deploy", False), ("patchwork", False), ("top-2000", False)])
def test_names_of_scripts_for_one_job(name, one):
    e = {"kind": "tool", "calls": [], "hooks": [], "used": {}, "last": 1, "times": 1, "path": f"scripts/{name}.py", "does": "", "words": {}}
    assert bool(debt.once(e, 1e9)) is one
    assert not debt.once(e | {"used": {"away": 1}}, 1e9) and not debt.once(e | {"calls": ["npm run x"]}, 1e9) and not debt.once(e | {"times": 9}, 1e9)


def test_a_script_that_another_repository_starts_is_in_use(repo, tmp_path):
    shop = Repo(tmp_path / "shop")
    repo.write({"scripts/backfill-beds.py": ONE.format("Give every bed a number."), "scripts/backfill-pots.py": ONE.format("Give every pot a number."), "scripts/run.py": ONE.format("A one-off run.")})
    shop.write({"nightly.sh": "python ../garden/scripts/backfill-beds.py\npython ..\\\\garden\\\\scripts\\\\run.py\n", "scripts/backfill-pots.py": ONE.format("Give every pot of the shop a number.") + "# another one\n", "go.sh": "python scripts/backfill-pots.py\n"})
    d = look(repo, shop)
    assert [(x["repo"], x["path"]) for x in d["done"]] == [(0, "scripts/backfill-pots.py")]  # the shop starts its own one of that name


def test_the_same_in_repeated_code(repo, tmp_path):
    from test_work import COUNT
    shop = Repo(tmp_path / "shop")
    repo.write({"scripts/count.py": COUNT, "scripts/count_old.py": COUNT + "\n# old\n"})
    shop.write({"nightly.sh": "python ../garden/scripts/count.py\n", "read.md": "See ../garden/scripts/count_old.py\n"})
    work.find([{"path": str(r.root), "version": "HEAD"} for r in (repo, shop)])
    used = {f["path"]: f["used"] for f in work.load("found")["files"]}
    assert used["scripts/count.py"] == {"away": 1} and used["scripts/count_old.py"] == {}


def test_a_file_beside_it_takes_it_in(repo):
    wanted = work._wanted(["scripts/beds.helpers.ts", "lib/paint.ts", "scripts/paint.ts"])
    assert work._mentions("scripts/beds.ts", 'import { a } from "./beds.helpers";\nimport { b } from "../lib/paint";\n', ".ts", wanted) == {"scripts/beds.helpers.ts", "lib/paint.ts"}
    assert work._mentions("scripts/beds.ts", 'const paint = "paint";\n', ".ts", wanted) == set()


# ---- tests that never run ----

@pytest.mark.parametrize("ext, text, found", [
    (".ts", 'it.skip("waters", () => {});', [[1, "off", "waters"]]), (".ts", "  describe.only('beds', () => {", [[1, "only", "beds"]]), (".js", 'xit("mows", () => {})', [[1, "off", "mows"]]), (".ts", "test.skip(\n  'rakes',\n", [[1, "off", "rakes"]]),
    (".ts", 'it.skip("quotes `this` one", f)', [[1, "off", "quotes `this` one"]]), (".ts", 'test.each([1])("a", f)', []), (".ts", "it.skipIf(!there)('a', f)", []), (".ts", "test.skip(isLinux, 'not here')", []), (".ts", 'context.skip("no other system")', []),
    (".ts", "const run = live ? it.skip : it;", []), (".ts", '// it.skip("old", f)', []), (".ts", "const a = `it.skip('x', f)`;", []), (".ts", 'rows.skip("a")', []), (".ts", 'unit.only("a")', []),
    (".py", "@pytest.mark.skip(reason='later')\ndef test_mow():\n", [[1, "off", "test_mow"]]), (".py", "@unittest.skip\nclass TestBeds:\n", [[1, "off", "TestBeds"]]), (".py", "@pytest.mark.skipif(os.name == 'nt')\ndef test_a():\n", []), (".py", "    pytest.skip('no water')\n", []),
    (".dart", "test('mows', () {\n  mow();\n}, skip: 'needs grass');\n", [[3, "off", "mows"]]), (".dart", "test('mows', () {}, skip: !there);", []), (".dart", "list.skip(1)", []), (".dart", "test('a', () {}, solo: true);", [[1, "only", "a"]]),
    (".go", 'func TestMow(t *testing.T) {\n\tt.Skip("later")\n}\n', [[1, "off", "TestMow"]]), (".go", "func TestMow(t *testing.T) {\n\tif short {\n\t\tt.Skip()\n", []),
    (".kt", '@Ignore("later")\n@Test\nfun mows() {', [[1, "off", "mows"]]), (".java", "@Disabled\nvoid mows() {", [[1, "off", "mows"]]), (".java", "@DisabledOnOs(WINDOWS)\nvoid mows() {", []), (".cs", '[Fact(Skip = "later")]\npublic void Mows() {', [[1, "off", "Mows"]]),
    (".rs", "#[ignore]\nfn mows() {", [[1, "off", "mows"]]), (".rb", "xit 'mows' do", [[1, "off", "mows"]]), (".sh", "skip: true", [])])
def test_a_test_that_is_switched_off(ext, text, found):
    assert debt.switched(text, ext) == found


# ---- notes, quiet checks, busy files ----

@pytest.mark.parametrize("ext, text, found", [
    (".ts", "a();\n  // TODO(rake): mow the lawn */\n", [[2, "TODO", "mow the lawn"]]), (".py", "# FIXME wet feet", [[1, "FIXME", "wet feet"]]), (".ts", "/* HACK: tape */", [[1, "HACK", "tape"]]), (".ts", " * @todo\n * TODO: rake", [[2, "TODO", "rake"]]), (".ts", "run(); // TODO rake", [[1, "TODO", "rake"]]),
    (".ts", "const TODO = 1;", []), (".ts", "'planning/TODO.md'", []), (".ts", "// the TODO list", []), (".ts", "// TODO-list of the garden", []), (".ts", "// XXX", []), (".ts", "# TODO no comment here", []), (".py", 'url = "http://a//TODO x"', [])])
def test_a_note_for_later(ext, text, found):
    assert debt.later(text, ext) == found


def test_quiet_checks_and_busy_files(repo, monkeypatch):
    repo.write({"src/big.ts": "/* eslint-disable */\n" + "a();\n" * 400, "src/loud.ts": "// eslint-disable-next-line x\na(); // @ts-ignore\n", "src/calm.ts": "b();\n" * 400, "src/made.ts": "// @generated by a program\n// @ts-ignore\n" + "a();\n" * 400})
    for n in range(8):
        repo.write({"src/big.ts": "/* eslint-disable */\n" + f"a({n});\n" * 400, "src/made.ts": f"// @generated by a program {n}\n// @ts-ignore\n" + "a();\n" * 400})
    d = look(repo)
    assert [(x["path"], x["n"], x["whole"]) for x in d["hush"]] == [("src/big.ts", 1, True), ("src/loud.ts", 2, False)]
    assert [(x["path"], x["year"], x["lines"]) for x in d["busy"]] == [("src/big.ts", 9, 401)] and d["count"] == {"done": 0, "off": 0, "busy": 1, "later": 0, "hush": 3}


def test_a_commit_about_everything_says_nothing_of_one_file(repo):
    repo.write({f"src/{n}.ts": f"a{n}();\n" for n in range(70)})
    repo.write({"src/1.ts": "b();\n"})
    past = git.story(str(repo.root), "HEAD")
    assert past["src/1.ts"][1] == 2 and past["src/1.ts"][4] == 1 and past["src/2.ts"][4] == 0


def test_how_deep():
    assert debt.deep("a\n" * 20) == 0 and debt.deep("a\n    b\n        c\n            d\n" * 5) == 3 and debt.deep("") == 0


def test_a_part_of_the_history_is_said(repo, tmp_path):
    repo.write({"a.py": "# TODO rake\n"})
    repo.write({"a.py": "# TODO rake the lawn\n"})
    assert not look(repo)["repos"][0]["shallow"]
    (repo.root / ".git/shallow").write_text(git.ask(str(repo.root), "rev-parse", "HEAD"))
    assert look(repo)["repos"][0]["shallow"]


# ---- the result ----

def test_it_says_whether_there_is_more(repo):
    repo.write({"a.py": "# TODO rake\n"})
    assert look(repo)["before"] is None
    past = work.load("debt-past")
    past[0] |= {"day": "x", "at": time.time() - 9 * DAY}
    work.save("debt-past", past)
    repo.write({"a.py": "# TODO rake\n# FIXME mow\n"})
    look(repo)
    d = look(repo)
    assert d["before"]["count"]["later"] == 1 and d["count"]["later"] == 2 and len(work.load("debt-past")) == 2


def test_the_command(repo, capsys, tmp_path):
    repo.write({"a.py": "# FIXME mow\n", "tests/a.test.ts": 'it.only("waters", f)\n'})
    assert cli.main(["debt"]) == 2 and "gmst debt" in capsys.readouterr().err
    assert cli.main(["debt", str(repo.root)]) == 0
    out = capsys.readouterr().out
    assert "only this one runs waters" in out and "line 1: FIXME mow" in out and "Nothing was changed" in out
    assert cli.main(["debt", "--json"]) == 0 and json.loads(capsys.readouterr().out)["count"]["later"] == 1


def test_the_page(repo, page):
    assert page("/api/debt")[1]["found"] is None
    repo.write({"a.py": "# FIXME mow\n"})
    page("/api/repos", {"add": str(repo.root)})
    assert page.job("debt")["state"] == "done"
    assert paths(page("/api/debt")[1]["found"]["later"]) == ["a.py"]
