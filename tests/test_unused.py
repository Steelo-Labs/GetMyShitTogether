"""Code that nobody uses. All repositories here are made up."""

import json
import time

import pytest
from made import run, write

from gmst import tools, unused, work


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
    got = look(
        START
        | {
            "src/index.ts": "import { water } from './beds';\nwater();\n",
            "src/beds.ts": "export function water() { hose(); }\nfunction hose() {}\nexport function mow() { rake(); }\nfunction rake() {}\n",
            "src/old.ts": "export const pots = 1;\n",
            "tests/pots.test.ts": "import { dig } from '../src/spade';\ndig();\n",
            "src/spade.ts": "export function dig() {}\n",
        }
    )
    assert got == {
        "src/beds.ts:mow": "nobody",
        "src/beds.ts:rake": "nobody",
        "src/old.ts": "nobody",
        "src/spade.ts": "tests",
    }


@pytest.mark.parametrize(
    "kind", ["type Wet = (a: number) => void", "type Wet = string | void", "declare function wet(): void"]
)
def test_a_type_that_ends_in_void_ends_there(kind):
    got = look(
        START
        | {
            "src/index.ts": "import { Bed } from './bed'\nnew Bed().grow()\n",
            "src/bed.ts": kind
            + "\n\nclass Hose {\n  on() {\n    open(noop)\n  }\n}\nexport class Bed {\n  hose = new Hose()\n  grow() {\n    this.hose.on()\n  }\n}\nfunction noop() {}\n",
        }
    )
    assert not {"Hose", "noop"} & {k.rsplit(":", 1)[-1] for k in got}, got


def test_what_only_it_uses_is_told_with_it():
    [x] = [
        x
        for x in repo(
            START
            | {
                "src/index.ts": "import { a } from './beds';\na();\n",
                "src/beds.ts": "export function a() {}\nexport function mow() {\n  rake();\n}\nfunction rake() {\n  b();\n}\nfunction b() {}\n",
            }
        ).look()
    ]
    assert (x["name"], x["line"], x["lines"], x["all"], sorted(w[2] for w in x["with"])) == (
        "mow",
        2,
        3,
        7,
        ["b", "rake"],
    )


@pytest.mark.parametrize(
    "files",
    [
        {"src/index.ts": "export * from './beds';\n"},
        {"src/index.ts": "export { water } from './beds';\n"},
        {"src/index.ts": "export { water as rain } from './beds';\n"},
        {"src/index.ts": "import { water } from './beds';\nexport { water };\n"},
        {"src/index.ts": "import * as beds from './beds';\nbeds.water();\n"},
        {"src/index.ts": "const { water } = require('./beds');\nwater();\n"},
        {"src/index.ts": "const b = await import('./beds');\nb.water();\n"},
        {"src/index.ts": "import { water } from './beds.js';\nwater();\n"},
        {
            "src/index.ts": "import { water } from '@/beds';\nwater();\n",
            "tsconfig.json": '{"compilerOptions": {"baseUrl": ".", "paths": {"@/*": ["src/*"]}}}',
        },
        {
            "src/index.ts": "import { rain } from './middle';\nrain();\n",
            "src/middle.ts": "export { water as rain } from './beds';\n",
        },
        {
            "src/index.ts": "export { storm } from './all';\n",
            "src/all.ts": "export { rain as storm } from './middle';\n",
            "src/middle.ts": "export { water as rain } from './beds';\n",
        },
        {"src/index.ts": "a();\n", "src/page.vue": "<script>import { water } from './beds'; water()</script>\n"},
        {"src/index.ts": "a();\n", "scripts/run.ts": "import { water } from '../src/beds';\nwater();\n"},
    ],
)
def test_ways_to_use_it(files):
    assert (
        "src/beds.ts:water"
        not in (got := look(START | {"src/beds.ts": "export function water() {}\nexport const x = 1;\n"} | files))
        and "src/beds.ts" not in got
    )


PY = {"manage.py": "import garden.settings\n", "garden/__init__.py": ""}


@pytest.mark.parametrize(
    "files",
    [
        # a mark on a line of its own
        {
            "src/index.ts": "import { AppModule } from './app';\nstart(AppModule);\n",
            "src/app.ts": "import { Users } from './users';\n@Module({\n  providers: [Users],\n})\nexport class AppModule {}\n",
            "src/users.ts": "export class Users {}\n",
        },
        {
            "src/index.ts": "import { AppModule } from './app';\nstart(AppModule);\n",
            "src/app.ts": "import { Users } from './users'\n@Module({\n  providers: [Users],\n})\nexport class AppModule {}\n",
            "src/users.ts": "export class Users {}\n",
        },
        {
            "src/index.ts": "import { Beds } from './beds';\nstart(Beds);\n",
            "src/beds.ts": "import { help } from './help';\nexport class Beds {\n  @Get()\n  async findAll() { return help(); }\n  @Get('x')\n  create() {}\n}\n",
            "src/help.ts": "export function help() {}\n",
        },
        # what runs when a file is loaded
        {
            "src/index.ts": "import { start } from './start';\nconst server = start();\n",
            "src/start.ts": "export function start() {}\n",
        },
        {
            "src/index.ts": "import express from 'express'\nimport { routes } from './routes'\nconst app = express()\napp.use(routes)\nstart(app)\nfunction start(a) {}\n",
            "src/routes.ts": "export const routes = 1\n",
        },
        {
            "src/main.tsx": "import { App } from './App'\nconst root = createRoot(at)\nroot.render(<App />)\n",
            "src/App.tsx": "export function App() { return null }\n",
            "index.html": '<script src="/src/main.tsx"></script>',
        },
        {
            "src/index.ts": "import { b } from './b';\nb();\n",
            "src/b.ts": "import { reg } from './reg';\nconst _x = reg();\nexport function b() {}\n",
            "src/reg.ts": "export function reg() {}\n",
        },
        # a text that says what to load
        PY
        | {
            "garden/settings.py": "T = {'x': ['garden.context.season']}\nM = ['garden.middle.Wet']\n",
            "garden/context.py": "def season(request): pass\n",
            "garden/middle.py": "class Wet:\n    def process_view(self): pass\n",
        },
        PY
        | {
            "garden/urls.py": "from django.urls import include\nurlpatterns = [include('garden.shop_urls')]\n",
            "garden/shop_urls.py": "from . import views\nurlpatterns = [views.till]\n",
            "garden/views.py": "def till(request): pass\n",
        },
        {
            "setup.py": "setup(entry_points={'console_scripts': ['garden = garden.run:main']})\n",
            "garden/__init__.py": "",
            "garden/run.py": "def main(): pass\n",
        },
        {
            "main.py": "import importlib\nimportlib.import_module('garden.plugs.one')\n",
            "garden/plugs/one.py": "def go(): pass\n",
        },
        {"main.py": "import uvicorn\nuvicorn.run('garden.web:api')\n", "garden/web.py": "api = 1\n"},
        PY | {"garden/templatetags/pots.py": "from django import template\nregister = template.Library()\n"},
        {"main.py": "from plants import *\nwater()\n", "plants.py": "def water(): pass\n"},
        {
            "main.py": "import cli\ncli.top()\n",
            "cli.py": "import click\n@click.group()\ndef top(): pass\n@top.command()\ndef mow(): pass\n",
        },
        # names that only a build knows
        {
            "src/index.ts": "import { B } from './Button';\nB();\n",
            "src/Button.ios.tsx": "export function B() {}\n",
            "src/Button.android.tsx": "export function B() {}\n",
        },
        {"src/index.ts": "import { q } from '$lib/q';\nq();\n", "src/lib/q.ts": "export function q() {}\n"},
        {
            "web/src/main.ts": "import { q } from '@/q';\nq();\n",
            "web/src/q.ts": "export function q() {}\n",
            "index.html": '<script src="web/src/main.ts"></script>',
        },
        {
            "src/index.ts": "import { q } from '#x/q';\nq();\n",
            "old/q.ts": "export function q() {}\n",
            "tsconfig.json": '{"compilerOptions": {"paths": {"#x/*": ["gone/*", "old/*"]}}}',
        },
        # what a framework asks for
        {
            "pages/a.tsx": "import { q } from '../lib/q';\nexport default function A() {}\nexport const getServerSideProps = async () => q();\n",
            "pages/b.tsx": "import A from './a';\nexport default function B() { return A; }\n",
            "lib/q.ts": "export function q() {}\n",
        },
        {
            "src/index.ts": "a();\n",
            "src/Page.vue": "<script setup>\nimport load from './things'\nload()\n</script>\n",
            "src/things.ts": "export default function fetchThings() {}\n",
        },
    ],
)
def test_ways_that_frameworks_use_it(files):
    assert look({"package.json": '{"main": "src/index.ts", "dependencies": {"express": "1"}}'} | files) == {}


def test_a_package_from_elsewhere_is_not_a_file_from_here():
    got = look(
        {
            "package.json": '{"main": "src/index.ts", "dependencies": {"lodash": "4"}}',
            "src/index.ts": "import { chunk } from 'lodash/chunk';\nchunk();\n",
            "src/chunk.ts": "export function chunk() {}\n",
        }
    )
    assert got == {"src/chunk.ts": "nobody"}


@pytest.mark.parametrize(
    "more, use",
    [
        ("extension Wet on Bed {\n  void soak() {}\n}\n", "Bed().soak();"),
        ("mixin Wet {\n  void soak() {}\n}\nclass Pot with Wet {}\n", "Pot().soak();"),
        ("class Pot {\n  Pot();\n  factory Pot.of(Map x) => Pot();\n  Map toJson() => {};\n}\n", "Pot.of({});"),
        ("enum Kind { a, b;\n  static Kind of(int x) => a;\n}\n", "Kind.of(1);"),
        (
            "class Pot {\n  static const size = 3;\n  int get deep => 1;\n  set deep(int x) {}\n}\n",
            "Pot().deep = Pot.size;",
        ),
        ("typedef Dig = void Function(int);\n", "Dig? d;"),
    ],
)
def test_ways_to_use_it_in_dart(more, use):
    assert (
        look(
            {
                "pubspec.yaml": "name: garden\npublish_to: none\n",
                "lib/main.dart": "import 'beds.dart';\nvoid main() { Bed(); " + use + " }\n",
                "lib/beds.dart": "class Bed {}\n" + more,
            }
        )
        == {}
    )


def test_a_file_for_each_system_in_dart():
    assert (
        look(
            {
                "pubspec.yaml": "name: garden\npublish_to: none\n",
                "lib/main.dart": "import 'hose_none.dart'\n    if (dart.library.io) 'hose_io.dart'\n    if (dart.library.js) 'hose_web.dart';\nvoid main() { hose(); }\n",
                "lib/hose_none.dart": "void hose() {}\n",
                "lib/hose_io.dart": "void hose() {}\n",
                "lib/hose_web.dart": "void hose() {}\n",
            }
        )
        == {}
    )


def test_the_same_name_elsewhere_is_no_use_of_it():
    got = look(
        START
        | {
            "src/index.ts": "import { water } from './beds';\nwater();\n",
            "src/beds.ts": "export function water() {}\n",
            "src/pots.ts": "export function water() {}\n",
        }
    )
    assert got == {"src/pots.ts": "nobody"}


def test_dart():
    got = look(
        {
            "pubspec.yaml": "name: garden\npublish_to: none\n",
            "lib/main.dart": "import 'package:garden/beds.dart';\nvoid main() { Bed().water(); }\n",
            "lib/beds.dart": "part 'beds_more.dart';\nclass Bed {\n  void water() {}\n  void mow() {}\n  @override\n  String toString() => '';\n}\n",
            "lib/beds_more.dart": "part of 'beds.dart';\nclass Pot {}\nint count() => 1;\n",
            "test/beds_test.dart": "import 'package:garden/beds.dart';\nvoid main() { Pot(); }\n",
        }
    )
    assert got == {"lib/beds.dart:Bed.mow": "nobody", "lib/beds_more.dart": "tests"}


def test_python():
    got = look(
        {
            "main.py": "from garden.beds import water\nwater()\n",
            "garden/__init__.py": "",
            "garden/beds.py": "import functools\n\ndef water():\n    hose()\n\ndef hose(): pass\n\ndef mow(): pass\n\n@app.route('/x')\ndef page(): pass\n",
        }
    )
    assert got == {"garden/beds.py:mow": "nobody"}


def test_what_a_program_may_find_by_itself_is_left_out():
    got = look(
        START
        | {
            "src/index.ts": "run('src/jobs/nightly.ts');\n",
            "src/jobs/nightly.ts": "export function job() {}\n",
            "vite.config.ts": "export default {};\n",
            "pages/about.tsx": "export default function About() {}\n",
            "src/types.d.ts": "export interface A {}\n",
            "src/generated/api.ts": "export function api() {}\n",
        }
    )
    assert not got


def test_a_name_in_another_repository():
    files = START | {
        "src/index.ts": "import { water } from './beds';\nwater();\n",
        "src/beds.ts": "export function water() {}\nexport function mow() {}\n",
    }
    assert look(files) == {"src/beds.ts:mow": "nobody"}
    assert look(files, [{"src/a.ts": "import { mow } from 'garden';\nmow();\n"}]) == {}
    assert look(files, [{"lib/a.dart": "void main() { mow(); }\n"}]) == {
        "src/beds.ts:mow": "nobody"
    }  # another language cannot bring it in


def test_round_in_a_circle():
    got = look(
        START
        | {
            "src/index.ts": "go();\n",
            "src/a.ts": "import { b } from './b';\nexport function a() { b(); }\n",
            "src/b.ts": "import { a } from './a';\nexport function b() { a(); }\n",
        }
    )
    assert got == {"src/a.ts": "nobody", "src/b.ts": "nobody"}


def test_many_files_take_no_time():
    files = (
        START
        | {"src/index.ts": "import { f0 } from './f0';\nf0();\n"}
        | {
            f"src/f{n}.ts": f"import {{ f{n + 1} }} from './f{n + 1}';\nexport function f{n}() {{ f{n + 1}(); }}\nexport function g{n}() {{}}\n"
            for n in range(2000)
        }
    )
    began = time.time()
    got = look(files)
    assert len(got) == 2000 and time.time() - began < 15


@pytest.mark.parametrize(
    "text",
    [
        "export {",
        "import {{ from",
        "class A { b( }",
        "export default",
        "export * from",
        "function",
        "part of",
        "enum {",
        "}" * 99,
        "const { a, b: { c } } =",
    ],
)
def test_broken_code_gives_no_error(text):
    look({"a.ts": text, "b.dart": text, "c.py": text, "tsconfig.json": "{", "package.json": text})


def test_what_is_made_for_the_tests_and_says_so_is_no_question():
    got = look(
        START
        | {
            "src/index.ts": "import { water } from './beds';\nwater();\n",
            "tests/a.test.ts": "import { resetForTests, dig, Bed } from '../src/beds';\nresetForTests();\ndig();\nBed.emptyForTest();\n",
            "src/beds.ts": "export function water() { new Bed(); }\nexport function resetForTests() { sweep(); rake(); }\nfunction sweep() {}\nexport function rake() {}\nexport function dig() {}\nexport function mowForTesting() {}\nexport class Bed {\n  static emptyForTest() {}\n}\n",
        }
    )
    assert got == {"src/beds.ts:rake": "tests", "src/beds.ts:dig": "tests", "src/beds.ts:mowForTesting": "nobody"}


def test_what_dart_marks_for_the_tests_is_no_question():
    got = look(
        {
            "pubspec.yaml": "name: garden\npublish_to: none\n",
            "lib/main.dart": "import 'package:garden/beds.dart';\nvoid main() { water(); Bed(); }\n",
            "lib/beds.dart": "void water() {}\n@visibleForTesting\nvoid dig() {}\nvoid mow() {}\nclass Bed {\n  @visibleForTesting\n  int get depth => 1;\n  int get width => 1;\n}\n",
            "test/beds_test.dart": "import 'package:garden/beds.dart';\nvoid main() { dig(); mow(); Bed().depth; Bed().width; }\n",
        }
    )
    assert got == {"lib/beds.dart:mow": "tests", "lib/beds.dart:Bed.width": "tests"}


def test_a_test_that_names_a_private_thing_itself_still_asks_about_it():
    got = look(
        START
        | {
            "src/index.ts": "import { water } from './beds';\nwater();\n",
            "tests/a.test.ts": "import { __test__ } from '../src/beds';\n__test__.price();\n",
            "src/beds.ts": "export function water() {}\nfunction price() { return cent(); }\nfunction cent() {}\nexport const __test__ = { price };\n",
        }
    )
    assert got == {"src/beds.ts:price": "tests", "src/beds.ts:cent": "tests"}


@pytest.mark.parametrize(
    "name, made",
    [
        ("resetForTest", True),
        ("clear_for_tests", True),
        ("RESET_FOR_TESTS", True),
        ("bedTestHelpers", True),
        ("test_only", True),
        ("__test__", True),
        ("__testing", False),
        ("showLatestOnly", False),
        ("latest_only", False),
        ("contestHelper", False),
        ("attestUtils", False),
        ("testDrive", False),
        ("effortTest", False),
    ],
)
def test_which_names_say_that_it_is_for_tests(name, made):
    assert unused.Piece(name, "function", 1, 1).helps is made


def test_a_key_of_a_map_in_dart_is_a_use():
    got = look(
        {
            "pubspec.yaml": "name: garden\npublish_to: none\n",
            "lib/main.dart": "import 'package:garden/beds.dart';\nvoid main() { print({...old, kDepth: 1}); paint(depth: 2); }\n",
            "lib/beds.dart": "const kDepth = 1;\nconst depth = 2;\n",
        }
    )
    assert got == {"lib/beds.dart:depth": "nobody"}


@pytest.mark.parametrize(
    "files",
    [
        {
            "garden/beds/__init__.py": "from importlib import import_module\ndef load(v):\n    name = f\".bed{v}\"\n    return import_module(name, 'garden.beds').rows\n",
            "garden/beds/bed12.py": "rows = [1]\n",
        },
        {
            "garden/start.py": "import importlib\ndef load(v):\n    return importlib.import_module('garden.plugs.' + v)\n",
            "garden/plugs/hose.py": "def run():\n    pass\n",
        },
        {
            "garden/tools/__init__.py": "import pkgutil\nfor m in pkgutil.iter_modules(__path__):\n    print(m)\n",
            "garden/tools/rake.py": "def run():\n    pass\n",
        },
        {
            "src/index.ts": "export const load = (l: string) => import(`./words/${l}.ts`);\n",
            "src/words/nl.ts": "export const bed = 'bed';\n",
        },
        {
            "src/index.js": "module.exports = (l) => require('./words/' + l);\n",
            "src/words/nl.js": "exports.bed = 'bed';\n",
        },
        {
            "src/index.ts": "export const all = import.meta.glob('./words/*.ts');\n",
            "src/words/nl.ts": "export const bed = 'bed';\n",
        },
    ],
)
def test_what_is_loaded_by_a_name_that_is_put_together_is_in_use(files):
    assert not {
        k
        for k in look(
            START
            | {
                "garden/__init__.py": "",
                "main.py": "from garden import beds, start, tools\nbeds.load(1); start.load(2)\n",
            }
            | files
        )
        if k in files or k.split(":")[0] in list(files)[1:]
    }


def test_a_folder_that_is_loaded_from_here_is_no_other_folder_of_that_name():
    files = {
        "src/index.ts": "export const all = import.meta.glob('./words/*.ts');\n",
        "src/words/nl.ts": "export const bed = 'bed';\n",
        "server/words/count.ts": "export const many = 3;\n",
    }
    got = look(START | files)
    assert "server/words/count.ts" in got and "src/words/nl.ts" not in got


def test_an_example_that_people_copy_keeps_what_it_says():
    files = {
        "manage.py": "import os\nos.environ.setdefault('SETTINGS_MODULE', 'garden.settings.garden')\nimport garden.beds\n",
        "garden/__init__.py": "",
        "garden/beds.py": "def mow():\n    pass\n\ndef rake():\n    pass\n\nrake()\n",
        "garden/settings/__init__.py": "",
        "garden/settings/base.py": "HOSTS = []\nROOT = '/'\n",
        "garden/settings/garden.py": "from .base import *\ntry:\n    from .local_settings import *\nexcept ImportError:\n    pass\n",
        "garden/settings/local_settings.example.py": "HOSTS = ['*']\nROOT = '/data'\n",
    }
    assert look(files) == {"garden/beds.py:mow": "nobody"}


def test_the_pages_of_one_app_say_nothing_of_the_folder_app_in_another_package():
    files = {
        "phone/package.json": '{"name": "phone", "private": true, "dependencies": {"expo-router": "1"}}',
        "phone/src/app/beds.tsx": "export default function Beds() {}\n",
        "server/package.json": '{"name": "server", "private": true}',
        "server/src/modules/app/cookies.ts": "export const bake = () => 1;\n",
    }
    got = look(START | files)
    assert "server/src/modules/app/cookies.ts" in got and "phone/src/app/beds.tsx" not in got


def test_a_name_that_is_put_together_saves_only_what_it_fits():
    files = {
        "main.py": "from garden.beds import load\nload(1)\n",
        "garden/__init__.py": "",
        "garden/beds/__init__.py": "from importlib import import_module\ndef load(v):\n    print(f'loading {v}')\n    return import_module(f'garden.beds.bed{v}')\n",
        "garden/beds/bed1.py": "rows = [1]\n",
        "garden/shed/old.py": "def rust():\n    pass\n",
        "garden/beds/bed2.txt.py": "rows = 2\n",
    }
    assert "garden/shed/old.py" in look(files) and "garden/beds/bed1.py" not in look(files)
    # A name that stands there in full is an import like any other, and saves nobody else.
    files["garden/beds/__init__.py"] = (
        "from importlib import import_module\ndef load(v):\n    return import_module('garden.beds.bed1')\n"
    )
    assert "garden/beds/bed2.txt.py" in look(files)


def test_what_is_asked_for_by_a_name_that_is_put_together_is_in_use():
    files = {
        "main.py": "from garden.beds import Bed\nBed().show('rose')\n",
        "garden/__init__.py": "",
        "garden/beds.py": "class Bed:\n    def show(self, kind):\n        return getattr(self, f'_as_{kind}')()\n\n    def _as_rose(self):\n        return 1\n\n    def _is_old(self):\n        return 2\n",
    }
    assert look(files) == {"garden/beds.py:Bed._is_old": "nobody"}
    script = "class Bed {\n  run(x) { return this[`on${x}`](); }\n  onRain() {}\n  offRain() {}\n}\nexport const make = () => new Bed();\n"
    assert look(
        START | {"src/index.ts": "import { make } from './beds';\nmake().run('Rain');\n", "src/beds.ts": script}
    ) == {"src/beds.ts:Bed.offRain": "nobody"}


def test_what_a_notebook_asks_for_is_in_use():
    assert not look(
        {
            "main.py": "from garden import Bed\nBed()\n",
            "garden/__init__.py": "class Bed:\n    def _repr_html_(self):\n        return ''\n\n\ndef load_ipython_extension(ip):\n    pass\n",
        }
    )


def test_a_private_thing_in_a_file_that_can_be_started():
    files = {
        "main.py": "from garden.beds import water\nwater()\n",
        "garden/__init__.py": "",
        "garden/beds.py": "_ROWS = frozenset('ab')\n\n\ndef water():\n    pass\n\n\ndef _mow():\n    pass\n\n\nif __name__ == '__main__':\n    water()\n",
    }
    assert look(files) == {"garden/beds.py:_ROWS": "nobody", "garden/beds.py:_mow": "nobody"}


def test_only_the_files_that_the_name_fits_are_loaded():
    files = {
        "main.py": "from garden import load\nload('a')\n",
        "garden/__init__.py": "from importlib import import_module\n\n\ndef load(x):\n    return import_module(f'garden.bed_{x}')\n",
        "garden/bed_a.py": "rows = 1\n",
        "garden/_shed.py": "def rust():\n    pass\n",
    }
    assert look(files) == {"garden/_shed.py": "nobody"}


@pytest.mark.parametrize(
    "about, left",
    [
        ("[project]\nname = 'garden'\nclassifiers = ['License :: Free']\n", {"_mow", "Bed._old"}),
        ("[project]\nname = 'garden'\n", {"_mow", "Bed._old", "rake", "Bed.water"}),
        ("[project]\nclassifiers = ['Private :: Do not upload']\n", {"_mow", "Bed._old", "rake", "Bed.water"}),
    ],
)
def test_a_package_for_others_offers_what_they_can_see(about, left):
    files = {
        "pyproject.toml": about,
        "main.py": "from garden import Bed\nBed()\n",
        "garden/__init__.py": "from ._beds import Bed, rake\n",
        "garden/_beds.py": "class Bed:\n    def water(self):\n        pass\n\n    def _old(self):\n        pass\n\n\ndef rake():\n    pass\n\n\ndef _mow():\n    pass\n",
    }
    assert {k.split(":")[1] for k in look(files)} == left


@pytest.mark.parametrize(
    "about, public",
    [
        ("[[tool.uv.index]]\nurl = 'https://garden.example/simple'\n", False),
        ("[project.urls]\nHome = 'https://garden.example'\n", True),
        ("[tool.poetry]\nhomepage = 'https://garden.example'\n", True),
        ("[project\n", False),
    ],
)
def test_only_what_speaks_of_the_package_itself_makes_it_public(about, public):
    assert unused._is_public("pyproject.toml", about) == public
    assert unused._is_public(
        "setup.cfg", "[metadata]\nname = garden\nurl = https://garden.example\n"
    ) and not unused._is_public("setup.cfg", "[shed]\nurl = x\n")


def test_many_files_that_nobody_brings_in_take_no_time():
    began = time.time()
    look({"main.py": ""} | {f"garden/bed{i}/rows{i}.py": "x = 1\n" for i in range(4000)})
    assert time.time() - began < 6


def test_what_measures_is_not_unused():
    assert not look(
        {
            "main.py": "",
            "benchmarks/beds.py": "class Beds:\n    def setup(self):\n        pass\n\n    def time_water(self):\n        pass\n",
        }
    )


def test_loading_any_name_does_not_save_the_files_beside_it():
    files = {
        "main.py": "from garden.load import get\nget('garden.beds')\n",
        "garden/__init__.py": "",
        "garden/load.py": "from importlib import import_module\n\n\ndef get(name):\n    return import_module(name)\n",
        "garden/_shed.py": "def rust():\n    pass\n",
    }
    assert look(files) == {"garden/_shed.py": "nobody"}


def test_python_asks_a_file_for_some_names_itself():
    assert not look(
        {
            "main.py": "import garden\nprint(garden.old)\n",
            "garden/__init__.py": "def __getattr__(name):\n    return _tell(name)\n\n\ndef _tell(name):\n    return name\n",
        }
    )


def test_a_long_name_in_a_text_is_a_use():
    deep = "yard/beds/east/rows/more/last/deep"
    files = {
        "main.py": f"SORT = '{deep.replace('/', '.')}.rows._by_name'\nrun(SORT)\n",
        f"{deep}/rows.py": "def _by_name(x):\n    pass\n\n\ndef _by_age(x):\n    pass\n",
    } | {"/".join(deep.split("/")[:n]) + "/__init__.py": "" for n in range(1, 8)}
    assert look(files) == {f"{deep}/rows.py:_by_age": "nobody"}


LOADER = "from importlib import import_module\n\n\ndef get(x):\n    return import_module(f'garden.beds.{x}.plan')\n"


def test_a_file_that_is_loaded_out_of_each_folder_is_in_use():
    """garden/beds/rose/plan.py: only the name of the folder is put together."""
    files = {
        "main.py": "from garden.load import get\nget('rose').draw()\n",
        "garden/__init__.py": "",
        "garden/load.py": LOADER,
        "garden/beds/__init__.py": "",
        "garden/beds/rose/__init__.py": "",
        "garden/beds/rose/plan.py": "from garden.paint import red\n\n\ndef draw():\n    red()\n\n\ndef old():\n    pass\n",
        "garden/paint.py": "def red():\n    pass\n",
    }
    assert look(files).keys() == {"garden/beds/rose/plan.py:old"}  # no text has that name
    files["main.py"] += "getattr(get('rose'), input())()\n"
    files["garden/load.py"] += "\n\ndef ask(m, step):\n    getattr(m, step)()\n"
    assert "garden/beds/rose/plan.py:old" not in look(files)  # it can be asked for anything


def test_a_file_that_is_loaded_by_name_and_brought_in_by_another_too():
    files = {
        "main.py": "from garden.load import get\nfrom garden.beds.rose.plan import SIZE\nprint(SIZE, get('rose').draw())\n",
        "garden/__init__.py": "",
        "garden/load.py": LOADER,
        "garden/beds/__init__.py": "",
        "garden/beds/rose/__init__.py": "",
        "garden/beds/rose/plan.py": "SIZE = 3\n\n\ndef draw():\n    pass\n",
    }
    assert not look(files)


@pytest.mark.parametrize(
    "script",
    [
        "python -c 'import os; from shed import mow; mow(os.environ[\"A\"])'\n",
        "python3 - <<'END'\nimport shed as s\ns.mow(1)\nEND\n",
        'python -c \'import runpy; g = runpy.run_path("garden/shed.py"); g["mow"](2)\'\n',
    ],
)
def test_python_inside_of_a_shell_script_uses_things_too(script):
    files = {
        "main.py": "from garden.shed import dig\ndig()\n",
        "garden/__init__.py": "",
        "garden/shed.py": "def dig():\n    pass\n\n\ndef mow(x):\n    pass\n\n\ndef old():\n    pass\n",
    }
    assert {"garden/shed.py:mow", "garden/shed.py:old"} <= look(files).keys()
    assert "garden/shed.py:mow" not in look(files | {"go.sh": script})


def test_a_file_that_no_import_can_name_is_loaded_by_its_path():
    files = {
        "main.py": "from garden.load import load\nload('beds-one.py').mow()\n",
        "garden/__init__.py": "",
        "garden/load.py": "import importlib.util\n\n\ndef load(x):\n    return importlib.util.spec_from_file_location('x', x).loader.load_module()\n",
        "garden/beds-one.py": "def mow():\n    pass\n\n\ndef old():\n    pass\n",
    }
    assert "garden/beds-one.py:mow" not in look(files) and "garden/beds-one.py:old" in look(files)


def test_a_file_that_is_loaded_by_its_path_with_a_plain_name():
    files = {
        "main.py": "import importlib.util\n\nspec = importlib.util.spec_from_file_location('beds', 'other/beds.py')\nm = importlib.util.module_from_spec(spec)\nm.mow()\n",
        "other/beds.py": "def mow():\n    pass\n",
        "other/use.py": "from beds import dig\n",
    }
    assert "other/beds.py:mow" not in look(files)


def test_a_test_that_asks_for_a_file_only_when_it_is_there():
    files = {
        "main.py": "from garden.beds import mow\nmow()\n",
        "garden/__init__.py": "",
        "garden/beds.py": "def mow():\n    pass\n\n\ndef reset():\n    pass\n",
        "tests/test_beds.py": "import pytest\n\nb = pytest.importorskip('garden.beds')\n\n\ndef test_it():\n    b.reset()\n",
    }
    assert look(files) == {"garden/beds.py:reset": "tests"}


def test_a_loose_file_in_the_folder_on_top_that_another_brings_in():
    files = {
        "app.py": "from shed import mow\nmow()\n",
        "shed.py": "SIZE = 3\n\n\ndef mow():\n    pass\n\n\ndef old():\n    pass\n",
    }
    assert look(files).keys() == {"shed.py:SIZE", "shed.py:old"}


@pytest.mark.parametrize(
    "asks",
    [
        "inspect.getmembers(m, inspect.isfunction)",
        "[f() for f in vars(m).values()]",
        "m.__dict__[x]()",
        "getattr(m, args.step)()",
        "getattr(m, cfg['fn'])()",
        "getattr(importlib.import_module(f'garden.plugs.{x}'), step)()",
    ],
)
def test_who_loads_a_file_can_ask_it_for_anything(asks):
    files = {
        "main.py": "from garden.load import get\nget('rose')\n",
        "garden/__init__.py": "",
        "garden/load.py": f"import importlib\n\n\ndef get(x):\n    m = importlib.import_module(f'garden.plugs.{{x}}')\n    return {asks}\n",
        "garden/plugs/__init__.py": "",
        "garden/plugs/rose.py": "def mow():\n    pass\n",
    }
    assert not look(files)
    assert look(files | {"garden/load.py": files["garden/load.py"].replace(asks, "m.dig()")})


@pytest.mark.parametrize(
    "more",
    [
        {"garden/__init__.py": "def grow():\n    pass\n"},
        {"garden/__init__.py": "def plant():\n    pass\n", "Procfile.yml": "web: gunicorn 'garden:plant()'\n"},
        {"garden/__init__.py": "bl_info = {}\n\n\ndef unregister():\n    pass\n", "main.py": "import garden\n"},
        {"garden/__init__.py": "def pytest_configure(config):\n    pass\n", "main.py": "import garden\n"},
        {"garden/__init__.py": "async def async_setup_entry(a, b):\n    pass\n", "main.py": "import garden\n"},
        {"garden/__init__.py": "def plant():\n    pass\n", "main.py": "import garden\n", "a.yml": "x: garden:plant\n"},
    ],
)
def test_a_framework_can_ask_a_package_for_what_it_holds(more):
    assert not look({"garden/beds.py": "from . import x\n"} | more)


def test_a_change_of_the_database_with_a_dash_in_its_name():
    files = {
        "migrations/versions/2024_01_02-ab12_beds.py": "def upgrade():\n    pass\n\n\ndef downgrade():\n    pass\n"
    }
    assert not look(files)


@pytest.mark.parametrize(
    "takes",
    [
        "if win:\n    import garden.win as beds\nelse:\n    import garden.nix as beds\nbeds.mow()\n",
        "try:\n    import garden.win as beds\nexcept ImportError:\n    import garden.nix as beds\nbeds.mow()\n",
        "def a():\n    import garden.win as m\n    m.mow()\n\n\ndef b():\n    import garden.nix as m\n    m.mow()\n\n\na()\nb()\n",
    ],
)
def test_one_name_that_stands_for_two_files(takes):
    one = "def mow():\n    pass\n"
    assert not look({"main.py": takes, "garden/__init__.py": "", "garden/win.py": one, "garden/nix.py": one})


@pytest.mark.parametrize(
    "start",
    [
        "fire.Fire()",
        "globals()[sys.argv[1]]()",
        "globals().get(sys.argv[1])()",
        "getattr(sys.modules[__name__], sys.argv[1])()",
    ],
)
def test_a_script_that_starts_its_functions_by_name(start):
    files = {"scripts/run.py": f"import sys\n\n\ndef train():\n    pass\n\n\nif __name__ == '__main__':\n    {start}\n"}
    assert not look(files)
    assert look({"scripts/run.py": files["scripts/run.py"].replace(start, "print(1)")})


def test_a_cloud_asks_a_file_on_top_for_a_function():
    files = {
        "handler.py": "def util():\n    pass\n\n\ndef hello(event, context):\n    pass\n",
        "other.py": "from handler import util\nutil()\n",
    }
    assert look(files).keys() == {"handler.py:hello"}
    assert not look(files | {"serverless.yml": "functions:\n  hello:\n    handler: handler.hello\n"})


def test_what_a_package_holds_itself_can_be_unused():
    files = {
        "main.py": "import garden\ngarden.mow()\n",
        "garden/__init__.py": "LATER = 2\n\n\ndef mow():\n    pass\n\n\ndef dig():\n    pass\n",
    }
    assert look(files).keys() == {"garden/__init__.py:LATER", "garden/__init__.py:dig"}


def test_it_says_why_something_that_looks_unused_is_in_use():
    r = repo(
        {
            "main.py": "from garden.beds import Bed\nfrom garden.load import get\nBed().show('rose')\nget('a')\nSORT = 'garden.beds._by_name'\nprint(SORT)\n",
            "garden/__init__.py": "",
            "garden/load.py": "from importlib import import_module\n\n\ndef get(x):\n    return import_module(f'garden._bed_{x}')\n",
            "garden/_bed_a.py": "rows = 1\n",
            "garden/beds.py": "class Bed:\n    def show(self, kind):\n        return getattr(self, f'_as_{kind}')()\n\n    def _as_rose(self):\n        return _used()\n\n\ndef _by_name(x):\n    pass\n\n\ndef _used():\n    pass\n\n\n@app.on('start')\ndef _begin():\n    pass\n",
        }
    )
    assert not r.look()
    assert {(x["name"] or x["path"]): (x["why"], x["by"]) for x in r.spared()} == {
        "Bed._as_rose": ("called by a name that begins with “_as_”", "garden/beds.py"),
        "_by_name": ("named in a text", "main.py"),
        "_begin": ("found by the mark above it", "garden/beds.py"),
        "garden/_bed_a.py": ("loaded by a name that is put together", "garden/load.py"),
    }


def test_what_a_search_shows_and_is_no_use_of_it():
    r = repo(
        {
            "main.py": "from garden.beds import _mow, water\nfrom garden.pots import dig\nwater()\ndig()\n",
            "garden/__init__.py": "",
            "garden/beds.py": "def water():\n    pass\n\n\ndef _mow():\n    pass\n\n\ndef _rake():\n    pass\n",
            "garden/pots.py": "def dig():\n    _rake()\n\n\ndef _rake():\n    pass\n",
        }
    )
    assert {x["name"]: x["but"] for x in r.look()} == {
        "_mow": ["main.py brings it in, and does not use it"],
        "_rake": ["garden/pots.py has its own _rake"],
    }


def test_a_folder_called_tasks_in_a_package_is_a_part_of_it():
    files = {
        "main.py": "from garden.tasks.base import run\nrun()\n",
        "garden/__init__.py": "",
        "garden/tasks/__init__.py": "",
        "garden/tasks/base.py": "def run():\n    pass\n\n\ndef _old():\n    pass\n",
    }
    assert look(files) == {"garden/tasks/base.py:_old": "nobody"}


@pytest.mark.parametrize(
    ("ask", "left"),
    [
        ("getattr(app, f'{kind}_{name}', None)", {"garden/beds.py:Bed.mow"}),
        ("getattr(app, name)", {"garden/beds.py:Bed.mow", "garden/beds.py:Bed.get_rose"}),
    ],
)
def test_a_name_that_is_put_together_from_the_start_can_be_any_method_that_fits(ask, left):
    beds = "class Bed:\n    def get_rose(self):\n        return 1\n\n    def mow(self):\n        return 2\n"
    main = f"from garden.beds import Bed\n\n\nclass Page:\n    def get_all(self):\n        return 1\n\n\ndef answer(app, kind, name):\n    return {ask}()\n\n\nanswer(Bed(), 'get', 'rose')\nPage()\n"
    assert look({"main.py": main, "garden/__init__.py": "", "garden/beds.py": beds}).keys() == left


@pytest.mark.parametrize(
    "head",
    [
        "class Bed<T extends Soil = {}, U = any>",
        "class Bed<T = { deep: boolean }>",
        "class Bed extends Plot<{ deep: boolean }>",
        "class Bed extends Plot.of<Bed, { readonly deep: () => Soil; wide: number }>()('bed')",
    ],
)
def test_the_braces_in_the_type_of_a_class_are_not_its_body(head):
    beds = f"interface Rain {{\n  much: number;\n}}\nexport {head} {{\n  get wet(): Rain {{\n    return pour();\n  }}\n}}\nfunction pour() {{}}\n"
    assert not look(START | {"src/index.ts": "export { Bed } from './beds';\n", "src/beds.ts": beds})


def test_what_a_test_uses_too_does_not_go_with_what_nobody_uses():
    [x] = [
        x
        for x in repo(
            START
            | {
                "src/index.ts": "import { a } from './beds';\na();\n",
                "src/beds.ts": "export function a() {}\nexport function mow() {\n  rake();\n}\nexport function rake() {}\n",
                "tests/beds.test.ts": "import { rake } from '../src/beds';\nrake();\n",
            }
        ).look()
        if x["name"] == "mow"
    ]
    assert x["with"] == []


@pytest.mark.parametrize("made", ["register({ name: 'mow' })", "tools.register<Tool>('mow', {})"])
def test_what_is_put_on_a_list_when_the_file_is_loaded_is_used(made):
    files = START | {
        "src/index.ts": "import './parts';\n",
        "src/parts/index.ts": "export { mow } from './mow';\n",
        "src/parts/mow.ts": f"import {{ register, tools }} from '../list';\nexport const mow = {made};\nexport const old = plan({{ name: 'old' }});\nfunction plan(x) {{ return x; }}\n",
        "src/list.ts": "export const tools = [];\nexport function register(x) {\n  tools.push(x);\n  return x;\n}\ntools.map(String);\n",
    }
    assert "src/parts/mow.ts:mow" not in look(files) and "src/parts/mow.ts:old" in look(files)


def test_the_same_in_python():
    files = {
        "main.py": "import garden.tools\n",
        "garden/__init__.py": "",
        "garden/tools.py": "from garden.jobs import jobs, plan\nmow = jobs.register('mow')\nold = plan('old')\n",
        "garden/jobs.py": "jobs = 1\n\n\ndef plan(x):\n    return x\n",
    }
    assert look(files).keys() == {"garden/tools.py:old"}


def test_what_the_default_of_a_file_names_is_used():
    assert not look(
        START
        | {
            "src/index.ts": "import beds from './beds';\nbeds.mow();\n",
            "src/beds.ts": "import { dig } from './dig';\nexport default {\n  mow() { return dig(); },\n  wide: `${width}`,\n};\nconst width = 3;\n",
            "src/dig.ts": "export function dig() {}\n",
        }
    )


def test_a_file_that_is_given_to_another_as_a_whole_when_it_is_needed():
    files = START | {
        "src/index.ts": "import { lazy } from 'garden';\nlazy(() => import('./beds'));\n",
        "src/beds.ts": "export const mow = 1;\n",
    }
    assert not look(files)
    assert look(files | {"src/index.ts": "import { lazy } from 'react';\nlazy(() => import('./beds'));\n"}).keys() == {
        "src/beds.ts:mow"
    }


def test_a_page_that_answers_calls_and_a_maker_of_code_are_found_by_their_place():
    assert not look(
        START
        | {
            "src/index.ts": "import type { Beds } from './server/api/beds';\nexport const x: Beds = 1;\n",
            "src/server/api/beds.ts": "export type Beds = number;\nexport default answer(() => 1);\n",
        }
    )
    dart = {"pubspec.yaml": "name: garden\npublish_to: none\n", "lib/builder.dart": "Object makeBeds(Object o) => o;\n"}
    assert look(dart)
    assert not look(
        dart
        | {
            "build.yaml": "builders:\n  beds:\n    import: 'package:garden/builder.dart'\n    builder_factories: ['makeBeds']\n"
        }
    )


def test_the_same_name_in_two_files_is_two_things():
    files = START | {
        "src/index.ts": "import { rake } from './shed';\nimport { hoe } from './old';\nrake(hoe);\n",
        "src/old.ts": "export const rake = 1;\nexport const hoe = 2;\n",
        "src/shed.ts": "export { mow as rake } from './mow';\n",
        "src/mow.ts": "export function mow() {}\n",
    }
    assert look(files).keys() == {"src/old.ts:rake"}
    python = {
        "main.py": "from garden.old import hoe\nfrom garden.shed import rake\nrake(hoe)\n",
        "garden/__init__.py": "",
        "garden/old.py": "rake = 1\nhoe = 2\n",
        "garden/shed.py": "def rake(x):\n    pass\n",
    }
    assert look(python).keys() == {"garden/old.py:rake"}


def test_a_name_that_comes_from_one_of_two_files_is_used_in_both():
    files = {
        "main.py": "try:\n    from garden.fast import rake\nexcept ImportError:\n    from garden.slow import rake\nrake()\n",
        "garden/__init__.py": "",
        "garden/fast.py": "def rake():\n    pass\n",
        "garden/slow.py": "def rake():\n    pass\n",
    }
    assert not look(files)


def test_what_was_read_can_be_kept():
    f = unused.read("a.ts", "import { a as b, c } from './x';\nb(c);\n", ".ts")
    assert (
        unused.unpack(json.loads(json.dumps(unused.pack(f)))).picks
        == f.picks
        == {"b": [("a", "./x")], "c": [("c", "./x")]}
    )


@pytest.mark.parametrize(
    "files, left",
    [
        # a hook of React is no command that somebody starts
        (
            {
                "src/index.ts": "import { useBeds } from './hooks/useBeds';\nuseBeds();\n",
                "src/hooks/useBeds.ts": "export function useBeds() {}\nexport function useOld() {}\n",
            },
            "src/hooks/useBeds.ts:useOld",
        ),
        # Loader.tsx is a thing on a page, and loader.ts a name that a program looks for
        ({"src/index.ts": "", "src/parts/Loader.tsx": "export function Loader() {}\n"}, "src/parts/Loader.tsx"),
        # the browser's own code that asks a server
        ({"src/index.ts": "", "src/api/plants.ts": "export function plants() {}\n"}, "src/api/plants.ts"),
        # what a program only starts asks nobody for what it hands on
        (
            {
                "package.json": '{"name": "x", "private": true, "scripts": {"start": "node server/run.ts"}}',
                "server/run.ts": "export * from './beds';\nimport { water } from './beds';\nwater();\n",
                "server/beds.ts": "export function water() {}\nexport function mow() {}\n",
            },
            "server/beds.ts:mow",
        ),
        # it does something when it is loaded, and nothing ever loads it
        ({"src/index.ts": "", "src/old.ts": "start();\nexport const pots = 1;\n"}, "src/old.ts"),
        # a page says “default” all the time
        (
            {
                "src/index.ts": "",
                "index.html": "<p>the default from here</p>",
                "src/old.tsx": "export default function Beds() {}\n",
            },
            "src/old.tsx",
        ),
        # an index of one folder goes with the only file that asked it
        (
            {
                "src/index.ts": "",
                "src/old.ts": "import * as parts from './parts';\nexport const pots = parts.mow();\n",
                "src/parts/index.ts": "import { mow } from './mow';\nexport { mow };\n",
                "src/parts/mow.ts": "export function mow() {}\n",
            },
            "src/parts/index.ts",
        ),
    ],
)
def test_more_that_nobody_uses(files, left):
    assert left in look(START | files)


@pytest.mark.parametrize(
    "files, stays",
    [
        ({"src/index.ts": "", "pages/api/beds.ts": "export default function beds() {}\n"}, "pages/api/beds.ts"),
        ({"src/index.ts": "", "app/loader.ts": "export function mow() {}\n"}, "app/loader.ts"),
        (
            {
                "package.json": '{"name": "x", "dependencies": {"expo-router": "1"}}',
                "app/beds.tsx": "export default function Beds() {}\n",
            },
            "app/beds.tsx",
        ),
    ],
)
def test_more_that_is_found_by_its_place(files, stays):
    got = look(START | files)
    assert stays not in got and stays.split(":")[0] not in got


def test_the_settings_of_pytest_say_what_a_test_is_called():
    files = {
        "main.py": "import garden\n",
        "garden/__init__.py": "",
        "garden/beds.py": "def mow():\n    pass\n",
        "checks/beds_check.py": "from garden.beds import mow\n\nclass Checks:\n    def check_it(self):\n        mow()\n",
    }
    assert look(files | {"pytest.ini": "[pytest]\npython_files = *_check.py\n"}) == {
        "garden/beds.py:mow": "tests"
    } or look(files | {"pytest.ini": "[pytest]\npython_files = *_check.py\n"}) == {"garden/beds.py": "tests"}


def test_a_file_that_is_too_long_still_uses_what_it_names():
    r = repo(
        START
        | {
            "src/index.ts": "import './long';\n",
            "src/beds.ts": "export function water() {}\nexport function mow() {}\n",
        }
    )
    r.big("src/long.ts", "import { water } from './beds';\nwater();\n" * 3, ".ts")
    assert [x["name"] for x in r.look()] == ["mow"]


LIBRARY = {
    "tools/pyproject.toml": '[project]\nname = "garden"\nclassifiers = ["Topic :: Garden"]\n',
    "tools/src/garden/__init__.py": "from garden.beds import water\n",
    "tools/src/garden/beds.py": "def water():\n    return hose()\n\n\ndef hose():\n    pass\n\n\ndef mow():\n    return _rake()\n\n\ndef _rake():\n    pass\n",
}


def test_what_only_others_could_use_is_a_list_of_its_own():
    r = repo(LIBRARY)
    assert not r.look()
    assert [(x["name"], x["by"], [w[2] for w in x["with"]]) for x in r.offered] == [("mow", "others", ["_rake"])]
    r = repo(LIBRARY | {"tools/src/garden/beds.py": "__all__ = ['mow']\n" + LIBRARY["tools/src/garden/beds.py"]})
    assert not r.look() and not r.offered


def test_what_a_package_in_a_folder_of_tools_keeps_to_itself_is_no_script():
    assert look(
        LIBRARY | {"tools/src/garden/beds.py": LIBRARY["tools/src/garden/beds.py"] + "\n\ndef _old():\n    pass\n"}
    ).keys() == {"tools/src/garden/beds.py:_old"}


def test_settings_that_a_server_names_are_used():
    files = {
        "manage.py": "import garden\n",
        "garden/__init__.py": "",
        "garden/settings/__init__.py": "",
        "garden/settings/dev.py": "DEBUG = True\n",
    }
    assert look(files) and not look(
        files | {"uwsgi.ini": "[uwsgi]\nenv = DJANGO_SETTINGS_MODULE=garden.settings.dev\n"}
    )


def test_a_thing_on_a_page_that_closes_itself_is_no_pattern():
    page = "function Row({ a }: Props & { b?: number }) {\n  const some = [\n    { icon: (s) => <Cut size={s} />, to: `/beds/${a.id}/cut`, big: true },\n  ];\n  return <List some={some} />;\n}\n\nexport default function Beds() {\n  return <Row a={spade()} />;\n}\n"
    f = unused.read("app/beds.tsx", "import { spade } from './spade';\n" + page, ".tsx")
    assert [(p.name, p.end - p.line + 1) for p in f.pieces] == [("Row", 6), ("Beds", 3)]


@pytest.mark.parametrize(
    "files, left",
    [
        (
            {
                "src/index.ts": "",
                "src/hooks/index.ts": "export { default as useBeds } from './useBeds';\n",
                "src/hooks/useBeds.ts": "const useBeds = () => 1;\nexport default useBeds;\n",
            },
            {"src/hooks/index.ts", "src/hooks/useBeds.ts"},
        ),
        ({"src/index.ts": "", "src/empty.ts": ""}, {"src/empty.ts"}),
        (
            {
                "src/index.ts": "",
                "index.html": "<p title='mow it'>mow the lawn</p><script>rake()</script>",
                "src/beds.js": "export function mow() {}\nexport function rake() {}\n",
            },
            set(),
        ),
        (
            {
                "src/index.ts": "",
                "index.html": "<p>dig the lawn</p><script>rake()</script>",
                "src/beds.js": "export function dig() {}\nexport function rake() {}\n",
            },
            {"src/beds.js:dig"},
        ),
        ({"src/index.ts": "", "docs/beds/[bed].paths.ts": "export default { paths: () => [] };\n"}, set()),
        (
            {
                "src/index.ts": "",
                "web/app/entry.server.tsx": "start();\nexport const wait = 1;\nexport default function handle() {}\n",
            },
            set(),
        ),
    ],
)
def test_what_stands_by_itself(files, left):
    assert look(START | files).keys() == left


def test_settings_that_take_all_of_another_file():
    assert not look(
        {
            "manage.py": "import garden\n",
            "garden/__init__.py": "",
            "garden/settings.py": "try:\n    from .local import *\nexcept ImportError:\n    pass\n",
            "garden/local.py": "DEBUG = True\n",
        }
    )


def test_what_a_text_names_as_a_whole_is_not_offered():
    loads = {
        "tools/src/garden/jobs.py": "JOBS = {'cut': 'mow'}\n\n\ndef start(name):\n    return JOBS[name]\n",
        "tools/src/garden/__init__.py": "from garden.beds import water\nfrom garden.jobs import start\n",
    }
    r = repo(LIBRARY | loads)
    assert not r.look() and not r.offered


def test_a_list_of_names_and_their_files_offers_only_those_names():
    files = {
        "main.py": "import garden\ngarden.start('mow')\n",
        "garden/__init__.py": "from importlib import import_module\nLATER = {'mow': 'garden.beds'}\n\n\ndef start(name):\n    return getattr(import_module(LATER[name]), name)()\n",
        "garden/beds.py": "def mow():\n    pass\n\n\ndef dig():\n    pass\n",
    }
    assert look(files).keys() == {"garden/beds.py:dig"}
    assert not look(
        files
        | {"garden/__init__.py": files["garden/__init__.py"].replace("{'mow': 'garden.beds'}", "{'x': 'garden.beds'}")}
    )


def test_what_a_script_does_not_use_itself():
    script = "def main():\n    pass\n\n\ndef old():\n    pass\n\n\nif __name__ == '__main__':\n    main()\n"
    assert look({"scripts/cut.py": script, "garden/__init__.py": "", "garden/run.py": script}).keys() == {
        "garden/run.py:old",
        "scripts/cut.py:old",
    }


@pytest.mark.parametrize(
    "main, dead",
    [
        ("from garden.beds import mow\nlog = 1\nprint(log)\nmow()\n", {"log", "dig"}),  # main.py has its own log
        ("from garden import beds\nbeds.mow()\nprint(beds.log)\n", {"dig"}),
        ("import garden.beds\ngarden.beds.mow()\ngarden.beds.dig()\n", {"log"}),
        ("import garden.beds as b\nb.mow()\n", {"log", "dig"}),
        ("import garden\nimport garden.beds\ngarden.beds.mow()\n", {"log", "dig"}),
        ("from garden import beds\ndef go(x):\n    x.mow()\n    x.log\ngo(beds)\n", {"dig"}),  # it can be any file
        (
            "from garden.beds import mow\nclass A:\n    def go(self):\n        self.log = self.dig = 1\nmow(A().go())\n",
            {"log", "dig"},
        ),
        ("from garden.beds import mow as m\nmow = 2\nm(mow)\n", {"log", "dig"}),
    ],
)
def test_a_name_in_python_means_one_thing(main, dead):
    beds = "log = make()\n\n\ndef mow():\n    pass\n\n\ndef dig():\n    pass\n"
    got = look({"main.py": main, "garden/__init__.py": "", "garden/beds.py": beds})
    assert got.keys() == {f"garden/beds.py:{n}" for n in dead}


def test_a_class_that_is_mixed_with_one_from_outside_can_be_called_from_there():
    files = {
        "main.py": "from garden.beds import Bed\nprint(Bed)\n",
        "garden/__init__.py": "",
        "garden/beds.py": "from web import Base\n\n\ndef check():\n    pass\n\n\nclass Mixed:\n    def answer(self):\n        check()\n\n\nclass Bed(Mixed, Base):\n    pass\n",
    }
    assert not look(files)


def test_an_app_in_a_folder_begins_beside_its_settings():
    """Expo starts App.tsx by itself."""
    app = "import { Bed } from './src/bed';\nexport default function App() { return Bed(); }\n"
    bed = "export function Bed() {}\nexport function Old() {}\n"
    files = {
        "phone/package.json": '{"name": "phone", "main": "expo/AppEntry.js", "private": true}',
        "phone/App.tsx": app,
        "phone/src/bed.ts": bed,
    }
    assert look(files).keys() == {"phone/src/bed.ts:Old"}


def test_a_class_that_stands_in_for_a_package():
    """Metro or webpack puts it there, and the caller sees only the package."""
    server = "export class Server {\n  start() {\n    return 1;\n  }\n}\n"
    files = {"src/index.ts": "import { Server } from '../shims/server.web';\nnew Server();\n"}
    assert not look(files | {"shims/server.web.ts": server})
    other = {"src/index.ts": files["src/index.ts"].replace("shims", "beds"), "beds/server.web.ts": server}
    assert look(other).keys() == {"beds/server.web.ts:Server.start"}


def test_python_finds_the_classes_of_unittest_in_a_script():
    script = "import unittest\n\n\nclass Beds(unittest.TestCase):\n    def test_it(self):\n        help_me()\n\n\ndef help_me():\n    pass\n\n\nif __name__ == '__main__':\n    unittest.main()\n"
    assert not look({"scripts/check-beds.py": script})


def test_a_library_of_dart_in_parts():
    """An extension without a name, and a name behind the “as” of the library that the part belongs to."""
    files = {
        "pubspec.yaml": "name: garden\npublish_to: none\n",
        "lib/main.dart": "import 'bed.dart';\nvoid main() { Bed().show(); }\n",
        "lib/bed.dart": "import 'names.dart' as n;\npart 'bed_more.dart';\nclass Bed {\n  void show() { _paint(); }\n  void _full() {}\n}\n",
        "lib/bed_more.dart": "part of 'bed.dart';\nextension on Bed {\n  void _paint() { print(n.colour); tap(_full); }\n}\nclass _Old {}\n",
        "lib/names.dart": "const colour = 1;\nconst size = 2;\n",
    }
    assert look(files).keys() == {"lib/names.dart:size", "lib/bed_more.dart:_Old"}


def test_a_test_that_puts_something_in_the_place_of_a_file_does_not_use_all_of_it():
    files = {
        "main.py": "import garden.beds\n",
        "garden/__init__.py": "",
        "garden/beds.py": "def dig():\n    pass\n",
        "tests/test_beds.py": "def test_it(monkeypatch):\n    monkeypatch.setitem(modules, 'garden.beds', None)\n",
    }
    assert look(files) == {"garden/beds.py:dig": "nobody"} or look(files) == {"garden/beds.py": "nobody"}


@pytest.mark.parametrize(
    "files",
    [
        {
            "package.json": '{"name": "x", "private": true, "main": "lib/entry.js", "scripts": {"x": "node src/beds.js"}}',
            "src/entry.ts": "export { mow } from './beds';\n",
        },
        {
            "package.json": '{"name": "x", "private": true}',
            "wrangler.toml": 'main = "src/entry.ts"\n',
            "src/entry.ts": "export { mow } from './beds';\nexport default {};\n",
        },
    ],
)
def test_what_a_cloud_asks_the_first_file_for(files):
    beds = {"src/beds.ts": "export function mow() {}\n"}
    assert not look(files | beds)
    assert look(
        {
            "package.json": '{"name": "x", "private": true, "scripts": {"start": "node src/entry.ts"}}',
            "src/entry.ts": files["src/entry.ts"],
        }
        | beds
    )


MOW, ALL_BEDS = "export function mow() {}\n", "export * from './beds';\n"
PRIVATE = {"package.json": '{"name": "x", "private": true}'}
PACKAGE = {"pyproject.toml": '[project]\nname = "garden"\nclassifiers = ["Topic :: Garden"]\n'}


@pytest.mark.parametrize(
    "files",
    [
        *(
            {"package.json": json.dumps({"name": "x", "main": main}), "src/index.ts": ALL_BEDS, "src/beds.ts": MOW}
            for main in ("./dist", "./lib/index", "dist/garden.umd.js", "./dist/index.umd.js", "dist/cjs/index.js")
        ),
        {
            "package.json": '{"name": "x", "version": "1.0.0"}',
            "index.js": "export * from './lib/beds.js';\n",
            "lib/beds.js": MOW,
        },
        {
            "deno.json": '{"name": "@g/garden", "exports": "./mod.ts"}',
            "mod.ts": "export * from './src/beds.ts';\n",
            "src/beds.ts": MOW,
        },
        PRIVATE
        | {
            "projects/garden/package.json": '{"name": "garden"}',
            "projects/garden/ng-package.json": '{"lib": {"entryFile": "src/public-api.ts"}}',
            "projects/garden/src/public-api.ts": ALL_BEDS,
            "projects/garden/src/beds.ts": MOW,
        },
        {
            "firebase.json": '{"functions": {"source": "functions"}}',
            "functions/package.json": '{"name": "functions", "private": true, "main": "lib/functions/src/index.js"}',
            "functions/src/index.ts": ALL_BEDS,
            "functions/src/beds.ts": MOW,
        },
        PRIVATE
        | {
            "serverless.yml": "functions:\n  mow:\n    handler: src/index.mow\n",
            "src/index.ts": ALL_BEDS,
            "src/beds.ts": MOW,
        },
        PRIVATE | {"template.yaml": "Handler: src/index.mow\n", "src/index.ts": ALL_BEDS, "src/beds.ts": MOW},
        {
            "package.json": '{"name": "x", "exports": {"./*": "./dist/*.js"}}',
            "src/index.ts": "",
            "src/beds/index.ts": "export { mow } from './mow';\n",
            "src/beds/mow.ts": MOW,
        },
    ],
)
def test_what_a_package_hands_on_may_be_used_by_others(files):
    assert not look(files)


def test_a_private_package_hands_on_nothing_by_a_pattern():
    assert look(
        {
            "package.json": '{"name": "x", "private": true, "exports": {"./*": "./src/*.ts"}}',
            "src/index.ts": "",
            "src/beds.ts": MOW,
        }
    ).keys() == {"src/beds.ts"}


def test_a_file_that_is_started_and_also_taken_as_a_whole_hands_on_everything():
    assert not look(
        PRIVATE
        | {
            "src/index.ts": ALL_BEDS,
            "src/beds.ts": MOW,
            "src/main.ts": "import * as all from './index';\nfor (const k of Object.keys(all)) all[k]();\n",
        }
    )


@pytest.mark.parametrize(
    "files",
    [
        {"src/index.ts": "go();\n", "src/jobs/daily.ts": "async function run() {}\nrun();\nexport {};\n"},
        {
            "package.json": '{"name": "x", "private": true, "dependencies": {"@strapi/strapi": "5"}}',
            "src/index.ts": "go();\n",
            "src/api/bed/services/bed.ts": "export default make('bed');\n",
        },
        {
            "apps/web/package.json": '{"name": "web", "private": true}',
            "apps/web/api/hello.ts": "export default function hello() {}\n",
            "apps/web/src/index.ts": "go();\n",
        },
        {
            "src/main.ts": "import App from './App.vue';\nApp();\n",
            "src/App.vue": "<script>\nconst chart = await import('./chart');\nchart.default();\n</script>\n",
            "src/chart.ts": "export default function draw() {}\n",
        },
        {
            "src/main.ts": "import App from './App.svelte';\nApp();\n",
            "src/App.svelte": "<script>\n  const { Chart } = await import('./parts');\n</script>\n",
            "src/parts/index.ts": "export { Chart } from './Chart';\n",
            "src/parts/Chart.ts": "export function Chart() {}\n",
        },
        {
            "src/index.ts": "console.log(window.settings);\n",
            "src/globals.ts": "export interface Settings { big: boolean }\ndeclare global {\n  interface Window { settings: Settings }\n}\n",
        },
        {
            "src/index.ts": "go();\n",
            "vite.config.ts": "export default { alias: { fs: path.resolve(__dirname, 'src/empty') } };\n",
            "src/empty.ts": "",
        },
        {
            "src/index.tsx": "import { lazy } from 'react';\nconst BedsPage = lazy(() => import('./features/beds'));\nstart(BedsPage);\n",
            "src/features/beds/index.ts": "export { default } from './Beds';\n",
            "src/features/beds/Beds.tsx": "export default function Beds() {}\n",
        },
        {
            "app/routes/_index.tsx": "export default function I() {}\n",
            "app/root.tsx": "export function Layout() {}\nexport default function App() {}\n",
        },
        {
            "src/index.js": "go();\n",
            "src/page.html": "<p><%= price(3) %></p>\n",
            "src/price.js": "export function price() {}\n",
        },
    ],
)
def test_what_is_found_in_a_way_that_no_import_shows(files):
    assert not look(PRIVATE | files)


STARTED = "def mow():\n    return 1\n\n\ndef _demo():\n    pass\n\n\nif __name__ == '__main__':\n    _demo()\n"


@pytest.mark.parametrize(
    "files",
    [
        {"Procfile.yml": "web: gunicorn web:mow\n", "web.py": STARTED},
        {"Dockerfile": 'CMD ["gunicorn", "web:mow()"]\n', "web.py": STARTED},
        {"serverless.yml": "handler: web.mow\n", "web.py": STARTED},
        {"setup.py": "from setuptools import setup\nsetup(name='web', py_modules=['web'])\n", "web.py": STARTED},
        {
            "main.py": "from garden.go import run\nrun(input())\n",
            "garden/__init__.py": "",
            "garden/go.py": "from importlib import import_module\n\n\ndef run(step='build'):\n    getattr(import_module('garden.steps'), step)()\n",
            "garden/steps.py": "def build():\n    pass\n\n\ndef lint():\n    pass\n",
        },
        {
            "main.py": "from importlib import import_module\nm = import_module('g.all')\nm.mow()\n",
            "g/__init__.py": "",
            "g/all.py": "from .beds import *\n",
            "g/beds.py": STARTED,
        },
        {
            "main.py": "from importlib import import_module\nm = import_module('g.all')\nm.mow()\n",
            "g/__init__.py": "",
            "g/all.py": "from .beds import mow\n",
            "g/beds.py": "def mow():\n    pass\n",
        },
    ],
)
def test_what_a_setting_or_a_text_asks_of_a_python_file(files):
    assert not look(files)


@pytest.mark.parametrize(
    "first",
    [
        "from . import beds\n\n__all__ = ['beds']\n",
        "import garden.beds as beds\n",
        "_LAZY = {'mow': '.beds', 'dig': '.beds'}\n\n\ndef __getattr__(name):\n    return getattr(import_module(_LAZY[name], __name__), name)\n",
    ],
)
def test_a_file_that_a_package_names_is_what_it_offers(first):
    r = repo(
        PACKAGE | {"garden/__init__.py": first, "garden/beds.py": "def mow():\n    pass\n\n\ndef dig():\n    pass\n"}
    )
    assert not r.look() and not r.offered
    r = repo(
        PACKAGE
        | {
            "garden/__init__.py": "from garden.beds import mow\n",
            "garden/beds.py": "def mow():\n    pass\n\n\ndef dig():\n    pass\n",
        }
    )
    assert not r.look() and [x["name"] for x in r.offered] == ["dig"]


def test_a_page_with_many_open_signs_and_many_lists_nobody_uses_take_no_time():
    start = time.time()
    r = repo(
        {
            "a.html": "i<b " * 12500 + "{{" * 9000,
            **{f"src/d{i}/index.ts": "export * from './x';\n" for i in range(300)},
            **{f"src/d{i}/x.ts": f"export function g{i}() {{}}\n" for i in range(300)},
            **{f"src/m{i}.ts": f"import './m{i + 1}';\n" for i in range(1500)},
        }
    )
    assert len(r.look()) >= 300 and time.time() - start < 5


@pytest.mark.parametrize(
    "exports",
    [
        '{"./*": "./' + "*a" * 12 + 'b.js"}',
        "{" * 200000,
        '{"x": ' + "[" * 30000 + "]" * 30000 + "}",
        json.dumps({f"./{i}/*": f"./dist/{i}/*.js" for i in range(3000)}),
    ],
    ids=["stars", "braces", "brackets", "many"],  # Windows has no room for a name that is as long as these
)
def test_a_package_that_is_made_to_be_slow_is_not(exports):
    start = time.time()
    look(
        {
            "package.json": '{"name": "x", "exports": ' + exports + "}",
            "src/" + "a" * 200 + ".ts": MOW,
            **{f"src/m{i}.ts": MOW for i in range(200)},
        }
    )
    assert time.time() - start < 3


BEDS = "def mow():\n    pass\n\n\ndef old():\n    pass\n"


def test_python_that_a_program_in_javascript_starts():
    files = {
        "main.py": "import shed\nshed.dig()\n",
        "shed.py": BEDS + "\n\ndef dig():\n    pass\n",
        "shots.js": "const { spawnSync } = require('child_process');\nspawnSync('python', ['-c', 'import os; from shed import mow; mow(os.environ[\"A\"])']);\n",
    }
    got = look(files)
    assert "shed.py:mow" not in got and "shed.py:old" in got
    assert "shed.py:mow" in look(files | {"shots.js": "require('child_process');\n"})


def test_a_file_that_python_loads_can_hold_what_nobody_asks_for():
    """It begins at app.py, and still each name there is asked for by somebody or by nobody."""
    app = "SIZE = 3\nLEFT = 4\n\n\ndef mow():\n    return SIZE\n\n\ndef old():\n    pass\n\n\nprint(mow())\n"
    assert look({"app.py": app}).keys() == {"app.py:LEFT", "app.py:old"}
    assert not look({"settings.py": "SIZE = 3\nLEFT = 4\n"})
    names = "from django.urls import path\n\nurlpatterns = [path('', 1)]\napp_name = 'garden'\nleft = 2\n"  # Django asks for the first two
    files = {
        "garden/__init__.py": "",
        "garden/urls.py": names,
        "manage.py": "import django\ndjango.go('garden.urls')\n",
    }
    assert not look(files)
    asks = {"main.py": "from garden import urls\nprint(urls.urlpatterns)\n"}
    assert not look(files | asks)  # a text names it, for somebody else
    assert look(asks | {k: v for k, v in files.items() if k != "manage.py"}).keys() == {"garden/urls.py:left"}


@pytest.mark.parametrize(
    "path, more",
    [
        (
            "garden/steps/first.py",
            {
                "main.py": "from importlib import import_module\n\nfor x in open('all'):\n    import_module(f'garden.steps.{x}').go()\n"
            },
        ),
        (
            "garden/settings/base.py",
            {"garden/settings/dev.py": "from .base import *\n", "manage.py": "go('garden.settings.dev')\n"},
        ),
        ("garden/base.py", {"garden/dev.py": "from .base import *\n", "manage.py": "go('garden.dev')\n"}),
    ],
)
def test_what_nobody_brings_in_by_name_is_read_by_somebody_else(path, more):
    assert not look({path: "BEDS = 3\nSIZE = 4\n"} | more)


@pytest.mark.parametrize(
    "base, dead",
    [
        ("", True),
        ("(queue.Queue)", True),
        ("(PriorityQueue)", True),
        ("(Exception)", True),
        ("(Protocol[int])", True),
        ("(web.View)", False),
        ("(queue.Queue, web.View)", False),
        ("(metaclass=web.All)", False),
    ],
)
def test_a_class_can_be_found_by_what_it_is_made_from(base, dead):
    app = f"import queue\nfrom queue import PriorityQueue\nfrom typing import Protocol\n\nimport web\n\n\nclass Bed{base}:\n    pass\n\n\nprint(queue, web)\n"
    assert ("app.py:Bed" in look({"app.py": app})) == dead


@pytest.mark.parametrize(
    "use, dead",
    [
        ("from garden.beds import mow\nmow()\n", True),
        ("def mow():\n    pass\n\n\nmow()\n", True),
        ("from elsewhere import mow\nmow()\n", False),
        ("import app\napp.mow()\n", False),
        ("print('mow')\n", False),
    ],
)
def test_the_same_name_from_another_file_is_no_use_of_this_one(use, dead):
    files = {
        "app.py": BEDS + "\n\ndef go():\n    pass\n\n\ngo()\n",
        "garden/__init__.py": "",
        "garden/beds.py": BEDS,
        "main.py": use,
    }
    assert ("app.py:mow" in look(files)) == dead


def test_a_long_file_of_python_is_read_too(tmp_path, monkeypatch):
    monkeypatch.setenv("GMST_HOME", str(tmp_path / "home"))
    long = (
        "ROWS = [\n"
        + "    'a row of a long table',\n" * 30_000
        + "]\n\n\ndef mow():\n    print(ROWS)\n\n\ndef old():\n    pass\n"
    )
    assert len(long) > 600_000
    run(tmp_path, "init", "-q")
    write(tmp_path, {"main.py": "from shed import mow\n\nmow()\n", "shed.py": long}, "A long one")
    tools.look([{"path": str(tmp_path), "version": "HEAD"}])
    assert [x["name"] for x in work.load("debt")["unused"]] == ["old"]


FLASK = "from flask import Flask\nfrom flask_wtf import CSRFProtect\n\napp = Flask(__name__)\n"
STEPS = {"garden/__init__.py": "", "garden/steps.py": BEDS}
READS = "from garden.steps import SIZE\n\nprint(SIZE)\n"
ERRORS = "class ShopError(Exception):\n    code = 0\n\n\nclass SoldOutError(ShopError):\n    code = 1\n\n\n"


@pytest.mark.parametrize(
    "files",
    [
        pytest.param(
            {"app.py": FLASK + "csrf = CSRFProtect(app)\n\nprint(app)\n"}, id="it does its work when it is made"
        ),
        pytest.param(
            {"main.py": "import shed\n\nprint(shed.app)\n", "shed.py": FLASK + "csrf = CSRFProtect(app)\n"},
            id="also in a file that is brought in",
        ),
        pytest.param({"__main__.py": "import aws\n\nbucket = aws.s3.Bucket('x')\n"}, id="a thing in a cloud"),
        pytest.param(
            {
                "main.py": "def mow(event, context):\n    print(event)\n",
                "cloudbuild.yaml": "args: ['--entry-point=mow']\n",
            },
            id="a cloud starts it",
        ),
        pytest.param({"main.py": "def mow(event, context):\n    print(event)\n"}, id="and no file says so"),
        pytest.param(
            STEPS
            | {
                "run.py": "import sys\nfrom importlib import import_module\n\nsteps = import_module('garden.steps')\ngetattr(steps, sys.argv[1])()\n"
            },
            id="a name that comes in while it runs",
        ),
        pytest.param(
            STEPS | {"run.py": "import sys\nfrom garden import steps\n\ngetattr(steps, sys.argv[1])()\n"},
            id="the same, of a file that is brought in",
        ),
        pytest.param(
            STEPS | {"run.py": "import inspect\nimport garden.steps\n\nprint(inspect.getmembers(garden.steps))\n"},
            id="all that is in a file",
        ),
        pytest.param(
            {
                "run.py": "import sys\nfrom importlib import import_module\n\nm = import_module(f'garden.plugs.{sys.argv[1]}')\ngetattr(m, sys.argv[2])()\n",
                "garden/plugs/rose.py": BEDS + "\n\nif __name__ == '__main__':\n    mow()\n",
            },
            id="a file with a name that is put together",
        ),
        pytest.param(
            {
                "garden/steps.py": "SIZE = 3\nINSTALLED_APPS = ['a']\n",
                "garden/dev.py": "from .steps import *\n",
                "manage.py": "go('garden.dev')\n",
                "main.py": READS,
            },
            id="settings that are handed on",
        ),
        pytest.param(
            {
                "main.py": READS + "app.from_object('garden.steps')\n",
                "garden/steps.py": "SIZE = 3\nCOOKIE_SECURE = True\n",
            },
            id="settings that a text names",
        ),
        pytest.param(
            {
                "main.py": "from garden.beds import Bed\n\nprint(Bed().waterings)\n",
                "garden/beds.py": "from django.db import models\n\n\nclass BaseModel(models.Model):\n    pass\n\n\nclass Bed(BaseModel):\n    pass\n\n\nclass Watering(BaseModel):\n    pass\n",
            },
            id="a table",
        ),
        pytest.param({"main.py": ERRORS + "print(ShopError.__subclasses__())\n"}, id="all that is made from it"),
        pytest.param(
            {
                "main.py": "from typing import TypedDict\n\n\nclass Row(TypedDict):\n    a: int\n\n\ndef load() -> 'list[Row]':\n    return []\n\n\nprint(load())\n"
            },
            id="a type between quotes",
        ),
        pytest.param(
            {"main.py": "import shop\n\nLIMIT = 5\nshop.query('price > @LIMIT')\n"}, id="a name in a longer text"
        ),
        pytest.param(
            {
                "main.py": "import garden.steps\n",
                "garden/steps.py": BEDS,
                "look.ipynb": json.dumps(
                    {
                        "cells": [
                            {"cell_type": "code", "source": ["%matplotlib inline\n", "from garden import steps\n"]},
                            {"cell_type": "code", "source": "steps.mow(); steps.old()"},
                        ]
                    }
                ),
            },
            id="a notebook",
        ),
    ],
)
def test_python_that_is_in_use_in_a_way_that_is_easy_to_miss(files):
    """Each of these was once called unused, and to take it out breaks a program."""
    assert not look(files)


def test_the_same_shapes_without_that_use_are_still_found():
    assert "app.py:SIZE" in look({"app.py": FLASK + "SIZE = 3\n\n\ndef go():\n    print(app)\n\n\ngo()\n"})
    assert "garden/steps.py:old" in look(STEPS | {"run.py": "from garden import steps\n\nsteps.mow()\n"})
    assert "main.py:SoldOutError" in look(
        {"main.py": ERRORS + "print(ShopError)\n\nif __name__ == '__main__':\n    pass\n"}
    )


def test_a_long_list_of_imports_is_quick():
    start = time.time()
    look({"a.js": "// python\n" + "import os;\n" * 20_000})
    assert time.time() - start < 3


@pytest.mark.parametrize("first", ["source", "server", "packages/garden/source"])
@pytest.mark.parametrize("second", ["src", "site/src", "src/db"])
def test_any_index_can_be_the_one_that_is_built(first, second):
    """Two of them, and one is named as dist/index.js. Which one that is cannot be told from the names, so none is called unused."""
    got = look(
        {
            "package.json": '{"exports": "./dist/index.js"}',
            "site/package.json": "{}",
            f"{first}/index.ts": "export { sow } from './beds';\n",
            f"{first}/beds.ts": "export function sow() {}\n",
            f"{second}/index.ts": "export const mow = 1;\n",
        }
    )
    assert got == {}
