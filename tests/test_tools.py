"""Your tools: the list, the search, and what is worth a look. All repositories here are made up."""

import importlib.util
import json
import subprocess
import time

import pytest
from test_server import page  # noqa: F401
from test_work import Repo

from gmst import cli, meaning, tools, work

SWEEP = '''#!/usr/bin/env python
"""Remove seedlings that nobody watered for a month.

Asks before it touches the greenhouse table.
"""
import sys


def oldest(rows):
    return sorted(rows, key=lambda r: r["watered"])


print("Nothing to remove, every seedling is fresh")
'''
DEPLOY = """#!/bin/sh
# Publish the seed catalogue to the shop window.
set -e
echo "Uploading the catalogue"
rsync -a catalogue/ window/
"""
PRICE = '''"""Compare the price list with what the shop shows."""
import csv


def differences(a, b):
    return [k for k in a if a[k] != b.get(k)]


def read(path):
    with open(path) as f:
        return dict(csv.reader(f))


print(differences(read("prices.csv"), read("shop.csv")))
'''
GUARD = '''"""Stop an edit of the frozen harvest books."""
import sys
print("The harvest books are frozen, write a new page", file=sys.stderr)
sys.exit(2)
'''


@pytest.fixture
def repo(tmp_path):
    return Repo(tmp_path / "garden")


def look(*repos):
    tools.look([{"path": str(r.root), "version": "HEAD"} for r in repos])
    return {e["path"] if e["kind"] != "command" else e["name"]: e for e in work.load("tools")["items"]}


def asked(question, **kw):
    return [e["name"] for e in tools.ask(question, **kw)["items"]]


# ---- what a tool says about itself ----


@pytest.mark.parametrize(
    "name, text, says",
    [
        ("a.py", '#!/usr/bin/env python\n"""Water the beds.\n\nMore of it."""\n', "Water the beds."),
        (
            "a.py",
            '# coding: utf-8\n# Copyright 2020 Somebody\n"""Water the beds twice daily."""\n',
            "Water the beds twice daily.",
        ),
        ("a.sh", "#!/bin/bash\n# a.sh - water all the beds\nset -e\n", "water all the beds"),
        (
            "a.ps1",
            "<#\n.SYNOPSIS\nWater the beds by hand.\n.PARAMETER Bed\nWhich one\n#>\nparam($Bed)\n",
            "Water the beds by hand.",
        ),
        (
            "a.ts",
            "import x from 'x';\nimport {\n  a,\n  b,\n} from 'y';\n\n/**\n * Water the beds each morning.\n * @author me\n */\n\nrun();\n",
            "Water the beds each morning.",
        ),
        ("a.bat", "@echo off\nrem Water the beds on Windows\nstart x\n", "Water the beds on Windows"),
        (
            "a.py",
            'import argparse\np = argparse.ArgumentParser(description="Water the beds from the tank")\n',
            "Water the beds from the tank",
        ),
    ],
)
def test_it_reads_what_a_tool_says(name, text, says):
    assert tools.says(name, text, "." + name.split(".")[1])[0] == says


def test_a_comment_about_one_function_is_not_about_the_whole_file():
    one, whole = tools.says(
        "a.ts",
        "import x from 'x';\n\n/** Adds two numbers and rounds them. */\nexport function add(a, b) { return a + b }\n",
        ".ts",
    )
    assert one == "" and "rounds" in whole  # still of use for a search


def test_what_says_nothing_is_described_by_the_documents_or_its_first_commit(repo):
    code = "import os\nprint(os.getcwd())\nx = 1\ny = 2\n"
    repo.write(
        {
            "tools/turn_compost.py": code,
            "tools/dig.py": code + "z = 3\n",
            "README.md": '# Garden\n\n| Tool | What |\n|---|---|\n| <b>`turn_compost.py`</b> | <td class="r">turns the compost heap every week</td> |\n',
        }
    )
    e = look(repo)
    assert e["tools/turn_compost.py"]["by"] == "told"
    assert (
        e["tools/turn_compost.py"]["does"] == "turn_compost.py turns the compost heap every week"
    )  # no marks of a page or a table
    assert e["tools/dig.py"]["does"] == ""  # its commit is called x, which says nothing
    assert asked("turn the compost") == ["turn_compost.py"]


# ---- what is a tool ----


def test_kinds(repo):
    repo.write(
        {
            "scripts/sweep.py": SWEEP,
            "tests/test_sweep.py": "def test_removes_only_the_dry_ones():\n    assert True\n",
            ".githooks/pre-commit": "#!/bin/sh\n# Look at the beds first.\npython scripts/sweep.py\n",
            "src/shop/cart.py": "def total(rows):\n    return sum(rows)\n",
            "vendor/scripts/theirs.py": SWEEP + "#\n",
            "package.json": json.dumps({"scripts": {"dev": "vite --open"}}),
        }
    )
    e = look(repo)
    assert {k: v["kind"] for k, v in e.items()} == {
        "scripts/sweep.py": "tool",
        "tests/test_sweep.py": "test",
        ".githooks/pre-commit": "hook",
        "dev": "command",
    }
    assert e["tests/test_sweep.py"]["does"] == "removes_only_the_dry_ones"


@pytest.mark.parametrize(
    "path, text, kind",
    [
        ("src/hooks/useBasket.ts", "export const useBasket = () => 1;\n// keeps the basket\n", ""),
        ("src/hooks/use-basket.js", "export const useBasket = () => 1;\n// keeps the basket\n", ""),
        ("src/hooks/basket.ts", "import { useState } from 'react';\nexport const basket = () => useState(1);\n", ""),
        ("src/hooks/Basket.tsx", "export const Basket = () => <b>basket</b>;\n", ""),
        (
            "agent/hooks/user-prompt.ts",
            "// Remind the helper of the rules.\nconsole.log('Remember the rules of the garden')\n",
            "hook",
        ),
        ("agent/hooks/remind.py", GUARD, "hook"),
    ],
)
def test_a_react_hook_is_a_part_of_a_page(path, text, kind):
    assert tools._kind(path, "." + path.rsplit(".", 1)[1], text) == kind


def test_one_file_in_two_places_of_a_repository_is_one_tool(repo):
    repo.write({"a/scripts/sweep.py": SWEEP, "b/scripts/sweep.py": SWEEP})
    e = look(repo)
    assert len(e) == 1 and e["a/scripts/sweep.py"]["also"] == ["b/scripts/sweep.py"]


# ---- commands and hooks ----


@pytest.mark.parametrize(
    "path, text, wanted",
    [
        (
            "package.json",
            '{"scripts": {"tidy": "node tools/tidy.mjs", "//note": "x"}}',
            [("tidy", "node tools/tidy.mjs", "")],
        ),
        ("package.json", "{not json", []),
        ("package.json", "[1]", []),
        (
            "Makefile",
            "A := 1\n# Water the beds\nwater: beds\n\tsh water.sh\n\nplant: ## Plant it all\n\tsh plant.sh\n",
            [("water", "sh water.sh", "Water the beds"), ("plant", "sh plant.sh", "Plant it all")],
        ),
        (
            "justfile",
            "# Water the beds\nwater bed='1':\n    sh water.sh\n",
            [("water", "sh water.sh", "Water the beds")],
        ),
        (
            "pyproject.toml",
            '[project.scripts]\nbed = "garden.bed:main"\n\n[tool.x]\na = "b"\n',
            [("bed", "garden.bed:main", "")],
        ),
    ],
)
def test_commands(path, text, wanted):
    assert tools.commands(path, text) == wanted


def test_task_files():
    got = tools.commands(
        "Taskfile.yml",
        "version: '3'\ntasks:\n  water:\n    desc: Water the beds\n    cmds:\n      - sh water.sh\n  plant: sh plant.sh\n",
    )
    assert (
        [(n, d) for n, _, d in got] == [("water", "Water the beds"), ("plant", "")]
        and "water.sh" in got[0][1]
        and "plant.sh" in got[1][1]
    )


@pytest.mark.parametrize(
    "path, text, wanted",
    [
        (
            ".claude/settings.json",
            json.dumps(
                {
                    "env": {"KEY": "very-secret"},
                    "hooks": {
                        "PreToolUse": [
                            {"matcher": "Edit|Write", "hooks": [{"type": "command", "command": "python h/guard.py"}]}
                        ]
                    },
                }
            ),
            [("PreToolUse", "Edit|Write", "python h/guard.py")],
        ),
        (".claude/settings.json", '{"hooks": [1, 2]}', []),
        (".claude/settings.json", '{"hooks": {"Stop": [7, {"hooks": "x"}, {"hooks": [3]}]}}', []),
        (".cursor/hooks.json", '{"hooks": {"stop": [{"command": "sh bye.sh"}]}}', [("stop", "", "sh bye.sh")]),
        ("package.json", '{"husky": {"hooks": {"pre-push": "npm test"}}}', [("pre-push", "", "npm test")]),
        (
            ".pre-commit-config.yaml",
            "repos:\n- repo: local\n  hooks:\n  - id: tidy\n    entry: python tidy.py\n    files: \\.py$\n  - id: slow\n    stages: [push]\n",
            [("pre-commit", r"\.py$", "python tidy.py"), ("pre-push", "", "slow")],
        ),
        (
            "lefthook.yml",
            "pre-commit:\n  commands:\n    tidy:\n      run: python tidy.py\n",
            [("pre-commit", "", "python tidy.py")],
        ),
        (
            ".husky/pre-commit",
            "#!/bin/sh\nset -e\nA=1\nif true; then\nnpm run tidy\nfi\n",
            [("pre-commit", "", "npm run tidy")],
        ),
    ],
)
def test_hooks(path, text, wanted):
    assert [(h["event"], h["only"], h["runs"]) for h in tools.hooks(path, text)] == wanted


def test_no_value_of_a_settings_file_is_kept(repo):
    key = "sk" + "9f8e7d6c5b4a" * 3
    repo.write(
        {
            ".claude/settings.json": json.dumps(
                {
                    "env": {"KEY": "hidden-word"},
                    "permissions": {"allow": ["other-word"]},
                    "hooks": {
                        "Stop": [{"hooks": [{"type": "command", "command": f"TOKEN=short-word curl -H {key} x"}]}]
                    },
                }
            )
        }
    )
    look(repo)
    kept = json.dumps(work.load("tools"))
    assert "curl" in kept and not any(x in kept for x in ("hidden-word", "other-word", "short-word", key))


MADE_UP = "Zq7" + "x8K2m9P4w1" * 3


@pytest.mark.parametrize(
    "line, kept, gone",
    [
        (f"curl -H 'Authorization: Bearer {MADE_UP}' garden.example", "garden.example", MADE_UP),
        ("curl -u gardener:rake99 garden.example", "garden.example", "rake99"),
        ("push https://gardener:rake99@garden.example/x", "garden.example/x", "rake99"),
        ("API_KEY=rake99 npm run x", "npm run x", "rake99"),
        ("send --token rake99 now", "now", "rake99"),
        ("login --password=rake-rake", "login", "rake-rake"),
        (f"send {MADE_UP} now", "now", MADE_UP),
        (f"the api key is rake, not {MADE_UP}", "is rake", MADE_UP),
    ],
)
def test_a_key_in_a_command_is_not_kept(repo, line, kept, gone):
    assert kept in tools.hush(line) and gone not in tools.hush(line)
    repo.write(
        {
            "package.json": json.dumps({"scripts": {"one": line}}),
            "Makefile": f"# {line}\ntwo:\n\techo x\n",
            "scripts/a.py": f'"""Water the beds: {line}"""\nprint("Water them all: {line}")\n',
        }
    )
    look(repo)
    assert gone not in json.dumps(work.load("tools"))


@pytest.mark.parametrize(
    "line",
    [
        "node scripts/admin/greenhouse/water-the-seedlings-2026-11.mjs --dry-run",
        "NODE_ENV=production vite build",
        "tsc -p tsconfig.json",
        "checks the key of every shed and the token count",
        "TOKEN=$TOKEN sh a.sh",
        "open http://localhost:3000/a and http://localhost:$PORT",
        "the password: kept in the vault",
        '["http://localhost:3000","@garden/rake"]',
        "remove_old_seedlings_from_the_greenhouse_table",
    ],
)
def test_what_is_not_a_key_stays(line):
    assert tools.hush(line) == line


@pytest.mark.parametrize(
    "piece",
    [
        "\n",
        " \n",
        "# \n",
        "a",
        "a/",
        "a.py",
        "a:\n",
        "  a:\n",
        "- id: a\n",
        "'",
        "[",
        "[](",
        "<a ",
        "<!--",
        "description='",
        "ArgumentParser(",
        "/*",
        "tasks:\n  a:\n",
        "pre-commit:\n  run: \n",
        "://a:",
        "key ",
        "const a = (\n",
        "Future<\n",
        "test\n",
        "      - run: |\n",
        "a-",
        "@",
    ],
)
@pytest.mark.parametrize("before", ["", "echo", "test"])
def test_no_file_can_hold_it_up(piece, before):
    text, began = before + piece * (150_000 // len(piece)), time.perf_counter()
    for name in ("package.json", "Makefile", "justfile", "Taskfile.yml", "pyproject.toml"):
        tools.commands(name, text)
    for name in ("settings.json", ".pre-commit-config.yaml", "lefthook.yml", ".husky/pre-commit"):
        tools.hooks(name, text)
    for ext in (".py", ".ts", ".sh", ".ps1"):
        tools.says("a" + ext, text, ext)
    for r in (tools._PRINTS, tools._DEF, tools._FLAG, tools._GENERATED, work._TITLES, work._PY_TITLES, work._PIECES):
        r.findall(text)
    tools._runs(text, {}, "a")
    tools._missing(text, set(), set(), "a")
    tools._steps(text)
    tools._line_about("a/b-c.py", text)
    tools.hush(text[:3000])
    assert time.perf_counter() - began < 5  # it took hours


@pytest.mark.parametrize(
    "line, gone",
    [
        ("send --token $rake99word", "rake99word"),
        ("PASSWORD=rake@99@x sh a.sh", "99"),
        ("login --password 'rake 99 and more'", "more"),
        ("send 3f2b8c1e-9d4a-4b7c-8e21-5a6f7b8c9d0e now", "5a6f7b8c9d0e"),
        ("send aB3/dEfG+hIj4KlMn/oPqR5sTu= now", "KlMn"),
        ("push https://rake:pot/99@hoe@garden.example/x", "hoe"),
        ("push https://rake:potandhoe", "potandhoe"),
        ('push https://rake:pot"hoe99@garden.example/x', "hoe99"),
        ("push https://rake:9'hoe@garden.example/x", "hoe"),
        ('push https://rake:pot"x@hoe99@garden.example/x', "hoe99"),
        ("push https://rake:pot@hoe99@garden.example/x", "hoe99"),
        ("push https://rake:99/hoe@garden.example/x", "hoe"),
        ("login --password 'rake and", "rake"),
        ('login --password "rake\\" and hoe" now', "hoe"),
        ("the password: potato for all", "potato"),
    ],
)
def test_odd_keys_are_not_kept_either(line, gone):
    if "$" not in line:
        assert gone not in tools.hush(line)
    else:
        assert tools.hush(line) == line  # this is the name of a value, and not the value


def test_no_key_of_a_commit_or_a_test_title_is_kept(repo):
    repo.write(
        {
            "scripts/old.sh": "#!/bin/sh\nls everything here\n",
            "tests/a.test.js": "it('signs in with password=hunter22 as gardener', () => {})\n",
        },
        "Rotate the shop key, was password=rake9999 before today",
    )
    e = look(repo)
    assert (
        e["scripts/old.sh"]["by"] == "made"
        and "hunter22" not in json.dumps(work.load("tools"))
        and "rake9999" not in json.dumps(work.load("tools"))
    )


def test_two_hooks_for_the_same_thing_that_say_the_same(repo):
    other = GUARD.replace("Stop an edit", "Refuse any edit").replace("write a new page", "write a new page please")
    hook = lambda f, m: {"matcher": m, "hooks": [{"type": "command", "command": f"python .claude/hooks/{f}"}]}  # noqa: E731
    repo.write(
        {
            ".claude/hooks/guard_books.py": GUARD,
            ".claude/hooks/books_guard.py": other,
            ".claude/settings.json": json.dumps(
                {
                    "hooks": {
                        "PreToolUse": [
                            hook("guard_books.py", "Edit|Write"),
                            hook("books_guard.py", "Edit"),
                            hook("guard_books.py", "Read"),
                        ]
                    }
                }
            ),
            **{
                f"scripts/other_{w}.py": f'"""Count the {w} in the shed and print them."""\nprint("{w} counted in the shed")\n'
                for w in ("rakes", "spades", "pots", "gloves", "hoses", "boots")
            },
        }
    )
    look(repo)
    [g] = tools.page()["hooks"]
    assert [(x["name"], x["only"], x.get("like")) for x in g["hooks"]] == [
        ("guard_books.py", "Edit|Write", None),
        ("books_guard.py", "Edit", "guard_books.py"),
        ("guard_books.py", "Read", None),
    ]


@pytest.mark.parametrize(
    "a, b, same",
    [
        ("", "Edit", True),
        ("*", "Edit", True),
        ("Edit|Write", "Write", True),
        ("Edit", "Read", False),
        ("mcp__*", "mcp__x", True),
    ],
)
def test_overlap(a, b, same):
    assert tools.overlap(a, b) is same


# ---- who starts it ----


def test_what_starts_a_tool(repo, tmp_path):
    other = Repo(tmp_path / "shop")
    repo.write(
        {
            "scripts/sweep.py": SWEEP,
            "scripts/publish.sh": DEPLOY,
            "scripts/prices.py": PRICE,
            "package.json": '{"scripts": {"sweep": "python scripts/sweep.py"}}',
            ".github/workflows/night.yml": "name: Night\njobs:\n  a:\n    steps:\n      - run: sh scripts/publish.sh\n",
        }
    )
    other.write(
        {
            "deploy.md": "Then run `prices.py` of the garden.\n",
            "nightly.sh": "#!/bin/sh\n# Compare prices at night\npython ../garden/scripts/prices.py\n",
        }
    )
    e = look(repo, other)
    assert e["scripts/sweep.py"]["calls"] == ["npm run sweep"] and not e["scripts/sweep.py"].get("alone")
    assert e["scripts/publish.sh"]["used"]["ci"] == 1
    assert e["scripts/prices.py"]["used"] == {"away": 1, "told": 1} and not e["scripts/prices.py"].get("alone")


SAY = "#!/bin/sh\n# {}\nls everything here\n"


def test_what_others_start_is_not_called_alone(repo):
    """Each of these was once said to be started by nothing."""
    s = {
        f"scripts/{n}": SAY.format(f"Do the {n} work of the garden")
        for n in (
            "entry.sh",
            "post_create.sh",
            "tidy.sh",
            "serve.sh",
            "checks/a_one.sh",
            "checks/b_two.sh",
            "nobody.sh",
        )
    }
    repo.write(
        s
        | {
            ".husky/pre-commit": "#!/bin/sh\nnpx lint-staged\n",
            ".githooks/pre-push": "#!/bin/sh\npython -m scripts.sweep\n",
            "scripts/sweep.py": SWEEP,
            "scripts/water.py": PRICE,
            "Makefile": "water:\n\tpython -m scripts.water\n",
            "all.sh": "for f in scripts/checks/*.sh; do sh $f; done\n",
            "Dockerfile.dev": "COPY scripts/entry.sh /e\n",
            ".devcontainer/devcontainer.json": '{"postCreateCommand": "bash scripts/post_create.sh"}',
            "tools.mk": "tidy:\n\tsh scripts/tidy.sh\n",
            "deploy.service": "ExecStart=/srv/scripts/serve.sh\n",
        }
    )
    e = look(repo)
    assert {p for p, x in e.items() if x.get("alone")} == {"all.sh", "scripts/nobody.sh"}
    assert (
        e["scripts/sweep.py"]["hooks"] == ["pre-push"]
        and e["scripts/water.py"]["calls"] == ["make water"]
        and e["scripts/tidy.sh"]["calls"] == ["make -f tools.mk tidy"]
    )


def test_how_to_start_it(repo):
    named = lambda n: f'"""Do the {n} work of the garden."""\nprint("the {n} work")\n'  # noqa: E731
    repo.write(
        {
            "packages/web/package.json": '{"scripts": {"build": "node scripts/build.js", "dev": "vite --open"}}',
            "packages/web/scripts/build.js": "// Build the page of the shop\nconsole.log('building the page')\n",
            "package.json": json.dumps(
                {
                    "scripts": {
                        "lint": "shellcheck scripts/deploy.sh",
                        "prune": "node node_modules/pkg/install.js",
                        "both": "NODE_ENV=x node -r dotenv/config ./scripts/first.js --out=scripts/deploy.sh",
                    }
                }
            ),
            "pnpm-lock.yaml": "a: 1\n",
            "scripts/deploy.sh": DEPLOY,
            "scripts/install.js": "// Put the tool on this computer\nconsole.log('hello to you')\n",
            "scripts/first.js": "// Say what comes first of all\nconsole.log('hello to you')\n",
            "pyproject.toml": '[tool.poe.tasks]\nfmt = "python scripts/fmt.py"\n[tool.taskipy.tasks]\nzed = "python scripts/zed.py"\n',
            "scripts/fmt.py": named("fmt"),
            "scripts/zed.py": named("zed"),
            ".github/workflows/night.yml": "jobs:\n  a:\n    steps:\n      - run: |\n          sh scripts/nightly.sh\n",
            "scripts/nightly.sh": SAY.format("Copy the table every night"),
        }
    )
    assert {p: x["calls"] for p, x in look(repo).items() if x["kind"] == "tool"} == {
        "packages/web/scripts/build.js": ["cd packages/web && pnpm run build"],
        "scripts/deploy.sh": [],
        "scripts/install.js": [],
        "scripts/first.js": ["pnpm run both"],
        "scripts/fmt.py": ["poe fmt"],
        "scripts/zed.py": ["task zed"],
        "scripts/nightly.sh": [],
    }


def test_what_is_there_after_all(repo):
    """Each of these was once said to start something that is not in the repository."""
    repo.write(
        {
            "src/a.ts": "let x = 1\n",
            ".gitignore": "/made/\n",
            "real.sh": DEPLOY,
            "package.json": json.dumps(
                {
                    "scripts": {
                        "a": "esbuild src/a.ts --outfile=public/app.js",
                        "b": "node .output/server/index.mjs",
                        "c": "rm -f public/old.js",
                        "d": "node -r dotenv/config.js src/a.ts",
                        "e": "curl -fsSL get.example.com/install.sh | sh",
                        "f": "bash shared/setup.sh",
                        "g": "bash bin/run.sh",
                        "h": "tsc && node compiled/server.js",
                        "i": "node made/server.js",
                        "j": "tsc && node later/server.js",
                    }
                }
            ),
            ".github/workflows/a.yml": "# see tools/history.py\non:\n  push:\n    paths: ['old/gone.py']\njobs:\n  a:\n    steps:\n      - uses: actions/checkout@v4\n        with:\n          repository: rake/three.js\n      - run: sh other/ci/go.sh\n",
            ".github/workflows/b.yml": "jobs:\n  a:\n    steps:\n      - run: |\n          # sh old/one.sh\n          sh old/two.sh\n",
        }
    )
    blob = (
        subprocess.run(
            ["git", "hash-object", "-w", "--stdin"], input=b"../real.sh", cwd=repo.root, capture_output=True, check=True
        )
        .stdout.decode()
        .strip()
    )
    repo.git("update-index", "--add", "--cacheinfo", f"120000,{blob},bin/run.sh")
    repo.git("update-index", "--add", "--cacheinfo", f"160000,{'1' * 40},shared")
    repo.git("commit", "-q", "-m", "x")
    look(repo)
    assert [(g["name"], g["text"].split()[1]) for g in tools.page()["worth"]["gone"]] == [("b.yml", "old/two.sh,")]


@pytest.mark.parametrize(
    "files",
    [
        {},
        {"package.json": '{"husky": {"hooks": []}}'},
        {"package.json": '{"husky": {"hooks": null}, "scripts": ["a"]}'},
        {"package.json": '{"scripts": {"a": "echo \\ud800 x"}}'},
        {".claude/settings.json": '{"hooks": {"Stop": [{"matcher": "\\ud800", "hooks": [{"command": "x"}]}]}}'},
        {"package.json": "[" * 100_000},
    ],
)
def test_an_odd_repository_does_not_stop_the_others(repo, tmp_path, files):
    repo.write({"scripts/sweep.py": SWEEP})
    other = Repo(tmp_path / "odd")
    if files:
        other.write(files)
    assert "scripts/sweep.py" in look(repo, other)
    assert [r["name"] for r in tools.page()["skipped"]] == ([] if files else ["odd"])


def test_odd_commits(repo):
    repo.write({"scripts/sweep.py": SWEEP})
    git = lambda *a, data: (  # noqa: E731
        subprocess.run(["git", *a], input=data, cwd=repo.root, capture_output=True, check=True).stdout.decode().strip()
    )
    tree = git(
        "mktree",
        "-z",
        data=f"100644 blob {git('hash-object', '-w', '--stdin', data=DEPLOY.encode())}\t\x01evil.sh\0".encode(),
    )
    commit = git(
        "hash-object",
        "-t",
        "commit",
        "-w",
        "--stdin",
        "--literally",
        data=f"tree {tree}\nauthor A <a@example.com> \ncommitter A <a@example.com> \n\nhello\n".encode(),
    )
    repo.git("update-ref", "refs/heads/main", commit)
    assert len(look(repo)) == 1  # no date, and a file name that looks like the start of a commit


def test_a_tool_about_generated_files_is_not_one(repo):
    repo.write(
        {
            "scripts/check_generated.py": '"""Check that generated files are up to date."""\nprint("all of them are")\n',
            "scripts/build/release.sh": SAY.format("Release the app to the store"),
            "scripts/lock.sh": SAY.format("Do not edit the lock by hand, this does it"),
            "scripts/made.py": "# This file was generated by rake. Do not edit.\nprint('made by a program')\n",
            "scripts/made.sh": "#!/bin/sh\n# Code generated by rake. DO NOT EDIT.\nls everything\n",
            "build/scripts/copy.sh": SAY.format("Copy that a build made"),
        }
    )
    assert set(look(repo)) == {"scripts/check_generated.py", "scripts/build/release.sh", "scripts/lock.sh"}
    assert tools.page()["left"] == 2 and asked("release the app")[0] == "release.sh"


@pytest.mark.parametrize(
    "name, title",
    [
        ("backup.sh", "Copy, back up and restore"),
        ("restore_db.py", "Copy, back up and restore"),
        ("bundle-size.js", "Other"),
        ("commit_all.sh", "Other"),
        ("remove_unused.py", "Clean up"),
        ("check_links.py", "Check"),
        ("seed.ts", "Fill and repair data"),
    ],
)
def test_groups_by_the_work_they_do(name, title):
    assert tools.job({"kind": "tool", "name": name, "does": ""}) == title


# ---- worth a look ----


def test_a_command_that_starts_what_is_not_there(repo):
    repo.write(
        {
            "scripts/sweep.py": SWEEP,
            "package.json": json.dumps(
                {
                    "scripts": {
                        "sweep": "python scripts/sweep.py",
                        "old": "python scripts/gone.py",
                        "made": "node dist/x/a.js",
                        "away": "cd ../b && python x/y.py",
                        "put": "python scripts/$NAME.py",
                    }
                }
            ),
        }
    )
    look(repo)
    assert [(g["name"], g["text"]) for g in tools.page()["worth"]["gone"]] == [
        ("old", "Starts scripts/gone.py, and that is not in the repository.")
    ]


def test_two_commands_with_one_name(repo):
    repo.write({"package.json": '{"scripts": {"water": "vite water"}}', "Makefile": "water:\n\techo water\n"})
    look(repo)
    assert [x["name"] for x in tools.page()["worth"]["two"]] == ["water"]


def test_same_name_other_content_and_the_same_job(repo, tmp_path):
    other = Repo(tmp_path / "shop")
    again = '''"""Compare the price list with what the shop shows, line by line."""
import json


def unequal(ours, shown):
    out = []
    for name, price in ours.items():
        if shown.get(name) != price:
            out.append(name)
    return out
'''
    more = {
        f"scripts/{w}_count.py": f'"""Count the {w} in the shed and write them down."""\nprint("{w}: the number of them")\nx = 1\n'
        for w in ("rake", "spade", "pot", "glove")
    }
    repo.write({"scripts/sweep.py": SWEEP, "scripts/prices.py": PRICE, "scripts/check_price_list.py": again, **more})
    other.write({"scripts/sweep.py": SWEEP + 'print("and the shop has a line more")\n', "scripts/publish.sh": DEPLOY})
    look(repo, other)
    w = tools.page()["worth"]
    assert [(d["name"], len(d["items"])) for d in w["drift"]] == [("sweep.py", 2)]
    assert {"prices.py", "check_price_list.py"} in [{e["name"] for e in t["items"]} for t in w["twins"]]
    assert not any("sweep.py" in {e["name"] for e in t["items"]} for t in w["twins"])  # said once is enough
    assert {e["name"] for e in w["alone"]} >= {"publish.sh"}


# ---- asking ----


@pytest.fixture
def garden(repo):
    repo.write(
        {
            "scripts/sweep.py": SWEEP,
            "scripts/publish.sh": DEPLOY,
            "scripts/prices.py": PRICE,
            "hooks/frozen.py": GUARD,
            **{
                f"tests/test_seedlings_{i}.py": f"def test_remove_old_seedlings_{i}():\n    assert {i} + 1\n"
                for i in range(30)
            },
        }
    )
    look(repo)


@pytest.mark.parametrize(
    "question, first",
    [
        ("delete old seedlings", "sweep.py"),
        ("clean up plants nobody watered", "sweep.py"),
        ("deploy the catalogue", "publish.sh"),
        ("do we have something that uploads the catalog?", "publish.sh"),
        ("check price differences", "prices.py"),
        ("catalouge", "publish.sh"),
        ("block edits of the books", "frozen.py"),
    ],
)
def test_plain_questions(garden, question, first):
    assert asked(question)[0] == first


def test_tests_do_not_hide_the_tools(garden):
    assert not any(n.startswith("test_") for n in asked("remove old seedlings"))
    assert len(asked("remove old seedlings", kind="test", most=25)) == 25  # chosen first, then cut
    assert asked("remove old seedlings", kind="tool") == ["sweep.py"]
    assert "words" not in tools.ask("seedlings")["items"][0]


@pytest.mark.parametrize("question", ["", "   ", "the of and", "???", "zzzqqq", "𝕏" * 400, "(((["])
def test_a_question_without_an_answer(garden, question):
    assert asked(question) == []


KITCHEN = {
    "money": 0,
    "price": 0,
    "cost": 0,
    "invoice": 0,
    "plant": 1,
    "seedling": 1,
    "greenery": 1,
    "remove": 2,
    "sweep": 2,
    "discard": 2,
    "publish": 3,
    "deploy": 3,
    "ship": 3,
}


@pytest.fixture
def meant(monkeypatch):
    """A tiny stand-in for the language model: it knows which of a few words mean the same. It writes down what it had to read."""
    import numpy as np

    asked_for = []

    def read(texts, progress=lambda *_: None, cancelled=lambda: False):
        asked_for.append(texts)
        progress(0, len(texts))
        if cancelled():
            return None
        out = np.full((len(texts), meaning.SIZE), 0.01, "f4")
        for row, text in zip(out, texts):
            for w, n in KITCHEN.items():
                row[n] += w in text.lower()
            row[9] += 0.4
        return out / np.linalg.norm(out, axis=1, keepdims=True)

    meaning.question.cache_clear()
    monkeypatch.setattr(meaning, "ready", lambda: True)
    monkeypatch.setattr(meaning, "read", read)
    yield asked_for
    meaning.question.cache_clear()


def test_it_is_found_in_words_that_are_nowhere_in_it(repo, meant, garden):
    assert asked("discard greenery")[0] == "sweep.py" and asked("ship")[0] == "publish.sh"
    assert not any(n.startswith("test_") for n in asked("discard greenery"))


def test_only_what_is_new_is_read_again(repo, meant, garden):
    before = len(meant[0])
    assert before >= 4
    repo.write({"scripts/rake.py": '"""Sharpen the rake before spring."""\nprint("sharp as it can be")\n'})
    look(repo)
    assert 1 <= len(meant[-1]) < before and any("rake" in t for t in meant[-1])
    assert asked("discard greenery")[0] == "sweep.py"


def test_a_stop_while_it_reads_leaves_the_list_and_the_words(repo, meant):
    repo.write({"scripts/sweep.py": SWEEP, "scripts/publish.sh": DEPLOY})
    stop = []
    tools.look(
        [{"path": str(repo.root), "version": "HEAD"}],
        lambda stage, **_: stop.append(1) if stage.startswith("Reading what they mean") else None,
        lambda: bool(stop),
    )
    assert stop and work.load("tools-meaning") is None and asked("old seedlings") == ["sweep.py"]


def test_numbers_of_an_older_list_are_not_used(repo, meant, garden, monkeypatch):
    monkeypatch.setattr(meaning, "ready", lambda: False)  # as when the next look is made without the model
    repo.write({"a/first.py": '"""Water the roses in the evening."""\nprint("water on the roses")\n'})
    look(repo)
    got = tools.ask("old seedlings")
    assert not got["meant"] and got["items"][0]["name"] == "sweep.py"


def test_what_nobody_wrote_is_said_to_be_missing(repo, meant, garden, capsys, monkeypatch):
    monkeypatch.setattr(tools, "NOTHING", 2)
    got = tools.ask("bake bread from old flour and yeast")
    assert got["far"] and len(got["items"]) <= 3
    assert not tools.ask("remove seedlings")["far"]  # it says so itself
    assert (
        cli.main(["tools", "bake", "bread", "from", "old", "flour"]) == 0 and "Probably not" in capsys.readouterr().out
    )


@pytest.mark.parametrize(
    "question, first",
    [
        ("sweep.py", "sweep.py"),
        ("scripts/sweep.py", "sweep.py"),
        ("where is publish.sh?", "publish.sh"),
        ("scripts\\\\PRICES.py", "prices.py"),
        ("what does `test_seedlings_4.py` do", "test_seedlings_4.py"),
    ],
)
def test_a_tool_asked_for_by_its_name_is_there(meant, garden, monkeypatch, question, first):
    monkeypatch.setattr(tools, "NOTHING", 2)  # though nothing is near it in meaning
    got = tools.ask(question, most=1)
    assert [e["name"] for e in got["items"]] == [first] and not got["far"]


def test_a_question_during_a_look_does_not_turn_it_off(repo, meant):
    repo.write({"scripts/sweep.py": SWEEP, "scripts/publish.sh": DEPLOY})
    during = []
    tools.look(
        [{"path": str(repo.root), "version": "HEAD"}],
        lambda stage, **_: (
            during.append(tools.ask("discard greenery")["meant"])
            if stage.startswith("Reading what they mean")
            else None
        ),
    )
    assert during and not any(during) and tools.ask("discard greenery")["meant"]


def test_numbers_without_what_reads_them(meant, garden, monkeypatch):
    """The download made the list, and now one asks that was installed without the reader."""
    monkeypatch.setattr(meaning, "ready", lambda: False)
    monkeypatch.setattr(meaning, "unpack", lambda _: pytest.fail("needs numpy"))
    got = tools.ask("remove seedlings")
    assert not got["meant"] and got["items"][0]["name"] == "sweep.py"


def test_the_words_of_the_model():
    known = {
        w: i for i, w in enumerate(["[PAD]", "[UNK]", "[CLS]", "[SEP]", "cafe", "un", "##watered", "plants", "!", "-"])
    }
    assert meaning.tokens("Café-plants unwatered!", known) == [2, 4, 9, 7, 5, 6, 8, 3]
    assert meaning.tokens("zebra " * 500, known) == [2, *[1] * (meaning.LONG - 2), 3] and meaning.tokens("", known) == [
        2,
        3,
    ]


def test_no_key_gets_into_what_the_model_reads(repo, meant):
    repo.write(
        {
            "package.json": json.dumps({"scripts": {"ship": "deploy --token abcd1234efgh5678ijkl"}}),
            "scripts/publish.sh": DEPLOY,
        }
    )
    look(repo)
    assert meant and not any("abcd1234" in t for some in meant for t in some)


@pytest.mark.skipif(
    not meaning.folder() or not importlib.util.find_spec("onnxruntime"),
    reason="needs the model: python packaging/model.py",
)
def test_the_real_model(repo, garden):
    assert meaning.ready()
    assert asked("throw away greenery that dried out")[0] == "sweep.py"
    near = meaning.read(["free disk space", "is my drive nearly full", "bake a loaf of bread"])
    assert near[0] @ near[1] > near[0] @ near[2] + 0.1


def test_there_is_no_list_yet(drive):
    assert tools.page() is None
    with pytest.raises(ValueError, match="no list yet"):
        tools.ask("anything")


def test_a_look_by_another_program_is_used(garden):
    asked("seedlings")
    found = work.load("tools")
    found["items"], found["at"] = [], found["at"] + 1
    work.save("tools", found)
    work.save("tools-at", found["at"])
    assert asked("seedlings") == []


def test_a_new_look_is_used_at_once(repo, garden):
    assert "rake.py" not in asked("sharpen the rake")
    repo.write({"scripts/rake.py": '"""Sharpen the rake before spring."""\nprint("sharp as it can be")\n'})
    look(repo)
    assert asked("sharpen the rake")[0] == "rake.py"


# ---- the command and the page ----


def test_the_command(repo, garden, capsys):
    assert cli.main(["tools", "delete old seedlings", "--most", "1"]) == 0
    out = capsys.readouterr().out
    assert "garden: scripts/sweep.py" in out and "Remove seedlings that nobody watered" in out and "publish" not in out
    assert cli.main(["tools", "zzzqqq"]) == 0 and "Nothing here says it does that" in capsys.readouterr().out
    assert cli.main(["tools", "deploy", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["items"][0]["name"] == "publish.sh"
    assert cli.main(["tools", "--json", "--most", "2", "--kind", "test"]) == 0
    got = json.loads(capsys.readouterr().out)
    assert [e["kind"] for e in got["items"]] == ["test", "test"] and "words" not in got["items"][0]
    assert cli.main(["tools"]) == 0 and "NOTHING STARTS THESE" in capsys.readouterr().out


def test_the_command_makes_the_list(repo, capsys):
    repo.write({"scripts/sweep.py": SWEEP})
    (repo.root.parent / "nothing").mkdir()
    assert (
        cli.main(["tools", "--look", str(repo.root.parent / "nothing")]) == 2
        and "no git repository" in capsys.readouterr().err
    )
    assert cli.main(["tools"]) == 2 and "no list yet" in capsys.readouterr().err
    assert cli.main(["tools", "--look", str(repo.root), "old seedlings"]) == 0  # the question is not taken for a folder
    assert "sweep.py" in capsys.readouterr().out
    assert cli.main(["tools", "--shared", "--look", str(repo.root)]) == 0


def test_the_page(repo, page):
    repo.write({"scripts/sweep.py": SWEEP, "scripts/publish.sh": DEPLOY})
    assert page("/api/devtools")[1]["repos"] == []
    assert page("/api/ask?q=x")[0] == 400
    work.save("repos", [{"path": str(repo.root), "version": "HEAD", "on": True}])
    assert page.job("devtools")["state"] == "done"
    d = page("/api/devtools")[1]
    assert d["total"] == 2 and d["counts"] == {"tool": 2}
    assert page("/api/ask?q=delete%20seedlings")[1]["items"][0]["name"] == "sweep.py"
    got = page("/api/toollist?kind=tool")[1]
    assert {g["title"]: g["n"] for g in got["groups"]} == {"Clean up": 1, "Release": 1}
