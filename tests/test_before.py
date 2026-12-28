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
AGAIN = ROWS.replace("/** Turns the lines of a seed list into rows. */\n", "").replace("seedRows", "readBeds").replace("cells", "parts").replace("cell)", "one)").replace("cell.", "one.").replace("rows", "out")
FENCE = """/** How many planks a fence of this length takes. */
export function planks(length: number, wide: number): number {
  return Math.ceil(length / wide);
}
"""
START = {"package.json": json.dumps({"name": "garden", "main": "src/index.ts", "scripts": {"frost": "node scripts/frost.js"}}),
         "src/index.ts": "import { seedRows } from './seeds';\nimport { planks } from './fence';\nseedRows('');\nplanks(1, 2);\n", "src/seeds.ts": ROWS, "src/fence.ts": FENCE,
         "scripts/frost.js": "// Warns of frost in the coming night.\nconsole.log('cold');\n"}


class Repo:
    def __init__(self, root):
        self.root = root
        root.mkdir()
        self.git("init", "-q", "-b", "main")

    def git(self, *a):
        return subprocess.run(["git", "-C", str(self.root), "-c", "core.autocrlf=false", "-c", "maintenance.auto=false", "-c", "gc.auto=0", "-c", "user.name=a", "-c", "user.email=a@example.org", *a], check=True, capture_output=True, text=True).stdout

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
    assert (got["answer"], got["keep"]["name"], got["keep"]["path"], got["keep"]["line"]) == ("use", "seedRows", "src/seeds.ts", 2)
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
    assert got["answer"] == "merge" and got["keep"]["name"] == "seedRows" and [e["name"] for e in got["others"]] == ["readBeds"]


def test_two_that_only_sound_alike_are_not_to_be_merged(shop):
    shop.commit({"src/beds.ts": "/** Turns the lines of a seed list into rows. */\nexport function plant(at: Date) {\n  while (at.getDay() !== 1) at.setDate(at.getDate() + 1);\n  return new Intl.DateTimeFormat('en').format(at);\n}\n"})
    assert shop.ask("lines of a seed list into rows")["answer"] == "use"


def test_after_a_commit_only_what_changed_is_read(shop, monkeypatch):
    shop.ask("rows")
    read, real = [], before._gather
    monkeypatch.setattr(before, "_gather", lambda repo, want, *a: read.append([w[0] for w in want]) or real(repo, want, *a))
    shop.commit({"src/water.ts": "/** Opens the tap of the hose. */\nexport function hose() {\n  return open('tap');\n}\n"}, gone=["src/fence.ts"])
    assert shop.ask("opens the tap of the hose")["keep"]["name"] == "hose" and read == [["src/water.ts"]]
    assert not any(e["path"] == "src/fence.ts" for e in before.look(str(shop.root))["items"])
    assert shop.ask("lines of a seed list into rows")["keep"]["by"] == ["src/index.ts"]
    assert len(read) == 1  # and the same commit is not read again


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
    assert "USE THIS ONE" in out and "src/seeds.ts:2  seedRows" in out and "used by 1 file, such as src/index.ts" in out and "words alone" in out
    assert cli.main(["before", "chess", "robot", "--in", str(shop.root)]) == 0
    assert "BUILD IT" in capsys.readouterr().out
    assert cli.main(["before", "rows", "--in", str(shop.root), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["question"] == "rows"


def test_a_folder_that_is_no_repository(tmp_path, capsys):
    assert cli.main(["before", "rows", "--in", str(tmp_path)]) == 2 and cli.main(["new", str(tmp_path)]) == 2
    assert "not in a git repository" in capsys.readouterr().err


@pytest.mark.parametrize("path, role", [("ios/RunnerTests/a.swift", "test"), ("Shop.Tests/Cart.cs", "test"), ("app/src/androidTest/A.kt", "test"), ("src/contests/a.ts", "product"), ("src/Latest/a.ts", "product")])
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
    assert (x["name"], x["path"], x["times"], x["also"][0]["name"], x["also"][0]["path"]) == ("readBeds", "src/beds.ts", 2, "seedRows", "src/seeds.ts")


def test_what_moved_or_was_edited_is_not_new(branch):
    branch.commit({"src/lists/seeds.ts": "// moved\n" + ROWS.replace("too short: ", "not enough: ")}, gone=["src/seeds.ts"])
    got = branch.adds()
    assert got["found"] == [] and got["changed"] == 1


def test_twice_before_is_no_news(shop):
    shop.commit({"src/beds.ts": AGAIN})
    shop.git("switch", "-qc", "more")
    shop.commit({"src/beds.ts": AGAIN + "export const two = 2;\n"})
    assert shop.adds()["found"] == []


def test_two_new_ones_of_the_same_are_said_once(branch):
    twin = AGAIN.replace("split(\";\")", "split(\"|\")")
    branch.commit({"src/seeds.ts": "export const none = 1;\n", "src/x.ts": AGAIN.replace("too short", "x"), "src/y.ts": twin.replace("readBeds", "readPots").replace("Error", "RangeError")})
    assert len(branch.adds()["found"]) <= 1


def test_plain_wiring_is_no_repeat(branch):
    calls = "export function start() {\n" + "".join(f"  add('{x}', make({x}), {{ kind: one({x}) }});\n" for x in "abcdefgh") + "}\n"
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
        subprocess.run(["git", "clone", "-q", "--depth", "1", "-b", branch_, branch.root.as_uri(), str(tmp_path / "cut" / branch_)], check=True, capture_output=True)
    with pytest.raises(ValueError, match="fetch-depth: 0"):
        added.look(str(tmp_path / "cut" / "more"), "origin/main")


@pytest.mark.parametrize("n, word", [(2, "second"), (6, "6th"), (11, "11th"), (21, "21st"), (22, "22nd"), (113, "113th")])
def test_which_one_it_is(n, word):
    assert added.nth(n) == word


# ---- keep ----

@pytest.mark.parametrize("what, path, name, stays", [("src/a.ts", "src/a.ts", "rows", True), ("src/a.ts:rows", "src/a.ts", "rows", True), ("src/a.ts:rows", "src/a.ts", "beds", False), ("src/", "src/x/a.ts", "", True),
                                                     ("src/*.ts", "src/a.ts", "", True), ("src/", "other/src/a.ts", "", False)])
def test_what_a_line_of_the_keep_file_covers(what, path, name, stays):
    assert (keep.why([{"what": what, "because": "so"}], path, name) == "so") is stays


def test_a_keep_file_that_cannot_be_read_says_so(shop):
    shop.commit({keep.FILE: "[[keep]\nwhat"})
    with pytest.raises(ValueError, match=r"\.gmst\.toml cannot be read"):
        keep.read(str(shop.root), "HEAD")


def test_the_lines_are_only_printed(shop, capsys, monkeypatch):
    monkeypatch.chdir(shop.root)
    assert cli.main(["keep", "src\\a.ts:rows", "it", "has", "to"]) == 0
    assert capsys.readouterr().out == '[[keep]]\nwhat = "src/a.ts:rows"\nbecause = "it has to"\n' and not (shop.root / keep.FILE).exists()


def test_code_debt_goes_by_the_keep_file_too(shop):
    def idle():
        tools.look([{"path": str(shop.root), "version": "HEAD"}])
        return [x["name"] or x["path"] for x in work.load("debt")["unused"]]
    shop.commit({"src/index.ts": "import { planks } from './fence';\nplanks(1, 2);\n"})
    assert idle() == ["src/seeds.ts"]
    shop.commit({keep.FILE: keep.line("src/seeds.ts", "", "for the spring")})
    assert idle() == []
