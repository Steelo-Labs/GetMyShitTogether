"""Tidy my code: what moves still works, and what is not understood stays."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from gmst import cli, git, tidy, work

pytestmark = pytest.mark.skipif(not git.there(), reason="git is not here")
NODE = shutil.which("node")
BASH = shutil.which("bash") if os.name != "nt" else next((str(b) for d in Path(git.program() or "x").parents if (b := d / "bin/bash.exe").is_file()), None)  # not the one of WSL


def make(tmp_path, files: dict[str, str | bytes], name="shop") -> str:
    repo = put(tmp_path / name, files)

    def run(*a):
        subprocess.run(["git", "-C", str(repo), "-c", "core.autocrlf=false", "-c", "user.name=a", "-c", "user.email=a@example.org", *a], check=True, capture_output=True)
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
    assert says(put(tmp_path / "after", after), sys.executable, "start.py") == says(tmp_path / "shop", sys.executable, "start.py")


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
@pytest.mark.parametrize("moves", [["check-a.mjs"], ["check-b.mjs", "old.cjs"], ["check-a.mjs", "check-b.mjs", "old.cjs", "part.cjs"]])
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
        assert says(tmp_path / "after", BASH, up + start, cwd=cwd) == says(tmp_path / "shop", BASH, up + "scripts/all.sh", cwd=cwd)


def test_workflows_and_documents_follow(tmp_path):
    got, after = tidied(tmp_path, SH, {"scripts/deploy-a.sh": "scripts/release/deploy-a.sh"})
    assert after[".github/workflows/x.yml"].endswith("bash scripts/release/deploy-a.sh\n")
    assert after["README.md"] == "Run `scripts/release/deploy-a.sh` or [this](scripts/release/deploy-a.sh).\n"
    assert 'cat "$(dirname "$0")/../../data.txt"' in after["scripts/release/deploy-a.sh"]
    assert not got["stays"]


A = {"scripts/a-check.py": "print('a')\n"}


@pytest.mark.parametrize(("files", "reason"), [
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
])
def test_what_is_not_understood_stays(tmp_path, files, reason):
    assert any(r in why(tmp_path / str(i), A | files) for i, r in enumerate(reason.split("|")))


def test_a_bare_import_and_a_short_name_keep_a_file(tmp_path):
    files = {"scripts/tool_a.py": "x = 1\n", "scripts/b.py": "from tool_a import x\n"}
    assert "bare name" in why(tmp_path / "1", files, "scripts/tool_a.py", "scripts/check/tool_a.py")
    files = {"scripts/tool_a.py": "x = 1\n", "b.py": "import importlib, sys\nsys.path.insert(0, 'x')\nimportlib.import_module('tool_a')\n"}
    assert "put together" in why(tmp_path / "3", files, "scripts/tool_a.py", "scripts/check/tool_a.py")
    files = {"scripts/tool-a.ts": "export {}\n", "src/b.ts": "import '@/scripts/tool-a';\n"}
    assert "short name" in why(tmp_path / "2", files, "scripts/tool-a.ts", "scripts/check/tool-a.ts")


def test_typescript_names_the_file_it_will_become(tmp_path):
    files = {"scripts/tool-a.ts": "import { b } from './b.js';\nexport const a = b;\n", "scripts/b.ts": "export const b = 1;\n",
             "src/c.test.ts": "import { a } from '../scripts/tool-a';\nvi.mock('../scripts/tool-a.js');\n"}
    _, after = tidied(tmp_path, files, {"scripts/tool-a.ts": "scripts/check/tool-a.ts"})
    assert "'../b.js'" in after["scripts/check/tool-a.ts"]
    assert after["src/c.test.ts"] == "import { a } from '../scripts/check/tool-a';\nvi.mock('../scripts/check/tool-a.js');\n"


def test_a_module_is_followed_in_settings_and_workflows_but_not_a_property(tmp_path):
    files = {"scripts/tool_a.py": "x = 1\n", "a.yml": "run: python -m scripts.tool_a --x\n", "pyproject.toml": "[project.scripts]\na = 'scripts.tool_a:main'\n", "a.js": "run(pkg.x, scripts.tool_a, ['-m', 'scripts.tool_a']);\n"}
    got, after = tidied(tmp_path, files, {"scripts/tool_a.py": "scripts/check/tool_a.py"})
    assert got["moves"], got["stays"]
    assert after["a.yml"] == "run: python -m scripts.check.tool_a --x\n" and "'scripts.check.tool_a:main'" in after["pyproject.toml"]
    assert after["a.js"] == "run(pkg.x, scripts.tool_a, ['-m', 'scripts.check.tool_a']);\n"


def test_an_import_with_a_question_and_a_place_from_a_setting(tmp_path):
    files = {"scripts/tool-a.js": "1;\n", "a.js": "import t from './scripts/tool-a.js?raw';\n", "a.sh": 'node "$ROOT"/scripts/tool-a.js\nnode "${ROOT}/scripts/tool-a.js"\nnode $ROOT/scripts/tool-a.js\n',
             "a.ps1": '& "$root\\scripts\\tool-a.js"\n'}
    got, after = tidied(tmp_path, files, {"scripts/tool-a.js": "scripts/check/tool-a.js"})
    assert got["moves"], got["stays"]
    assert after["a.js"] == "import t from './scripts/check/tool-a.js?raw';\n"
    assert after["a.sh"].count("ROOT") == after["a.sh"].count("/scripts/check/tool-a.js") == 3
    assert after["a.ps1"] == '& "$root\\scripts\\check\\tool-a.js"\n'


def test_a_name_with_a_space_stays(tmp_path):
    assert "hard to find" in why(tmp_path, {"scripts/a check.py": "1\n"}, "scripts/a check.py", "scripts/check/a check.py")


def test_another_repository_that_starts_it_keeps_it(tmp_path):
    other = make(tmp_path, {"run.sh": "python ../shop/scripts/a-check.py\n"}, "other")
    got, _ = tidied(tmp_path, A, {"scripts/a-check.py": "scripts/check/a-check.py"}, [{"path": other, "version": "HEAD"}])
    assert "another of your repositories" in got["stays"][0]["why"] and got["stays"][0]["by"] == "other: run.sh"


@pytest.mark.parametrize("to", ["../a-check.py", "/a-check.py", "scripts/.git/a-check.py", "scripts/con/a-check.py", "scripts/x./a-check.py", "scripts/b-check.py", "C:/a-check.py"])
def test_a_bad_place_is_refused(tmp_path, to):
    assert "name that does not work" in why(tmp_path, A, to=to)


def test_what_a_change_log_says_of_the_past_stays(tmp_path):
    got, after = tidied(tmp_path, A | {"CHANGELOG.md": "Added scripts/a-check.py\n"}, {"scripts/a-check.py": "scripts/check/a-check.py"})
    assert after["CHANGELOG.md"] == "Added scripts/a-check.py\n" and got["moves"]


def test_a_crowded_folder_gets_folders(tmp_path):
    names = ["check-links", "check-types", "verify-env", "deploy-web", "deploy-api", "release-notes", "one", "two"]
    repo = make(tmp_path, {f"scripts/{n}.js": f"// {n.replace('-', ' ')}\n" for n in names} | {"scripts/deploy/x.js": "//\n"})
    tree = tidy.read(repo, tidy.commit(repo))
    items = [{"path": f"scripts/{n}.js", "kind": "tool", "name": f"{n}.js", "does": "", "also": [], "calls": [1], "hooks": [], "used": {}, "last": 1, "times": 1, "words": {}} for n in names]
    got = {s["from"].split("/")[-1]: s["to"].split("/")[1] for s in tidy.suggest(items, tree, 2e9)}
    assert got == {"check-links.js": "check", "check-types.js": "check", "verify-env.js": "check", "deploy-web.js": "deploy", "deploy-api.js": "deploy", "release-notes.js": "deploy"}
    assert tidy.suggest(items[:5], tree, 2e9) == []


def test_a_pattern_is_read_as_a_shell_does():
    for glob, yes, no in (("a/*.py", "a/b.py", "a/c/b.py"), ("a/**/*.py", "a/c/b.py", "b/a.py"), ("a/{b,c}.py", "a/c.py", "a/d.py"), ("a/[!b]?.py", "a/cd.py", "a/bd.py")):
        assert tidy._rule(glob).match(yes) and not tidy._rule(glob).match(no)


def test_the_command_plans_and_changes_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("GMST_HOME", str(tmp_path / "home"))
    files = {f"scripts/check-{n}.mjs": f"// Checks part {n} of the shop\nconsole.log({n});\n" for n in range(8)} | {"package.json": '{"scripts": {"a": "node scripts/check-1.mjs"}}\n', "x.yml": "run: check-2.mjs\n"}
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
