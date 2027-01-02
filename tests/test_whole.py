"""One patch for a whole repository. Every patch here is put in place by git itself, in a made-up repository."""

import json
import subprocess
import time

import pytest
from made import GIT
from test_drop import put, repo

from gmst import code_cli, drop, options, whole


def made(tmp_path, files):
    tmp_path.mkdir(exist_ok=True)
    repo(tmp_path / "r", files)
    got = whole.look(str(tmp_path / "r"))
    return got, put(tmp_path / "r", got) if got["patch"] else files


PY = {"main.py": "from garden.beds import mow\nmow()\n", "garden/__init__.py": ""}


def test_all_of_it_is_in_one_patch(tmp_path):
    got, now = made(
        tmp_path,
        {"package.json": json.dumps({"name": "fence", "private": True, "main": "src/index.ts"})}
        | PY
        | {
            "src/index.ts": "import { water } from './beds';\nwater();\n",
            "src/beds.ts": "export function water() {}\nexport function mow() {}\n",
            "src/lawn.ts": "export const lawn = 1;\n",
            "garden/beds.py": "import os\nimport sys\n\n\ndef mow():\n    return sys.path\n\n\ndef rake():\n    pass\n",
        },
    )
    assert "src/lawn.ts" not in now and now["src/beds.ts"] == "export function water() {}\n"
    assert now["garden/beds.py"] == "import sys\n\n\ndef mow():\n    return sys.path\n"
    assert got["imports"] == [["garden/beds.py", "os"]] and len(got["done"]) == 3


def test_what_was_told_to_stay_stays(tmp_path):
    files = PY | {
        "garden/beds.py": "def mow():\n    pass\n\n\ndef rake():\n    pass\n",
        ".gmst.toml": '[[keep]]\nwhat = "garden/beds.py:rake"\nbecause = "the spring needs it"\n',
    }
    got, now = made(tmp_path, files)
    assert not got["patch"]


@pytest.mark.parametrize(
    "line",
    [
        "import os  # noqa",
        "from __future__ import annotations",
        "import garden.signals",  # it may be there for what it does
        "from garden import signals",
        "from garden.signals import ready",
        "import elsewhere",
        "from os import path as path",  # said twice: handed on
        "try:\n    import json\nexcept ImportError:\n    pass",
    ],
)
def test_an_import_that_may_do_something_stays(tmp_path, line):
    files = PY | {
        "garden/beds.py": f"{line}\n\n\ndef mow():\n    pass\n",
        "garden/signals.py": "from garden.hub import on\n\nready = 1\non('ready')\n",
        "garden/hub.py": "def on(what):\n    print(what)\n",
    }
    got, _ = made(tmp_path, files)
    assert not [x for x in got["imports"] if x[0] == "garden/beds.py"]


@pytest.mark.parametrize(
    "path, text",
    [
        ("garden/shed.py", "from garden.beds import os\nprint(os)\n"),
        ("garden/shed.py", "from garden import beds\nprint(beds.os)\n"),
        ("garden/shed.py", "from garden.beds import *\n"),
        ("tests/test_beds.py", "def test_it(mocker):\n    mocker.patch('garden.beds.os')\n"),
    ],
)
def test_an_import_that_another_file_asks_for_stays(tmp_path, path, text):
    files = PY | {"garden/beds.py": "import os\n\n\ndef mow():\n    pass\n", path: text}
    files["main.py"] += "import garden.shed\n" if "shed" in path else ""
    got, _ = made(tmp_path, files)
    assert ["garden/beds.py", "os"] not in got["imports"]


def test_the_command_writes_a_new_file_and_changes_nothing(tmp_path, monkeypatch, capsys):
    path = tmp_path / "r"
    repo(path, PY | {"garden/beds.py": "import os\n\n\ndef mow():\n    pass\n"})
    monkeypatch.chdir(tmp_path)

    def run(*words):
        a = options.parser().parse_args(["patch", str(path), *words])
        return code_cli.COMMANDS["patch"](
            a, type("Line", (), {"__call__": lambda *_, **__: None, "end": lambda _: None})()
        )

    assert run() == 0
    assert (tmp_path / "gmst.patch").read_bytes().startswith(b"diff --git")
    assert "git apply --index gmst.patch" in capsys.readouterr().out
    assert run("--json") == 0
    assert json.loads(capsys.readouterr().out)["patch"] == "gmst-2.patch"
    with pytest.raises(FileExistsError):
        run("--to", "gmst.patch")
    said = subprocess.run([*GIT, "status", "--porcelain"], cwd=path, capture_output=True, text=True, check=True).stdout
    assert not said


def test_what_is_empty_goes(tmp_path):
    files = PY | {
        "garden/beds.py": "def mow():\n    pass\n",
        "garden/views.py": "\n",
        "garden/told.py": "",
        "web/Beds.vue": "<template>\n  <b />\n</template>\n\n<style scoped>\n\n</style>\n",
        "web/Lawn.vue": '<template>\n  <b />\n</template>\n\n<style src="./lawn.css"></style>\n',
    }
    files["main.py"] += "import garden.told\n"
    got, now = made(tmp_path, files)
    assert "garden/views.py" not in now and "garden/told.py" in now and "garden/__init__.py" in now
    assert now["web/Beds.vue"] == "<template>\n  <b />\n</template>\n" and now["web/Lawn.vue"] == files["web/Lawn.vue"]


def test_a_page_loses_what_it_loads_and_does_not_use(tmp_path):
    files = PY | {
        "garden/beds.py": "def mow():\n    pass\n",
        "garden/templates/a.html": "{% load i18n static %}\n<p>{% trans 'Beds' %}, static</p>\n",
        "garden/templates/b.html": "{% load humanize %}\n{% load own_tags %}\n<p>{{ beds }}</p>\n",
        "garden/templates/c.html": "{% load humanize %}\n<p>{{ beds|intcomma }}</p>\n",
    }
    got, now = made(tmp_path, files)
    assert now["garden/templates/a.html"] == "{% load i18n %}\n<p>{% trans 'Beds' %}, static</p>\n"
    assert now["garden/templates/b.html"] == "{% load own_tags %}\n<p>{{ beds }}</p>\n"
    assert now["garden/templates/c.html"] == files["garden/templates/c.html"]


@pytest.mark.parametrize(
    "more, stays", [("", False), ("{% include 'pages/old.html' %}\n", True), ("{% include './old.html' %}\n", True)]
)
def test_a_page_goes_with_the_only_code_that_showed_it(tmp_path, more, stays):
    files = PY | {
        "garden/beds.py": "def mow():\n    pass\n\n\ndef old():\n    return 'pages/old.html'\n",
        "garden/templates/pages/old.html": "<p>Old</p>\n",
        "garden/locale/nl/django.po": '#: garden/templates/pages/old.html:1\nmsgid "Old"\nmsgstr "Oud"\n',
        "garden/templates/pages/never_named.html": "<p>Somebody may find it by its name</p>\n" + more,
    }
    got, now = made(tmp_path, files)
    assert "old" not in now["garden/beds.py"] and "garden/templates/pages/never_named.html" in now
    assert ("garden/templates/pages/old.html" in now) == stays


JS = {"package.json": json.dumps({"name": "fence", "private": True, "main": "src/index.ts"})}


@pytest.mark.parametrize(
    "value, stays",
    [
        ("bus.on('mow', () => 1)", True),
        ("listen('mow')", True),
        ("{ off: listen('mow') }", True),
        ("[1].map((x) => bus.on(x))", True),
        ("new Map<string, number>()", False),
        ("StyleSheet.create({ green: {} })", False),
        ("{ off: () => listen('mow') }", False),
    ],
)
def test_a_value_goes_with_its_last_use_only_when_making_it_does_nothing_else(tmp_path, value, stays):
    line = f"const off = {value};\n"
    _, now = made(
        tmp_path,
        JS
        | {
            "src/index.ts": "import './hooks';\nconsole.log(1);\n",
            "src/hooks.ts": f"import {{ bus, listen }} from 'elsewhere';\n\n{line}\nexport function stop() {{ return off; }}\n\nconsole.log('loaded');\n",
        },
    )
    assert (line in now["src/hooks.ts"]) == stays


def test_what_a_call_keeps_alive_in_python_stays(tmp_path):
    files = PY | {"garden/beds.py": "def mow():\n    pass\n"}
    files["garden/hooks.py"] = "from elsewhere import on\n\n_off = on(print)\n\n\ndef stop():\n    _off()\n"
    files["main.py"] += "import garden.hooks\n"
    got, now = made(tmp_path, files)
    assert now["garden/hooks.py"] == "from elsewhere import on\n\n_off = on(print)\n"


BASE = "class Base:\n    all = []\n\n    def __init_subclass__(cls):\n        Base.all.append(cls)\n"
BED = "from garden.db import Base\n\n\nclass Bed(Base):\n    size = 1\n"


@pytest.mark.parametrize(
    "more",
    [
        {
            "garden/shed.py": "from json import loads\n",
            "pyproject.toml": '[project.scripts]\ngarden = "garden.shed:loads"\n',
        },
        {"run.py": "from json import loads\n\nprint(1)\n", "Procfile": "web: gunicorn run:loads\n"},
        {"garden/shed.py": "from json import loads\n"},  # nothing but what it hands on
        {"garden/shed.py": "# ruff: noqa: F401\nfrom json import loads\n\nprint(1)\n"},
        {"main.py": "import readline\n\nprint(input())\n"},
        {"main.py": "from sklearn.experimental import enable_iterative_imputer\n\nprint(1)\n"},
        {"main.py": "import importlib.util\n\nprint(1)\n"},
        {
            "main.py": "from garden.bed import Bed\nfrom garden.db import Base\n\nprint(Base.all)\n",
            "garden/bed.py": BED,
            "garden/db.py": BASE,
        },
        {
            "main.py": "from profile.signals import ready\n\nprint(1)\n",
            "profile/__init__.py": "",
            "profile/signals.py": "ready = 1\nprint('ready')\n",
        },
        {
            "garden/shed.py": "import json\n\nprint(1)\n",
            "tests/test_it.py": "from garden import shed\n\n\ndef test_it(monkeypatch):\n    monkeypatch.setattr(shed, 'json', None)\n",
        },
        {
            "garden/shed.py": "import json\n\nprint(1)\n",
            "tests/test_it.py": "def test_it(mocker):\n    mocker.patch('garden.shed.json.loads')\n",
        },
        {
            "tests/test_it.py": "from garden.beds import mow\nfrom garden.help import bed\n\n\ndef test_it():\n    assert mow\n",
            "garden/help.py": "bed = 1\n",
        },
        {
            "garden/shed.py": "from garden.beds import mow\n\nprint(1)\n",
            "pyproject.toml": '[project]\nname = "garden"\nurls = { home = "https://example.org" }\n',
        },
        {"garden/shed.py": "import json\n\nprint(1)\n", ".gmst.toml": '[[keep]]\nwhat = "garden/shed.py"\n'},
    ],
)
def test_an_import_that_somebody_may_need_stays(tmp_path, more):
    got, _ = made(tmp_path, PY | {"garden/beds.py": "def mow():\n    pass\n"} | more)
    assert not got["imports"]


def test_an_import_from_here_goes_when_loading_it_does_nothing_or_it_is_loaded_anyway(tmp_path):
    files = {
        "main.py": "from garden.bed import Bed\nfrom garden.shed import open\n\nprint(Bed, open)\n",
        "garden/__init__.py": "",
        "garden/bed.py": BED,
        "garden/db.py": BASE,
        "garden/soil.py": "from enum import Enum\n\n\nclass Soil(Enum):\n    SAND = 1\n\n\nprice = {Soil.SAND: 1}\n",
        "garden/shed.py": "from garden.bed import Bed\nfrom garden.soil import Soil, price\n\nopen = 1\n",
        "tests/test_soil.py": "from garden.soil import Soil, price\n\n\ndef test_it():\n    assert price[Soil.SAND]\n",
    }
    got, now = made(tmp_path, files)
    assert now["garden/shed.py"] == "open = 1\n" and len(got["imports"]) == 3


def test_what_has_to_stay_is_left_alone_in_every_way(tmp_path):
    files = (
        JS
        | PY
        | {
            "src/index.ts": "import { t } from './t';\nimport './hooks';\nt('beds.title');\n",
            "src/t.ts": "import en from '../locales/en.json';\nexport const t = (k: string) => en[k];\n",
            "src/hooks.ts": "import { t } from './t';\n\nconst key = new Map();\n\nexport const mow = () => [key, t('beds.mow.title')];\n\nconsole.log(1);\n",
            "locales/en.json": '{\n  "beds.title": "Beds",\n  "beds.mow.title": "Mow"\n}\n',
            "garden/beds.py": "def mow():\n    pass\n",
            "garden/views.py": "",
            "web/Beds.vue": "<template>\n  <b />\n</template>\n\n<style>\n</style>\n",
        }
    )
    got, now = made(tmp_path / "a", files)
    said = whole.text(got, "x")
    assert "key, which only that used" in said and "beds.mow.title (in 1 file)" in said
    assert "key" not in now["src/hooks.ts"] and "mow" not in now["locales/en.json"]
    assert "garden/views.py" not in now and "style" not in now["web/Beds.vue"]
    names = ["src/hooks.ts:key", "locales/", "garden/views.py", "web/*"]
    files[".gmst.toml"] = "".join(f'[[keep]]\nwhat = "{x}"\n\n' for x in names)
    got, now = made(tmp_path / "b", files)
    assert "const key = new Map()" in now["src/hooks.ts"] and "mow" not in now["src/hooks.ts"]
    assert [p for p in files if now.get(p) != files[p]] == ["src/hooks.ts"]


def test_a_file_that_has_to_stay_keeps_what_it_brings_in(tmp_path):
    files = JS | {
        "src/index.ts": "import './beds';\nconsole.log(1);\n",
        "src/beds.ts": "import { mow } from './mow';\nconsole.log(2);\n",
        "src/mow.ts": "export const mow = 1;\nexport const rake = 1;\n",
    }
    _, now = made(tmp_path / "a", files)
    assert "mow" not in now["src/beds.ts"]
    got, now = made(tmp_path / "b", files | {".gmst.toml": '[[keep]]\nwhat = "src/beds.ts"\n'})
    assert now["src/beds.ts"] == files["src/beds.ts"] and "const mow" in now["src/mow.ts"]


@pytest.mark.parametrize(
    "path", ["conftest.py", "garden/conftest.py", "tests/data/empty.py", "plugins/noop.py", "garden/told.py"]
)
def test_an_empty_file_that_somebody_may_look_for_stays(tmp_path, path):
    files = PY | {"garden/beds.py": "def mow():\n    pass\n", path: "", "setup.cfg": "[tool]\nfile = garden/told.py\n"}
    got, _ = made(tmp_path, files)
    assert not got["patch"]


@pytest.mark.parametrize(
    "page, more",
    [
        ("garden/bed_list.html", ""),  # Django makes this name by itself
        ("404.html", ""),
        ("pages/tulips.html", "\n\ndef show(kind):\n    print(f'pages/{kind}.html')\n\n\nshow('roses')\n"),
    ],
)
def test_a_page_whose_name_can_be_made_stays(tmp_path, page, more):
    files = PY | {
        "garden/beds.py": f"def mow():\n    pass\n\n\ndef old():\n    return '{page}'\n{more}",
        f"garden/templates/{page}": "<p>Old</p>\n",
    }
    got, now = made(tmp_path, files)
    assert "def old" not in now["garden/beds.py"] and f"garden/templates/{page}" in now


def test_a_page_made_to_be_slow_is_not(tmp_path):
    n = 200_000
    began = time.monotonic()
    for page in ("{% load" + " " * n, "{%" * n, "{{" * n, "{% load static %}" * (n // 20), "{% load a" * (n // 10)):
        whole._unloaded(page)
    for page in ("\n" * n, "<style>" * (n // 10), "<style" + " " * n, "<style>" + " " * n):
        whole._unstyled(page)
    for line in ("a" * n, "t(" * n, "`" * n, "'" + "{" * n, "a." * n, "t(" + " " * n):
        drop.holes(line)
        list(drop._KEY.finditer(line))
        list(whole._DOTTED.finditer(line))
        list(whole._QUOTED.finditer(line))
    assert time.monotonic() - began < 10


def test_a_load_in_a_line_leaves_the_line(tmp_path):
    assert whole._unloaded("{% extends 'a' %}{% load static %}\n<p>") == ("{% extends 'a' %}\n<p>", ["static"])
    assert whole._unloaded("{% load static from x %}\n")[1] == []


def test_a_file_that_only_hands_on_keeps_what_it_hands_on(tmp_path):
    files = PY | {
        "garden/beds.py": "def mow():\n    pass\n",
        "garden/_core.py": "def run():\n    return 1\n",
        "garden/api.py": "from ._core import run\n",
    }
    got, now = made(tmp_path, files)
    assert "garden/_core.py" in now and "garden/api.py hands it on" in whole.text(got, "x")


ROW = "export function row(a: number) {\n  const b = a + 1;\n  const c = b * 2;\n  return [a, b, c];\n}\n"
WET = "    total = []\n    for bed in {0}:\n        total.append(bed)\n    total.sort()\n    total.reverse()\n    total.append(0)\n    total.append(1)\n    total.append(2)\n    return sum(total)\n"


def test_what_is_there_twice_becomes_one(tmp_path):
    files = {
        "package.json": json.dumps({"name": "fence", "private": True, "main": "src/index.ts"}),
        "src/index.ts": "import { one } from './beds/one';\nimport { two } from './beds/two';\none();\ntwo();\n",
        "src/beds/one.ts": ROW.replace("export ", "") + "\nexport const one = () => row(1);\n",
        "src/beds/two.ts": ROW.replace("export ", "") + "\nexport const two = () => row(2);\n\nexport const old = 1;\n",
        "main.py": "from garden.beds import mow, rake\n\nmow([1])\nrake([2])\n",
        "garden/__init__.py": "",
        "garden/beds.py": f"def mow(beds):\n{WET.format('beds')}\n\ndef rake(pots):\n{WET.format('pots')}",
    }
    got, now = made(tmp_path / "a", files)
    assert now["src/beds/helpers/row.ts"] == ROW and "old" not in now["src/beds/two.ts"]
    assert all("import { row } from './helpers/row';" in now[f"src/beds/{x}.ts"] for x in ("one", "two"))
    assert now["garden/beds.py"].count("total.sort()") == 1
    said = whole.text(got, "x")
    assert "row in src/beds/helpers/row.ts, for 2 places" in said and "2 things that were there more than once" in said
    files[".gmst.toml"] = '[[keep]]\nwhat = "src/beds/one.ts:row"\n\n[[keep]]\nwhat = "garden/beds.py:mow"\n'
    got, now = made(tmp_path / "b", files)
    assert not got["merged"] and len(got["done"]) == 1


def test_places_are_lines_of_the_file_as_it_is_and_what_stays_is_named(tmp_path):
    idle = "def idle():\n    return 1\n\n\n"
    load = "from .net import fetch\n\n\ndef load(url):\n    got = fetch(url)\n    got.sort()\n    got.reverse()\n    got.append(1)\n    return got\n"
    files = {
        "main.py": "from garden import a, b, beds\n\nbeds.mow([1])\nbeds.rake([2])\na.load('x')\nb.load('x')\n",
        "garden/__init__.py": "",
        "garden/net.py": "def fetch(url):\n    return [url]\n",
        "garden/a.py": load,
        "garden/b.py": load,
        "garden/beds.py": idle
        + "\n\n".join(
            f"def {name}(beds):\n{text}"
            for name, text in (
                ("mow", WET.format("beds")),
                ("rake", WET.format("beds")),
            )
        ),
        "tests/test_b.py": "from unittest.mock import patch\n\nfrom garden import b\n\n\ndef test_b():\n    with patch('garden.b.fetch', return_value=[2]):\n        assert b.load('x') == [1, 2]\n",
    }
    got, now = made(tmp_path / "a", files)
    text = files["garden/beds.py"].split("\n")
    assert [[text[line - 1] for _, line in x["at"]] for x in got["merged"]] == [["    total = []"] * 2]
    assert "a test puts something else in its place" in whole.text(got, "x") and [x["name"] for x in got["copies"]] == [
        "load"
    ]
    files["tests/test_b.py"] = files["tests/test_b.py"].replace("patch('garden.b.fetch'", "patch.object(b, 'fetch'")
    assert [x["name"] for x in made(tmp_path / "b", files)[0]["copies"]] == ["load"]
    del files["tests/test_b.py"]
    got, _ = made(tmp_path / "c", files)
    assert not got["copies"] and len(got["merged"]) == 2
    alone = whole.look(str(tmp_path / "c" / "r"), merge=False)
    assert "code that is there more than once. gmst first" in whole.text(alone, "x")


def test_lines_become_one_beside_something_that_goes(tmp_path):
    """git puts it in place, and the lines named are those of the file as it was."""
    rows = "\n".join(f"  water({n}, {{ deep: [{n}, {n}] }});" for n in range(12))
    beds = (
        "import { water } from './water';\n\nexport function gone() {\n  water(0);\n}\n\n"
        f"export function one() {{\n{rows}\n  return 1;\n}}\n\nexport function two() {{\n{rows}\n  return 2;\n}}\n"
    )
    files = {
        "package.json": json.dumps({"name": "fence", "private": True, "main": "src/index.ts"}),
        "src/index.ts": "import { one, two } from './beds';\none();\ntwo();\n",
        "src/water.ts": "export function water(n: number, how?: object) {\n  console.log(n, how);\n}\n",
        "src/beds.ts": beds,
    }
    got, now = made(tmp_path, files)
    after = now["src/beds.ts"]
    assert "gone" not in after and after.count("deep: [3, 3]") == 1 and after.count("waterSteps();") == 2, after
    [one] = got["merged"]
    assert [beds.split("\n")[n - 1] for _, n in one["at"]] == ["  water(0, { deep: [0, 0] });"] * 2, one
