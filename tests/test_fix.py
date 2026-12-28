"""One of what was written again: only what is certain, and only on a branch. All repositories here are made up."""

import json
import shutil
import subprocess

import pytest
from test_branch import TEST, ask, commit, everything

from gmst import branch, cli, fix, git, keep, work

pytestmark = pytest.mark.skipif(not git.there(), reason="git is not here")
NODE = shutil.which("node")
BED = """function makeBed(name: string, size = 3) {
  const bed = { name, size, kind: 'raised' };
  return { ...bed, id: `bed-${name}` };
}
"""


def planned(tmp_path, files, **how):
    commit(tmp_path / "shop", files)
    return fix.plan(str(tmp_path / "shop"), ask(tmp_path / "shop", "rev-parse", "HEAD"), **how)


def spec(body, head="import { it } from 'vitest';\n"):
    return f"{head}\n{body}\nit('grows', () => {{\n  makeBed('a');\n}});\n"


def test_a_helper_of_two_tests_goes_to_a_new_file(tmp_path):
    got = planned(tmp_path, {"tests/a.test.ts": spec("// A bed for the tests.\n" + BED), "tests/b.test.ts": spec(BED, 'import { it } from "vitest"\n')})
    [f] = got["fixes"]
    assert (f["name"], f["keep"], f["new"], f["saves"], got["edges"]) == ("makeBed", "tests/helpers/make-bed.ts", True, 4, [])
    assert f["added"] == {"tests/helpers/make-bed.ts": "// A bed for the tests.\nexport " + BED}
    assert f["texts"] == {"tests/a.test.ts": "import { it } from 'vitest';\nimport { makeBed } from './helpers/make-bed';\n\nit('grows', () => {\n  makeBed('a');\n});\n",
                          "tests/b.test.ts": 'import { it } from "vitest"\nimport { makeBed } from "./helpers/make-bed"\n\nit(\'grows\', () => {\n  makeBed(\'a\');\n});\n'}


def test_the_helper_file_that_is_there_is_used(tmp_path):
    [f] = planned(tmp_path, {"tests/helpers/beds.ts": BED + "\nexport const none = 1;\n", "tests/x/a.test.ts": spec(BED, "import { it } from 'vitest';\nimport { none } from '../helpers/beds.js';\n") + "none;\n"})["fixes"]
    assert (f["keep"], f["new"]) == ("tests/helpers/beds.ts", False) and f["texts"]["tests/helpers/beds.ts"].startswith("export function makeBed")
    assert "import { none, makeBed } from '../helpers/beds.js';" in f["texts"]["tests/x/a.test.ts"]


def test_what_it_needs_comes_along_and_what_nobody_needs_any_more_goes(tmp_path):
    body = "function makeBed(name: string): Bed {\n  const at = stamp(name);\n  return { name, at, soil: soils.peat };\n}\n"
    files = {f"tests/{x}/a.test.ts": spec(body, f"import {{ it }} from 'vitest';\nimport type {{ Bed }} from '{up}src/bed.js';\nimport {{ stamp, wipe }} from '{up}src/time.js';\nimport * as soils from '{up}src/soils.js';\n") + "wipe();\n"
             for x, up in (("one", "../../"), ("two/three", "../../../"))}
    got = planned(tmp_path, files | {"src/bed.ts": "export type Bed = {};\n", "src/time.ts": "export const stamp = 1;\nexport const wipe = 1;\n", "src/soils.ts": "export const peat = 1;\n"})
    [f] = got["fixes"]
    assert f["added"]["tests/helpers/make-bed.ts"] == ("import * as soils from '../../src/soils.js';\nimport type { Bed } from '../../src/bed.js';\nimport { stamp } from '../../src/time.js';\n\nexport " + body)
    assert f["texts"]["tests/two/three/a.test.ts"].startswith("import { it } from 'vitest';\nimport { wipe } from '../../../src/time.js';\nimport { makeBed } from '../../helpers/make-bed.js';\n\nit(")


def test_one_that_needs_another_one_goes_after_it(tmp_path):
    both = BED + "\nfunction makePlot(name: string) {\n  const bed = makeBed(name);\n  return [bed, bed];\n}\n"
    got = planned(tmp_path, {"tests/a.test.ts": spec(both), "tests/b.test.ts": spec(both)})
    assert [f["name"] for f in got["fixes"]] == ["makeBed", "makePlot"] and got["edges"] == []
    assert "import { makeBed } from './make-bed';" in got["fixes"][1]["added"]["tests/helpers/make-plot.ts"]
    left = fix.plan(str(tmp_path / "shop"), "HEAD", {got["fixes"][0]["id"]})
    assert left["fixes"] == [] and "did not pass" in left["edges"][0]["why"] and "makeBed, which its own file makes" in left["edges"][1]["why"]


def test_what_others_bring_in_from_a_copy_still_works(tmp_path):
    got = planned(tmp_path, {"src/shop/a.ts": "export " + BED, "src/shop/longer.ts": "import { x } from './x';\nx();\nexport " + BED, "src/shop/x.ts": "export const x = 1;\n"}, product=True)
    [f] = got["fixes"]
    assert f["keep"] == "src/shop/a.ts" and f["texts"] == {"src/shop/longer.ts": "import { x } from './x';\nimport { makeBed } from './a';\n\nexport { makeBed };\nx();\n"}
    assert planned(tmp_path / "2", {"src/shop/a.ts": "export " + BED, "src/shop/b.ts": "export " + BED})["fixes"] == []  # the product only when asked


@pytest.mark.parametrize("above, goes", [("/**\n * A bed.\n *\n * LICENSE: MIT\n * SOURCE: elsewhere\n */\n", True), ("// eslint-disable-next-line\n", False), ("// one\n// two\n", True), ("/*\n\n * half\n */\n", False)])
def test_a_comment_goes_whole_or_not_at_all(tmp_path, above, goes):
    [f] = planned(tmp_path, {"tests/a.test.ts": spec("const x = 1;\n" + above + BED), "tests/b.test.ts": spec("const x = 1;\n" + BED)})["fixes"]
    [new] = f["added"].values()
    assert new == (above if goes else "") + "export " + BED and (above in f["texts"]["tests/a.test.ts"]) is not goes


def test_one_that_saves_nothing_is_left_alone(tmp_path):
    short = "const makeBed = (n) => {\n  use(n);\n};\n"
    assert planned(tmp_path, {"tests/a.test.ts": spec(short), "tests/b.test.ts": spec(short)}) == {"fixes": [], "edges": [], "more": 0}


def test_line_ends_stay_and_a_file_with_both_kinds_is_left(tmp_path):
    [f] = planned(tmp_path, {"tests/a.test.ts": spec(BED).replace("\n", "\r\n"), "tests/b.test.ts": spec(BED), "tests/c.test.ts": spec(BED).replace("\n", "\r\n", 3)})["fixes"]
    assert len(f["at"]) == 2 and "\n" not in f["texts"]["tests/a.test.ts"].replace("\r\n", "") and "\r" not in f["texts"]["tests/b.test.ts"]


@pytest.mark.parametrize("a, b, why", [
    (spec(BED), spec(BED.replace("'raised'", "'flat'")), None),  # another word between quotes is another function
    (spec(BED), spec(BED.replace("size = 3", "size = 4")), None),
    (spec("const kind = 'raised';\n" + BED.replace("'raised'", "kind")), spec("const kind = 'flat';\n" + BED.replace("'raised'", "kind")), "uses kind, which its own file makes"),
    (spec("const { kind } = open();\n" + BED.replace("'raised'", "kind")), spec("const { kind } = open();\n" + BED.replace("'raised'", "kind")), "uses kind, which its own file makes"),
    (spec(BED.replace("'raised'", "kind"), "import { kind } from './a1';\n"), spec(BED.replace("'raised'", "kind"), "import { kind } from './b1';\n"), "kind is not the same thing"),
    (spec(BED) + "vi.mock('./x', () => ({ bed: makeBed('x') }));\n", spec(BED), "while a mock is set up"),
    (spec(BED + "const wrap = () => makeBed('b');\n") + "const m = vi.hoisted(() => wrap());\n", spec(BED), "while a mock is set up"),
    (spec(BED.replace("'raised'", "__dirname")), spec(BED.replace("'raised'", "__dirname")), "its own place"),
    (spec(BED.replace("'raised'", "read('./x.json')")), spec(BED.replace("'raised'", "read('./x.json')")), "its own place"),
    (spec(BED, ""), spec(BED), "no module"),
    (spec(BED, "const x = require('x');\nimport { it } from 'vitest';\n"), spec(BED), "uses require"),
])
def test_what_is_not_certain_is_left_to_people(tmp_path, a, b, why):
    got = planned(tmp_path, {"tests/a.test.ts": a, "tests/b.test.ts": b})
    assert got["fixes"] == [] and ([why in e["why"] for e in got["edges"]] == [True] if why else got["edges"] == [])


@pytest.mark.parametrize("one, two, why", [
    ("tests/a.test.ts", "e2e/b.test.ts", "far apart"), ("web/tests/a.test.ts", "api/tests/b.test.ts", "more than one package"), ("tests/__tests__/a.ts", "tests/__tests__/b.ts", "counts as a test"), ("src/routes/a.test.ts", "src/routes/b.test.ts", "counts as a page")])
def test_no_place_for_it(tmp_path, one, two, why):
    got = planned(tmp_path, {one: spec(BED), two: spec(BED), "web/package.json": "{}", "api/package.json": "{}"})
    assert got["fixes"] == [] and why in got["edges"][0]["why"]


def test_round_in_a_circle(tmp_path):
    use = BED.replace("'raised'", "kind")
    got = planned(tmp_path, {"src/shop/a.ts": f"import {{ kind }} from './kind';\n{use}\nexport const a = 1;\n", "src/shop/b.ts": f"import {{ kind }} from './kind';\n{use}\nexport const b = 1;\n", "src/shop/kind.ts": "import { a } from './a';\nexport const kind = a;\n"}, product=True)
    assert got["fixes"] == [] and "circle" in got["edges"][0]["why"]


def test_one_with_a_reason_to_stay(tmp_path):
    assert planned(tmp_path, {"tests/a.test.ts": spec(BED), "tests/b.test.ts": spec(BED), keep.FILE: keep.line("tests/b.test.ts", "makeBed", "so")})["fixes"] == []


PY = "def rows(text, at=os.sep):\n    # a note\n    text = text.strip()\n    return [x.split(at) for x in text.splitlines() if x]\n"


def case(name, body=PY, more=""):
    return f'"""Tests."""\nimport os\nimport unittest\n\n\n{body}\n\nclass T(unittest.TestCase):\n    def test_{name}(self):\n        self.assertEqual(rows("a/b", "/"), [["a", "b"]])\n{more}'


def test_python(tmp_path):
    [f] = planned(tmp_path, {"tests/test_a.py": case("a"), "tests/test_b.py": case("b")})["fixes"]
    assert f["added"] == {"tests/rows.py": "import os\n\n\n" + PY}
    assert f["texts"]["tests/test_a.py"].startswith('"""Tests."""\nimport unittest\nfrom rows import rows\n\n\nclass T(')
    [f] = planned(tmp_path / "2", {"tests/__init__.py": "", "tests/test_a.py": case("a"), "tests/test_b.py": case("b")})["fixes"]
    assert "from .rows import rows" in f["texts"]["tests/test_b.py"]


@pytest.mark.parametrize("body, why", [(PY.replace("x.split(at)", "cut(x)"), "uses cut, and it cannot tell"), ("COUNT = 0\n\n\ndef rows(text):\n    global COUNT\n    COUNT += 1\n    print(COUNT)\n    return text\n", "its file keeps"),
                                       ("@cached\n" + PY, "a mark above it"), ("SEP = '/'\n\n\n" + PY.replace("os.sep", "SEP"), "uses SEP, which its own file makes")])
def test_python_that_is_not_certain(tmp_path, body, why):
    got = planned(tmp_path, {"tests/test_a.py": case("a", body), "tests/test_b.py": case("b", body)})
    assert got["fixes"] == [] and why in got["edges"][0]["why"]


# ---- on a branch ----

SUM = "def total(some):\n    out = 0\n    for x in some:\n        out += x\n    return out\n"


@pytest.fixture
def shop(tmp_path, monkeypatch):
    """Three helpers are there twice. A test reads its own file and wants to find one of them in it, which no plan can know."""
    reads = "\n    def test_mine(self):\n        self.assertIn('def ' + 'total', open(__file__).read())\n"
    third = "\n\ndef last(some):\n    out = None\n    for out in some:\n        pass\n    return out\n"
    commit(tmp_path / "shop", {"tests/test_a.py": case("a", PY + "\n\n" + SUM + third, reads), "tests/test_b.py": case("b", PY + "\n\n" + SUM + third), "notes.txt": "x"})
    monkeypatch.setattr(branch, "offers", lambda repo, at: [TEST])
    return tmp_path / "shop"


def go(shop, *picked, **how):
    fix.look(str(shop))
    return branch.attempt([{"path": str(shop), "version": "HEAD"}], str(shop), list(picked), fixes=True, **how)


def test_what_the_tests_do_not_pass_with_is_left_out(shop):
    (shop / "notes.txt").write_text("not committed")
    before = everything(shop)
    got = go(shop, TEST["id"])
    assert got["verdict"] == "ready", got
    assert [f["name"] for f in got["out"]] == ["total"] and sorted(f["name"] for f in got["fixes"]) == ["last", "rows"] and "1 did not" in got["why"]
    new = shop.parent / "shop-tidy-1"
    assert got["folder"] == str(new) and got["branch"] == "gmst-tidy-1" == ask(new, "rev-parse", "--abbrev-ref", "HEAD")
    said = ask(shop, "log", "--format=%s", "main..gmst-tidy-1").split("\n")
    assert sorted(said) == ["Bring in last from one place", "Bring in rows from one place"]
    changed = ask(shop, "diff", "--name-status", "main", "gmst-tidy-1").split("\n")
    assert changed == ["A\ttests/last.py", "A\ttests/rows.py", "M\ttests/test_a.py", "M\ttests/test_b.py"]
    assert "def total" in got["left"][0] and "left" not in work.load("fixed")  # what the tests said is not written down
    assert got["show"].endswith(f"diff {ask(shop, 'rev-parse', '--short=12', 'main')} HEAD")
    assert everything(shop) == before and work.load("fixed")["verdict"] == "ready" and work.load("tried") is None


def test_without_tests_it_says_so(shop):
    got = go(shop)
    assert got["verdict"] == "untested" and len(got["fixes"]) == 3 and ask(shop, "log", "--oneline", "main..gmst-tidy-1").count("\n") == 2


def test_no_branch_when_none_of_them_works(shop, monkeypatch):
    one = TEST | {"command": ["python", "-c", "import sys, os; sys.exit(os.path.exists('tests/rows.py') or os.path.exists('tests/total.py') or os.path.exists('tests/last.py'))"]}
    monkeypatch.setattr(branch, "offers", lambda repo, at: [one])
    got = go(shop, TEST["id"])
    assert got["verdict"] == "broke" and got["branch"] == "" and len(got["out"]) == 3 and "gmst-tidy" not in ask(shop, "for-each-ref")


def test_tests_that_fail_before_say_nothing(shop, monkeypatch):
    monkeypatch.setattr(branch, "offers", lambda repo, at: [TEST | {"command": ["python", "-c", "raise SystemExit(1)"]}])
    got = go(shop, TEST["id"])
    assert got["verdict"] == "unsure" and "before the fixes either" in got["why"] and len(got["fixes"]) == 3


def test_a_newer_commit_ends_the_plan(shop):
    fix.look(str(shop))
    commit(shop, {"more.txt": "x"})
    with pytest.raises(ValueError, match="Look again first"):
        branch.attempt([{"path": str(shop), "version": "HEAD"}], str(shop), [], fixes=True)


def test_a_new_file_never_lands_on_another(shop):
    at = ask(shop, "rev-parse", "HEAD")
    for path in ("notes.txt", "Notes.TXT", "notes.txt/a", "tests"):
        with pytest.raises(ValueError, match="there already"):
            branch.make(str(shop), at, {}, {}, "x", {path: "y"})


def test_the_command(shop, capsys):
    assert cli.main(["fix", str(shop)]) == 0
    out = capsys.readouterr().out
    assert "CAN BE ONE: 3 functions" in out and "tests/rows.py (a new file)" in out and not (shop.parent / "shop-tidy-1").exists()
    plan = work.load("fix")["id"]
    assert f"--yes {plan}" in out
    assert cli.main(["fix", str(shop), "--try", "--no-run"]) == 2  # nobody said yes
    assert cli.main(["fix", str(shop), "--try", "--no-run", "--yes", "abc"]) == 2 and not (shop.parent / "shop-tidy-1").exists()
    capsys.readouterr()
    assert cli.main(["fix", str(shop), "--try", "--no-run", "--yes", plan]) == 0
    assert "NOT TESTED" in capsys.readouterr().out and (shop.parent / "shop-tidy-1/tests/rows.py").exists()
    assert cli.main(["fix", str(shop), "--json"]) == 0 and json.loads(capsys.readouterr().out)["id"] == plan


@pytest.mark.skipif(not NODE, reason="node is not here")
def test_the_fixed_javascript_runs(tmp_path):
    bed = BED.replace(": string", "")
    test = "import {{ test }} from 'node:test';\nimport assert from 'node:assert';\nimport {{ soil }} from '{up}src/soil.js';\n\n" + bed.replace("'raised'", "soil").replace("{", "{{").replace("}", "}}") + "\ntest('a', () => {{\n  assert.equal(makeBed('x').kind, 'peat');\n}});\n"
    files = {"package.json": '{"type": "module"}', "src/soil.js": "export const soil = 'peat';\n", "tests/a.test.js": test.format(up="../"), "tests/deep/b.test.js": test.format(up="../../")}
    [f] = planned(tmp_path, files)["fixes"]
    for path, text in (f["texts"] | f["added"]).items():
        (tmp_path / "shop" / path).parent.mkdir(exist_ok=True)
        (tmp_path / "shop" / path).write_text(text)
    assert "soil" not in f["texts"]["tests/a.test.js"]
    got = subprocess.run([NODE, "--test", "tests/a.test.js", "tests/deep/b.test.js"], cwd=tmp_path / "shop", capture_output=True, text=True, timeout=60)
    assert got.returncode == 0, got.stdout
