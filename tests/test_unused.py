"""Code that nobody uses. All repositories here are made up."""

import json
import time

import pytest

from gmst import unused


def look(files: dict[str, str], others=()) -> dict[str, str]:
    """{what is not used: by whom}, with what only that uses."""
    out = {}
    for x in repo(files).look([repo(o) for o in others]):
        for path, name in [(x["path"], x["name"]), *((w[0], w[2]) for w in x["with"])]:
            out[f"{path}:{name}" if name else path] = x["by"]
    return out


def repo(files: dict[str, str]) -> unused.Repo:
    r = unused.Repo()
    for path, text in files.items():
        ext = "." + path.rsplit(".", 1)[-1]
        if ext in unused.READS:
            r.add(path, text, ext, "generated" in path)
        else:
            r.other(path, text, ext)
    return r


START = {"package.json": json.dumps({"name": "garden", "main": "src/index.ts"})}


def test_what_nobody_calls():
    got = look(START | {"src/index.ts": "import { water } from './beds';\nwater();\n", "src/beds.ts": "export function water() { hose(); }\nfunction hose() {}\nexport function mow() { rake(); }\nfunction rake() {}\n",
                        "src/old.ts": "export const pots = 1;\n", "tests/pots.test.ts": "import { dig } from '../src/spade';\ndig();\n", "src/spade.ts": "export function dig() {}\n"})
    assert got == {"src/beds.ts:mow": "nobody", "src/beds.ts:rake": "nobody", "src/old.ts": "nobody", "src/spade.ts": "tests"}


def test_what_only_it_uses_is_told_with_it():
    [x] = [x for x in repo(START | {"src/index.ts": "import { a } from './beds';\na();\n", "src/beds.ts": "export function a() {}\nexport function mow() {\n  rake();\n}\nfunction rake() {\n  b();\n}\nfunction b() {}\n"}).look()]
    assert (x["name"], x["line"], x["lines"], x["all"], sorted(w[2] for w in x["with"])) == ("mow", 2, 3, 7, ["b", "rake"])


@pytest.mark.parametrize("files", [
    {"src/index.ts": "export * from './beds';\n"}, {"src/index.ts": "export { water } from './beds';\n"}, {"src/index.ts": "export { water as rain } from './beds';\n"},
    {"src/index.ts": "import { water } from './beds';\nexport { water };\n"}, {"src/index.ts": "import * as beds from './beds';\nbeds.water();\n"}, {"src/index.ts": "const { water } = require('./beds');\nwater();\n"},
    {"src/index.ts": "const b = await import('./beds');\nb.water();\n"}, {"src/index.ts": "import { water } from './beds.js';\nwater();\n"}, {"src/index.ts": "import { water } from '@/beds';\nwater();\n", "tsconfig.json": '{"compilerOptions": {"baseUrl": ".", "paths": {"@/*": ["src/*"]}}}'},
    {"src/index.ts": "import { rain } from './middle';\nrain();\n", "src/middle.ts": "export { water as rain } from './beds';\n"},
    {"src/index.ts": "export { storm } from './all';\n", "src/all.ts": "export { rain as storm } from './middle';\n", "src/middle.ts": "export { water as rain } from './beds';\n"},
    {"src/index.ts": "a();\n", "src/page.vue": "<script>import { water } from './beds'; water()</script>\n"}, {"src/index.ts": "a();\n", "scripts/run.ts": "import { water } from '../src/beds';\nwater();\n"}])
def test_ways_to_use_it(files):
    assert "src/beds.ts:water" not in (got := look(START | {"src/beds.ts": "export function water() {}\nexport const x = 1;\n"} | files)) and "src/beds.ts" not in got


def test_the_same_name_elsewhere_is_no_use_of_it():
    got = look(START | {"src/index.ts": "import { water } from './beds';\nwater();\n", "src/beds.ts": "export function water() {}\n", "src/pots.ts": "export function water() {}\n"})
    assert got == {"src/pots.ts": "nobody"}


def test_dart():
    got = look({"pubspec.yaml": "name: garden\npublish_to: none\n", "lib/main.dart": "import 'package:garden/beds.dart';\nvoid main() { Bed().water(); }\n",
                "lib/beds.dart": "part 'beds_more.dart';\nclass Bed {\n  void water() {}\n  void mow() {}\n  @override\n  String toString() => '';\n}\n", "lib/beds_more.dart": "part of 'beds.dart';\nclass Pot {}\nint count() => 1;\n",
                "test/beds_test.dart": "import 'package:garden/beds.dart';\nvoid main() { Pot(); }\n"})
    assert got == {"lib/beds.dart:Bed.mow": "nobody", "lib/beds_more.dart": "tests"}


def test_python():
    got = look({"main.py": "from garden.beds import water\nwater()\n", "garden/__init__.py": "", "garden/beds.py": "import functools\n\ndef water():\n    hose()\n\ndef hose(): pass\n\ndef mow(): pass\n\n@app.route('/x')\ndef page(): pass\n"})
    assert got == {"garden/beds.py:mow": "nobody"}


def test_what_a_program_may_find_by_itself_is_left_out():
    got = look(START | {"src/index.ts": "run('src/jobs/nightly.ts');\n", "src/jobs/nightly.ts": "export function job() {}\n", "vite.config.ts": "export default {};\n", "pages/about.tsx": "export default function About() {}\n",
                        "src/types.d.ts": "export interface A {}\n", "src/generated/api.ts": "export function api() {}\n"})
    assert not got


def test_a_name_in_another_repository():
    files = START | {"src/index.ts": "import { water } from './beds';\nwater();\n", "src/beds.ts": "export function water() {}\nexport function mow() {}\n"}
    assert look(files) == {"src/beds.ts:mow": "nobody"}
    assert look(files, [{"src/a.ts": "import { mow } from 'garden';\nmow();\n"}]) == {}
    assert look(files, [{"lib/a.dart": "void main() { mow(); }\n"}]) == {"src/beds.ts:mow": "nobody"}  # another language cannot bring it in


def test_round_in_a_circle():
    got = look(START | {"src/index.ts": "go();\n", "src/a.ts": "import { b } from './b';\nexport function a() { b(); }\n", "src/b.ts": "import { a } from './a';\nexport function b() { a(); }\n"})
    assert got == {"src/a.ts": "nobody", "src/b.ts": "nobody"}


def test_many_files_take_no_time():
    files = START | {"src/index.ts": "import { f0 } from './f0';\nf0();\n"} | {f"src/f{n}.ts": f"import {{ f{n + 1} }} from './f{n + 1}';\nexport function f{n}() {{ f{n + 1}(); }}\nexport function g{n}() {{}}\n" for n in range(2000)}
    began = time.time()
    got = look(files)
    assert len(got) == 2000 and time.time() - began < 15


@pytest.mark.parametrize("text", ["export {", "import {{ from", "class A { b( }", "export default", "export * from", "function", "part of", "enum {", "}" * 99, "const { a, b: { c } } ="])
def test_broken_code_gives_no_error(text):
    look({"a.ts": text, "b.dart": text, "c.py": text, "tsconfig.json": "{", "package.json": text})
