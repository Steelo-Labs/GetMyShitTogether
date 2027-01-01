"""The promise: this tool deletes nothing. Checked on the source itself."""

import ast
from pathlib import Path

import pytest

from gmst import branch, git, tried

SOURCE = Path(__file__).parent.parent / "gmst"
DELETES = {
    "remove",
    "unlink",
    "rmdir",
    "removedirs",
    "rmtree",
    "truncate",
    "replace_file",
    "DeleteFileW",
    "RemoveDirectoryW",
    "MoveFileExW",
    "SHFileOperationW",
    "send2trash",
    "copyfile",
    "copytree",
    "copy2",
    "copyfileobj",
    "copymode",
    "extractall",
    "ftruncate",
    "O_TRUNC",
    "O_WRONLY",
    "O_RDWR",
    "O_APPEND",
}
CHANGES = {
    "rename",
    "renames",
    "move",
    "mkdir",
    "makedirs",
    "symlink",
    "link",
    "write_text",
    "write_bytes",
    "touch",
    "chmod",
    "utime",
    "renameat2",
    "renamex_np",
    "system",
    "popen",
    "Popen",
    "startfile",
    "ShellExecuteExW",
    "ShellExecuteW",
    "CreateProcessW",
    "WinExec",
    "WriteFile",
}
# Every place allowed to change anything on disk, and how.
ALLOWED = {
    ("mover.py", "rename"),
    ("mover.py", "mkdir"),
    ("mover.py", "renameat2"),
    ("mover.py", "renamex_np"),
    ("paths.py", "mkdir"),  # the tool's own folder
    ("table.py", "ShellExecuteExW"),  # starts the helper that reads the list of a drive
    ("git.py", "Popen"),  # asks git a question, see the tests at the end
    ("tried.py", "Popen"),  # tries functions that can only work something out, see the tests at the end
    ("branch.py", "Popen"),
}  # writes a new branch in a new folder, and runs the project's own tests there, see the tests at the end
OPENS = {
    ("alike.py", "Image"),
    ("extract.py", "z"),
    ("server.py", "webbrowser"),
}  # a picture, a page in a zip file, the browser: all take something else than a mode
STARTS = {"git.py", "branch.py", "tried.py"}  # the three files that may bring in subprocess


def _in_memory(tree: ast.AST) -> set[int]:
    """The calls that save to a name which, in that function, is a file in memory and never anything else."""
    fine = set()
    for f in (f for f in ast.walk(tree) if isinstance(f, ast.FunctionDef)):
        every = list(ast.walk(f))
        made = [n.id for n in every if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)]
        made += [n.arg for n in every if isinstance(n, ast.arg)]
        memory = {
            n.targets[0].id
            for n in every
            if isinstance(n, ast.Assign)
            and isinstance(n.targets[0], ast.Name)
            and ast.unparse(n.value) == "io.BytesIO()"
            and made.count(n.targets[0].id) == 1
        }
        fine |= {
            id(n)
            for n in every
            if isinstance(n, ast.Call) and n.args and isinstance(n.args[0], ast.Name) and n.args[0].id in memory
        }
    return fine


def offences(code: str, file: str) -> list[str]:
    out, tree = [], ast.parse(code)
    memory = _in_memory(tree)
    for node in ast.walk(tree):
        name = node.attr if isinstance(node, ast.Attribute) else node.id if isinstance(node, ast.Name) else None
        if name == "system" and isinstance(node, ast.Name):
            continue  # a variable, not os.system
        if name in DELETES or (name in CHANGES and (file, name) not in ALLOWED):
            out.append(f"{file}:{node.lineno} {name}")
        if (
            isinstance(node, ast.Attribute)
            and name == "replace"
            and isinstance(node.value, ast.Name)
            and node.value.id == "os"
        ):
            out.append(f"{file}:{node.lineno} os.replace")
        if (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == "shutil"
            and name != "disk_usage"
        ):
            out.append(f"{file}:{node.lineno} shutil.{name}")
        if isinstance(node, ast.Import) and any(
            a.asname and a.name in ("os", "shutil", "subprocess") for a in node.names
        ):
            out.append(f"{file}:{node.lineno} a module by another name, which the rest here would not see")
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] + [getattr(node, "module", None) or ""]
            if (
                "send2trash" in names
                or "subprocess" in names
                and file not in STARTS
                or (DELETES | {"rename", "replace"}) & set(names)
            ):
                out.append(f"{file}:{node.lineno} import")
        if isinstance(node, ast.Call) and name is None:
            fn = node.func
            called = fn.id if isinstance(fn, ast.Name) else fn.attr if isinstance(fn, ast.Attribute) else ""
            owner = fn.value.id if isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name) else None
            if called == "open" and (file, owner) not in OPENS:
                given = node.args[0 if isinstance(fn, ast.Attribute) else 1 :][:1] + [
                    k.value for k in node.keywords if k.arg == "mode"
                ]
                if any(
                    not isinstance(m, ast.Constant) or isinstance(m.value, str) and set(m.value) & set("wa+")
                    for m in given
                ):
                    out.append(f"{file}:{node.lineno} open for writing over a file, or nobody knows how")
            if called == "open" and any(k.arg is None for k in node.keywords):
                out.append(f"{file}:{node.lineno} open, and nobody knows how")
            if called in ("ZipFile", "TarFile") and (
                len(node.args) > 1 or any(k.arg != "metadata_encoding" for k in node.keywords)
            ):
                out.append(f"{file}:{node.lineno} an archive that is written")
            if called == "save" and isinstance(fn, ast.Attribute) and owner != "work" and id(node) not in memory:
                out.append(f"{file}:{node.lineno} a picture that is written")
            if called == "replace" and isinstance(fn, ast.Attribute) and len(node.args) == 1 and not node.keywords:
                out.append(f"{file}:{node.lineno} a file put over another one")  # of a text it takes two
            if (
                called in ("getattr", "vars")
                and node.args
                and isinstance(node.args[0], ast.Name)
                and node.args[0].id in ("os", "shutil", "subprocess")
            ):
                out.append(f"{file}:{node.lineno} a call by a name that is made up")
    return out


def test_source_has_no_way_to_delete():
    files = list(SOURCE.rglob("*.py"))
    assert len(files) > 8
    assert [o for f in files for o in offences(f.read_text("utf-8"), f.name)] == []


@pytest.mark.parametrize(
    "bad",
    [
        "import os\nos.remove('x')",
        "p.unlink()",
        "import shutil\nshutil.rmtree('x')",
        "import os\nos.replace('a','b')",
        "import shutil\nshutil.move('a','b')",
        "open('x','w')",
        "open('x', mode='a')",
        "from os import remove",
        "import subprocess",
        "p.rename('b')",
        "p.open('w')",
        "p.open(mode='r+')",
        "open(p, how)",
        "p.replace(q)",
        "import shutil\nshutil.copy('a','b')",
        "import os\nos.open(p, os.O_TRUNC | os.O_WRONLY)",
        "z.extractall(d)",
        "import os\ngetattr(os, 'rem' + 'ove')(p)",
        "import os as o\no.replace('a', 'b')",
        "import shutil as s\ns.move('a', 'b')",
        "open(p, **how)",
        "zipfile.ZipFile(p, 'w')",
        "zipfile.ZipFile(p, mode='a')",
        "im.save(p)",
        "im.save('a.jpg', 'JPEG')",
        "im.convert('RGB').save(p)",
        "self.im.save(p)",
        "import io\ndef f(im, ps):\n    out = io.BytesIO()\n    for out in ps:\n        im.save(out)",
        "import io\ndef f(im, out):\n    im.save(out)\n    out = io.BytesIO()\n    out = 'a.jpg'",
    ],
)
def test_the_check_itself_catches(bad):
    assert offences(bad, "other.py")


def test_git_is_only_asked_questions():
    """git.py starts one program, in one place, and only with a question that changes nothing."""
    tree = ast.parse((SOURCE / "git.py").read_text("utf-8"))
    used = [
        n
        for n in ast.walk(tree)
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "subprocess"
    ]
    calls = [
        n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func in used
    ]
    assert [c.func.attr for c in calls] == ["Popen"]
    assert {n.attr for n in used} == {"Popen", "PIPE", "DEVNULL"}
    start = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and calls[0] in ast.walk(n))
    assert start.name == "_start" and isinstance(start.body[0], ast.If) and isinstance(start.body[0].body[0], ast.Raise)
    assert git.ASKS == {"rev-parse", "ls-tree", "ls-files", "cat-file", "log", "for-each-ref", "check-ignore"}


@pytest.mark.parametrize("ask", ["rm", "clean", "checkout", "reset", "gc", "config", "-c", "stash", "update-ref"])
def test_git_refuses_everything_else(ask, tmp_path):
    with pytest.raises(ValueError):
        git.ask(str(tmp_path), ask)


def test_only_python_and_node_are_started_to_try_a_function():
    """tried.py starts a program in one place, with its rights off and none of your environment, and asks Node how old it is. test_tried.py has what may run in it."""
    source = (SOURCE / "tried.py").read_text("utf-8")
    tree = ast.parse(source)
    calls = {
        f.name: ast.unparse(n)
        for f in tree.body
        if isinstance(f, ast.FunctionDef)
        for n in ast.walk(f)
        if isinstance(n, ast.Call) and ast.unparse(n.func).startswith("subprocess.")
    }
    assert set(calls) == {"_run", "node"} and source.count("subprocess.Popen(") == source.count("subprocess.run(") == 1
    assert "[*command, str(start)]" in calls["_run"] and "[at, '--version']" in calls["node"]
    assert all("env=_env()" in c for c in calls.values())
    given = [
        ast.unparse(n.value)
        for n in ast.walk(tree)
        if isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) == "command"
    ]
    assert given == ["[at, *_SHUT, '-e', _JS] if js else _python()"]
    assert {"--permission", "--disallow-code-generation-from-strings"} <= set(tried._SHUT)
    assert not [x for x in tried._SHUT if x.startswith("--allow")]  # nothing is given back
    assert not {"PATH", "HOME", "USERPROFILE"} & set(tried._env())


def test_a_branch_is_all_that_git_may_write():
    """branch.py starts programs in two places: git, with nothing but the words of STEPS, and a command of the project in the new folder."""
    tree = ast.parse((SOURCE / "branch.py").read_text("utf-8"))
    functions = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
    used = [
        n.attr
        for n in ast.walk(tree)
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "subprocess"
    ]
    assert (
        set(used) == {"Popen", "PIPE", "DEVNULL", "STDOUT", "TimeoutExpired"} and used.count("Popen") == 4
    )  # three calls, and what _go says it gives

    def callers(name: str) -> list[str]:
        return [
            f.name
            for f in functions
            for n in ast.walk(f)
            if isinstance(n, ast.Call) and name in (getattr(n.func, "id", None), getattr(n.func, "attr", None))
        ]

    assert callers("Popen") == ["_write", "_go", "_go"]  # _go: one for Windows, one for the others
    assert (callers("_go"), callers("_run")) == (["_run"], ["attempt"])
    write = next(f for f in functions if f.name == "_write")
    assert isinstance(write.body[0], ast.If) and isinstance(write.body[0].body[0], ast.Raise)
    some, new, words = "[0-9a-f]{40,64}", "gmst-tidy-[0-9]{1,4}", r"[^-\0][^\0]*"
    assert branch.STEPS == [
        ("config", "--list", "--includes", "--show-scope", "-z"),
        ("hash-object", "-w", "--stdin"),
        ("mktree", "-z", "--batch"),
        ("commit-tree", "-p", some, "-m", words, some),
        ("update-ref", f"refs/heads/{new}", some, "0{40,64}"),
        ("worktree", "add", "--detach", words, some),
        ("switch", "--no-guess", new),
        ("switch", "--detach", some),
    ]
    switched = [
        ast.unparse(n.args[0])
        for n in ast.walk(tree)
        if isinstance(n, ast.Call)
        and getattr(n.func, "id", "") == "_write"
        and getattr(n.args[1], "value", "") == "switch"
    ]
    assert switched == ["folder"] * 4  # never where a person works


A = "a" * 40


@pytest.mark.parametrize(
    "words",
    [
        ("push",),
        ("merge", "main"),
        ("worktree", "remove", "x"),
        ("worktree", "prune"),
        ("worktree", "add", "--force", "x", A),
        ("worktree", "add", "--detach", "--force", A),
        ("switch", "--force", "gmst-tidy-1"),
        ("switch", "--no-guess", "main"),
        ("switch", "--discard-changes", "gmst-tidy-1"),
        ("switch",),
        ("update-ref", "refs/heads/main", A, "0" * 40),
        ("update-ref", "refs/heads/gmst-tidy-1", A, A),
        ("update-ref", "-d", "refs/heads/gmst-tidy-1", A),
        ("update-ref", "refs/heads/gmst-tidy-1", A),
        ("update-ref", "refs/heads/gmst-tidy-1\n", A, "0" * 40),
        ("hash-object", "-w", "--stdin", "x"),
        ("commit-tree", "-p", A, "-m", "-F", A),
        ("reset", "--hard"),
        ("checkout", "."),
        ("clean", "-fd"),
        ("stash",),
        ("gc",),
        ("config", "a", "b"),
        ("config", "--list"),
        ("switch", "--detach", "main"),
        (),
        ("-c", "x"),
    ],
)
def test_git_writes_nothing_else(words, tmp_path, monkeypatch):
    monkeypatch.setattr(branch.subprocess, "Popen", lambda *a, **k: pytest.fail("git was started"))
    with pytest.raises(ValueError, match="is not one of the steps"):
        branch._write(str(tmp_path), *words)
