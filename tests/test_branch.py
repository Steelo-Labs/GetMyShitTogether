"""Try it: a new branch in a new folder, with the tests before and after. What you work in stays as it is, byte for byte."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from gmst import branch, cli, code_cli, git, scan, server, tidy, work

pytestmark = pytest.mark.skipif(not git.there(), reason="git is not here")
FILES = {
    "scripts/check.py": "import os\nHERE = os.path.dirname(os.path.abspath(__file__))\nprint(open(os.path.join(HERE, '..', 'data', 'x.txt')).read())\n",
    "scripts/other.py": "print(1)\n",
    "data/x.txt": "hello",
    "README.md": "Run `python scripts/check.py`.\r\nThen look.\r\n",
    "tests/test_it.py": "import subprocess, sys, unittest\n\n\nclass T(unittest.TestCase):\n    def test_it(self):\n        self.assertEqual(subprocess.run([sys.executable, 'scripts/check.py'], capture_output=True, text=True).stdout.strip(), 'hello')\n",
    "naïve/ünïcode name.txt": "x",
}
MOVES = {"scripts/check.py": "scripts/check/check.py"}
TEST = {
    "id": ": python -m unittest",
    "say": "python -m unittest",
    "folder": "",
    "command": ["python", "-m", "unittest", "discover", "tests"],
    "on": True,
    "first": None,
}


def ask(repo, *words, given=None):
    got = subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "core.autocrlf=false",
            "-c",
            "user.name=a",
            "-c",
            "user.email=a@example.org",
            *words,
        ],
        check=True,
        capture_output=True,
        input=given,
    )
    return got.stdout.decode("utf-8", "replace").strip()


def commit(folder, files):
    for path, text in files.items():
        p = folder / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text.encode())
    if not (folder / ".git").exists():
        ask(folder, "init", "-q", "-b", "main")
        ask(folder, "config", "core.autocrlf", "false")
    ask(folder, "add", "-A")
    ask(folder, "commit", "-qm", "one")
    return ask(folder, "rev-parse", "HEAD")


def make(folder, files, monkeypatch, test=TEST):
    commit(folder, files)
    monkeypatch.setattr(branch, "offers", lambda repo, at: [test])
    return folder


@pytest.fixture
def shop(tmp_path, monkeypatch):
    return make(tmp_path / "shop", FILES, monkeypatch)


def go(repo, moves=MOVES, picked=(TEST["id"],), **how):
    repos = [{"path": str(repo), "version": "HEAD"}]
    tidy.look(repos, str(repo), moves)
    assert work.load("tidy")["moves"], work.load("tidy")["stays"]
    return branch.attempt(repos, str(repo), list(picked), **how)


def everything(repo):
    """All that a person has in this folder: files, index, HEAD, settings, and every branch but ours."""
    files = {
        str(p.relative_to(repo)): (p.read_bytes(), p.stat().st_mtime_ns)
        for p in repo.rglob("*")
        if p.is_file() and ".git" not in p.relative_to(repo).parts
    }
    own = {n: (repo / ".git" / n).read_bytes() for n in ("HEAD", "index", "config")}
    return (
        files,
        own,
        [r for r in ask(repo, "for-each-ref").splitlines() if "gmst-tidy" not in r],
        ask(repo, "stash", "list"),
    )


def test_ready(shop):
    got = go(shop)
    assert got["verdict"] == "ready", got
    assert [(s["before"], s["after"]) for s in got["steps"]] == [("passed", "passed")]
    new = shop.parent / "shop-tidy-1"
    assert got["folder"] == str(new) and got["branch"] == "gmst-tidy-1" == ask(new, "rev-parse", "--abbrev-ref", "HEAD")
    assert (new / "scripts/check/check.py").exists() and not (new / "scripts/check.py").exists()
    assert (
        new / "README.md"
    ).read_bytes() == b"Run `python scripts/check/check.py`.\r\nThen look.\r\n"  # its line ends stay
    assert (new / "naïve/ünïcode name.txt").read_text() == "x"
    assert ask(shop, "rev-parse", "gmst-tidy-1^") == ask(shop, "rev-parse", "main")
    changed = ask(shop, "diff", "--name-status", "--no-renames", "main", "gmst-tidy-1").split("\n")
    assert changed == ["M\tREADME.md", "D\tscripts/check.py", "A\tscripts/check/check.py", "M\ttests/test_it.py"]
    assert work.load("tried")["verdict"] == "ready" and "said" not in work.load("tried")


def test_what_you_work_in_stays_as_it_is(shop):
    (shop / "scripts/other.py").write_text("print(2)  # not committed\n")
    (shop / "new.txt").write_text("new")
    (shop / "README.md").write_text("staged")
    ask(shop, "add", "README.md")
    hook = shop / ".git/hooks/post-checkout"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\necho x > hooked.txt\n")
    hook.chmod(0o755)
    before = everything(shop)
    assert go(shop)["verdict"] == "ready"
    assert everything(shop) == before
    assert not list(shop.parent.rglob("hooked.txt"))
    assert (shop.parent / "shop-tidy-1/scripts/other.py").read_text() == "print(1)\n"  # what was committed, and no more


@pytest.mark.parametrize(
    "setting",
    [
        '[filter "a"]\n\tsmudge = touch ran; cat\n',
        '[filter "a"] process = touch ran\n',
        '[filter "a"]\n\tSmudge = \\\ntouch ran\n',
        '[filter "a"]\n\tclean = touch ran; cat\n',
        '[filter "a"]\n# a note \\\n\tsmudge = touch ran; cat\n',
        '[filter "a"]\n\tx = a\\\\\n\tsmudge = touch ran; cat\n',
        '[filter "lfs"]\n\tsmudge = "git-lfs smudge -- %f; touch ran"\n',
        '[lfs "extension.a"]\n\tsmudge = touch ran\n',
        '[lfs "customtransfer.a"]\n\tpath = touch\n',
        "[lfs]\n\tstandalonetransferagent = a\n",
        "[include]\n\tpath = more\n",
        '[includeIf "onbranch:gmst-tidy-1"]\n\tpath = more\n',
        '[hook "a"]\n\tcommand = touch ran\n\tevent = post-checkout\n',
    ],
)
def test_what_a_repository_wants_to_start_by_itself(shop, setting):
    (shop / ".gitattributes").write_text("* filter=a\n")
    ask(shop, "add", "-A")
    ask(shop, "commit", "-qm", "two")
    with open(shop / ".git/config", "a", newline="") as f:
        f.write(setting)
    with pytest.raises(ValueError, match="Nobody picked that|lead git"):
        go(shop)
    assert "shop-tidy-1" not in os.listdir(shop.parent) and not list(shop.parent.rglob("ran"))


def test_git_lfs_is_no_reason_to_stop(shop):
    ask(shop, "config", "filter.lfs.smudge", "git-lfs smudge -- %f")
    ask(shop, "config", "filter.lfs.process", "git-lfs filter-process")
    ask(shop, "config", "lfs.repositoryformatversion", "0")
    ask(shop, "config", "lfs.https://example.org/a.git/info/lfs.access", "basic")
    assert go(shop, picked=())["verdict"] == "untested"


def test_no_setting_is_added(shop):
    ask(shop, "config", "worktree.useRelativePaths", "true")
    before = everything(shop)
    go(shop, picked=())
    assert everything(shop) == before


def test_a_command_that_reaches_the_settings(tmp_path, monkeypatch):
    """What is set up in a worktree can write into the settings that all of them share. That is said."""
    got = go(
        script(
            tmp_path,
            monkeypatch,
            "import subprocess\nsubprocess.run(['git', 'config', 'core.hooksPath', 'x'], check=True)\nsys.exit(os.environ['HUSKY'] != '0')\n",
        )
    )
    assert got["verdict"] == "ready" and got["changed"] == ["settings"] == work.load("tried")["changed"]


def test_nothing_is_installed_in_the_python_of_the_person(tmp_path, monkeypatch):
    monkeypatch.setenv("VIRTUAL_ENV", "mine")
    assert "VIRTUAL_ENV" not in branch._around()
    first = {"steps": [["python", "-m", "pip", "--version"]], "folder": "", "say": "pip"}
    got = go(make(tmp_path / "shop", FILES, monkeypatch, TEST | {"first": first}))
    assert got["steps"][0]["before"] == "missing" and got["verdict"] == "unsure"


def test_a_folder_that_went_away(shop):
    ask(shop, "worktree", "add", "-q", "--detach", str(shop.parent / "shop-tidy-1"))
    (shop.parent / "shop-tidy-1").rename(shop.parent / "elsewhere")
    assert go(shop, picked=())["branch"] == "gmst-tidy-2"


def test_a_test_that_works_once(tmp_path, monkeypatch):
    got = go(script(tmp_path, monkeypatch, "os.mkdir('out')\n"))
    assert got["verdict"] == "unsure" and "also without the change" in got["why"]
    assert ask(tmp_path / "shop-tidy-1", "rev-parse", "--abbrev-ref", "HEAD") == "gmst-tidy-1"


@pytest.mark.parametrize("kind", ["sha256", "detached", "sparse", "autocrlf"])
def test_other_kinds_of_repositories(tmp_path, monkeypatch, kind):
    shop = tmp_path / "shop"
    if kind == "sha256":
        shop.mkdir()
        ask(shop, "init", "-q", "-b", "main", "--object-format=sha256")
        ask(shop, "config", "core.autocrlf", "false")
    make(shop, FILES, monkeypatch)
    for words in {
        "detached": [("switch", "-q", "--detach")],
        "sparse": [("sparse-checkout", "set", "scripts", "data", "tests")],
        "autocrlf": [("config", "core.autocrlf", "true")],
    }.get(kind, []):
        ask(shop, *words)
    before = everything(shop)
    got = go(shop)
    assert got["verdict"] == "ready" and got["changed"] == [] and everything(shop) == before
    assert sorted(ask(shop, "diff", "--name-only", "--no-renames", "HEAD", "gmst-tidy-1").split()) == [
        "README.md",
        "scripts/check.py",
        "scripts/check/check.py",
        "tests/test_it.py",
    ]


@pytest.mark.parametrize("sign", ['"', "\u201c", "\u201d", "\u201e", "$", "`", "%", "!", "\n", ";", "&"])
def test_no_command_for_a_path_that_a_terminal_reads_otherwise(sign):
    assert branch.shows("C:\\my code (1)\\naïve-tidy-1") == 'git -C "C:\\my code (1)\\naïve-tidy-1" show'
    assert branch.shows(f"/code/a{sign}b") == ""


def test_from_a_worktree(shop):
    """A person may work in a worktree of their own. The branch is made from that one, and both stay as they are."""
    other = shop.parent / "other"
    ask(shop, "worktree", "add", "-q", "-b", "side", str(other))
    before = everything(shop)
    got = go(other)
    assert (
        got["verdict"] == "ready" and os.path.basename(got["folder"]) == "other-tidy-1" and everything(shop) == before
    )
    assert ask(other, "status", "--porcelain") == "" and ask(other, "rev-parse", "--abbrev-ref", "HEAD") == "side"


def test_a_script_that_may_be_run_still_may(shop):
    ask(shop, "update-index", "--chmod=+x", "scripts/check.py")
    ask(shop, "commit", "-qm", "two")
    go(shop, picked=())
    assert ask(shop, "ls-tree", "gmst-tidy-1", "scripts/check/check.py").startswith("100755 ")


def test_links_and_repositories_inside_stay(shop):
    link = ask(shop, "hash-object", "-w", "--stdin", given=b"data/x.txt")
    ask(shop, "update-index", "--add", "--cacheinfo", f"120000,{link},a-link")
    ask(shop, "update-index", "--add", "--cacheinfo", f"160000,{'1' * 40},inside")
    ask(shop, "commit", "-qm", "two")
    go(shop, picked=())
    for path in ("a-link", "inside"):
        assert ask(shop, "ls-tree", "gmst-tidy-1", path) == ask(shop, "ls-tree", "main", path) != ""


def test_a_name_in_other_letters_stays(shop):
    blob = ask(shop, "hash-object", "-w", "--stdin", given=b"x")
    tree = (
        subprocess.run(["git", "-C", str(shop), "ls-tree", "-z", "HEAD"], capture_output=True, check=True).stdout
        + b"100644 blob "
        + blob.encode()
        + b"\tcaf\xe9.txt\0"
    )
    at = ask(shop, "commit-tree", "-p", "HEAD", "-m", "two", ask(shop, "mktree", "-z", given=tree))
    new = branch.make(str(shop), at, MOVES, {}, "x")
    assert (
        b"\tcaf\xe9.txt\0"
        in subprocess.run(["git", "-C", str(shop), "ls-tree", "-z", new], capture_output=True, check=True).stdout
    )


def test_names_that_are_taken(shop):
    ask(shop, "branch", "gmst-tidy-1")
    (shop.parent / "shop-tidy-2").mkdir()
    (shop.parent / "shop-tidy-2/mine.txt").write_text("mine")
    was = ask(shop, "rev-parse", "gmst-tidy-1")
    got = go(shop, picked=())
    assert (os.path.basename(got["folder"]), got["branch"], got["verdict"]) == (
        "shop-tidy-3",
        "gmst-tidy-3",
        "untested",
    )
    assert ask(shop, "rev-parse", "gmst-tidy-1") == was and os.listdir(shop.parent / "shop-tidy-2") == ["mine.txt"]
    assert go(shop, picked=())["branch"] == "gmst-tidy-4"


def script(tmp_path, monkeypatch, code):
    """A project whose test is this code. In it, new says whether the script has moved, in a way that does not name it."""
    return make(
        tmp_path / "shop",
        FILES | {"go.py": "import os, sys, time\nnew = 'k/c' in open('README.md').read()\n" + code},
        monkeypatch,
        TEST | {"command": ["python", "go.py"]},
    )


def test_broke(tmp_path, monkeypatch):
    got = go(script(tmp_path, monkeypatch, "print('no such thing')\nsys.exit(3 if new else 0)\n"))
    assert got["verdict"] == "broke" and "no such thing" in got["said"][0] and got["branch"]


def test_a_test_that_failed_before_cannot_tell(tmp_path, monkeypatch):
    got = go(script(tmp_path, monkeypatch, "sys.exit(0 if new else 'red')\n"))
    assert got["verdict"] == "unsure" and "did not pass before" in got["why"] and got["said"] == ["red"]


def test_a_test_that_changes_its_mind_cannot_tell(tmp_path, monkeypatch):
    got = go(
        script(
            tmp_path,
            monkeypatch,
            "if new and not os.path.exists('mark'):\n    open('mark', 'x').close()\n    sys.exit(1)\n",
        )
    )
    assert got["verdict"] == "unsure" and got["steps"][0]["after"] == "shaky"


def test_what_a_build_left_behind(tmp_path, monkeypatch):
    got = go(
        script(
            tmp_path,
            monkeypatch,
            "os.makedirs('dist/scripts', exist_ok=True)\nopen('dist/scripts/check.js', 'a').close()\n",
        )
    )
    assert got["verdict"] == "unsure" and "dist/scripts/check.js" in got["why"]


def test_a_test_that_changes_a_file(tmp_path, monkeypatch):
    got = go(script(tmp_path, monkeypatch, "f = open('README.md', 'a')\nf.write('x')\n"))
    assert got["verdict"] == "unsure" and "changed files" in got["why"]
    assert (tmp_path / "shop-tidy-1/README.md").read_text().endswith("x")  # nothing was forced


def test_the_set_up(tmp_path, monkeypatch):
    first = {"steps": [["python", "set-up.py"]], "folder": "", "say": "python set-up.py"}
    test = TEST | {"command": ["python", "go.py"], "first": first}
    shop = make(
        tmp_path / "shop",
        FILES | {"set-up.py": "open('ready', 'w').close()\n", "go.py": "open('ready').close()\n"},
        monkeypatch,
        test,
    )
    got = go(shop)
    assert got["verdict"] == "ready" and [s["setup"] for s in got["steps"]] == [True, False]
    assert go(shop, setup=False)["verdict"] == "unsure"
    monkeypatch.setattr(
        branch,
        "offers",
        lambda repo, at: [test | {"first": first | {"steps": [["python", "-c", "raise SystemExit('no net')"]]}}],
    )
    got = go(shop)
    assert (
        got["verdict"] == "unsure"
        and "could not be set up" in got["why"]
        and got["said"][0] == "no net"
        and got["steps"][1]["before"] == ""
    )


def test_stop(tmp_path, monkeypatch):
    shop = script(tmp_path, monkeypatch, "open('on', 'w').close()\ntime.sleep(60)\n")
    began = time.time()
    with pytest.raises(scan.Cancelled):
        go(shop, cancelled=lambda: (tmp_path / "shop-tidy-1/on").exists())
    assert time.time() - began < 30
    assert (
        work.load("tried")["verdict"] == "stopped"
        and work.load("tried")["branch"] == ""
        and "gmst-tidy" not in ask(shop, "branch")
    )


def gone(pid):
    if os.name != "nt":
        return subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()[
            :1
        ] in ("", "Z")
    import ctypes

    k = ctypes.windll.kernel32
    k.OpenProcess.restype = ctypes.c_void_p
    handle, code = ctypes.c_void_p(k.OpenProcess(0x1000, False, pid)), ctypes.c_ulong()
    ended = not handle or bool(k.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value != 259
    if handle:
        k.CloseHandle(handle)
    return ended


@pytest.mark.parametrize("wait", [True, False])
def test_all_that_a_test_started_ends(tmp_path, wait):
    """Also a server that a test forgot, and one that keeps the test from ending."""
    (tmp_path / "go.py").write_text(
        f"import subprocess, sys, time\np = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\nprint(p.pid, flush=True)\nif {wait}:\n    time.sleep(60)\n"
    )
    began = time.time()
    state, said = branch._run(["python", "go.py"], str(tmp_path), longest=4)
    assert state == ("slow" if wait else "passed") and time.time() - began < 20
    for _ in range(50):
        if gone(int(said)):
            break
        time.sleep(0.1)
    assert gone(int(said))


def test_what_it_said_is_short_and_plain(tmp_path):
    (tmp_path / "go.py").write_text(
        "import sys\nfor i in range(5000):\n    print('line', i)\nprint('\\x1b[31mred\\x1b[0m\\x07')\nsys.exit(1)\n"
    )
    state, said = branch._run(["python", "go.py"], str(tmp_path))
    assert state == "failed" and said.count("\n") == 39 and said.endswith("\nred\ufffd")


def test_only_what_the_project_has_can_run(shop):
    repos = [{"path": str(shop), "version": "HEAD"}]
    with pytest.raises(ValueError, match="Make a plan first"):
        branch.attempt(repos, str(shop), [])
    with pytest.raises(ValueError, match="not one of the commands"):
        go(shop, picked=["echo mine"])
    with pytest.raises(ValueError, match="Make a plan first"):
        branch.attempt([], str(shop), [])
    assert "shop-tidy-1" not in os.listdir(shop.parent)


def test_a_plan_that_is_old(shop):
    repos = [{"path": str(shop), "version": "HEAD"}]
    tidy.look(repos, str(shop), MOVES)
    ask(shop, "commit", "-qm", "two", "--allow-empty")
    with pytest.raises(ValueError, match="Something newer"):
        branch.attempt(repos, str(shop), [])


def test_a_program_in_the_project_is_not_the_program(tmp_path, monkeypatch):
    for name in ("npm", "npm.exe", "npm.cmd"):
        (tmp_path / name).write_text("x")
        (tmp_path / name).chmod(0o755)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", os.pathsep.join([".", "", str(tmp_path)]))
    assert branch._run(["npm", "ci"], str(tmp_path)) == ("missing", "npm was not found on this computer.")


def test_who_never_told_git_a_name(shop, monkeypatch, tmp_path):
    for k in ("HOME", "USERPROFILE", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(k, str(tmp_path / "nobody"))
    ask(shop, "config", "user.useConfigOnly", "true")
    go(shop, picked=())
    assert "GetMyShitTogether" in ask(shop, "log", "-1", "--format=%an <%ae>", "gmst-tidy-1")


# ---- which commands a project has ----


def found(tmp_path, files):
    at = commit(tmp_path / "it", files)
    return {
        (o["folder"], o["say"]): (o["on"], o["first"] and (o["first"]["folder"], o["first"]["say"]))
        for o in branch.offers(str(tmp_path / "it"), at)
    }


@pytest.mark.parametrize(
    "lock, program, first",
    [
        ("package-lock.json", "npm", "npm ci"),
        ("pnpm-lock.yaml", "pnpm", "pnpm install --frozen-lockfile"),
        ("yarn.lock", "yarn", "yarn install --frozen-lockfile"),
        ("bun.lock", "bun", "bun install --frozen-lockfile"),
        ("nothing", "npm", "npm install"),
    ],
)
def test_javascript(tmp_path, lock, program, first):
    scripts = '{"scripts": {"test": "vitest", "test:watch": "x", "typecheck": "tsc", "lint": "x", "lint:fix": "x", "deploy": "x", "test & calc": "x", "start": "x", "build:prod": "x"}, "devDependencies": {"a": "1"}}'
    assert found(tmp_path, {"package.json": scripts, lock: ""}) == {
        ("", f"{program} run test"): (True, ("", first)),
        ("", f"{program} run typecheck"): (True, ("", first)),
        ("", f"{program} run lint"): (False, ("", first)),
    }


def test_a_workspace_is_set_up_at_its_top(tmp_path):
    got = found(
        tmp_path,
        {
            "package.json": '{"scripts": {"test": "echo \\"Error: no test specified\\" && exit 1"}}',
            "pnpm-lock.yaml": "",
            "web/package.json": '{"scripts": {"test": "x"}}',
            "node_modules/a/package.json": '{"scripts": {"test": "x"}}',
            "bad/package.json": "{",
            "worse/package.json": '{"scripts": []}',
            "list/package.json": "[]",
        },
    )
    assert got == {("web", "pnpm run test"): (True, ("", "pnpm install --frozen-lockfile"))}


@pytest.mark.parametrize(
    "files, say, first",
    [
        ({"uv.lock": "", "pyproject.toml": ""}, "uv run pytest", "uv sync"),
        ({"poetry.lock": "", "pyproject.toml": ""}, "poetry run pytest", "poetry install"),
        (
            {"requirements.txt": "", "requirements-dev.txt": "", "requirements-gpu.txt": ""},
            "python -m pytest",
            "python -m venv .venv && python -m pip install --quiet -r requirements-dev.txt -r requirements.txt pytest",
        ),
        (
            {"pyproject.toml": "[project]\nname='a'\n[project.optional-dependencies]\ntest=['x']\ngpu=['y']"},
            "python -m pytest",
            "python -m venv .venv && python -m pip install --quiet -e .[test] pytest",
        ),
        (
            {"pyproject.toml": "[broken"},
            "python -m pytest",
            "python -m venv .venv && python -m pip install --quiet pytest",
        ),
        ({}, "python -m pytest", "python -m venv .venv && python -m pip install --quiet pytest"),
    ],
)
def test_python(tmp_path, files, say, first):
    assert found(tmp_path, files | {"tests/test_a.py": ""}) == {("", say): (True, ("", first))}


def test_other_languages(tmp_path):
    got = found(
        tmp_path,
        {
            "go.mod": "",
            "Cargo.toml": "",
            "app/pubspec.yaml": "dependencies:\n  flutter:\n    sdk: flutter\n",
            "app/test/a_test.dart": "",
            "Makefile": "test: a\n\tx\ntest_all:\ncheck := 1\nlint:\n",
            "shop.sln": "",
            "composer.json": '{"scripts": {"test": "x"}}',
            "deno.json": '{"tasks": {"test": "x"}}',
        },
    )
    assert {k: v[0] for k, v in got.items()} == {
        ("", "go test ./..."): True,
        ("", "cargo test"): True,
        ("", "dotnet test"): True,
        ("", "deno task test"): True,
        ("", "composer run-script test"): True,
        ("", "make test"): False,
        ("", "make lint"): False,
        ("app", "flutter test"): False,
    }
    assert found(tmp_path / "b", {"a.txt": ""}) == {}


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows has these")
def test_a_command_file_of_windows_runs(tmp_path, monkeypatch):
    tools = tmp_path / "Program Files"
    tools.mkdir()
    (tools / "npm.cmd").write_text('@echo off\r\nif not "%2"=="test" exit /b 1\r\n')
    monkeypatch.setenv("PATH", str(tools))
    assert branch._run(["npm", "run", "test"], str(tmp_path))[0] == "passed"


# ---- on the command line and on the page ----


def test_the_command_line(shop, monkeypatch, capsys):
    move = [f"{a}={b}" for a, b in MOVES.items()]
    assert cli.main(["tidy", str(shop), "--move", *move]) == 0
    assert "1: - Run `python scripts/check.py`.\n" in capsys.readouterr().out  # each on a line of its own
    assert cli.main(["tidy", str(shop), "--move", *move, "--try", "--run", "echo mine"]) == 2
    monkeypatch.setattr(code_cli, "sure", lambda *a: False)
    assert cli.main(["tidy", str(shop), "--move", *move, "--try"]) == 0
    assert os.listdir(shop.parent).count("shop-tidy-1") == 0  # nobody said yes
    monkeypatch.setattr(code_cli, "sure", lambda *a: True)
    capsys.readouterr()
    assert cli.main(["tidy", str(shop), "--move", *move, "--try"]) == 0
    out = capsys.readouterr().out
    assert "\nREADY TO LOOK AT: " in out and "\n  branch gmst-tidy-1 in " in out and "\ufffd" not in out
    assert cli.main(["tidy", str(shop), "--move", *move, "--try", "--no-run"]) == 0
    assert "\nNOT TESTED: " in capsys.readouterr().out


def test_a_program_says_yes_to_what_it_was_shown(shop, capsys):
    """Without a terminal: the plan has an id, only that id makes the branch, and --json gives nothing else than what came of it."""
    of = ["tidy", str(shop), "--move", *[f"{a}={b}" for a, b in MOVES.items()], "--json"]
    assert cli.main([*of, "--no-run"]) == 0
    plan = json.loads(capsys.readouterr().out)["id"]
    assert cli.main(of) == 0
    assert json.loads(capsys.readouterr().out)["id"] != plan  # a yes to it would be a yes to the tests too
    assert cli.main([*of, "--no-run", "--try", "--yes", "another"]) == 2
    assert capsys.readouterr().out == "" and not (shop.parent / "shop-tidy-1").exists()
    assert cli.main([*of, "--no-run", "--try"]) == 2 and capsys.readouterr().out == ""  # nobody said yes
    assert cli.main([*of, "--no-run", "--try", "--yes", plan]) == 0
    got = json.loads(capsys.readouterr().out)
    assert got["verdict"] == "untested" and Path(got["folder"]).is_dir()
    with pytest.raises(SystemExit):
        cli.main([*of, "--yes", plan])


def test_the_page(shop):
    app = server.App()
    with pytest.raises(ValueError, match="Make a plan first"):
        app.get_try({})
    work.save("repos", [{"path": str(shop), "version": "HEAD", "on": True}])
    tidy.look(app._repos(), str(shop), MOVES)
    assert app.get_try({})["runs"] == [{k: TEST[k] for k in ("id", "say", "folder", "on", "first")}]
    app.post_try({"repo": str(shop), "runs": [TEST["id"]]})
    until = time.time() + 40
    while app.job["state"] == "running" and time.time() < until:
        time.sleep(0.05)
    got = app.get_tidy({})
    assert (
        app.job["state"] == "done"
        and (got["tried"]["verdict"], got["tried"]["plan"]) == ("ready", got["found"]["at"])
        and got["tried"]["said"] == [""]
    )
    assert "said" not in server.App().get_tidy({})["tried"]  # another start of the tool does not know it any more
