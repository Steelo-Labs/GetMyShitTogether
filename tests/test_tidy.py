"""Tidy my code: what moves still works, and what is not understood stays."""

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from gmst import cli, git, mentions, tidy, work

pytestmark = pytest.mark.skipif(not git.there(), reason="git is not here")
NODE = shutil.which("node")
BASH = (
    shutil.which("bash")
    if os.name != "nt"
    else next((str(b) for d in Path(git.program() or "x").parents if (b := d / "bin/bash.exe").is_file()), None)
)  # not the one of WSL


def make(tmp_path, files: dict[str, str | bytes], name="shop") -> str:
    repo = put(tmp_path / name, files)

    def run(*a):
        subprocess.run(
            [
                "git",
                "-C",
                str(repo),
                "-c",
                "core.autocrlf=false",
                "-c",
                "maintenance.auto=false",
                "-c",
                "gc.auto=0",
                "-c",
                "user.name=a",
                "-c",
                "user.email=a@example.org",
                *a,
            ],
            check=True,
            capture_output=True,
        )

    run("init", "-q")
    run("add", "-A")
    run("commit", "-qm", "one")
    return str(repo)


def tidied(tmp_path, files, moves, others=()):
    repo = make(tmp_path, files)
    got = tidy.plan(repo, tidy.commit(repo), moves, others)
    new = {m["from"]: m["to"] for m in got["moves"]}
    return got, {new.get(p, p): got["texts"].get(p, t) for p, t in files.items()}


def put(folder, files):
    for path, text in files.items():
        p = folder / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text if isinstance(text, bytes) else text.encode())
    return folder


def says(folder, *command, cwd="."):
    got = subprocess.run(command, cwd=folder / cwd, capture_output=True, text=True, timeout=60)
    assert got.returncode == 0, got.stderr
    return got.stdout


def why(tmp_path, files, path="scripts/a-check.py", to="scripts/check/a-check.py"):
    got, _ = tidied(tmp_path, files, {path: to})
    assert not got["moves"], got["edits"]
    return got["stays"][0]["why"]


PY = {
    "scripts/__init__.py": "",
    "data/x.txt": "hello",
    "scripts/check_a.py": """import os
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
HERE = os.path.dirname(os.path.abspath(__file__))
TOP = Path(__file__).resolve().parents[1]
def run():
    return (ROOT / 'data/x.txt').read_text() + open(os.path.join(HERE, '..', 'data', 'x.txt')).read() + (TOP / 'data' / 'x.txt').read_text()

if __name__ == '__main__':
    print(run())
""",
    "scripts/check_b.py": """from scripts.check_a import run
from .check_a import run as again
import scripts.check_a
assert scripts.check_a.run() == again()
print('b', run())
""",
    "start.py": """import subprocess, sys, os
ROOT = os.path.dirname(os.path.abspath(__file__))
for a in ([os.path.join(ROOT, 'scripts', 'check_a.py')], ['scripts/check_a.py'], ['-m', 'scripts.check_a'], ['-m', 'scripts.check_b']):
    print(subprocess.run([sys.executable, *a], capture_output=True, text=True, check=True, cwd=ROOT).stdout)
""",
}


@pytest.mark.parametrize("moves", [["check_a"], ["check_b"], ["check_a", "check_b"]])
def test_python_still_runs(tmp_path, moves):
    got, after = tidied(tmp_path, PY, {f"scripts/{n}.py": f"scripts/check/{n}.py" for n in moves})
    assert len(got["moves"]) == len(moves), got["stays"]
    assert says(put(tmp_path / "after", after), sys.executable, "start.py") == says(
        tmp_path / "shop", sys.executable, "start.py"
    )


JS = {
    "package.json": '{"type": "module", "scripts": {"check-a": "node scripts/check-a.mjs && node ./scripts/check-b.mjs"}}\n',
    "lib/x.mjs": "export const x = 'x';\n",
    "data.txt": "hi",
    "scripts/check-a.mjs": """import { x } from '../lib/x.mjs';
import { b } from './check-b.mjs';
import path from 'node:path';
import fs from 'node:fs';
import { fileURLToPath } from 'node:url';
const __dirname = path.dirname(fileURLToPath(import.meta.url));
const text = fs.readFileSync(path.join(__dirname, '..', 'data.txt'), 'utf8') + fs.readFileSync(new URL('../data.txt', import.meta.url), 'utf8');
export const a = x + b + text;
if (process.argv[1] === fileURLToPath(import.meta.url)) console.log(a);
""".replace("\n", "\r\n"),
    "scripts/check-b.mjs": "export const b = 'b';\n",
    "scripts/old.cjs": """const path = require('path'); const fs = require('fs');
const read = (p) => fs.readFileSync(p, 'utf8');
console.log(read(path.join(__dirname, '../data.txt')) + read(`${__dirname}/../data.txt`) + read(__dirname + '/../data.txt') + require('./part.cjs'));
""",
    "scripts/part.cjs": "module.exports = 'part';\n",
    "start.mjs": """import { a } from './scripts/check-a.mjs';
import { execFileSync } from 'node:child_process';
import path from 'node:path';
const load = await import('./scripts/check-b.mjs');
console.log(a, load.b, String(execFileSync('node', [path.join('scripts', 'old.cjs')])), String(execFileSync('node', ['scripts/check-a.mjs'])));
""",
}


@pytest.mark.skipif(not NODE, reason="node is not here")
@pytest.mark.parametrize(
    "moves", [["check-a.mjs"], ["check-b.mjs", "old.cjs"], ["check-a.mjs", "check-b.mjs", "old.cjs", "part.cjs"]]
)
def test_javascript_still_runs_and_keeps_its_line_ends(tmp_path, moves):
    got, after = tidied(tmp_path, JS, {f"scripts/{n}": f"scripts/check/{n}" for n in moves})
    assert len(got["moves"]) == len(moves), got["stays"]
    assert says(put(tmp_path / "after", after), NODE, "start.mjs") == says(tmp_path / "shop", NODE, "start.mjs")
    for p, t in after.items():
        assert t.count("\r\n") == t.count("\n") * p.endswith("check-a.mjs")
    if "check-a.mjs" in moves:
        assert "node scripts/check/check-a.mjs &&" in after["package.json"]


SH = {
    "data.txt": "hi\n",
    "scripts/deploy-a.sh": """#!/usr/bin/env bash
set -e
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cat "$ROOT/data.txt"
cat "$(dirname "$0")/../data.txt"
""",
    "scripts/all.sh": """cd "$(dirname "$0")/.."
bash scripts/deploy-a.sh
ROOT=$PWD
bash "$ROOT/scripts/deploy-a.sh"
bash "${ROOT}/scripts/deploy-a.sh"
""",
    ".github/workflows/x.yml": "jobs:\n  a:\n    steps:\n      - run: bash scripts/deploy-a.sh\n",
    "README.md": "Run `scripts/deploy-a.sh` or [this](scripts/deploy-a.sh).\n",
}


@pytest.mark.skipif(not BASH, reason="bash is not here")
@pytest.mark.parametrize("moves", [["deploy-a.sh"], ["deploy-a.sh", "all.sh"]])
def test_shell_still_runs(tmp_path, moves):
    got, after = tidied(tmp_path, SH, {f"scripts/{n}": f"scripts/release/{n}" for n in moves})
    assert len(got["moves"]) == len(moves), got["stays"]
    put(tmp_path / "after", after)
    start = "scripts/release/all.sh" if "all.sh" in moves else "scripts/all.sh"
    for cwd, up in ((".", ""), ("lib", "../")):
        for d in ("shop", "after"):
            (tmp_path / d / "lib").mkdir(exist_ok=True)
        assert says(tmp_path / "after", BASH, up + start, cwd=cwd) == says(
            tmp_path / "shop", BASH, up + "scripts/all.sh", cwd=cwd
        )


def test_workflows_and_documents_follow(tmp_path):
    got, after = tidied(tmp_path, SH, {"scripts/deploy-a.sh": "scripts/release/deploy-a.sh"})
    assert after[".github/workflows/x.yml"].endswith("bash scripts/release/deploy-a.sh\n")
    assert after["README.md"] == "Run `scripts/release/deploy-a.sh` or [this](scripts/release/deploy-a.sh).\n"
    assert 'cat "$(dirname "$0")/../../data.txt"' in after["scripts/release/deploy-a.sh"]
    assert not got["stays"]


A = {"scripts/a-check.py": "print('a')\n"}


@pytest.mark.parametrize(
    ("files", "reason"),
    [
        ({"x.py": "import glob\nfor f in glob.glob('scripts/*.py'): print(f)\n"}, "pattern|put together|goes through"),
        ({"run.sh": "for f in scripts/*.py; do python $f; done\n"}, "pattern|put together|goes through"),
        ({"run.sh": "python scripts/$1-check.py\n"}, "put together"),
        ({"x.js": "require('fs').readdirSync('scripts')\n"}, "goes through"),
        ({"x.py": "import os\nD = os.path.join('..', 'scripts')\nfor f in os.listdir(D): print(f)\n"}, "goes through"),
        ({"x.yml": "run: a-check.py\n"}, "without its folder"),
        ({"x.py": "names = ['a-check.py']\n"}, "without its folder"),
        ({"x.sh": "python /app/scripts/a-check.py\n"}, "top of a computer"),
        ({"x.sh": "curl https://example.org/r/main/scripts/a-check.py | python\n"}, "internet"),
        ({"app/scripts/a-check.py": "print(2)\n", "x.sh": "cd app\npython scripts/a-check.py\n"}, "same name"),
        ({"scripts/helper.py": "x = 1\n", "scripts/a-check.py": "import helper\n"}, "beside it"),
        ({"scripts/a-check.py": "ME = __file__\nprint(ME)\n"}, "where it is"),
        ({"x.cfg": b"\xff caf\xe9 scripts/a-check.py"}, "cannot be read"),
        ({"scripts/check/A-Check.py": "print(3)\n"}, "another file"),
        ({"scripts/check": "a file\n"}, "another file"),
        ({".gitignore": "node_modules\ncheck/\n"}, "leaves it out"),
        ({"scripts/.gitignore": "/ch*\n"}, "leaves it out"),
    ],
)
def test_what_is_not_understood_stays(tmp_path, files, reason):
    assert any(r in why(tmp_path / str(i), A | files) for i, r in enumerate(reason.split("|")))


def test_a_bare_import_and_a_short_name_keep_a_file(tmp_path):
    files = {"scripts/tool_a.py": "x = 1\n", "scripts/b.py": "from tool_a import x\n"}
    assert "bare name" in why(tmp_path / "1", files, "scripts/tool_a.py", "scripts/check/tool_a.py")
    files = {
        "scripts/tool_a.py": "x = 1\n",
        "b.py": "import importlib, sys\nsys.path.insert(0, 'x')\nimportlib.import_module('tool_a')\n",
    }
    assert "without its ending" in why(tmp_path / "3", files, "scripts/tool_a.py", "scripts/check/tool_a.py")
    files = {"scripts/tool-a.ts": "export {}\n", "src/b.ts": "import '@/scripts/tool-a';\n"}
    assert "short name" in why(tmp_path / "2", files, "scripts/tool-a.ts", "scripts/check/tool-a.ts")


def test_typescript_names_the_file_it_will_become(tmp_path):
    files = {
        "scripts/tool-a.ts": "import { b } from './b.js';\nexport const a = b;\n",
        "scripts/b.ts": "export const b = 1;\n",
        "src/c.test.ts": "import { a } from '../scripts/tool-a';\nvi.mock('../scripts/tool-a.js');\n",
    }
    _, after = tidied(tmp_path, files, {"scripts/tool-a.ts": "scripts/check/tool-a.ts"})
    assert "'../b.js'" in after["scripts/check/tool-a.ts"]
    assert (
        after["src/c.test.ts"]
        == "import { a } from '../scripts/check/tool-a';\nvi.mock('../scripts/check/tool-a.js');\n"
    )


def test_a_module_is_followed_in_settings_and_workflows_but_not_a_property(tmp_path):
    files = {
        "scripts/tool_a.py": "x = 1\n",
        "a.yml": "run: python -m scripts.tool_a --x\n",
        "pyproject.toml": "[project.scripts]\na = 'scripts.tool_a:main'\n",
        "a.js": "run(pkg.x, scripts.tool_a, ['-m', 'scripts.tool_a']);\n",
    }
    got, after = tidied(tmp_path, files, {"scripts/tool_a.py": "scripts/check/tool_a.py"})
    assert got["moves"], got["stays"]
    assert (
        after["a.yml"] == "run: python -m scripts.check.tool_a --x\n"
        and "'scripts.check.tool_a:main'" in after["pyproject.toml"]
    )
    assert after["a.js"] == "run(pkg.x, scripts.tool_a, ['-m', 'scripts.check.tool_a']);\n"


def test_an_import_with_a_question_and_a_place_from_a_setting(tmp_path):
    files = {
        "scripts/tool-a.js": "1;\n",
        "a.js": "import t from './scripts/tool-a.js?raw';\n",
        "a.sh": 'node "$ROOT"/scripts/tool-a.js\nnode "${ROOT}/scripts/tool-a.js"\nnode $ROOT/scripts/tool-a.js\n',
        "a.ps1": '& "$root\\scripts\\tool-a.js"\n',
    }
    got, after = tidied(tmp_path, files, {"scripts/tool-a.js": "scripts/check/tool-a.js"})
    assert got["moves"], got["stays"]
    assert after["a.js"] == "import t from './scripts/check/tool-a.js?raw';\n"
    assert after["a.sh"].count("ROOT") == after["a.sh"].count("/scripts/check/tool-a.js") == 3
    assert after["a.ps1"] == '& "$root\\scripts\\check\\tool-a.js"\n'


def test_a_name_with_a_space_stays(tmp_path):
    assert "hard to find" in why(
        tmp_path, {"scripts/a check.py": "1\n"}, "scripts/a check.py", "scripts/check/a check.py"
    )


def test_another_repository_that_starts_it_keeps_it(tmp_path):
    other = make(tmp_path, {"run.sh": "python ../shop/scripts/a-check.py\n"}, "other")
    got, _ = tidied(
        tmp_path, A, {"scripts/a-check.py": "scripts/check/a-check.py"}, [{"path": other, "version": "HEAD"}]
    )
    assert "another of your repositories" in got["stays"][0]["why"] and got["stays"][0]["by"] == "other: run.sh"


@pytest.mark.parametrize(
    "to",
    [
        "../a-check.py",
        "/a-check.py",
        "scripts/.git/a-check.py",
        "scripts/con/a-check.py",
        "scripts/x./a-check.py",
        "scripts/b-check.py",
        "C:/a-check.py",
    ],
)
def test_a_bad_place_is_refused(tmp_path, to):
    assert "name that does not work" in why(tmp_path, A, to=to)


def test_what_a_change_log_says_of_the_past_stays(tmp_path):
    got, after = tidied(
        tmp_path, A | {"CHANGELOG.md": "Added scripts/a-check.py\n"}, {"scripts/a-check.py": "scripts/check/a-check.py"}
    )
    assert after["CHANGELOG.md"] == "Added scripts/a-check.py\n" and got["moves"]


def test_a_crowded_folder_gets_folders(tmp_path):
    names = ["check-links", "check-types", "verify-env", "deploy-web", "deploy-api", "release-notes", "one", "two"]
    repo = make(
        tmp_path, {f"scripts/{n}.js": f"// {n.replace('-', ' ')}\n" for n in names} | {"scripts/deploy/x.js": "//\n"}
    )
    tree = tidy.read(repo, tidy.commit(repo))
    items = [
        {
            "path": f"scripts/{n}.js",
            "kind": "tool",
            "name": f"{n}.js",
            "does": "",
            "also": [],
            "calls": [1],
            "hooks": [],
            "used": {},
            "last": 1,
            "times": 1,
            "words": {},
        }
        for n in names
    ]
    got = {s["from"].split("/")[-1]: s["to"].split("/")[1] for s in tidy.suggest(items, tree, 2e9)}
    assert got == {
        "check-links.js": "check",
        "check-types.js": "check",
        "verify-env.js": "check",
        "deploy-web.js": "deploy",
        "deploy-api.js": "deploy",
        "release-notes.js": "deploy",
    }
    assert tidy.suggest(items[:5], tree, 2e9) == []


def test_a_pattern_is_read_as_a_shell_does():
    for glob, yes, no in (
        ("a/*.py", "a/b.py", "a/c/b.py"),
        ("a/**/*.py", "a/c/b.py", "b/a.py"),
        ("a/{b,c}.py", "a/c.py", "a/d.py"),
        ("a/[!b]?.py", "a/cd.py", "a/bd.py"),
    ):
        assert mentions.match(glob, yes) and mentions.match(glob, no) is False


def test_the_command_plans_and_changes_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("GMST_HOME", str(tmp_path / "home"))
    files = {f"scripts/check-{n}.mjs": f"// Checks part {n} of the shop\nconsole.log({n});\n" for n in range(8)} | {
        "package.json": '{"scripts": {"a": "node scripts/check-1.mjs"}}\n',
        "x.yml": "run: check-2.mjs\n",
    }
    repo = make(tmp_path, files)

    def state():
        return {str(p): (p.stat().st_mtime_ns, p.read_bytes()) for p in Path(repo).rglob("*") if p.is_file()}

    before = state()
    assert cli.main(["tidy", repo]) == 0
    said = capsys.readouterr().out
    assert "scripts/check-1.mjs  ->  scripts/check/check-1.mjs" in said and "node scripts/check/check-1.mjs" in said
    assert "scripts/check-2.mjs: it is named without its folder (x.yml:1)" in said and "Nothing was changed" in said
    assert cli.main(["tidy", repo, "--move", "scripts/check-3.mjs=tools/check-3.mjs"]) == 0
    assert "COULD MOVE: 1" in capsys.readouterr().out
    assert cli.main(["tidy", repo, "--move", "scripts/check-3.mjs"]) == 2
    assert state() == before


def test_the_page_asks_only_for_repositories_it_knows(tmp_path, monkeypatch):
    monkeypatch.setenv("GMST_HOME", str(tmp_path / "home"))
    repo = make(tmp_path, A)
    with pytest.raises(ValueError, match="one of your repositories"):
        tidy.look([], repo)
    got = tidy.look([{"path": repo, "version": "HEAD"}], repo, {"scripts/a-check.py": "scripts/check/a-check.py"})
    assert got == {"moves": 1, "stays": 0, "edits": 0} and work.load("tidy")["before"] == {"scripts": 1}


C, D = "scripts/a-check.py", "scripts/check/a-check.py"


@pytest.mark.parametrize(
    ("files", "path", "to"),
    [
        # a path behind a name, or in pieces, that cannot be followed
        ({"run.sh": 'python "$DIR/a-check.py"\n'}, C, D),
        ({"Dockerfile": 'COPY scripts/ /opt/app/\nCMD ["/opt/app/a-check.py"]\n'}, C, D),
        ({"app/a.py": "HERE = 'x'\nHERE = 'y'\nrun(HERE / 'a-check.py')\n"}, C, D),
        ({"run.ps1": "python ./scripts/A-Check.py\n"}, C, D),
        ({".pre-commit-config.yaml": "exclude: ^scripts/a-check\\.py$\n"}, C, D),
        ({".pre-commit-config.yaml": "exclude: ^scripts/(b|a-check)\\.py$\n"}, C, D),
        ({"n.ipynb": '{"cells": [{"source": ["%run scripts/a-check.py"]}]}\n'}, C, D),
        ({"order.txt": "a-check.py\nb.py\n"}, C, D),
        # names that are put together
        ({".github/workflows/x.yml": "run: python scripts/${{ matrix.x }}-check.py\n"}, C, D),
        ({"Makefile": "%:\n\tpython scripts/$*.py\n"}, C, D),
        ({"run.sh": "for x in b a-check; do python scripts/$x.py; done\n"}, C, D),
        ({"run.sh": "x() { python scripts/$1.py; }\n"}, C, D),
        ({"a.js": "run('scripts/' + name + '.py');\n"}, C, D),
        ({"a.py": "import sys\nrun('scripts/%s.py' % sys.argv[1])\n"}, C, D),
        # modules
        (
            {"scripts/tool.py": "", "a.py": "from scripts import (x,  # one\n    tool)\n"},
            "scripts/tool.py",
            "scripts/x/tool.py",
        ),
        (
            {"scripts/tool.py": "", "a.py": "import scripts, b\nscripts.tool.run()\n"},
            "scripts/tool.py",
            "scripts/x/tool.py",
        ),
        (
            {"scripts/tool.py": "", "a.py": "import importlib\nimportlib.import_module(f'scripts.{x}')\n"},
            "scripts/tool.py",
            "scripts/x/tool.py",
        ),
        ({"scripts/tool.py": "", "a.py": "print 'old', tool\n"}, "scripts/tool.py", "scripts/x/tool.py"),
        ({"scripts/tool.py": "", "a.sh": "cd scripts\npython -m tool\n"}, "scripts/tool.py", "scripts/x/tool.py"),
        ({"scripts/tool.py": "", "a.sh": "cd scripts\nuvicorn tool:app\n"}, "scripts/tool.py", "scripts/x/tool.py"),
        (
            {"scripts/tool.py": "", "a.sh": 'python -c "from scripts import tool"\n'},
            "scripts/tool.py",
            "scripts/x/tool.py",
        ),
        (
            {"scripts/tool.py": "", "scripts/__init__.py": "__all__ = ['tool']\n"},
            "scripts/tool.py",
            "scripts/x/tool.py",
        ),
        ({"scripts/tool.py": "", "en.yml": "scripts.tool: A word\n"}, "scripts/tool.py", "scripts/x/tool.py"),
        (
            {
                "scripts/tool.py": "",
                "scripts/__init__.py": "",
                "pyproject.toml": "[tool.setuptools]\npackages = ['scripts']\n",
            },
            "scripts/tool.py",
            "scripts/x/tool.py",
        ),
        # what goes through a folder
        ({"scripts/all.py": "import os\nfor f in os.listdir(os.path.dirname(__file__)): print(f)\n"}, C, D),
        ({"scripts/index.js": "require('fs').readdirSync(__dirname)\n"}, C, D),
        ({"a.py": "import pkgutil, scripts\npkgutil.iter_modules(scripts.__path__)\n"}, C, D),
        ({"a.sh": "ls scripts | wc -l\n"}, C, D),
        # patterns: taken in before and not after, or the other way round
        ({"a.json": '{"files": ["scripts/*.py"]}\n'}, C, D),
        ({"a.json": '{"files": ["scripts/check/**"]}\n'}, C, D),
        # JavaScript and TypeScript
        ({"scripts/one.js": "", "a.js": "require(DIR + '/one');\n"}, "scripts/one.js", "scripts/x/one.js"),
        (
            {"scripts/one.js": "", "a.js": "require(path.join(ROOT, 'scripts', 'one'));\n"},
            "scripts/one.js",
            "scripts/x/one.js",
        ),
        ({"scripts/one.js": "", "a.js": "require('./scripts/o' + 'ne');\n"}, "scripts/one.js", "scripts/x/one.js"),
        (
            {"src/one-two.ts": "", "package.json": '{"scripts": {"a": "node dist/one-two.js"}}\n'},
            "src/one-two.ts",
            "src/x/one-two.ts",
        ),
        ({"scripts/one.js": "", "scripts/x/package.json": "{}\n"}, "scripts/one.js", "scripts/x/one.js"),
        ({"scripts/one.js": "for (const n of all) require(`./${n}`);\n"}, "scripts/one.js", "scripts/x/one.js"),
        (
            {"scripts/one.mjs": "const load = createRequire(import.meta.url);\nload('../package.json');\n"},
            "scripts/one.mjs",
            "scripts/x/one.mjs",
        ),
        ({"scripts/one.js": "const d = path.dirname(require.main.filename);\n"}, "scripts/one.js", "scripts/x/one.js"),
        ({"scripts/one.js": "proxyquire('./two', {});\n", "scripts/two.js": ""}, "scripts/one.js", "scripts/x/one.js"),
        # its own place
        ({"one.py": "import config\n", "config.py": ""}, "one.py", "scripts/one.py"),
        (
            {"scripts/one.py": "try: import helper\nexcept ImportError: pass\n", "scripts/helper.py": ""},
            "scripts/one.py",
            "scripts/x/one.py",
        ),
        (
            {"scripts/one.py": "import os, sys\nD = os.path.dirname(os.path.realpath(sys.argv[0]))\n"},
            "scripts/one.py",
            "scripts/x/one.py",
        ),
        ({"scripts/one.py": "x = '" + "a" * 6000 + "'\n"}, "scripts/one.py", "scripts/x/one.py"),
        ({"scripts/one.zsh": 'source "${0:A:h}/lib.zsh"\n'}, "scripts/one.zsh", "scripts/x/one.zsh"),
    ],
)
def test_what_would_break_stays(tmp_path, files, path, to):
    assert why(tmp_path, (A if path == C else {}) | files, path, to)


def test_what_a_link_leads_to_stays(tmp_path):
    tree = tidy.Tree({p: ("100644", "") for p in [*A, "bin/a"]}, A, {}, {"bin/a": "../scripts/a-check.py"})
    assert "link" in tidy.plan("x", "y", {C: D}, tree=tree)["stays"][0]["why"]


def planned(files, moves):
    got = tidy.plan("x", "y", moves, tree=tidy.Tree({p: ("100644", "") for p in files}, files, {}, {}))
    assert len(got["moves"]) == len(moves), got["stays"]
    return got["texts"]


def test_a_name_for_a_folder_is_followed():
    files = {
        "tools/One.ps1": "'1'\n",
        "tools/Two.ps1": ". $PSScriptRoot\\One.ps1\n. \"${PSScriptRoot}\\One.ps1\"\n& (Join-Path $PSScriptRoot 'One.ps1')\n",
        "tools/a.cmd": '@pwsh -File "%~dp0One.ps1"\r\n',
        "s/one.sh": "echo\n",
        "s/two.sh": 'D="$(cd "$(dirname "$0")" && pwd)"\nbash "$D/one.sh"\nbash "$(dirname "$0")/one.sh"\n',
        "go.sh": "cd s && bash one.sh\n",
        "p/one.py": "\n",
        "p/two.py": "from pathlib import Path\nHERE = Path(__file__).parent\nrun(HERE / 'one.py')\n",
    }
    texts = planned(files, {"tools/One.ps1": "tools/x/One.ps1", "s/one.sh": "s/x/one.sh", "p/one.py": "p/x/one.py"})
    assert (
        texts["tools/Two.ps1"]
        == ". $PSScriptRoot\\x\\One.ps1\n. \"${PSScriptRoot}\\x\\One.ps1\"\n& (Join-Path $PSScriptRoot 'x/One.ps1')\n"
    )
    assert '"%~dp0x/One.ps1"' in texts["tools/a.cmd"] or '"%~dp0x\\One.ps1"' in texts["tools/a.cmd"]
    assert (
        texts["s/two.sh"] == 'D="$(cd "$(dirname "$0")" && pwd)"\nbash "$D/x/one.sh"\nbash "$(dirname "$0")/x/one.sh"\n'
    )
    assert texts["go.sh"] == "cd s && bash x/one.sh\n" and "HERE / 'x/one.py'" in texts["p/two.py"]


def test_powershell_that_moves_still_finds_its_place():
    texts = planned(
        {
            "t/a.ps1": '. $PSScriptRoot\\b.ps1\n"$PSScriptRoot/c"\n$x = $PSScriptRoot\n$here = Split-Path -Parent $MyInvocation.MyCommand.Path\n'
        },
        {"t/a.ps1": "t/x/a.ps1"},
    )
    assert (
        texts["t/a.ps1"]
        == '. "$(Split-Path $PSScriptRoot)\\b.ps1"\n"$(Split-Path $PSScriptRoot)/c"\n$x = (Split-Path $PSScriptRoot)\n$here = Split-Path (Split-Path -Parent $MyInvocation.MyCommand.Path)\n'
    )


def test_modules_are_followed_wherever_the_package_begins():
    files = {
        "src/app/__init__.py": "",
        "src/app/one.py": "from . import two\n",
        "src/app/two.py": "\n",
        "src/go.py": "import app.one\nfrom app import one\napp.one.run()\nfrom app.one import run\n",
        "setup.cfg": "a = app.one:main\n",
        "go.sh": "python -m app.one\n",
    }
    texts = planned(files, {"src/app/one.py": "src/app/x/one.py"})
    assert texts == {
        "src/go.py": "import app.x.one\nfrom app.x import one\napp.x.one.run()\nfrom app.x.one import run\n",
        "setup.cfg": "a = app.x.one:main\n",
        "go.sh": "python -m app.x.one\n",
        "src/app/one.py": "from .. import two\n",
    }


def test_a_resolve_that_begins_at_the_working_folder_is_no_import():
    files = {
        "tools/a.js": "const R = path.resolve('.'); read(path.resolve('./data.json')); require.resolve('./b.js');\n",
        "tools/b.js": "1;\n",
        "data.json": "1\n",
    }
    assert (
        planned(files, {"tools/a.js": "tools/x/a.js"})["tools/a.js"]
        == "const R = path.resolve('.'); read(path.resolve('./data.json')); require.resolve('../b.js');\n"
    )


def test_a_line_that_would_change_twice_and_one_that_fails_the_last_look(monkeypatch):
    files = A | {"a.md": "scripts/a-check.py\n"}
    tree = tidy.Tree({p: ("100644", "") for p in files}, files, {}, {})
    real = tidy.find
    monkeypatch.setattr(tidy, "find", lambda *a, **k: real(*a, **k) * (1 + (not k)))
    assert "twice" in tidy.plan("x", "y", {C: D}, tree=tree)["stays"][0]["why"]
    monkeypatch.setattr(tidy, "find", lambda *a, **k: [] if k else real(*a, **k))
    assert "after the move" in tidy.plan("x", "y", {C: D}, tree=tree)["stays"][0]["why"]


def test_a_long_line_is_shown_where_it_changes():
    files = A | {"a.md": "word " * 200 + "scripts/a-check.py" + " word" * 200 + "\n"}
    got = tidy.plan("x", "y", {C: D}, tree=tidy.Tree({p: ("100644", "") for p in files}, files, {}, {}))
    ((_, was, now),) = got["edits"][0]["lines"]
    assert was[0] == was[-1] == "…" and "scripts/a-check.py" in was and D in now and len(now) < 300
    assert all(len(x) < 2000 for x in tidy._short("a" + "b" * 9000 + "a", "c" + "b" * 9000 + "c"))


def test_what_was_not_read_is_listed(tmp_path):
    got, _ = tidied(tmp_path, A | {"list.csv": "a\n", "a.png": b"\x89"}, {C: D})
    assert got["unread"] == ["list.csv"]


@pytest.mark.parametrize(
    ("path", "text"),
    [
        ("a.txt", "." * 400_000),
        ("a.js", "a('scripts/x-y.js');" * 20_000),
        ("a.json", "[" + '"scripts/x-y.js",' * 20_000 + "1]"),
        ("a.ps1", "gci " * 100_000),
        ("a.sh", "find x " * 60_000),
        ("a.py", "from a import (\n" * 25_000),
        ("scripts/x-y.js", "process.argv[1];" * 25_000),
        ("scripts/x-y.js", "new URL(" + " " * 400_000),
        ("a.json", '"scripts/' + "*-" * 200 + '" ' + " ".join(f'"scripts/{"*-" * 9}{i}"' for i in range(5000))),
        ("scripts/x-y.js", ("Usage process.argv[1] " * 200 + "\n") * 100),
        ("scripts/x_y.py", ("# x\nprint('" + "usage " * 700 + "')\n") * 100),
        ("scripts/x-y.sh", ("dirname [ BASH_SOURCE " * 200 + "\n") * 100),
        ("a.sh", "$(" * 200_000),
        ("a.js", "'a' + " * 60_000),
        ("a.js", "(a|" * 130_000),
        (".gitignore", "**/" * 100_000 + "x\n" + "*a" * 100 + "\n"),
    ],
)
def test_no_text_makes_it_slow(path, text):
    files = {"scripts/x-y.js": "1;\n", "scripts/x_y.py": "1\n"} | {path: text}
    began = time.perf_counter()
    tidy.plan(
        "x",
        "y",
        {p: p.replace("/", "/k/") for p in {"scripts/x-y.js", "scripts/x_y.py", path} if p.startswith("scripts/")},
        tree=tidy.Tree({p: ("100644", "") for p in files}, files, {}, {}),
    )
    assert time.perf_counter() - began < 10


def test_it_can_be_stopped_inside_a_big_file():
    files = A | {"a.txt": "a-check " * 200_000}
    asked = []
    with pytest.raises(tidy.Cancelled):
        tidy.plan(
            "x",
            "y",
            {C: D},
            tree=tidy.Tree({p: ("100644", "") for p in files}, files, {}, {}),
            cancelled=lambda: asked.append(1) or len(asked) > 2,
        )


def test_what_holds_back_the_most_comes_first():
    stays = [
        {"path": f"scripts/{n}.py", "to": "", "why": why, "by": by, "line": line}
        for n, why, by, line in [
            ("a", "x", "one.py", 3),
            ("b", "y", "", 0),
            ("c", "x", "one.py", 9),
            ("d", "y", "", 0),
            ("e", "y", "", 0),
            ("f", "x", "one.py", 3),
        ]
    ]
    assert [(h["why"], h["by"], h["line"], [p[8] for p in h["paths"]]) for h in tidy.held(stays)] == [
        ("y", "", 0, ["b", "d", "e"]),
        ("x", "one.py", 3, ["a", "f"]),
        ("x", "one.py", 9, ["c"]),
    ]


def test_what_holds_back_on_the_command_line(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("GMST_HOME", str(tmp_path / "home"))
    repo = make(
        tmp_path,
        {
            f"scripts/check_{i}.py": f'"""Checks that shelf {i} is full."""\nimport sys\nprint(sys.argv)\n'
            for i in range(9)
        }
        | {"run.py": "import os\nfor f in os.listdir('scripts'):\n    print(f)\n"},
    )
    assert cli.main(["tidy", repo]) == 0
    out = capsys.readouterr().out
    assert (
        "9 scripts. Each is in a folder that a program goes through (run.py:2)" in out and "… and 6 more. --all" in out
    )
    assert cli.main(["tidy", repo, "--all"]) == 0
    assert "    scripts/check_8.py\n" in capsys.readouterr().out


@pytest.mark.parametrize(
    "call, stays",
    [
        ('root.glob(depth + "/train.log")', False),
        ('root.glob(depth + "/a-check.py")', True),
        ('root.glob(depth + ".py")', True),
        ('root.glob(depth + "/*.py")', True),
        ('root.glob("train.log" if depth else depth)', True),
        ("root.glob('*.py' if depth else 'jobs/main.py')", True),
        ("glob.glob('*.py', root_dir='scripts/logs.web')", True),
        ("root.glob(depth + '/{a-check,b/c.py')", True),
    ],
)
def test_a_search_for_one_name(tmp_path, call, stays):
    got, _ = tidied(
        tmp_path,
        {
            "scripts/a-check.py": "print(1)\n",
            "scripts/logs.py": f"from pathlib import Path\nroot = Path('scripts')\nfor depth in ('*', '*/*'):\n    print(list(p for d in ('*', '*/*') for p in {call}))\n",
        },
        {"scripts/a-check.py": "scripts/check/a-check.py"},
    )
    assert bool(got["stays"]) == stays, got["stays"]


@pytest.mark.parametrize(
    "path, code",
    [
        (
            "scripts/a-check.py",
            "from pathlib import Path\nfor p in Path('scripts').glob('*.py' if 1 else 'jobs/main.py'):\n    print(p)\n",
        ),
        (
            "scripts/site.web/a-check.py",
            "import glob\nfor p in glob.glob('*.py', root_dir='scripts/site.web'):\n    print(p)\n",
        ),
    ],
)
def test_a_search_with_more_in_it(tmp_path, path, code):
    folder, name = path.rsplit("/", 1)
    got, _ = tidied(tmp_path, {path: "print(1)\n", "run.py": code}, {path: f"{folder}/check/{name}"})
    assert got["stays"] and "goes through" in got["stays"][0]["why"]
