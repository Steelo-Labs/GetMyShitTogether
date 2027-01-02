"""One patch for a whole repository. Every patch here is put in place by git itself, in a made-up repository."""

import json
import subprocess

import pytest
from made import GIT
from test_drop import put, repo

from gmst import code_cli, options, whole


def made(tmp_path, files):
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
