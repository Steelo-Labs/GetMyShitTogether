"""The draft that takes unused code out. Every patch here is put in place by git itself, in a made-up repository."""

import json
import subprocess

import pytest

from gmst import drop, git, unused

GIT = ["git", "-c", "user.name=a", "-c", "user.email=a@b.c", "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false"]
START = {"package.json": json.dumps({"name": "garden", "main": "src/index.ts"})}


def repo(path, files):
    path.mkdir()
    subprocess.run([*GIT, "init", "-q"], cwd=path, check=True)
    for name, text in files.items():
        (path / name).parent.mkdir(parents=True, exist_ok=True)
        (path / name).write_bytes(text if isinstance(text, bytes) else text.encode())
    subprocess.run([*GIT, "add", "."], cwd=path, check=True)
    subprocess.run([*GIT, "commit", "-qm", "x"], cwd=path, check=True)
    return drop.Version(str(path), git.commit(str(path), "HEAD"))


def idle(v):
    r = unused.Repo()
    for path, ext, text in v.every():
        (r.add if ext in unused.READS else r.other)(path, text, ext)
    return [x | {"also": len(x["with"])} for x in r.look()]


def put(path, got):
    """The files after git put the patch in place."""
    subprocess.run([*GIT, "apply", "--index", "-"], cwd=path, input=got["patch"], check=True)
    return {p.relative_to(path).as_posix(): p.read_bytes().decode() for p in path.rglob("*") if p.is_file() and ".git" not in p.parts}


def gone(tmp_path, files):
    v = repo(tmp_path / "r", files)
    items = idle(v)
    got = drop.draft(v, items)
    return items, got, put(tmp_path / "r", got) if got["patch"] else files


def test_a_function_goes_with_its_comment_what_only_it_used_and_the_import(tmp_path):
    _, got, now = gone(tmp_path, START | {
        "src/index.ts": "import { water } from './beds';\nwater();\n",
        "src/beds.ts": "import { cut, join } from './tools';\n\n// Waters.\nexport function water() { join(); }\n\n/**\n * Mows.\n */\nexport function mow() {\n  rake(cut());\n}\n\nfunction rake(x) {\n  return x;\n}\n\nexport const pots = water();\n",
        "src/tools.ts": "export function cut() {}\nexport function join() {}\n"})
    assert got["out"] == [] and now["src/beds.ts"] == "import { join } from './tools';\n\n// Waters.\nexport function water() { join(); }\n"[:-1] + "\n" and now["src/tools.ts"] == "export function join() {}\n"


def test_the_line_that_hands_it_on_goes_too(tmp_path):
    _, got, now = gone(tmp_path, {"package.json": '{"name": "garden", "private": true}', "src/main.ts": "import { water } from './all';\nwater();\n", "src/all.ts": "import { mow } from './beds';\nexport { water } from './beds';\n",
                                  "src/beds.ts": "export function water() {}\nexport function mow() {}\n"})
    assert got["out"] == [] and now["src/all.ts"] == "export { water } from './beds';\n" and now["src/beds.ts"] == "export function water() {}\n"


def test_a_whole_file_goes(tmp_path):
    _, got, now = gone(tmp_path, START | {"src/index.ts": "a();\n", "src/my old.ts": "export const a = 1;"})
    assert got["files"] == 1 and "src/my old.ts" not in now and b"No newline at end of file" in got["patch"]


def test_lines_that_end_like_windows_stay_so(tmp_path):
    _, _, now = gone(tmp_path, {"app/main.py": "from app.beds import water\r\nwater()\r\n", "app/__init__.py": "", "app/beds.py": "import os\r\nimport re\r\n\r\n\r\ndef water():\r\n    return os.sep\r\n\r\n\r\ndef mow():\r\n    return re.escape('a')\r\n"})
    assert now["app/beds.py"] == "import os\r\n\r\n\r\ndef water():\r\n    return os.sep\r\n"


def test_a_file_without_a_last_line_end(tmp_path):
    _, _, now = gone(tmp_path, START | {"src/index.ts": "import { water } from './beds';\nwater();\n", "src/beds.ts": "export function mow() {}\n\nexport function water() {}"})
    assert now["src/beds.ts"] == "export function water() {}"


@pytest.mark.parametrize(("beds", "why"), [
    ("export function water() {}\n// eslint-disable-next-line\nexport function mow() {}\n", "comment above"),
    ("export function water() {}\nexport function mow() {} export const pots = 1;\n", "shares a line"),
])
def test_what_is_not_sure_stays_out_and_says_why(tmp_path, beds, why):
    items, got, _ = gone(tmp_path, START | {"src/index.ts": "import { water } from './beds';\nwater();\n", "src/beds.ts": beds})
    assert items and got["in"] == [] and got["patch"] == b"" and why in got["out"][0][1]


def test_where_else_it_is_named(tmp_path):
    v = repo(tmp_path / "r", START | {"src/index.ts": "import { water } from './beds';\nwater();\n", "src/beds.ts": "export function water() {}\n// mow comes later\nexport function mow() {\n  mow;\n}\n", "README.md": "Call mow() first.\n",
                                      "src/other.ts": "const mow = 1;\nstart(mow);\n", "tests/a.test.ts": "it('mow', () => {});\n", "a.yml": "run: mow\n"})
    [x] = [x for x in idle(v) if x["name"] == "mow"]
    [some], big = drop.named(v, [x])
    assert big == 0 and sorted((m["path"], m["line"], m["what"]) for m in some) == [("README.md", 1, "document"), ("a.yml", 1, "setting"), ("src/beds.ts", 2, "comment"), ("src/other.ts", 1, "other"), ("src/other.ts", 2, "other"), ("tests/a.test.ts", 1, "test")]
