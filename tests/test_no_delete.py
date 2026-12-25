"""The promise: this tool deletes nothing. Checked on the source itself."""

import ast
from pathlib import Path

import pytest

from gmst import git

SOURCE = Path(__file__).parent.parent / "gmst"
DELETES = {"remove", "unlink", "rmdir", "removedirs", "rmtree", "truncate", "replace_file", "DeleteFileW",
           "RemoveDirectoryW", "MoveFileExW", "SHFileOperationW", "send2trash", "copyfile", "copytree", "copy2"}
CHANGES = {"rename", "renames", "move", "mkdir", "makedirs", "symlink", "link", "write_text", "write_bytes",
           "touch", "chmod", "utime", "renameat2", "renamex_np", "system", "popen", "Popen", "startfile",
           "ShellExecuteExW", "ShellExecuteW", "CreateProcessW", "WinExec", "WriteFile"}
# Every place allowed to change anything on disk, and how.
ALLOWED = {("mover.py", "rename"), ("mover.py", "mkdir"), ("mover.py", "renameat2"), ("mover.py", "renamex_np"),
           ("paths.py", "mkdir"),  # the tool's own folder
           ("table.py", "ShellExecuteExW"),  # starts the helper that reads the list of a drive
           ("git.py", "Popen")}  # asks git a question, see the test at the end
STARTS = {"git.py"}  # the one file that may bring in subprocess


def offences(code: str, file: str) -> list[str]:
    out = []
    for node in ast.walk(ast.parse(code)):
        name = node.attr if isinstance(node, ast.Attribute) else node.id if isinstance(node, ast.Name) else None
        if name == "system" and isinstance(node, ast.Name):
            continue  # a variable, not os.system
        if name in DELETES or (name in CHANGES and (file, name) not in ALLOWED):
            out.append(f"{file}:{node.lineno} {name}")
        if isinstance(node, ast.Attribute) and name == "replace" and isinstance(node.value, ast.Name) \
                and node.value.id == "os":
            out.append(f"{file}:{node.lineno} os.replace")
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] + [getattr(node, "module", None) or ""]
            if "send2trash" in names or "subprocess" in names and file not in STARTS or (DELETES | {"rename", "replace"}) & set(names):
                out.append(f"{file}:{node.lineno} import")
        if isinstance(node, ast.Call) and name is None:
            fn = node.func
            called = fn.id if isinstance(fn, ast.Name) else fn.attr if isinstance(fn, ast.Attribute) else ""
            if called == "open":
                mode = [a.value for a in node.args[1:2] if isinstance(a, ast.Constant)] + \
                       [k.value.value for k in node.keywords if k.arg == "mode" and isinstance(k.value, ast.Constant)]
                if any(isinstance(m, str) and set(m) & set("wa+") for m in mode):
                    out.append(f"{file}:{node.lineno} open for writing over a file")
    return out


def test_source_has_no_way_to_delete():
    files = list(SOURCE.rglob("*.py"))
    assert len(files) > 8
    assert [o for f in files for o in offences(f.read_text("utf-8"), f.name)] == []


@pytest.mark.parametrize("bad", [
    "import os\nos.remove('x')", "p.unlink()", "import shutil\nshutil.rmtree('x')", "import os\nos.replace('a','b')",
    "import shutil\nshutil.move('a','b')", "open('x','w')", "open('x', mode='a')", "from os import remove",
    "import subprocess", "p.rename('b')",
])
def test_the_check_itself_catches(bad):
    assert offences(bad, "other.py")


def test_git_is_only_asked_questions():
    """git.py starts one program, in one place, and only with a question that changes nothing."""
    tree = ast.parse((SOURCE / "git.py").read_text("utf-8"))
    used = [n for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "subprocess"]
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func in used]
    assert [c.func.attr for c in calls] == ["Popen"]
    assert {n.attr for n in used} == {"Popen", "PIPE", "DEVNULL"}
    start = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and calls[0] in ast.walk(n))
    assert start.name == "_start" and isinstance(start.body[0], ast.If) and isinstance(start.body[0].body[0], ast.Raise)
    assert git.ASKS == {"rev-parse", "ls-tree", "cat-file", "log", "for-each-ref"}


@pytest.mark.parametrize("ask", ["rm", "clean", "checkout", "reset", "gc", "config", "-c", "stash", "update-ref"])
def test_git_refuses_everything_else(ask, tmp_path):
    with pytest.raises(ValueError):
        git.ask(str(tmp_path), ask)
