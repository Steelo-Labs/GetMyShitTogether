"""Files that share code: which lines go together, and what a set could become. Every repository here is made up."""

import random
import shutil

import pytest
from test_server import page  # noqa: F401 - a fixture
from test_work import COUNT, repo  # noqa: F401 - a fixture

from gmst import cli, sets, work

needs_git = pytest.mark.skipif(not shutil.which("git"), reason="needs git")

SETUP = """import { describe, it, expect, vi, beforeEach } from 'vitest';
import { water } from '../src/water';

const { hose, tap } = vi.hoisted(() => {
  const hose = { open: vi.fn(), close: vi.fn(), reach: vi.fn() };
  const tap = { turn: vi.fn(), drip: vi.fn(), rust: vi.fn() };
  return { hose, tap };
});
vi.mock('../src/hose', () => ({
  hose,
}));
vi.mock('../src/tap', () => ({
  tap,
}));
function garden(beds: number, dry = false) {
  const rows = [];
  for (let i = 0; i < beds; i++) {
    rows.push({ id: i, dry, plants: [i + 1, i + 2] });
  }
  return { rows, gate: { open: true, key: null } };
}
beforeEach(() => {
  hose.open.mockReset();
  tap.turn.mockReset();
});
"""
DRY = """  it('waters a dry bed', async () => {
    const g = garden(2, true);
    await water(g, { slow: true });
    expect(hose.open).toHaveBeenCalledTimes(2);
  });
"""
RAIN = """  it('stays in when it rains', async () => {
    const rain = { mm: 12 };
    expect(await water(garden(1), rain)).toBe('no need');
    expect(tap.turn).not.toHaveBeenCalled();
  });
"""


def cases(*some):
    return "".join(
        f"  it('counts {n} beds', async () => {{\n    const g = garden({n});\n    expect(await water(g)).toBe('{n} done');\n    expect(tap.turn).toHaveBeenCalledTimes({n});\n  }});\n"
        for n in some
    )


def suite(*tests, setup=SETUP):
    return setup + "describe('water', () => {\n" + "".join(tests) + "});\n"


def judge(*texts, ext=".test.ts", role="test", used=()):
    files = [
        {
            "repo": 0,
            "path": f"tests/water{i or ''}{ext}",
            "ext": "." + ext.rsplit(".", 1)[-1],
            "role": role,
            "used": dict(used[i]) if i < len(used) else {},
        }
        for i in range(len(texts))
    ]
    return sets.verdict(files, list(texts), [f["path"][6:] for f in files])


def both(one, two, ext=".ts"):
    got = sets.beside(one, two, (ext, ext))
    a, b = one.split("\n"), two.split("\n")
    # Every line of both is there, once and in order.
    assert [r[1] for r in got["rows"] if r[1]] == list(range(1, len(a) + 1)) and [
        r[2] for r in got["rows"] if r[2]
    ] == list(range(1, len(b) + 1))
    for what, x, y, _ in got["rows"]:
        assert {
            "=": x and y and a[x - 1].strip() == b[y - 1].strip(),
            "~": x and y and a[x - 1].strip() != b[y - 1].strip(),
            "<": x and not y,
            ">": y and not x,
        }[what]
    return got["rows"]


# ---- side by side ----


def test_the_same_line_stands_next_to_itself():
    one, two = suite(DRY, RAIN), "// a new line on top\n" + suite(RAIN)
    rows = both(one, two)
    at = {one.split("\n")[r[1] - 1]: (r[0], two.split("\n")[r[2] - 1]) for r in rows if r[1] and r[2]}
    assert at["    const rain = { mm: 12 };"] == ("=", "    const rain = { mm: 12 };")
    assert [r[0] for r in rows].count(">") == 1 and [r[0] for r in rows].count("<") == 5


def test_a_name_or_a_value_that_differs_is_nearly_the_same():
    rows = both("const beds = count(3);\nhose.open(beds);\n", "const rows = count(4);\nhose.open(rows);\n")
    assert [r[0] for r in rows] == ["~", "~", "="]


def test_what_stands_elsewhere_says_where():
    a, b = [f"alpha{i}(one, {i});" for i in range(4)], [f"beta{i}[two] = {i};" for i in range(6)]
    rows = both("\n".join(a + b), "\n".join(b + a))
    assert {r[0] for r in rows} == {"=", "<", ">"} and all(r[3] for r in rows if r[0] != "=")
    assert [r[3] for r in rows if r[0] == "<"] in ([7, 8, 9, 10], [1, 2, 3, 4, 5, 6])


def test_brackets_alone_are_no_match():
    rows = both(
        "alpha(1, () => {\n  one.two();\n});\nz();\n", "for (const x of y) {\n  three[four] = 5;\n}\n});\nq = [7];\n"
    )
    assert not [r for r in rows if r[0] == "=" and r[1] == 3]


def test_any_two_texts_keep_all_their_lines():
    rnd = random.Random(4)
    some = [
        "",
        "}",
        "});",
        "const a = 1;",
        "const b = 'x';",
        "// a note",
        "call(me);",
        "call(you);",
        "if (x) {",
        "`long",
        "text`",
        "/* open",
        "close */",
    ]
    for _ in range(300):
        one, two = ("\n".join(rnd.choices(some, k=rnd.randrange(30))) for _ in range(2))
        both(one, two)
        both(one, two, ".py")


def test_only_a_part_of_each():
    one = "x = 1\n" + COUNT
    got = sets.beside(one, COUNT, (".py", ".py"), ((7, 13), (6, 12)))
    assert [r[:3] for r in got["rows"]] == [["=", i, i - 1] for i in range(7, 14)]


def test_long_files_take_no_time():
    import time

    one = "\n".join(f"  call{i % 40}(a, {i});" for i in range(5000))
    began = time.time()
    both(one, one.replace("call7(", "other("))
    assert time.time() - began < 15


# ---- what to do ----


def test_one_set_up_and_every_test_stays():
    d = judge(suite(DRY, cases(1)), suite(RAIN))
    assert (
        d["say"] == "One set-up instead of 2. 3 tests stay" and d["tests"] == 3 and not d["twice"] and d["mocks"] == 2
    )
    [first, second] = d["parts"]
    assert first["setup"] > 15 and second["setup"] == first["setup"] and [first["tests"], second["tests"]] == [2, 1]
    # A line for each mock stays in the second file.
    assert d["before"] - d["after"] == second["setup"] - 2
    assert any("Leave one line for each mock (2)" in x for x in d["steps"]) and any(
        "Keep all 3 tests" in x for x in d["steps"]
    )


def test_a_test_that_is_there_twice():
    d = judge(suite(DRY, RAIN), suite(RAIN))
    assert [t["title"] for t in d["twice"]] == ["stays in when it rains"] and "2 tests stay" in d["say"]
    assert d["twice"][0]["at"][0][0] == 0 and d["twice"][0]["at"][1][0] == 1


@pytest.mark.parametrize(
    "was, now",
    [
        ("[i + 1, i + 2]", "[]"),
        ("function garden(beds: number, dry = false) {", "function garden(beds: number, dry = true) {"),
        ("  tap.turn.mockReset();\n", ""),
        ("vi.mock('../src/tap', () => ({\n  tap,\n}));\n", ""),
        ("from '../src/water'", "from '../src/rain'"),
        ("drip: vi.fn()", "drip: vi.fn(() => 3)"),
    ],
)
def test_the_same_steps_with_another_set_up_are_not_the_same_test(was, now):
    d = judge(suite(DRY, RAIN), suite(RAIN, setup=SETUP.replace(was, now)))
    assert (
        [t["title"] for t in d["look"]] == ["stays in when it rains"] and not d["twice"] and "3 tests stay" in d["say"]
    )


PY = """import os
import pytest
from garden import water

MODE = 3


class Base:
    size = 2


class TestBeds(Base):
    size = 2

    def setup_method(self):
        self.bed = water(self.size)
        self.bed.dig(4)

    def test_rows(self):
        for row in self.bed.rows:
            row.rake(MODE)
            assert row.wet
        assert self.bed.done
"""


@pytest.mark.parametrize(
    "was, now",
    [
        ("            assert row.wet", "        assert row.wet"),
        ("(Base):\n    size = 2", "(Base):\n    size = 900"),
        ("TestBeds(Base)", "TestBeds(Other)"),
        ("class TestBeds", "@pytest.mark.skip\nclass TestBeds"),
        ("MODE = 3", "MODE = 3\npytestmark = pytest.mark.skip"),
        ("MODE = 3", "MODE = 3\nos.environ['DRY'] = '1'"),
        ("self.bed.dig(4)", "self.bed.dig(5)"),
    ],
)
def test_what_stands_around_a_test_in_python_counts(was, now):
    assert was in PY and len(judge(PY, PY, ext=".py")["twice"]) == 1
    more = (
        PY.replace("import os\n", "import os\nfrom garden import shed\n")
        + "\n\ndef test_shed():\n    assert shed(1).open\n"
    )
    assert [t["title"] for t in judge(more, PY, ext=".py")["twice"]] == [
        "test_rows"
    ]  # another test, and what that one needs, is no difference
    assert not judge(PY, PY.replace(was, now), ext=".py")["twice"]


@pytest.mark.parametrize(
    "was, now",
    [
        ("describe('water'", "describe.skip('water'"),
        ("describe('water', () => {\n", "describe('water', () => {\n  beforeEach(() => { tap.rust(); });\n"),
        ("describe('water', () => {\n", "describe('water', () => {\n  hose.reach = 3;\n"),
        ("vi.mock('../src/hose'", "process.env.MODE = 'dry';\nvi.mock('../src/hose'"),
        ("drip: vi.fn(), rust", "drip: vi.fn(),\n    rust"),
    ],
)
def test_what_stands_around_a_test_counts(was, now):
    one = suite(DRY, RAIN)
    assert was in one and len(judge(one, "// the second one\n" + one)["twice"]) == 2
    d = judge(one, one.replace(was, now))
    assert not d["twice"] and len(d["look"]) == 2


def test_the_name_of_a_group_is_no_difference():
    one = suite(DRY, RAIN)
    assert (
        len(
            judge(
                one,
                one.replace("describe('water', () => {", "describe('the garden', () => {\n describe('wet', () => {")
                + "});\n",
            )["twice"]
        )
        == 2
    )


def test_another_group_beside_it_is_no_difference():
    more = (
        suite(RAIN)
        + "describe('snow', () => {\n  beforeEach(() => { tap.rust(); });\n  it('melts', () => {\n    expect(tap.drip).toBe(3);\n  });\n});\n"
    )
    assert not judge(more, suite(RAIN))["twice"]  # what runs before a test may count for all
    assert len(judge(more.replace("  beforeEach(() => { tap.rust(); });\n", ""), suite(RAIN))["twice"]) == 1


@pytest.mark.parametrize(
    "was, now", [("bed.dig(2);", "bed.dig(3);"), ("import '../lib/bed.dart';", "import '../lib/old_bed.dart';")]
)
def test_a_helper_in_dart_that_does_something_else(was, now):
    top = "import 'package:test/test.dart';\nimport '../lib/bed.dart';\n\nBed ready(String name) {\n  final bed = Bed(name);\n  bed.dig(2);\n  bed.rake();\n  bed.water(4);\n  return bed;\n}\n\nvoid main() {\n"
    one = "  test('is wet', () {\n    final b = ready('a');\n    expect(b.wet, isTrue);\n    expect(b.rows, hasLength(2));\n  });\n"
    texts = [top + one + one.replace("is wet", "is dry").replace("isTrue", "isFalse") + "}\n", top + one + "}\n"]
    assert len(judge(*texts, ext="_test.dart")["twice"]) == 1
    d = judge(texts[0], texts[1].replace(was, now), ext="_test.dart")
    assert not d["twice"] and len(d["look"]) == 1


def test_the_same_steps_under_another_value_are_a_table():
    d = judge(suite(DRY, cases(1, 2, 3)), suite(cases(4, 5)))
    [group] = d["table"]
    assert (
        len(group) == 5 and any("5 tests differ only in names and values" in x for x in d["steps"]) and not d["twice"]
    )


def test_tests_in_python():
    top = "import pytest\nfrom garden import water, Bed\n\n\n@pytest.fixture\ndef bed():\n    b = Bed(3, 4)\n    b.dig(depth=2)\n    b.rake(times=3)\n    yield b\n    b.close()\n\n\ndef count(bed):\n    return sum(p.alive for p in bed.plants if p.kind != 'weed')\n"
    one, two = (
        "\n\ndef test_dry(bed):\n    water(bed)\n    assert count(bed) == 3\n",
        "\n\ndef test_wet(bed):\n    bed.rain(5)\n    assert not water(bed) and count(bed) == 0\n",
    )
    d = judge(top + one + two, top + one, ext=".py")
    assert [t["title"] for t in d["twice"]] == ["test_dry"] and d["tests"] == 3 and d["parts"][1]["setup"] > 6


def test_a_script_that_is_all_in_another_one():
    longer = (
        COUNT
        + "\n\ndef draw(totals):\n    for kind in totals:\n        print(kind * totals[kind])\n        print('-' * len(kind), end='')\n    return len(totals) or None\n"
    )
    d = judge(longer, COUNT, ext=".py", role="tool", used=[{}, {"ci": 1}])
    assert d["keep"] == 1 and "it is used by CI" in d["steps"][0] and "bring over draw" in d["steps"][1]
    d = judge(longer, COUNT, ext=".py", role="tool")
    assert (
        d["keep"] == 0
        and d["say"] == "One file could do it all"
        and "nothing is only in it" in d["steps"][1]
        and d["whole"] == [1]
    )


@pytest.mark.parametrize(
    "was, now",
    [
        ("db.archive(row)", "db.erase(row)"),
        ("'staging'", "'live'"),
        ("        db.archive(row)\n", "    db.archive(row)\n"),
    ],
)
def test_a_script_that_does_something_else_does_not_just_go(was, now):
    one = (
        COUNT
        + "\n\ndef sweep(db):\n    db.open('staging')\n    for row in db.rows:\n        row.mark(db)\n        db.archive(row)\n    db.close()\n"
    )
    assert was in one and "nothing is only in it" in judge(one, one, ext=".py", role="tool")["steps"][1]
    d = judge(one, one.replace(was, now), ext=".py", role="tool")
    assert (
        len(d["parts"][1]["differ"]) == 1
        and "look at 1 line of it" in d["steps"][1]
        and "It can go only when" in d["steps"][1]
        and "if it takes over what differs" in d["say"]
    )


def test_two_scripts_with_a_job_each_stay():
    own = "".join(
        f"\n\ndef job{i}(a, b):\n    c = a.open(b, {i})\n    while c.more():\n        a.put(c.next(), b[{i}])\n        c.skip({i}).mark(a)\n    return c.close(a, b) or a.rows[{i}]\n"
        for i in range(8)
    )
    d = judge(
        COUNT + own,
        COUNT
        + own.replace("a.open", "b.start")
        .replace("c.next()", "[x for x in a]")
        .replace("return c", "yield a")
        .replace("c.more()", "len(a) > b.size"),
        ext=".py",
        role="tool",
    )
    assert d["say"] == "One helper for the part they share" and "keep the files" in d["steps"][-1] and not d["whole"]


@needs_git
def test_what_an_agent_gets(repo, capsys):
    repo.write(
        {
            "tests/water.test.ts": suite(DRY, RAIN, cases(1, 2)),
            "tests/water-2.test.ts": suite(RAIN, cases(3)),
            "package.json": "{}",
        }
    )
    r = repo.look()
    assert "do" in r["same"][0] and not any("spots" in p or "hit" in p for p in r["same"][0]["do"]["parts"])
    text = sets.task(1)
    assert "`tests/water.test.ts`: 4 tests. Set-up that the others have too: lines" in text
    assert (
        "“stays in when it rains”: tests/water.test.ts:" in text
        and "The same tests pass as before, 6 in all, without the 1 that were there twice" in text
    )
    assert "## Could be one table of cases" in text
    [one, two] = sets.shapes(1)
    assert {"s", "", "t"} <= {x[2] for x in one} and "w" in {x[2] for x in two}
    capsys.readouterr()
    assert cli.main(["code", "--set", "1"]) == 0 and "## Done when" in capsys.readouterr().out
    assert cli.main(["code", "--set", "9"]) != 0
    assert cli.main(["code", str(repo.root)]) == 0 and "1. One set-up instead of 2" in capsys.readouterr().out


@needs_git
def test_the_whole_list_and_nothing_a_terminal_obeys(repo, capsys):
    many = "".join(
        f"  it('dries bed {i} \x1b[31m', async () => {{\n    const g = garden({i});\n    expect(await water(g, {i})).toBe({i});\n    expect(tap.drip).toHaveBeenCalledTimes({i});\n  }});\n"
        for i in range(60)
    )
    repo.write({"tests/water.test.ts": suite(many, DRY), "tests/water-2.test.ts": suite(many), "package.json": "{}"})
    repo.look()
    capsys.readouterr()
    assert cli.main(["code", "--set", "1"]) == 0
    out = capsys.readouterr().out
    assert (
        "\x1b" not in out and "Remove 60 tests" in out and out.count("- “dries bed") == 60 and "without the 60" in out
    )


@needs_git
def test_what_an_older_version_found_gets_its_answer(repo, page):
    repo.write({"scripts/a.py": COUNT, "scripts/b.py": COUNT})
    found = repo.look()
    for s in found["same"]:
        s.pop("do")
    work.save("found", found)
    assert page("/api/work")[1]["found"]["same"][0]["do"]["say"] == "One file could do it all"
    assert (
        page("/api/shapes?set=1")[0] == 200
        and "# One file" in page("/api/brief?id=same")[1]["text"]
        and page("/api/brief?id=same-00000000")[0] == 400
    )
    assert page("/api/sides?a=0&b=1&af=6&at=12&bf=6&bt=12")[1]["rows"][0] == ["=", 6, 6, 0]
