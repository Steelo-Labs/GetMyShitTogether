"""Is it here already, and what does a branch add again. All repositories here are made up."""

import json
import subprocess

import pytest

from gmst import added, before, cli, git, keep, meaning, tools, work

pytestmark = pytest.mark.skipif(not git.there(), reason="git is not here")

ROWS = """/** Turns the lines of a seed list into rows. */
export function seedRows(text: string): string[][] {
  const rows: string[][] = [];
  for (const line of text.split("\\n")) {
    if (!line.trim()) continue;
    const cells = line.split(";").map((cell) => cell.trim());
    if (cells.length < 2) throw new Error("too short: " + line);
    rows.push(cells);
  }
  return rows;
}
"""
AGAIN = (
    ROWS.replace("/** Turns the lines of a seed list into rows. */\n", "")
    .replace("seedRows", "readBeds")
    .replace("cells", "parts")
    .replace("cell)", "one)")
    .replace("cell.", "one.")
    .replace("rows", "out")
)
FENCE = """/** How many planks a fence of this length takes. */
export function planks(length: number, wide: number): number {
  return Math.ceil(length / wide);
}
"""
START = {
    "package.json": json.dumps(
        {"name": "garden", "main": "src/index.ts", "scripts": {"frost": "node scripts/frost.js"}}
    ),
    "src/index.ts": "import { seedRows } from './seeds';\nimport { planks } from './fence';\nseedRows('');\nplanks(1, 2);\n",
    "src/seeds.ts": ROWS,
    "src/fence.ts": FENCE,
    "scripts/frost.js": "// Warns of frost in the coming night.\nconsole.log('cold');\n",
}


class Repo:
    def __init__(self, root):
        self.root = root
        root.mkdir()
        self.git("init", "-q", "-b", "main")

    def git(self, *a):
        return subprocess.run(
            [
                "git",
                "-C",
                str(self.root),
                "-c",
                "core.autocrlf=false",
                "-c",
                "maintenance.auto=false",
                "-c",
                "gc.auto=0",
                "-c",
                "user.name=a",
                "-c",
                "user.email=a@example.org",
                *a,
            ],
            check=True,
            capture_output=True,
            text=True,
        ).stdout

    def commit(self, files, gone=()):
        for path, text in files.items():
            p = self.root / path
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(text.encode())
        for path in gone:
            (self.root / path).unlink()
        self.git("add", "-A")
        self.git("commit", "-qm", "more")

    def ask(self, question):
        return before.ask(str(self.root), question)

    def adds(self):
        return added.look(str(self.root), "main")


@pytest.fixture
def words_only(monkeypatch):
    monkeypatch.setattr(meaning, "ready", lambda: False)


@pytest.fixture
def shop(tmp_path, words_only):
    r = Repo(tmp_path / "garden")
    r.commit(START)
    return r


# ---- before ----


def test_one_that_is_here_is_to_be_used(shop):
    got = shop.ask("lines of a seed list into rows")
    assert (got["answer"], got["keep"]["name"], got["keep"]["path"], got["keep"]["line"]) == (
        "use",
        "seedRows",
        "src/seeds.ts",
        2,
    )
    assert got["keep"]["by"] == ["src/index.ts"] and got["keep"]["does"] == "Turns the lines of a seed list into rows."


def test_a_script_comes_with_the_command_that_starts_it(shop):
    got = shop.ask("warns of frost in the coming night")
    assert got["answer"] == "use" and got["keep"]["path"] == "scripts/frost.js" and "frost" in got["keep"]["calls"][0]


def test_nothing_like_it_is_new_and_still_says_what_comes_closest(shop):
    got = shop.ask("play chess against a robot")
    assert got["answer"] == "new" and got["keep"] is None and got["commit"] == shop.git("rev-parse", "HEAD").strip()


def test_two_of_the_same_are_to_be_merged_into_the_one_that_is_used(shop):
    shop.commit({"src/beds.ts": "/** Turns the lines of a seed list into rows. */\n" + AGAIN})
    got = shop.ask("lines of a seed list into rows")
    assert (
        got["answer"] == "merge"
        and got["keep"]["name"] == "seedRows"
        and [e["name"] for e in got["others"]] == ["readBeds"]
    )


def test_two_that_only_sound_alike_are_not_to_be_merged(shop):
    shop.commit(
        {
            "src/beds.ts": "/** Turns the lines of a seed list into rows. */\nexport function plant(at: Date) {\n  while (at.getDay() !== 1) at.setDate(at.getDate() + 1);\n  return new Intl.DateTimeFormat('en').format(at);\n}\n"
        }
    )
    assert shop.ask("lines of a seed list into rows")["answer"] == "use"


def test_after_a_commit_only_what_changed_is_read(shop, monkeypatch):
    shop.ask("rows")
    read, real = [], before._read
    monkeypatch.setattr(before, "_read", lambda path, *a: read.append(path) or real(path, *a))
    shop.commit(
        {"src/water.ts": "/** Opens the tap of the hose. */\nexport function hose() {\n  return open('tap');\n}\n"},
        gone=["src/fence.ts"],
    )
    assert shop.ask("opens the tap of the hose")["keep"]["name"] == "hose" and read == ["src/water.ts"]
    assert not any(e["path"] == "src/fence.ts" for e in before.look(str(shop.root))["items"])
    shop.ask("rows")
    assert len(read) == 1  # and the same commit is not read again


def test_who_uses_it_is_right_after_every_commit(shop):
    ask = "lines of a seed list into rows"
    first = shop.ask(ask)["keep"]
    shop.commit({"src/pots.ts": "import { seedRows } from './seeds';\nexport const pots = seedRows('');\n"})
    assert shop.ask(ask)["keep"]["by"] == ["src/index.ts", "src/pots.ts"]
    shop.commit({}, gone=["src/pots.ts"])
    assert shop.ask(ask)["keep"] == first
    shop.commit(
        {"src/index.ts": "import { seedRows } from './rows';\nseedRows('');\n", "src/rows.ts": ROWS},
        gone=["src/seeds.ts"],
    )
    got = shop.ask(ask)["keep"]
    assert got["path"] == "src/rows.ts" and got["by"] == ["src/index.ts"] and not got["idle"]
    shop.commit({"src/index.ts": "console.log(1);\n"})
    assert shop.ask(ask)["keep"]["idle"] == "nobody"
    before.ask(str(shop.root), ask, "HEAD~4")  # an old version in between changes nothing
    shop.git("reset", "-q", "--hard", "HEAD~4")
    assert shop.ask(ask)["keep"] == first


def test_a_read_after_a_commit_gives_what_a_whole_read_gives(shop, monkeypatch, tmp_path):
    def all_():
        return sorted(before.look(str(shop.root))["items"], key=lambda e: (e["path"], e["line"], e["name"]))

    all_()
    shop.commit(
        {
            "src/seeds.ts": ROWS
            + "export class Bed extends Plot {\n  water(much: number) {\n    if (much > 3) {\n      throw new Error('too wet');\n    }\n    return this.dig(much);\n  }\n}\n",
            "py/a.py": "from b import rake\n\n\ndef go():\n    rake()\n",
            "py/b.py": "def rake():\n    pass\n",
            "lib/a.dart": "import 'b.dart' as b;\nvoid main() { b.sow(); }\n",
            "lib/b.dart": "void sow() {}\n",
        }
    )
    parts = all_()
    monkeypatch.setenv("GMST_HOME", str(tmp_path / "other"))
    assert parts == all_()


def test_the_command_of_a_script_is_the_one_it_has_now(shop):
    ask = "warns of frost in the coming night"
    shop.ask(ask)
    shop.commit({"scripts/frost.js": START["scripts/frost.js"] + "console.log('colder');\n"})
    assert shop.ask(ask)["keep"]["calls"] == ["npm run frost"]
    shop.commit({"package.json": START["package.json"].replace('"frost"', '"cold"')})
    assert shop.ask(ask)["keep"]["calls"] == ["npm run cold"]


@pytest.mark.parametrize(
    "path, text",
    [
        (
            "seeds.go",
            '// SeedRows turns the lines of a seed list into rows.\nfunc SeedRows(text string) [][]string {\n\tvar rows [][]string\n\tfor _, line := range strings.Split(text, "x") {\n\t\trows = append(rows, strings.Split(line, "y"))\n\t}\n\treturn rows\n}\n',
        ),
        (
            "Seeds.kt",
            "/** Turns the lines of a seed list into rows. */\nfun seedRows(text: String): List<List<String>> {\n    val rows = mutableListOf<List<String>>()\n    for (line in text.lines()) { rows.add(line.split(';')) }\n    return rows\n}\n",
        ),
        ("src/Seeds.vue", '<template><p>beds</p></template>\n<script lang="ts">\n' + ROWS + "</script>\n"),
        (
            "src/more.ts",
            "export class Seeds extends Base {\n"
            + ROWS.replace("export function ", "").replace("seedRows", "rowsOf")
            + "}\n",
        ),
        (
            "seeds.py",
            'class Seeds(Base):\n    def rows(self, text):\n        """Turns the lines of a seed list into rows."""\n        out = []\n        for line in text.split(\'x\'):\n            if line.strip():\n                out.append(line.split(\';\'))\n        return out\n',
        ),
    ],
)
def test_other_languages_and_classes_that_build_on_another(tmp_path, words_only, path, text):
    r = Repo(tmp_path / "field")
    r.commit({path: text})
    got = r.ask("turns lines of a seed list into rows")
    assert got["answer"] in ("use", "extend") and got["keep"]["path"] == path and got["keep"]["followed"] is False


def test_it_says_what_it_did_not_read(shop, capsys):
    shop.commit({"rows.lua": "function rows() end\n", "torn.py": "def rows(:\n"})
    assert shop.ask("play chess")["unread"] == {".lua": 1, ".py": 1}
    cli.main(["before", "play chess", "--in", str(shop.root)])
    out = capsys.readouterr().out
    assert "PERHAPS BUILD IT" in out and ".lua (1)" in out


def test_a_worktree_is_answered_as_itself(shop, tmp_path):
    shop.ask("rows")
    shop.git("worktree", "add", "-q", str(tmp_path / "beside"))
    assert before.ask(str(tmp_path / "beside"), "rows")["repo"] == str(tmp_path / "beside")


def test_one_that_nobody_uses_says_so(shop):
    shop.commit({"src/index.ts": "import { planks } from './fence';\nplanks(1, 2);\n"})
    assert shop.ask("lines of a seed list into rows")["keep"]["idle"] == "nobody"


def test_what_is_missing_is_said_in_the_words_of_the_question(shop):
    assert "watering" in shop.ask("turns lines of a seed list into rows by watering")["lacks"]


def test_a_question_without_words(shop):
    with pytest.raises(ValueError, match="few words"):
        shop.ask("the of a")


def test_the_answer_in_the_terminal(shop, capsys):
    assert cli.main(["before", "lines of a seed list into rows", "--in", str(shop.root / "src")]) == 0
    out = capsys.readouterr().out
    assert (
        "USE THIS ONE" in out
        and "src/seeds.ts:2  seedRows" in out
        and "used by 1 file, such as src/index.ts" in out
        and "words alone" in out
    )
    assert cli.main(["before", "chess", "robot", "--in", str(shop.root)]) == 0
    assert "BUILD IT" in capsys.readouterr().out
    assert cli.main(["before", "rows", "--in", str(shop.root), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["question"] == "rows"


def test_a_folder_that_is_no_repository(tmp_path, capsys):
    assert cli.main(["before", "rows", "--in", str(tmp_path)]) == 2 and cli.main(["new", str(tmp_path)]) == 2
    assert "not in a git repository" in capsys.readouterr().err


@pytest.mark.parametrize(
    "path, role",
    [
        ("ios/RunnerTests/a.swift", "test"),
        ("Shop.Tests/Cart.cs", "test"),
        ("app/src/androidTest/A.kt", "test"),
        ("src/contests/a.ts", "product"),
        ("src/Latest/a.ts", "product"),
    ],
)
def test_folders_of_tests_by_other_names(path, role):
    assert work.role(path) == role


# ---- new ----


@pytest.fixture
def branch(shop):
    shop.git("switch", "-qc", "more")
    return shop


def test_the_second_one_is_found_under_another_name(branch):
    branch.commit({"src/beds.ts": AGAIN})
    [x] = branch.adds()["found"]
    assert (x["name"], x["path"], x["times"], x["also"][0]["name"], x["also"][0]["path"]) == (
        "readBeds",
        "src/beds.ts",
        2,
        "seedRows",
        "src/seeds.ts",
    )


def test_what_moved_or_was_edited_is_not_new(branch):
    branch.commit(
        {"src/lists/seeds.ts": "// moved\n" + ROWS.replace("too short: ", "not enough: ")}, gone=["src/seeds.ts"]
    )
    got = branch.adds()
    assert got["found"] == [] and got["changed"] == 1


def test_twice_before_is_no_news(shop):
    shop.commit({"src/beds.ts": AGAIN})
    shop.git("switch", "-qc", "more")
    shop.commit({"src/beds.ts": AGAIN + "export const two = 2;\n"})
    assert shop.adds()["found"] == []


def test_two_new_ones_of_the_same_are_said_once(branch):
    twin = AGAIN.replace('split(";")', 'split("|")')
    branch.commit(
        {
            "src/seeds.ts": "export const none = 1;\n",
            "src/x.ts": AGAIN.replace("too short", "x"),
            "src/y.ts": twin.replace("readBeds", "readPots").replace("Error", "RangeError"),
        }
    )
    assert len(branch.adds()["found"]) <= 1


def test_moved_and_edited_is_not_new(shop):
    shop.commit({"src/beds.ts": AGAIN})
    shop.git("switch", "-qc", "more")
    shop.commit({"src/lists/beds.ts": AGAIN.replace("< 2", "> 9 || !line")}, gone=["src/beds.ts"])
    assert shop.adds()["found"] == []


def test_edited_beside_another_of_the_same_name(shop):
    one, two = (
        f"export class {n} {{\n{AGAIN.replace('export function readBeds', 'load').replace('< 2', x)}}}\n"
        for n, x in (("A", "< 2"), ("B", "> 7 && line"))
    )
    shop.commit({"src/both.ts": one + two})
    shop.git("switch", "-qc", "more")
    shop.commit({"src/both.ts": one.replace("< 2", "=== 2 && !line") + two})
    assert shop.adds()["found"] == []


def test_a_reason_for_one_does_not_hide_the_other(branch):
    branch.commit({"src/a.ts": AGAIN, "src/b.ts": AGAIN, keep.FILE: keep.line("src/a.ts", "readBeds", "so")})
    got = branch.adds()
    assert [x["path"] for x in got["found"]] == ["src/b.ts"] and [x["path"] for x in got["kept"]] == ["src/a.ts"]


def test_a_file_that_it_cannot_read_is_named(branch, capsys):
    branch.commit({"b.py": "def a(:\n"})
    assert branch.adds()["unread"] == ["b.py"] and "Not read" in added.text(branch.adds())
    cli.main(["new", str(branch.root), "--against", "main"])
    assert "Not read" in capsys.readouterr().out


def test_a_name_writes_nothing_of_its_own(branch, capsys):
    branch.commit({"src/$(echo hi).ts": AGAIN})
    cli.main(["new", str(branch.root), "--against", "main"])
    assert "gmst keep FILE:NAME why" in capsys.readouterr().out
    bad = {
        "found": [
            {
                "path": "a`\n\n# hi @all\x1b[31m.ts",
                "name": "x",
                "line": 1,
                "lines": 2,
                "times": 2,
                "also": [{"path": "`b", "name": "`y", "line": 1, "same": True}],
            }
        ],
        "unread": [],
    }
    assert "\n# hi" not in added.text(bad) and "\x1b" not in added.text(bad)
    monkey = {"base": "0" * 40, "looked": 1, "changed": 1, "kept": []} | bad
    with pytest.MonkeyPatch.context() as m:
        m.setattr(added, "look", lambda *a: monkey)
        cli.main(["new", str(branch.root)])
    assert "\x1b" not in capsys.readouterr().out


def test_plain_wiring_is_no_repeat(branch):
    calls = (
        "export function start() {\n"
        + "".join(f"  add('{x}', make({x}), {{ kind: one({x}) }});\n" for x in "abcdefgh")
        + "}\n"
    )
    branch.commit({"src/a.ts": calls, "src/b.ts": calls})
    assert branch.adds()["found"] == []


def test_a_reason_in_the_keep_file_ends_the_question(branch, capsys):
    line = keep.line("src/beds.ts", "readBeds", "it runs without the “shared” code")
    branch.commit({"src/beds.ts": AGAIN, keep.FILE: line})
    got = branch.adds()
    assert got["found"] == [] and got["kept"][0]["keep"] == "it runs without the “shared” code"
    assert cli.main(["new", str(branch.root), "--against", "main", "--check"]) == 0
    assert "may stay: it runs" in capsys.readouterr().out


def test_the_check_fails_only_when_asked(branch, capsys):
    branch.commit({"src/beds.ts": AGAIN})
    assert cli.main(["new", str(branch.root), "--against", "main"]) == 0
    out = capsys.readouterr().out
    assert "src/beds.ts:1  readBeds, 10 lines, is the second one" in out and "gmst keep" in out
    assert cli.main(["new", str(branch.root), "--against", "main", "--check", "--md"]) == 1
    out = capsys.readouterr().out
    assert "adds 1 function that" in out and "`seedRows` in `src/seeds.ts:2`" in out and "[[keep]]" in out
    assert cli.main(["new", str(branch.root), "--against", "nowhere"]) == 2


def test_half_a_history_says_what_to_do(branch, tmp_path):
    branch.commit({"src/beds.ts": AGAIN})
    for branch_ in ("main", "more"):
        (tmp_path / "cut").mkdir(exist_ok=True)
        subprocess.run(
            [
                "git",
                "clone",
                "-q",
                "--depth",
                "1",
                "-b",
                branch_,
                branch.root.as_uri(),
                str(tmp_path / "cut" / branch_),
            ],
            check=True,
            capture_output=True,
        )
    with pytest.raises(ValueError, match="fetch-depth: 0"):
        added.look(str(tmp_path / "cut" / "more"), "origin/main")


@pytest.mark.parametrize(
    "n, word", [(2, "second"), (6, "6th"), (11, "11th"), (21, "21st"), (22, "22nd"), (113, "113th")]
)
def test_which_one_it_is(n, word):
    assert added.nth(n) == word


# ---- keep ----


@pytest.mark.parametrize(
    "what, path, name, stays",
    [
        ("src/a.ts", "src/a.ts", "rows", True),
        ("src/a.ts:rows", "src/a.ts", "rows", True),
        ("src/a.ts:rows", "src/a.ts", "beds", False),
        ("src/", "src/x/a.ts", "", True),
        ("src/*.ts", "src/a.ts", "", True),
        ("src/", "other/src/a.ts", "", False),
        ("app/[id]/page.ts:rows", "app/[id]/page.ts", "rows", True),
        ("app/[id]/*:r*s", "app/[id]/page.ts", "rows", True),
        ("app/[id]/page.ts", "app/i/page.ts", "", False),
        ("a*b*b", "ab", "", False),
    ],
)
def test_what_a_line_of_the_keep_file_covers(what, path, name, stays):
    assert (keep.why([{"what": what, "because": "so"}], path, name) == "so") is stays


@pytest.mark.parametrize(
    "text",
    [
        b"[[keep]\nwhat",
        b"[keep]\nwhat = 'a'\n",
        b"[[keep]]\nbecause = 'a'\n",
        b"a = " + b"[" * 9000,
        b"\xff\xfe\x00",
        b"#" * 200_001,
    ],
    ids=[
        "open",
        "one",
        "no_what",
        "deep",
        "no_text",
        "long",
    ],  # Windows has no room for a name that is as long as these
)
def test_a_keep_file_that_cannot_be_read_says_so(shop, text):
    (shop.root / keep.FILE).write_bytes(text)
    shop.commit({})
    with pytest.raises(ValueError, match=r"\.gmst\.toml"):
        keep.read(str(shop.root), "HEAD")
    tools.look([{"path": str(shop.root), "version": "HEAD"}])  # and the other lists do not stop for it
    assert any(".gmst.toml" in x and "garden" in x for x in work.load("debt")["skipped"])


@pytest.mark.parametrize("code", ["utf-8", "utf-8-sig", "utf-16"])
def test_a_keep_file_from_windows(shop, code):
    (shop.root / keep.FILE).write_bytes(keep.line("src/a.ts", "", "so").replace("\n", "\r\n").encode(code))
    shop.commit({})
    assert keep.read(str(shop.root), "HEAD") == [{"what": "src/a.ts", "because": "so"}]


def test_the_lines_are_only_printed(shop, capsys, monkeypatch):
    monkeypatch.chdir(shop.root)
    assert cli.main(["keep", "src\\a.ts:rows", "it", "has", "to"]) == 0
    assert (
        capsys.readouterr().out == '[[keep]]\nwhat = "src/a.ts:rows"\nbecause = "it has to"\n'
        and not (shop.root / keep.FILE).exists()
    )


def test_code_debt_goes_by_the_keep_file_too(shop):
    def idle():
        tools.look([{"path": str(shop.root), "version": "HEAD"}])
        return [f"{x['path']}:{x['name']}" for x in work.load("debt")["unused"]]

    shop.commit(
        {
            "src/index.ts": "import { planks } from './fence';\nplanks(1, 2);\n",
            "src/seeds.ts": "import { deep } from './deep';\nexport function one() { return deep(); }\nexport function two() {}\n",
            "src/deep.ts": "export function deep() {}\n",
            "src/fence.ts": FENCE + "export function gate() {}\nexport function post() {}\n",
        }
    )
    assert idle() == ["src/seeds.ts:", "src/fence.ts:gate", "src/fence.ts:post"]
    shop.commit(
        {keep.FILE: keep.line("src/fence.ts", "gate", "for src/seeds.ts, in the spring")}
    )  # and a file that it names is not used by that
    assert idle() == ["src/seeds.ts:", "src/fence.ts:post"]
    assert shop.ask("two")["keep"]["idle"] == "nobody"


def test_the_functions_of_go():
    code = """package shop
type Plan struct{ rows func(int) int }
func (s *Shop) Rows(text string) ([][]string, error) {
\tif text == "" { return nil, errors.New("none") }
\treturn parse(func(a int) bool { return a > 1 }), nil
}
func Map[T any, U any](in []T, do func(T) U) map[string]interface{} {
\tfor _, x := range in { out = append(out, do(x), do(x)) }
\treturn out
}
"""
    assert [f[:3] for f in work.functions(code, ".go", *work.tokens(code, ".go"))] == [("Rows", 3, 6), ("Map", 7, 10)]


@pytest.mark.parametrize(
    "ending",
    [
        "export { planks, other as more };",
        "export default planks;",
        "module.exports = {\n  planks,\n  other: 1,\n};",
        "module.exports = planks;",
        "exports.planks = planks;",
    ],
)
def test_what_a_file_gives_away_at_its_end_can_be_used(tmp_path, ending):
    r = Repo(tmp_path / "garden")
    r.commit(
        {
            "src/fence.js": FENCE.replace("export ", "").replace(": number", "")
            + "function hidden(a) {\n  const b = a + 1;\n  return b * 2;\n}\n"
            + ending
            + "\n"
        }
    )
    got = {e["name"]: e["open"] for e in before.look(str(r.root))["items"]}
    assert got == {"planks": True, "hidden": False}


def test_other_words_for_the_same_thing_find_more(shop, capsys):
    shop.commit(
        {
            "src/lists.ts": "/** Yield consecutive slices of a sequence. */\nexport function inBatches(items, size) {\n  const out = [];\n  for (let i = 0; i < items.length; i += size) out.push(items.slice(i, i + size));\n  return out;\n}\n"
        }
    )
    found = before.look(str(shop.root))
    place = lambda q: next((i for i, e in enumerate(before.rank(found, q)) if e["name"] == "inBatches"), 99)  # noqa: E731
    assert before.ways("a / b\nc/d / a") == ["a", "b", "c/d"]
    assert place("groups of at most n / batches of a sequence") == 0 < place("groups of at most n")
    cli.main(["before", "groups of at most n", "--in", str(shop.root)])
    assert "--or" in capsys.readouterr().out
    cli.main(["before", "groups of at most n", "--or", "batches of a sequence", "--in", str(shop.root)])
    out = capsys.readouterr().out
    assert "inBatches" in out and "--or" not in out


def test_a_class_does_not_get_the_words_of_what_comes_after_it():
    text = 'class Bed(Plot):\n    rows = 3\n\n\n@mark\ndef dig(x):\n    """Turn the soil."""\n'
    said = before._inside(text)
    assert said[1, 2] == "" and said[5, 7] == said[6, 7] == "Turn the soil."  # with the mark above it, and without


def test_a_wording_that_says_nothing_is_left_out():
    assert before._asked("split a list / do it / chunks") == ["split a list", "chunks"] and before._asked("do it") == [
        "do it"
    ]
    assert len(before._asked(" / ".join(f"bed{i}" for i in range(12)))) == 8
