"""What stands in several files of JavaScript or TypeScript. git puts each patch in place, in a made-up repository, and Node says whether it still does the same."""

import json
import re
import shutil
import subprocess

import pytest
from test_whole import made

from gmst import once_js, once_over

ROWS = "\n".join(f"  water({n}, {{ deep: [{n}, {n}] }});" for n in range(14))
WATER = "export const log = [];\nexport function water(n, how) {\n  log.push(n, how);\n  return log.length;\n}\n"
TIDY = """  function tidy(row) {
    const out = [];
    for (const x of row) {
      if (x > 2) {
        out.push(x * 2);
      }
    }
    // the small ones last
    for (const x of row) {
      if (x <= 2) {
        out.push(x);
      }
    }
    return out;
  }
"""


def garden(beds, pots, more=None):
    main = "import { bed } from './garden/beds.mjs';\nimport { pot } from './garden/pots.mjs';\nimport { log } from './garden/water.mjs';\nconsole.log(JSON.stringify([bed(3), pot(4), log]));\n"
    return {
        "package.json": json.dumps({"name": "garden", "private": True, "main": "src/index.mjs"}),
        "src/index.mjs": main,
        "src/garden/water.mjs": WATER,
        "src/garden/beds.mjs": beds,
        "src/garden/pots.mjs": pots,
    } | (more or {})


def says(tmp_path, files, name):
    if not shutil.which("node"):
        pytest.skip("needs Node")
    for p, text in files.items():
        (tmp_path / name / p).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name / p).write_text(text, encoding="utf-8")
    run = subprocess.run(["node", str(tmp_path / name / "src/index.mjs")], capture_output=True, encoding="utf-8")
    assert not run.returncode, run.stderr
    return run.stdout


def same(tmp_path, files):
    got, now = made(tmp_path, files)
    assert says(tmp_path, now, "after") == says(tmp_path, files, "before")
    return got, now


TAKE = "import { water } from './water.mjs';\n\n"


def test_lines_of_two_files_go_to_one_that_both_bring_in(tmp_path):
    beds = f"{TAKE}export function bed(x) {{\n  const all = [x];\n{ROWS}\n  return all;\n}}\n"
    pots = f"{TAKE}export function pot(x) {{\n{ROWS}\n  const size = water(x);\n  return size;\n}}\n"
    got, now = same(tmp_path, garden(beds, pots))
    [one] = got["merged"]
    assert one["name"] == "waterSteps" and one["at"] == [["src/garden/beds.mjs", 5], ["src/garden/pots.mjs", 4]], one
    assert one["to"] == "src/garden/helpers/water-steps.mjs" and now[one["to"]].count("deep") == 14
    for p in ("src/garden/beds.mjs", "src/garden/pots.mjs"):
        assert "deep" not in now[p] and "import { waterSteps } from './helpers/water-steps.mjs';" in now[p], now[p]


def test_a_function_in_a_function_goes_to_where_others_can_take_it(tmp_path):
    beds = f"{TAKE}export function bed(x) {{\n{TIDY}\n  return tidy([1, x, water(x)]);\n}}\n"
    pots = f"{TAKE}export function pot(x) {{\n{TIDY.replace('    // the small ones last', '')}\n  return tidy([x, 9, water(x)]);\n}}\n"
    got, now = same(tmp_path, garden(beds, pots))
    [one] = got["merged"]
    assert one["name"] == "tidy" and "function tidy" not in now["src/garden/beds.mjs"] + now["src/garden/pots.mjs"]
    assert "// the small ones last" in now[one["to"]] and now["src/garden/beds.mjs"].count("tidy") == 3


@pytest.mark.parametrize(
    "change",
    [
        lambda t: t.replace("x * 2", "x * size"),  # of the function around it
        lambda t: t.replace("const out = [];", "const out = [this];"),
        lambda t: t.replace("  function tidy", "  // for the spring\n  function tidy"),
        lambda t: t + "  tidy = water;\n",
    ],
)
def test_a_function_that_needs_what_is_around_it_stays(change):
    text = (
        "import { water } from './water';\n\nexport function NAME(size) {\n"
        + change(TIDY)
        + "  return tidy([size]);\n}\n"
    )
    files = {f"{n}.js": (text.replace("NAME", n), ".js") for n in ("bed", "pot")}
    assert once_over.merge(files) == ({}, [])


def test_what_fix_does_not_take_is_as_it_was(tmp_path):
    """Both use LOW, which each file makes itself."""
    rows = ROWS.replace("water(3,", "water(LOW,")
    beds = f"{TAKE}const LOW = 1;\n\nexport function bed(x) {{\n{rows}\n  return x;\n}}\n"
    pots = f"{TAKE}const LOW = 2;\n\nexport function pot(x) {{\n{rows}\n  return [x];\n}}\n"
    got, now = same(tmp_path, garden(beds, pots))
    assert not got["patch"] and now["src/garden/beds.mjs"] == beds


def test_a_second_thing_still_becomes_one_when_the_first_cannot(tmp_path):
    rows = ROWS.replace("water(3,", "water(LOW,")
    beds = f"{TAKE}const LOW = 1;\n\nexport function bed(x) {{\n{rows}\n{TIDY}\n  return tidy([x, 1]);\n}}\n"
    pots = f"{TAKE}const LOW = 2;\n\nexport function pot(x) {{\n{rows}\n{TIDY}\n  return tidy([x]);\n}}\n"
    got, now = same(tmp_path, garden(beds, pots))
    assert [x["name"] for x in got["merged"]] == ["tidy"] and "LOW, {" in now["src/garden/beds.mjs"]


def test_all_places_are_one_and_none_only_calls_another(tmp_path):
    """Twice in one file and once in the other: one function for the three."""
    beds = f"{TAKE}export function bed(x) {{\n{ROWS}\n  return pots(x);\n}}\n\nfunction pots(x) {{\n{ROWS}\n  return x;\n}}\n"
    pots = f"{TAKE}export function pot(x) {{\n{ROWS}\n  return [x];\n}}\n"
    got, now = same(tmp_path, garden(beds, pots))
    [one] = got["merged"]
    assert len(one["at"]) == 3 and "".join(now.values()).count("deep: [3, 3]") == 1


def test_what_somebody_keeps_stays(tmp_path):
    beds = f"{TAKE}export function bed(x) {{\n{ROWS}\n  return x;\n}}\n"
    pots = f"{TAKE}export function pot(x) {{\n{ROWS}\n  return [x];\n}}\n"
    keep = {".gmst.toml": '[[keep]]\nwhat = "src/garden/beds.mjs:bed"\nbecause = "it is read aloud"\n'}
    assert not made(tmp_path, garden(beds, pots, keep))[0]["patch"]


def test_the_same_files_give_the_same_patch_in_any_order():
    text = "import { water } from './water';\n\nexport function NAME(size) {\n" + ROWS + "\n  return size;\n}\n"
    files = {f"{n}.ts": (text.replace("NAME", n), ".ts") for n in ("bed", "pot", "hut", "shed")}
    one, two = once_over.merge(files), once_over.merge(dict(reversed(files.items())))
    assert one[0] == two[0] and len(one[0]) == 4 and not re.search("deep", one[0]["bed.ts"].split("export")[1])


def test_the_body_of_a_function_with_a_type_is_looked_at_too():
    f = once_js._File(
        "type A = {\n  a(): void\n  b: 1\n}\nfunction a(x: A): Map<string, {}> {\n  return b\n}\nfunction c(): void\nclass D {\n}\n",
        ".ts",
    )
    assert [f.w.line(a) for a, _ in f.blocks()] == [5]


def test_a_function_that_is_handed_to_a_listener_stays(tmp_path):
    """With one function for both files, the one that stops to listen would take away the listener of the other."""
    go = "  function go(e) {\n    water('go');\n    water(e.type);\n    if (e.type === 'press') {\n      water(1);\n      water(2);\n      water(3);\n      water(4);\n    }\n  }\n"
    text = "export function NAME(x) {\n" + go + "  x.addEventListener('press', go);\n"
    text += "  return () => x.removeEventListener('press', go);\n}\n"
    beds, pots = TAKE + text.replace("NAME", "bed"), TAKE + text.replace("NAME", "pot")
    main = "import { bed } from './garden/beds.mjs';\nimport { pot } from './garden/pots.mjs';\nimport { log } from './garden/water.mjs';\n"
    main += "const x = new EventTarget();\nconst stop = bed(x);\npot(x);\nx.dispatchEvent(new Event('press'));\nstop();\nx.dispatchEvent(new Event('press'));\nconsole.log(log.length);\n"
    got, _ = same(tmp_path, garden(beds, pots, {"src/index.mjs": main}))
    assert not got["merged"]


def test_a_function_that_is_only_called_or_used_at_once_goes(tmp_path):
    text = f"export function NAME(x) {{\n{TIDY}\n  return [[x, 1], [2, x]].map(tidy);\n}}\n"
    got, _ = same(tmp_path, garden(TAKE + text.replace("NAME", "bed"), TAKE + text.replace("NAME", "pot")))
    assert [x["name"] for x in got["merged"]] == ["tidy"]


def test_shared_lines_always_get_a_file_of_their_own(tmp_path):
    """A file in shared/ loads more than these lines need, and a test may put something else in its place."""
    beds = f"{TAKE}import './shared/first.mjs';\n\nexport function bed(x) {{\n{ROWS}\n  return [x];\n}}\n".replace(
        "'./", "'../"
    ).replace("../shared/", "./")
    pots = f"{TAKE}export function pot(x) {{\n{ROWS}\n  return x;\n}}\n"
    files = garden("export { bed } from './shared/all.mjs';\n", pots) | {
        "src/garden/shared/all.mjs": beds,
        "src/garden/shared/first.mjs": "import { water } from '../water.mjs';\nwater('first');\n",
    }
    got, now = same(tmp_path, files)
    [one] = got["merged"]
    assert one["to"] not in files and "shared/all" not in now["src/garden/pots.mjs"]
