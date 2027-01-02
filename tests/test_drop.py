"""The draft that takes unused code out. Every patch here is put in place by git itself, in a made-up repository."""

import json
import shutil
import subprocess
import sys

import pytest
from made import GIT

from gmst import drop, git, unused

START = {"package.json": json.dumps({"name": "garden", "main": "src/index.ts"})}


def repo(path, files):
    path.mkdir()
    subprocess.run([*GIT, "init", "-q"], cwd=path, check=True)
    for name, text in files.items():
        (path / name).parent.mkdir(parents=True, exist_ok=True)
        (path / name).write_bytes(text if isinstance(text, bytes) else text.encode())
    subprocess.run([*GIT, "add", "."], cwd=path, check=True)
    subprocess.run([*GIT, "commit", "-qm", "x"], cwd=path, check=True)
    return drop.Version(str(path), git.commit(str(path), "HEAD"))


def idle(v):
    r = unused.Repo()
    for path, ext, text in v.every():
        (r.add if ext in unused.READS else r.other)(path, text, ext)
    return [x | {"also": len(x["with"])} for x in r.look()]


def put(path, got):
    """The files after git put the patch in place."""
    subprocess.run([*GIT, "apply", "--index", "-"], cwd=path, input=got["patch"], check=True)
    return {
        p.relative_to(path).as_posix(): p.read_bytes().decode()
        for p in path.rglob("*")
        if p.is_file() and ".git" not in p.parts
    }


def gone(tmp_path, files):
    v = repo(tmp_path / "r", files)
    items = idle(v)
    got = drop.draft(v, items)
    return items, got, put(tmp_path / "r", got) if got["patch"] else files


def test_a_function_goes_with_its_comment_what_only_it_used_and_the_import(tmp_path):
    _, got, now = gone(
        tmp_path,
        START
        | {
            "src/index.ts": "import { water } from './beds';\nwater();\n",
            "src/beds.ts": "import { cut, join } from './tools';\n\n// Waters.\nexport function water() { join(); }\n\n/**\n * Mows.\n */\nexport function mow() {\n  rake(cut());\n}\n\nfunction rake(x) {\n  return x;\n}\n\nexport const pots = water();\n",
            "src/tools.ts": "export function cut() {}\nexport function join() {}\n",
        },
    )
    assert (
        got["out"] == []
        and now["src/beds.ts"]
        == "import { join } from './tools';\n\n// Waters.\nexport function water() { join(); }\n"[:-1] + "\n"
        and now["src/tools.ts"] == "export function join() {}\n"
    )


def test_the_line_that_hands_it_on_goes_too(tmp_path):
    _, got, now = gone(
        tmp_path,
        {
            "package.json": '{"name": "garden", "private": true}',
            "src/main.ts": "import { water } from './all';\nwater();\n",
            "src/all.ts": "import { mow } from './beds';\nexport { water } from './beds';\n",
            "src/beds.ts": "export function water() {}\nexport function mow() {}\n",
        },
    )
    assert (
        got["out"] == []
        and now["src/all.ts"] == "export { water } from './beds';\n"
        and now["src/beds.ts"] == "export function water() {}\n"
    )


def test_a_whole_file_goes(tmp_path):
    _, got, now = gone(tmp_path, START | {"src/index.ts": "a();\n", "src/my old.ts": "export const a = 1;"})
    assert got["files"] == 1 and "src/my old.ts" not in now and b"No newline at end of file" in got["patch"]


def test_lines_that_end_like_windows_stay_so(tmp_path):
    _, _, now = gone(
        tmp_path,
        {
            "app/main.py": "from app.beds import water\r\nwater()\r\n",
            "app/__init__.py": "",
            "app/beds.py": "import os\r\nimport re\r\n\r\n\r\ndef water():\r\n    return os.sep\r\n\r\n\r\ndef mow():\r\n    return re.escape('a')\r\n",
        },
    )
    assert now["app/beds.py"] == "import os\r\n\r\n\r\ndef water():\r\n    return os.sep\r\n"


def test_a_file_without_a_last_line_end(tmp_path):
    _, _, now = gone(
        tmp_path,
        START
        | {
            "src/index.ts": "import { water } from './beds';\nwater();\n",
            "src/beds.ts": "export function mow() {}\n\nexport function water() {}",
        },
    )
    assert now["src/beds.ts"] == "export function water() {}"


@pytest.mark.parametrize(
    ("beds", "why"),
    [
        ("export function water() {}\n// eslint-disable-next-line\nexport function mow() {}\n", "comment above"),
        ("export function water() {}\nexport function mow() {} export const pots = 1;\n", "shares a line"),
    ],
)
def test_what_is_not_sure_stays_out_and_says_why(tmp_path, beds, why):
    items, got, _ = gone(
        tmp_path, START | {"src/index.ts": "import { water } from './beds';\nwater();\n", "src/beds.ts": beds}
    )
    assert items and got["in"] == [] and got["patch"] == b"" and why in got["out"][0][1]


def test_where_else_it_is_named(tmp_path):
    v = repo(
        tmp_path / "r",
        START
        | {
            "src/index.ts": "import { water } from './beds';\nwater();\n",
            "src/beds.ts": "export function water() {}\n// mow comes later\nexport function mow() {\n  mow;\n}\n",
            "README.md": "Call mow() first.\n",
            "src/other.ts": "const mow = 1;\nstart(mow);\n",
            "tests/a.test.ts": "it('mow', () => {});\n",
            "a.yml": "run: mow\n",
        },
    )
    [x] = [x for x in idle(v) if x["name"] == "mow"]
    [some], big = drop.named(v, [x])
    assert big == 0 and sorted((m["path"], m["line"], m["what"]) for m in some) == [
        ("README.md", 1, "document"),
        ("a.yml", 1, "setting"),
        ("src/beds.ts", 2, "comment"),
        ("src/other.ts", 1, "other"),
        ("src/other.ts", 2, "other"),
        ("tests/a.test.ts", 1, "test"),
    ]


# ---- after the patch the program still does the same ----

BEDS = "def mow():\n    pass\n\n\ndef water():\n    print('wet')\n"
PY = {
    "over several lines": (
        {"app/main.py": "from app.beds import (\n    mow,\n    water,\n)\nwater()\n"},
        "from app.beds import (\n    water,\n)\nwater()\n",
    ),
    "over several lines, two on one": (
        {"app/main.py": "from app.beds import (mow,\n                      water)\nwater()\n"},
        "from app.beds import (\n    water,\n)\nwater()\n",
    ),
    "with a remark": (
        {"app/main.py": "from app.beds import mow, water  # noqa: F401\nwater()\n"},
        "from app.beds import water  # noqa: F401\nwater()\n",
    ),
    "in a function": (
        {"app/main.py": "def run():\n    from app.beds import mow, water\n    water()\nrun()\n"},
        "def run():\n    from app.beds import water\n    water()\nrun()\n",
    ),
    "through another": (
        {"app/main.py": "from app.all import mow, water\nwater()\n", "app/all.py": "from app.beds import mow, water\n"},
        "from app.all import water\nwater()\n",
    ),
    "with another name": (
        {"app/main.py": "from app.beds import mow as cut, water as wet\nwet()\n"},
        "from app.beds import water as wet\nwet()\n",
    ),
    "a try": (
        {
            "app/main.py": "try:\n    from app.beds import mow\nexcept ImportError:\n    pass\nfrom app.beds import water\nwater()\n"
        },
        None,
    ),
    "a second statement": ({"app/main.py": "from app.beds import mow, water; water()\n"}, None),
    "remarks between": ({"app/main.py": "from app.beds import (mow, water,  # both\n    )\nwater()\n"}, None),
    "a whole file": (
        {"app/main.py": "from app import (beds, old)\nbeds.water()\n", "app/old.py": "def dig():\n    pass\n"},
        "from app import (beds)\nbeds.water()\n",
    ),
    "on one line with something else": (
        {
            "app/main.py": "from app.beds import water\nfrom app.pots import pot\nwater()\nprint(pot)\n",
            "app/pots.py": "pot = 1\nold = 2; print('filled')\n",
        },
        "from app.beds import water\nfrom app.pots import pot\nwater()\nprint(pot)\n",
    ),
    "what an import does": (
        {
            "app/main.py": "from app.beds import water\nfrom app.pots import pot\nimport sys\nwater()\nprint(pot, sys.flags.rain if hasattr(sys.flags, 'rain') else getattr(sys, 'rain', 0))\n",
            "app/pots.py": "from app.rain import fall\npot = 1\n\n\ndef old():\n    fall()\n",
            "app/rain.py": "import sys\nsys.rain = 3\n\n\ndef fall():\n    pass\n",
        },
        None,
    ),
}


@pytest.mark.parametrize("case", PY)
def test_a_python_program_does_the_same_after_it(tmp_path, case):
    files, main = PY[case]
    files = {"app/__init__.py": "", "app/beds.py": BEDS} | files
    v = repo(tmp_path / "r", files)
    items, before = idle(v), run(tmp_path / "r", sys.executable, "-B", "-m", "app.main")
    assert before and items
    got = drop.draft(v, items)
    now = put(tmp_path / "r", got) if got["patch"] else files
    assert run(tmp_path / "r", sys.executable, "-B", "-m", "app.main") == before
    assert main is None or now["app/main.py"] == main
    assert main is not None or got["out"]


def run(path, *words):
    return subprocess.run(words, cwd=path, check=True, capture_output=True, text=True).stdout


TOP = "import { water } from './beds.js';\nwater();\n"
JS_BEDS = "export function water() { console.log('wet', globalThis.rain); }\nexport function mow() {}\n"
JS = {
    "through two others": (
        {
            "src/index.js": "import { water } from './all.js';\nwater();\n",
            "src/all.js": "export { water, mow } from './mid.js';\n",
            "src/mid.js": "export { water, mow } from './beds.js';\n",
        },
        {"src/all.js": "export { water } from './mid.js';\n"},
    ),
    "brought in through another": (
        {
            "src/index.js": "import { water, mow } from './all.js';\nwater();\n",
            "src/all.js": "export { water, mow } from './beds.js';\n",
        },
        {"src/index.js": "import { water } from './all.js';\nwater();\n"},
    ),
    "from the same folder": (
        {
            "src/index.js": "import { go } from './garden/index.js';\ngo();\n",
            "src/garden/index.js": "export { water, mow } from '../beds.js';\nexport { go } from './go.js';\n",
            "src/garden/go.js": "import { water, mow } from './index.js';\nexport function go() { water(); }\n",
        },
        {"src/garden/go.js": "import { water } from './index.js';\nexport function go() { water(); }\n"},
    ),
    "the first of a file": (
        {
            "src/index.js": "import mow, { water } from './beds.js';\nwater();\n",
            "src/beds.js": "export function water() { console.log('wet'); }\nexport default function mow() {}\n",
        },
        {"src/index.js": "import { water } from './beds.js';\nwater();\n"},
    ),
    "the first, handed on": (
        {
            "src/index.js": "import { water } from './all.js';\nwater();\n",
            "src/all.js": "export { default as mow, water } from './beds.js';\n",
            "src/beds.js": "export function water() { console.log('wet'); }\nexport default function mow() {}\n",
        },
        {"src/all.js": "export { water } from './beds.js';\n"},
    ),
    "a remark above it": (
        {
            "src/index.js": "import { water } from './all.js';\nwater();\n",
            "src/all.js": "export {\n  water,\n  // for the lawn, and more\n  mow,\n} from './beds.js';\n",
        },
        {"src/all.js": "export {\n  water,\n  // for the lawn, and more\n} from './beds.js';\n"},
    ),
    "a remark on the same line": (
        {
            "src/index.js": "import { water } from './all.js';\nwater();\n",
            "src/all.js": "export { water, /* lawn */ mow } from './beds.js';\n",
        },
        None,
    ),
    "what an import does": (
        {
            "src/index.js": "import { water } from './beds.js';\nwater();\nconsole.log(globalThis.rain);\n",
            "src/beds.js": "import { pour } from './rain.js';\nexport function water() { console.log('wet'); }\nexport function mow() { pour(); }\n",
            "src/rain.js": "globalThis.rain = 3;\nexport function pour() {}\n",
        },
        None,
    ),
    "what an import does that nobody uses": (
        {
            "src/index.js": "import { pour } from './rain.js';\nimport { water } from './beds.js';\nwater();\n",
            "src/rain.js": "globalThis.rain = 3;\nexport function pour() {}\n",
        },
        None,
    ),
    "what another loads too": (
        {
            "src/index.js": "import './rain.js';\nimport { water } from './beds.js';\nwater();\n",
            "src/beds.js": "import { pour } from './rain.js';\nexport function water() { console.log('wet', globalThis.rain); }\nexport function mow() { pour(); }\n",
            "src/rain.js": "globalThis.rain = 3;\nexport function pour() {}\n",
        },
        {"src/beds.js": "export function water() { console.log('wet', globalThis.rain); }\n"},
    ),
    "on one line with something else": (
        {
            "src/index.js": TOP,
            "src/beds.js": "export function water() { console.log('wet', globalThis.rain); }\nexport const mow = 1; globalThis.rain = 3;\n",
        },
        None,
    ),
    "when it is needed": (
        {
            "src/index.js": TOP + "import('./tools.js').then((m) => m.mow());\n",
            "src/tools.js": "export function mow() { console.log('mown'); }\n",
        },
        {"src/tools.js": "export function mow() { console.log('mown'); }\n"},
    ),
    "when it is needed, under another name": (
        {
            "src/index.js": TOP + "const { mow: cut } = await import('./tools.js');\ncut();\n",
            "src/tools.js": "export function mow() { console.log('mown'); }\n",
        },
        {"src/tools.js": "export function mow() { console.log('mown'); }\n"},
    ),
}


@pytest.mark.skipif(not shutil.which("node"), reason="there is no Node here")
@pytest.mark.parametrize("case", JS)
def test_a_program_in_javascript_does_the_same_after_it(tmp_path, case):
    files, want = JS[case]
    files = {
        "package.json": '{"name": "garden", "private": true, "type": "module", "main": "src/index.js"}',
        "src/beds.js": JS_BEDS,
    } | files
    v = repo(tmp_path / "r", files)
    items, before = idle(v), run(tmp_path / "r", "node", "src/index.js")
    assert before and items
    got = drop.draft(v, items)
    now = put(tmp_path / "r", got) if got["patch"] else files
    assert run(tmp_path / "r", "node", "src/index.js") == before
    assert want is None or {k: now[k] for k in want} == want
    assert want is not None or got["out"]


def test_a_short_name_in_the_settings_is_followed(tmp_path):
    _, got, now = gone(
        tmp_path,
        START
        | {
            "tsconfig.json": '{"compilerOptions": {"paths": {"@/*": ["./src/*"]}}}',
            "src/index.ts": "import { water, type Mow } from '@/beds';\nwater();\n",
            "src/beds.ts": "export function water() {}\nexport type Mow = 1;\n",
        },
    )
    assert not got["out"] and now["src/index.ts"] == "import { water } from '@/beds';\nwater();\n"


@pytest.mark.parametrize(
    ("files", "why"),
    [
        ({"src/beds.ts": b"export function water() {}\r\nexport function mow() {}\n"}, "ends its lines in two ways"),
        (
            {"src/beds.ts": "export function water() {} // f\u00fcr\nexport function mow() {}\n".encode("latin-1")},
            "is not UTF-8",
        ),
        (
            {
                "src/page.vue": "<script>\nimport { mow } from './beds';\n</script>\n",
                "src/beds.ts": "export function water() {}\nexport function mow() {}\n",
            },
            "",
        ),
        ({"src/beds.ts": "export function water() {}\nexport function mow() {}\nmow.wide = 1;\n"}, ""),
    ],
)
def test_what_is_not_certain_stays_out_and_says_why(tmp_path, files, why):
    v = repo(tmp_path / "r", START | {"src/index.ts": "import { water } from './beds';\nwater();\n"} | files)
    got = drop.draft(v, [{"path": "src/beds.ts", "line": 2, "name": "mow", "kind": "function", "lines": 1, "with": []}])
    assert not got["patch"] and not got["in"] and why in got["out"][0][1]


def test_a_dart_import_that_shows_it_keeps_it_out(tmp_path):
    v = repo(
        tmp_path / "r",
        {
            "pubspec.yaml": "name: garden\n",
            "lib/main.dart": "import 'beds.dart' show water, mow;\nvoid main() { water(); }\n",
            "lib/beds.dart": "void water() {}\nvoid mow() {}\n",
        },
    )
    got = drop.draft(
        v, [{"path": "lib/beds.dart", "line": 2, "name": "mow", "kind": "function", "lines": 1, "with": []}]
    )
    assert not got["patch"] and "lib/main.dart" in got["out"][0][1]


def test_what_a_call_makes_is_said(tmp_path):
    _, got, _ = gone(
        tmp_path,
        START
        | {
            "src/index.ts": "import { water } from './beds';\nwater();\n",
            "src/beds.ts": "export function water() {}\nexport const mow = 1;\nexport const rain = water();\n",
        },
    )
    assert len(got["in"]) == 2 and len(got["calls"]) == 1


def test_only_in_a_title_stays(tmp_path):
    v = repo(tmp_path / "r", {"tests/a.test.ts": "it('it.only here', f); it.only('x', f);\n"})
    got = drop.let_run(v, [{"path": "tests/a.test.ts", "at": [[1, "only", "x"]]}])
    assert put(tmp_path / "r", got)["tests/a.test.ts"] == "it('it.only here', f); it('x', f);\n"


def test_what_only_another_one_of_them_brings_in_can_go_in_the_same_draft(tmp_path):
    v = repo(
        tmp_path / "r",
        START
        | {
            "src/index.ts": "",
            "src/beds.ts": "export const beds = 1;\n",
            "src/old.ts": "import { beds } from './beds';\nexport const old = () => beds;\n",
        },
    )
    got = drop.draft(v, [{"path": p, "line": 0, "name": "", "kind": "file"} for p in ("src/beds.ts", "src/old.ts")])
    assert (got["in"], got["out"]) == ([0, 1], [])
    assert put(tmp_path / "r", got).keys() == {"package.json", "src/index.ts"}


def test_what_only_it_used_in_the_same_file_goes_too_and_then_the_file(tmp_path):
    _, got, now = gone(
        tmp_path,
        START
        | {
            "src/index.ts": "import { water } from './beds';\nwater();\n",
            "src/beds.ts": "import Soil, { dig } from './soil';\n\ntype Props = { deep: number };\n\nexport function water() { return dig; }\n\nexport function mow(p: Props) { return new Soil(p.deep); }\n",
            "src/soil.ts": "export default class Soil {}\nexport const dig = 1;\n",
            "src/lawn.ts": "import { sheet } from 'elsewhere';\n\nconst styles = sheet({ green: 1 });\n\ntype Props = { high: number };\n\nexport function Lawn(p: Props) { return [styles.green, p.high]; }\n",
        },
    )
    assert now["src/beds.ts"] == "import { dig } from './soil';\n\nexport function water() { return dig; }\n"
    assert "src/lawn.ts" not in now


def test_a_file_that_a_test_loads_stays_when_it_is_empty(tmp_path):
    _, got, now = gone(
        tmp_path,
        START
        | {
            "src/index.ts": "console.log(1);\n",
            "src/lawn.ts": "import { sheet } from 'elsewhere';\n\nexport function lawn() { return sheet; }\n",
            "src/lawn.test.ts": "import './lawn';\ntest('it loads', () => {});\n",
        },
    )
    assert "src/lawn.ts" in now


WORDS = {
    "src/index.ts": "import { t } from './t';\nimport { bed } from './beds';\nbed();\nt('beds.title');\n",
    "src/t.ts": "import { words } from './en';\nexport const t = (key: string) => words[key];\n",
    "src/beds.ts": "import { t } from './t';\nexport const bed = () => t('beds.title');\nexport const mow = () => t('beds.mow.title');\n",
    "src/en.ts": "export const words = {\n  'beds.title': 'Beds',\n  'beds.mow.title':\n    \"Mow it, don't wait\",\n  'beds.end': 'End',\n};\n",
    "locales/nl.json": '{\n  "beds.title": "Perken",\n  "beds.mow.title": "Maaien"\n}\n',
}


def test_a_text_that_only_it_showed_goes_in_every_language(tmp_path):
    _, got, now = gone(tmp_path, START | WORDS)
    assert now["src/en.ts"] == "export const words = {\n  'beds.title': 'Beds',\n  'beds.end': 'End',\n};\n"
    assert json.loads(now["locales/nl.json"]) == {"beds.title": "Perken"}


@pytest.mark.parametrize(
    "more",
    [
        "import { t } from './t';\nexport const one = (x: string) => t(`beds.${x}.title`);\none('mow');\n",
        "// beds.mow.title is for the printer\nconsole.log(2);\n",
    ],
)
def test_a_text_that_somebody_may_still_ask_for_stays(tmp_path, more):
    files = START | WORDS | {"src/more.ts": more}
    files["src/index.ts"] += "import './more';\n"
    _, got, now = gone(tmp_path, files)
    assert "mow = " not in now["src/beds.ts"]
    assert "beds.mow.title" in now["src/en.ts"] and "beds.mow.title" in now["locales/nl.json"]


@pytest.mark.parametrize(
    "more",
    [
        {"src/more.ts": "import { t } from './t';\nexport const one = (x: string) => t(`${x}.title`);\none('a');\n"},
        {"src/more.ts": "import { t } from './t';\nexport const one = (x: string) => t('beds.' + x);\none('a');\n"},
        {"src/more.ts": "import { t } from './t';\nt('beds.mow.title.long');\n"},
        {"data/needs.json": '{\n  "beds.title": "2",\n  "beds.mow.title": "1"\n}\n'},
        {"locales/fr.json": '{\n  "beds": "x",\n  "beds.mow.title": "a", "b": "c"\n}\n'},  # two in a line
    ],
)
def test_a_text_stays_when_its_key_can_be_made_or_its_list_is_not_certain(tmp_path, more):
    files = START | WORDS | more
    files["src/index.ts"] += "import './more';\n" if "src/more.ts" in more else ""
    _, got, now = gone(tmp_path, files)
    assert "mow = " not in now["src/beds.ts"] and not got["texts"]
    assert all(now[p] == files[p] for p in files if p.startswith("locales/") or p in ("src/en.ts", "data/needs.json"))


def test_a_text_for_one_and_for_many_stays(tmp_path):
    files = {p: t.replace("beds.mow.title", "beds.mow.title_one") for p, t in (START | WORDS).items()}
    _, got, now = gone(tmp_path, files)
    assert "mow = " not in now["src/beds.ts"] and now["locales/nl.json"] == files["locales/nl.json"]


def test_two_texts_go_when_one_key_is_a_part_of_the_other(tmp_path):
    files = START | WORDS
    files["src/beds.ts"] = files["src/beds.ts"].replace(
        "t('beds.mow.title')", "[t('beds.mow.title'), t('beds.mow.title.long')]"
    )
    files["locales/nl.json"] = files["locales/nl.json"].replace(
        'Maaien"', 'Maaien",\n  "beds.mow.title.long": "Gras maaien"'
    )
    _, got, now = gone(tmp_path, files)
    assert json.loads(now["locales/nl.json"]) == {"beds.title": "Perken"} and len(got["texts"]) == 2


def test_the_last_text_of_a_list_goes_and_the_list_can_still_be_read(tmp_path):
    files = START | WORDS | {"locales/nl.json": '{\n  "beds.title": "Perken",\n\n  "beds.mow.title": "Maaien"\n}\n'}
    _, got, now = gone(tmp_path, files)
    assert json.loads(now["locales/nl.json"]) == {"beds.title": "Perken"} and got["texts"] == [["beds.mow.title", 2]]


def test_what_a_list_hands_on_under_another_name_stays(tmp_path):
    files = START | {
        "src/index.ts": "import { water, type Deep } from './beds';\nexport const at: Deep = water();\n",
        "src/beds.ts": "type Props = { deep: number };\n\nexport function water() {}\n\nexport function mow(p: Props) { return p; }\n\nexport { Props as Deep };\n",
    }
    _, got, now = gone(tmp_path, files)
    assert "type Props" in now["src/beds.ts"]
