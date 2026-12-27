"""Your tools: the list, the search, and what is worth a look. All repositories here are made up."""

import json
import time

import pytest
from test_server import page  # noqa: F401
from test_work import Repo

from gmst import cli, tools, work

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

@pytest.mark.parametrize("name, text, says", [
    ("a.py", '#!/usr/bin/env python\n"""Water the beds.\n\nMore of it."""\n', "Water the beds."),
    ("a.py", '# coding: utf-8\n# Copyright 2020 Somebody\n"""Water the beds twice daily."""\n', "Water the beds twice daily."),
    ("a.sh", "#!/bin/bash\n# a.sh - water all the beds\nset -e\n", "water all the beds"),
    ("a.ps1", "<#\n.SYNOPSIS\nWater the beds by hand.\n.PARAMETER Bed\nWhich one\n#>\nparam($Bed)\n", "Water the beds by hand."),
    ("a.ts", "import x from 'x';\nimport {\n  a,\n  b,\n} from 'y';\n\n/**\n * Water the beds each morning.\n * @author me\n */\n\nrun();\n", "Water the beds each morning."),
    ("a.bat", "@echo off\nrem Water the beds on Windows\nstart x\n", "Water the beds on Windows"),
    ("a.py", 'import argparse\np = argparse.ArgumentParser(description="Water the beds from the tank")\n', "Water the beds from the tank"),
])
def test_it_reads_what_a_tool_says(name, text, says):
    assert tools.says(name, text, "." + name.split(".")[1])[0] == says


def test_a_comment_about_one_function_is_not_about_the_whole_file():
    one, whole = tools.says("a.ts", "import x from 'x';\n\n/** Adds two numbers and rounds them. */\nexport function add(a, b) { return a + b }\n", ".ts")
    assert one == "" and "rounds" in whole  # still of use for a search


def test_what_says_nothing_is_described_by_the_documents_or_its_first_commit(repo):
    code = "import os\nprint(os.getcwd())\nx = 1\ny = 2\n"
    repo.write({"tools/turn_compost.py": code, "tools/dig.py": code + "z = 3\n", "README.md": "# Garden\n\n| Tool | What |\n|---|---|\n| <b>`turn_compost.py`</b> | <td class=\"r\">turns the compost heap every week</td> |\n"})
    e = look(repo)
    assert e["tools/turn_compost.py"]["by"] == "told"
    assert e["tools/turn_compost.py"]["does"] == "turn_compost.py turns the compost heap every week"  # no marks of a page or a table
    assert e["tools/dig.py"]["does"] == ""  # its commit is called x, which says nothing
    assert asked("turn the compost") == ["turn_compost.py"]


# ---- what is a tool ----

def test_kinds(repo):
    repo.write({"scripts/sweep.py": SWEEP, "tests/test_sweep.py": "def test_removes_only_the_dry_ones():\n    assert True\n", ".githooks/pre-commit": "#!/bin/sh\n# Look at the beds first.\npython scripts/sweep.py\n",
                "src/shop/cart.py": "def total(rows):\n    return sum(rows)\n", "vendor/scripts/theirs.py": SWEEP + "#\n", "package.json": json.dumps({"scripts": {"dev": "vite --open"}})})
    e = look(repo)
    assert {k: v["kind"] for k, v in e.items()} == {"scripts/sweep.py": "tool", "tests/test_sweep.py": "test", ".githooks/pre-commit": "hook", "dev": "command"}
    assert e["tests/test_sweep.py"]["does"] == "removes_only_the_dry_ones"


@pytest.mark.parametrize("path, text, kind", [
    ("src/hooks/useBasket.ts", "export const useBasket = () => 1;\n// keeps the basket\n", ""),
    ("src/hooks/use-basket.js", "export const useBasket = () => 1;\n// keeps the basket\n", ""),
    ("src/hooks/basket.ts", "import { useState } from 'react';\nexport const basket = () => useState(1);\n", ""),
    ("src/hooks/Basket.tsx", "export const Basket = () => <b>basket</b>;\n", ""),
    ("agent/hooks/user-prompt.ts", "// Remind the helper of the rules.\nconsole.log('Remember the rules of the garden')\n", "hook"),
    ("agent/hooks/remind.py", GUARD, "hook"),
])
def test_a_react_hook_is_a_part_of_a_page(path, text, kind):
    assert tools._kind(path, "." + path.rsplit(".", 1)[1], text) == kind


def test_one_file_in_two_places_of_a_repository_is_one_tool(repo):
    repo.write({"a/scripts/sweep.py": SWEEP, "b/scripts/sweep.py": SWEEP})
    e = look(repo)
    assert len(e) == 1 and e["a/scripts/sweep.py"]["also"] == ["b/scripts/sweep.py"]


# ---- commands and hooks ----

@pytest.mark.parametrize("path, text, wanted", [
    ("package.json", '{"scripts": {"tidy": "node tools/tidy.mjs", "//note": "x"}}', [("tidy", "node tools/tidy.mjs", "")]),
    ("package.json", "{not json", []),
    ("package.json", "[1]", []),
    ("Makefile", "A := 1\n# Water the beds\nwater: beds\n\tsh water.sh\n\nplant: ## Plant it all\n\tsh plant.sh\n", [("water", "sh water.sh", "Water the beds"), ("plant", "sh plant.sh", "Plant it all")]),
    ("justfile", "# Water the beds\nwater bed='1':\n    sh water.sh\n", [("water", "sh water.sh", "Water the beds")]),
    ("pyproject.toml", '[project.scripts]\nbed = "garden.bed:main"\n\n[tool.x]\na = "b"\n', [("bed", "garden.bed:main", "")]),
])
def test_commands(path, text, wanted):
    assert tools.commands(path, text) == wanted


def test_task_files():
    got = tools.commands("Taskfile.yml", "version: '3'\ntasks:\n  water:\n    desc: Water the beds\n    cmds:\n      - sh water.sh\n  plant: sh plant.sh\n")
    assert [(n, d) for n, _, d in got] == [("water", "Water the beds"), ("plant", "")] and "water.sh" in got[0][1] and "plant.sh" in got[1][1]


@pytest.mark.parametrize("path, text, wanted", [
    (".claude/settings.json", json.dumps({"env": {"KEY": "very-secret"}, "hooks": {"PreToolUse": [{"matcher": "Edit|Write", "hooks": [{"type": "command", "command": "python h/guard.py"}]}]}}), [("PreToolUse", "Edit|Write", "python h/guard.py")]),
    (".claude/settings.json", '{"hooks": [1, 2]}', []),
    (".claude/settings.json", '{"hooks": {"Stop": [7, {"hooks": "x"}, {"hooks": [3]}]}}', []),
    (".cursor/hooks.json", '{"hooks": {"stop": [{"command": "sh bye.sh"}]}}', [("stop", "", "sh bye.sh")]),
    ("package.json", '{"husky": {"hooks": {"pre-push": "npm test"}}}', [("pre-push", "", "npm test")]),
    (".pre-commit-config.yaml", "repos:\n- repo: local\n  hooks:\n  - id: tidy\n    entry: python tidy.py\n    files: \\.py$\n  - id: slow\n    stages: [push]\n", [("pre-commit", r"\.py$", "python tidy.py"), ("pre-push", "", "slow")]),
    ("lefthook.yml", "pre-commit:\n  commands:\n    tidy:\n      run: python tidy.py\n", [("pre-commit", "", "python tidy.py")]),
    (".husky/pre-commit", "#!/bin/sh\nset -e\nA=1\nif true; then\nnpm run tidy\nfi\n", [("pre-commit", "", "npm run tidy")]),
])
def test_hooks(path, text, wanted):
    assert [(h["event"], h["only"], h["runs"]) for h in tools.hooks(path, text)] == wanted


def test_no_value_of_a_settings_file_is_kept(repo):
    key = "sk" + "9f8e7d6c5b4a" * 3
    repo.write({".claude/settings.json": json.dumps({"env": {"KEY": "hidden-word"}, "permissions": {"allow": ["other-word"]}, "hooks": {"Stop": [{"hooks": [{"type": "command", "command": f"TOKEN=short-word curl -H {key} x"}]}]}})})
    look(repo)
    kept = json.dumps(work.load("tools"))
    assert "curl" in kept and not any(x in kept for x in ("hidden-word", "other-word", "short-word", key))


MADE_UP = "Zq7" + "x8K2m9P4w1" * 3


@pytest.mark.parametrize("line, kept, gone", [
    (f"curl -H 'Authorization: Bearer {MADE_UP}' garden.example", "garden.example", MADE_UP), ("curl -u gardener:rake99 garden.example", "garden.example", "rake99"), ("push https://gardener:rake99@garden.example/x", "garden.example/x", "rake99"),
    ("API_KEY=rake99 npm run x", "npm run x", "rake99"), ("send --token rake99 now", "now", "rake99"), ("login --password=rake-rake", "login", "rake-rake"), (f"send {MADE_UP} now", "now", MADE_UP), (f"the api key is rake, not {MADE_UP}", "is rake", MADE_UP)])
def test_a_key_in_a_command_is_not_kept(repo, line, kept, gone):
    assert kept in tools.hush(line) and gone not in tools.hush(line)
    repo.write({"package.json": json.dumps({"scripts": {"one": line}}), "Makefile": f"# {line}\ntwo:\n\techo x\n", "scripts/a.py": f'"""Water the beds: {line}"""\nprint("Water them all: {line}")\n'})
    look(repo)
    assert gone not in json.dumps(work.load("tools"))


@pytest.mark.parametrize("line", ["node scripts/admin/greenhouse/water-the-seedlings-2026-11.mjs --dry-run", "NODE_ENV=production vite build", "tsc -p tsconfig.json", "checks the key of every shed and the token count", "TOKEN=$TOKEN sh a.sh", "remove_old_seedlings_from_the_greenhouse_table"])
def test_what_is_not_a_key_stays(line):
    assert tools.hush(line) == line


@pytest.mark.parametrize("piece", ["\n", " \n", "# \n", "a", "a/", "a.py", "a:\n", "  a:\n", "- id: a\n", "'", "[", "[](", "<a ", "<!--", "description='", "ArgumentParser(", "/*", "tasks:\n  a:\n", "pre-commit:\n  run: \n", "://a:", "key "])
def test_no_file_can_hold_it_up(piece):
    text, began = piece * (150_000 // len(piece)), time.perf_counter()
    for name in ("package.json", "Makefile", "justfile", "Taskfile.yml", "pyproject.toml"):
        tools.commands(name, text)
    for name in ("settings.json", ".pre-commit-config.yaml", "lefthook.yml", ".husky/pre-commit"):
        tools.hooks(name, text)
    for ext in (".py", ".ts", ".sh", ".ps1"):
        tools.says("a" + ext, text, ext)
    tools._runs(text, {}, "a")
    tools._missing(text, set(), set(), "a")
    tools._line_about("a/b-c.py", text)
    tools.hush(text[:3000])
    assert time.perf_counter() - began < 5  # it took hours


def test_two_hooks_for_the_same_thing_that_say_the_same(repo):
    other = GUARD.replace("Stop an edit", "Refuse any edit").replace("write a new page", "write a new page please")
    hook = lambda f, m: {"matcher": m, "hooks": [{"type": "command", "command": f"python .claude/hooks/{f}"}]}  # noqa: E731
    repo.write({".claude/hooks/guard_books.py": GUARD, ".claude/hooks/books_guard.py": other, ".claude/settings.json": json.dumps({"hooks": {"PreToolUse": [hook("guard_books.py", "Edit|Write"), hook("books_guard.py", "Edit"), hook("guard_books.py", "Read")]}}),
                **{f"scripts/other_{w}.py": f'"""Count the {w} in the shed and print them."""\nprint("{w} counted in the shed")\n' for w in ("rakes", "spades", "pots", "gloves", "hoses", "boots")}})
    look(repo)
    [g] = tools.page()["hooks"]
    assert [(x["name"], x["only"], x.get("like")) for x in g["hooks"]] == [("guard_books.py", "Edit|Write", None), ("books_guard.py", "Edit", "guard_books.py"), ("guard_books.py", "Read", None)]


@pytest.mark.parametrize("a, b, same", [("", "Edit", True), ("*", "Edit", True), ("Edit|Write", "Write", True), ("Edit", "Read", False), ("mcp__*", "mcp__x", True)])
def test_overlap(a, b, same):
    assert tools.overlap(a, b) is same


# ---- who starts it ----

def test_what_starts_a_tool(repo, tmp_path):
    other = Repo(tmp_path / "shop")
    repo.write({"scripts/sweep.py": SWEEP, "scripts/publish.sh": DEPLOY, "scripts/prices.py": PRICE, "package.json": '{"scripts": {"sweep": "python scripts/sweep.py"}}', ".github/workflows/night.yml": "name: Night\njobs:\n  a:\n    steps:\n      - run: sh scripts/publish.sh\n"})
    other.write({"deploy.md": "Then run `prices.py` of the garden.\n"})
    e = look(repo, other)
    assert e["scripts/sweep.py"]["calls"] == ["npm run sweep"] and not e["scripts/sweep.py"].get("alone")
    assert e["scripts/publish.sh"]["used"]["ci"] == 1
    assert e["scripts/prices.py"]["used"] == {"away": 1} and not e["scripts/prices.py"].get("alone")


# ---- worth a look ----

def test_a_command_that_starts_what_is_not_there(repo):
    repo.write({"scripts/sweep.py": SWEEP, "package.json": json.dumps({"scripts": {"sweep": "python scripts/sweep.py", "old": "python scripts/gone.py", "made": "node dist/x/a.js", "away": "cd ../b && python x/y.py", "put": "python scripts/$NAME.py"}})})
    look(repo)
    assert [(g["name"], g["text"]) for g in tools.page()["worth"]["gone"]] == [("old", "Starts scripts/gone.py, which is not in the repository.")]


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
    more = {f"scripts/{w}_count.py": f'"""Count the {w} in the shed and write them down."""\nprint("{w}: the number of them")\nx = 1\n' for w in ("rake", "spade", "pot", "glove")}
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
    repo.write({"scripts/sweep.py": SWEEP, "scripts/publish.sh": DEPLOY, "scripts/prices.py": PRICE, "hooks/frozen.py": GUARD, **{f"tests/test_seedlings_{i}.py": f"def test_remove_old_seedlings_{i}():\n    assert {i} + 1\n" for i in range(30)}})
    look(repo)


@pytest.mark.parametrize("question, first", [
    ("delete old seedlings", "sweep.py"), ("clean up plants nobody watered", "sweep.py"), ("deploy the catalogue", "publish.sh"), ("do we have something that uploads the catalog?", "publish.sh"),
    ("check price differences", "prices.py"), ("catalouge", "publish.sh"), ("block edits of the books", "frozen.py")])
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
