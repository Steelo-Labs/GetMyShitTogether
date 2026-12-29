"""Code debt: what was left for later. All repositories here are made up."""

import json
import time

import pytest
from test_server import page  # noqa: F401
from test_work import Repo

from gmst import cli, debt, git, reports, steps, tools, work

DAY = 86_400
NOW = 1_700_000_000  # the day of the made-up commits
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
    repo.write(
        {
            "scripts/backfill-beds.py": ONE.format("Give every bed a number."),
            "scripts/water.py": ONE.format("Water the beds."),
            "scripts/fix_labels.py": ONE.format("Mend the labels."),
            "scripts/moles.py": ONE.format("A one-off count of the moles."),
            "scripts/prefix.py": ONE.format("Put a word before each name."),
            "db/migrations/migrate-1.py": ONE.format("Make the table."),
            "ci.sh": "python scripts/fix_labels.py\n",
            "notes.md": "We ran scripts/backfill-beds.py in May.\n",
        }
    )
    d = look(repo)
    assert paths(d["done"]) == ["scripts/backfill-beds.py", "scripts/moles.py"]
    assert (
        d["done"][0]["why"] == "Its name has “backfill”"
        and d["done"][0]["docs"] == 1
        and d["done"][1]["why"] == "It says “one-off”"
    )


def test_a_new_script_is_left_alone(repo):
    repo.n = int(time.time()) - NOW - 3 * DAY
    repo.write({"scripts/backfill-beds.py": ONE.format("Give every bed a number.")})
    assert not look(repo)["done"]


@pytest.mark.parametrize(
    "name, one",
    [
        ("fix_unawaited_v2", True),
        ("migrateUsers2", True),
        ("migrateUsers", False),
        ("migrate", False),
        ("lint-fix", False),
        ("fix", False),
        ("purge-cache", False),
        ("convert-images", False),
        ("clean-temp", False),
        ("fix-secret-names", True),
        ("patch-pass2", True),
        ("fix_final", True),
        ("report-2024-05-01", True),
        ("issue-120", True),
        ("prefix", False),
        ("fixtures", False),
        ("deploy", False),
        ("patchwork", False),
        ("top-2000", False),
    ],
)
def test_names_of_scripts_for_one_job(name, one):
    e = {
        "kind": "tool",
        "calls": [],
        "hooks": [],
        "used": {},
        "last": 1,
        "times": 1,
        "path": f"scripts/{name}.py",
        "does": "",
        "words": {},
    }
    assert bool(debt.once(e, 1e9)) is one
    for used in ("away", "data", "code", "ci", "maybe"):
        assert not debt.once(e | {"used": {used: 1}}, 1e9)
    assert bool(debt.once(e | {"used": {"docs": 1, "test": 1, "list": 1}}, 1e9)) is one
    assert not debt.once(e | {"times": 9}, 1e9) and not debt.once(e | {"calls": ["npm run x"]}, 1e9)


@pytest.mark.parametrize(
    "says, one",
    [
        ("A one-off count.", True),
        ("Run this once.", True),
        ("ONE-TIME, read only.", True),
        ("One-time script for the move.", True),
        ("Run once a day from cron.", False),
        ("Run it once after you clone.", False),
        ("Prints the one-time password.", False),
        ("Runs once per bed.", False),
        ("Keeps temporary files small.", False),
    ],
)
def test_what_scripts_for_one_job_say(says, one):
    e = {
        "kind": "tool",
        "calls": [],
        "hooks": [],
        "used": {},
        "last": 1,
        "times": 1,
        "path": "scripts/beds.py",
        "does": says,
        "words": {"made": "migrate all old scripts, a one-off"},
    }
    assert bool(debt.once(e, 1e9)) is one


@pytest.mark.parametrize(
    "file, text",
    [
        ("nightly.bat", "python scripts\\backfill-beds.py\n"),
        ("crontab", "0 1 * * * python scripts/backfill-beds.py\n"),
        ("docker-compose.yml", "services:\n  a:\n    command: python scripts/backfill-beds.py\n"),
        ("app.py", "from scripts.backfill_pots import (\n    pots,  # all of them\n    more as x,\n)\n"),
        ("go.py", "from scripts import (\n    other,\n    backfill_pots,\n)\n"),
    ],
)
def test_whatever_starts_it_counts(repo, file, text):
    repo.write(
        {
            "scripts/backfill-beds.py": ONE.format("Give every bed a number."),
            "old/scripts/backfill-beds.py": ONE.format("Give every old bed a number."),
            "scripts/backfill_pots.py": ONE.format("Pots."),
            file: text,
        }
    )
    assert ("scripts/backfill_pots.py" if file.endswith(".py") else "scripts/backfill-beds.py") not in paths(
        look(repo)["done"]
    )


def test_a_list_of_all_files_is_no_use_of_one(repo):
    many = {f"scripts/tool{n}.py": ONE.format("Water.") for n in range(45)} | {
        "scripts/backfill-beds.py": ONE.format("Give every bed a number.")
    }
    repo.write(many | {"all.json": json.dumps(sorted(many))})
    assert paths(look(repo)["done"]) == ["scripts/backfill-beds.py"]


def test_two_folders_of_one_project(repo, tmp_path):
    a, b = Repo(tmp_path / "shop"), Repo(tmp_path / "shop2")
    for r in (a, b):
        r.write({"scripts/backfill-pots.py": ONE.format("Give every pot a number.")})
    repo.write({"go.sh": "cd /srv/shop && python scripts/backfill-pots.py\n"})
    assert not look(repo, a, b)["done"]


def test_a_script_that_another_repository_starts_is_in_use(repo, tmp_path):
    shop = Repo(tmp_path / "shop")
    repo.write(
        {
            "scripts/backfill-beds.py": ONE.format("Give every bed a number."),
            "scripts/backfill-pots.py": ONE.format("Give every pot a number."),
            "scripts/run.py": ONE.format("A one-off run."),
        }
    )
    shop.write(
        {
            "nightly.sh": "python ../garden/scripts/backfill-beds.py\npython ..\\\\garden\\\\scripts\\\\run.py\n",
            "scripts/backfill-pots.py": ONE.format("Give every pot of the shop a number.") + "# another one\n",
            "go.sh": "python scripts/backfill-pots.py\n",
        }
    )
    d = look(repo, shop)
    assert [(x["repo"], x["path"]) for x in d["done"]] == [
        (0, "scripts/backfill-pots.py")
    ]  # the shop starts its own one of that name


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
    assert work._mentions(
        "scripts/beds.ts", 'import { a } from "./beds.helpers";\nimport { b } from "../lib/paint";\n', ".ts", wanted
    ) == {"scripts/beds.helpers.ts", "lib/paint.ts"}
    assert (
        work._mentions("src/index.ts", 'import { r } from "./report";\n', ".ts", work._wanted(["scripts/report.ts"]))
        == set()
    )  # that is src/report.ts
    assert work._mentions("src/go.sh", "sh ./report.sh\n", ".sh", work._wanted(["scripts/report.sh"])) == {
        "scripts/report.sh"
    }
    assert work._mentions("scripts/beds.ts", 'const paint = "paint";\n', ".ts", wanted) == set()


# ---- tests that never run ----


@pytest.mark.parametrize(
    "ext, text, found",
    [
        (".ts", 'it.skip("waters", () => {});', [[1, "off", "waters"]]),
        (".ts", "  describe.only('beds', () => {", [[1, "only", "beds"]]),
        (".js", 'xit("mows", () => {})', [[1, "off", "mows"]]),
        (".ts", "test.skip(\n  'rakes',\n", [[1, "off", "rakes"]]),
        (".ts", 'it.skip("quotes `this` one", f)', [[1, "off", "quotes `this` one"]]),
        (".ts", 'test.each([1])("a", f)', []),
        (".ts", "it.skipIf(!there)('a', f)", []),
        (".ts", "test.skip(isLinux, 'not here')", []),
        (".ts", 'context.skip("no other system")', []),
        (".ts", "const run = live ? it.skip : it;", []),
        (".ts", '// it.skip("old", f)', []),
        (".ts", "const a = `it.skip('x', f)`;", []),
        (".ts", 'rows.skip("a")', []),
        (".ts", 'unit.only("a")', []),
        (".py", "@pytest.mark.skip(reason='later')\ndef test_mow():\n", [[1, "off", "test_mow"]]),
        (".py", "@unittest.skip\nclass TestBeds:\n", [[1, "off", "TestBeds"]]),
        (".py", "@pytest.mark.skipif(os.name == 'nt')\ndef test_a():\n", []),
        (".py", "    pytest.skip('no water')\n", []),
        (".dart", "test('mows', () {\n  mow();\n}, skip: 'needs grass');\n", [[3, "off", "mows"]]),
        (".dart", "test('mows', () {}, skip: !there);", []),
        (".dart", "list.skip(1)", []),
        (".dart", "test('a', () {}, solo: true);", [[1, "only", "a"]]),
        (".go", 'func TestMow(t *testing.T) {\n\tt.Skip("later")\n}\n', [[1, "off", "TestMow"]]),
        (".go", "func TestMow(t *testing.T) {\n\tif short {\n\t\tt.Skip()\n", []),
        (".kt", '@Ignore("later")\n@Test\nfun mows() {', [[1, "off", "mows"]]),
        (".java", "@Disabled\nvoid mows() {", [[1, "off", "mows"]]),
        (".java", "@DisabledOnOs(WINDOWS)\nvoid mows() {", []),
        (".cs", '[Fact(Skip = "later")]\npublic void Mows() {', [[1, "off", "Mows"]]),
        (".ts", "test.skip(\n  browserName === 'firefox',\n  'later',\n);", []),
        (".ts", "if (!key) {\n  it.skip('pays', f);\n} else {\n  it('pays', f);\n}", []),
        (".ts", "describe('a', () => {\n  it.skip('b', f);", [[2, "off", "b"]]),
        (
            ".dart",
            "group('beds', () {\n  test('a', () {});\n  test('b (', () {}); // don't\n}, skip: 'later');",
            [[4, "off", "beds"]],
        ),
        (".dart", "bake(skip: true);", []),
        (".dart", "testWidgets(name, (t) {}, skip: true);", [[1, "off", ""]]),
        (".py", "if old:\n    @pytest.mark.skip\n    def test_a():", []),
        (".rb", "xit 'mows' do", [[1, "off", "mows"]]),
        (".sh", "skip: true", []),
    ],
)
def test_a_test_that_is_switched_off(ext, text, found):
    assert debt.switched(text, ext) == found


# ---- notes, quiet checks, busy files ----


@pytest.mark.parametrize(
    "ext, text, found",
    [
        (".ts", "a();\n  // TODO(rake): mow the lawn */\n", [[2, "TODO", "mow the lawn"]]),
        (".py", "# FIXME wet feet", [[1, "FIXME", "wet feet"]]),
        (".ts", "/* HACK: tape */", [[1, "HACK", "tape"]]),
        (".ts", " * @todo\n * TODO: rake", [[2, "TODO", "rake"]]),
        (".ts", "run(); // TODO rake", [[1, "TODO", "rake"]]),
        (".ts", "const TODO = 1;", []),
        (".ts", "'planning/TODO.md'", []),
        (".ts", "// the TODO list", []),
        (".ts", "// TODO-list of the garden", []),
        (".ts", "// XXX", []),
        (".ts", "# TODO no comment here", []),
        (".py", 'url = "http://a//TODO x"', []),
    ],
)
def test_a_note_for_later(ext, text, found):
    assert debt.later(text, ext) == found


def test_a_key_in_a_note_is_not_kept():
    got = debt.facts(
        "tests/a.test.ts",
        "// TODO drop password=hunter2secret9\nit.skip('logs in with token=abcd1234efgh', f)\n",
        ".ts",
        tools.hush,
    )
    assert "hunter2" not in str(got) and "abcd1234" not in str(got) and got["later"] and got["off"]


def test_odd_texts_take_no_time():
    began = time.time()
    work._mentions("a.ts", "./" * 40_000 + " " + "../" * 40_000 + "." * 40_000, ".ts", work._wanted(["scripts/a.ts"]))
    debt.switched("it.skip('" + "\\" * 900 + "\n" + "test('" + "\\" * 900 + "\n, skip: true", ".ts")
    debt.switched("it.skip('" + "\\" * 900 + "\n" + "test('" + "\\" * 900 + "\n, skip: true", ".dart")
    work._mentions("a.py", "from a import (" * 3000, ".py", work._wanted(["scripts/a.py"]))
    assert time.time() - began < 3


def test_quiet_for_a_part_of_a_file():
    assert debt.facts("a.ts", "/* eslint-disable */\na();\n/* eslint-enable */\n", ".ts")["hush"] == [1, False]


def test_quiet_checks_and_busy_files(repo):
    repo.n = int(time.time()) - NOW - 9 * DAY  # made-up commits are of 2023 otherwise
    repo.write(
        {
            "src/big.ts": "/* eslint-disable */\n" + "a();\n" * 400,
            "src/loud.ts": "// eslint-disable-next-line x\na(); // @ts-ignore\n",
            "src/calm.ts": "b();\n" * 400,
            "src/made.ts": "// @generated by a program\n// @ts-ignore\n" + "a();\n" * 400,
        }
    )
    for n in range(8):
        repo.write(
            {
                "src/big.ts": "/* eslint-disable */\n" + f"a({n});\n" * 400,
                "src/made.ts": f"// @generated by a program {n}\n// @ts-ignore\n" + "a();\n" * 400,
            }
        )
    d = look(repo)
    assert [(x["path"], x["n"], x["whole"]) for x in d["hush"]] == [("src/big.ts", 1, True), ("src/loud.ts", 2, False)]
    assert [(x["path"], x["year"], x["lines"]) for x in d["busy"]] == [("src/big.ts", 9, 401)] and {
        k: v for k, v in d["count"].items() if v
    } == {"busy": 1, "hush": 3}


def test_what_changed_years_ago_is_not_busy(repo):
    for n in range(9):
        repo.write({"src/big.ts": f"a({n});\n" * 400})
    assert not look(repo)["busy"]


def test_a_file_that_got_another_name_keeps_its_past(repo):
    repo.n = int(time.time()) - NOW - 9 * DAY
    for n in range(9):
        repo.write({"src/big.ts": f"a({n});\n" * 400, "R": f"{n}\n"}, said=f"step {n}")
    repo.git("mv", "src/big.ts", "src/large.ts")
    repo.write({"other.txt": "x\n"}, said="move")
    past = git.story(str(repo.root), "HEAD")
    assert past["src/large.ts"][1:] == [10, "step 0", "move", 10] and "src/big.ts" not in past and past["R"][1] == 9
    assert paths(look(repo)["busy"]) == ["src/large.ts"]


def test_a_commit_about_everything_says_nothing_of_one_file(repo):
    repo.n = int(time.time()) - NOW - 9 * DAY
    repo.write({f"src/{n}.ts": f"a{n}();\n" for n in range(70)})
    repo.write({"src/1.ts": "b();\n"})
    past = git.story(str(repo.root), "HEAD")
    assert past["src/1.ts"][1] == 2 and past["src/1.ts"][4] == 1 and past["src/2.ts"][4] == 0


def test_how_deep():
    assert (
        debt.deep("a\n" * 20) == 0 and debt.deep("a\n    b\n        c\n            d\n" * 5) == 3 and debt.deep("") == 0
    )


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
    assert work.load("repos") == [
        {"path": str(repo.root), "versions": ["HEAD"], "version": "HEAD", "on": True}
    ]  # the app shows it too
    out = capsys.readouterr().out
    assert "only this one runs: waters" in out and "line 1: FIXME mow" in out and "Nothing was changed" in out
    assert cli.main(["debt", "--json"]) == 0 and json.loads(capsys.readouterr().out)["count"]["later"] == 1


def test_one_list_at_a_time_and_why_the_rest_is_in_use(repo, capsys):
    repo.write(
        {
            "pyproject.toml": '[project]\nname = "garden"\n[project.scripts]\ngarden = "garden.main:run"\n',
            "garden/__init__.py": "",
            "garden/main.py": "from garden.beds import Bed\n# FIXME mow\ndef run():\n    kind = input()\n    return getattr(Bed(), f'_as_{kind}')()\n",
            "garden/beds.py": "class Bed:\n    def _as_text(self):\n        return 'bed'\n\n\ndef rake():\n    return 1\n",
        }
    )
    assert cli.main(["debt", str(repo.root), "--only", "unused"]) == 0
    out = capsys.readouterr().out
    listed, spared = out.split("LOOKS UNUSED TO A SEARCH, BUT IS IN USE")
    assert "rake" in listed and "_as_text" not in listed and "_as_text" in spared and "garden/main.py" in spared
    assert "FIXME" not in out and "START HERE" not in out
    with pytest.raises(SystemExit):
        cli.main(["debt", "--only", "weeds"])
    assert "unused" in capsys.readouterr().err


def test_the_page(repo, page):
    assert page("/api/debt")[1]["found"] is None
    repo.write({"a.py": "# FIXME mow\n"})
    page("/api/repos", {"add": str(repo.root)})
    assert page.job("debt")["state"] == "done"
    assert paths(page("/api/debt")[1]["found"]["later"]) == ["a.py"]


def test_the_plan_says_how_long_a_file_is_itself(repo):
    repo.write(
        {
            "package.json": '{"main": "src/index.ts"}',
            "src/index.ts": "import { water } from './beds';\nwater();\n",
            "src/beds.ts": "export function water() {}\nexport function rake() {\n  return 1;\n}\n",
            "src/old.ts": "import { rake } from './beds';\nexport function mow() {\n  return rake();\n}\n",
        }
    )
    d = look(repo)
    [step] = [s for p in steps.make(d, reports.shown(d)) for s in p["steps"] if s["kind"] == "unused"]
    assert step["where"][0][2] == "4 lines, and 3 more that can go with it (rake)" and step["why"].startswith(
        "7 lines, with what can go with it. No other code"
    )
