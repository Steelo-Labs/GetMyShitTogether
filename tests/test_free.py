"""Room on a drive: what tools can make again is found and set aside in one piece, and nothing else ever is."""

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from gmst import cli, free, mess, running
from gmst import paths as P

NOW = int(time.time())
OLD = NOW - 90 * 86400
BIG = os.urandom(1 << 20)


class Shelf:
    """Made-up projects, with all dates long ago."""

    def __init__(self, root: Path):
        self.root = root

    def put(self, path, data=BIG, when=OLD):
        p = self.root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data if isinstance(data, bytes) else data.encode())
        os.utime(p, (when, when))
        return p

    def calm(self, when=OLD):
        for p in sorted(self.root.rglob("*"), reverse=True):
            if not p.is_symlink() and p.stat().st_mtime > NOW - 3600:
                os.utime(p, (when, when))

    def files(self):
        return {
            p.relative_to(self.root).as_posix(): p.read_bytes()
            for p in self.root.rglob("*")
            if p.is_file() and p.relative_to(self.root).parts[0] not in (P.LOG,)
        }


@pytest.fixture
def shelf(tmp_path, monkeypatch):
    root = tmp_path / "drive"
    root.mkdir()
    monkeypatch.setattr(free, "WORTH", 1000)
    monkeypatch.setattr(free, "base", lambda path: str(root))
    monkeypatch.setattr(running, "programs", list)
    # git tidies up in the background after a commit, and files that come and go upset calm()
    for k, v in {
        "COUNT": "2",
        "KEY_0": "maintenance.auto",
        "VALUE_0": "false",
        "KEY_1": "gc.auto",
        "VALUE_1": "0",
    }.items():
        monkeypatch.setenv(f"GIT_CONFIG_{k}", v)
    return Shelf(root)


def look(shelf, *folders, **how):
    shelf.calm()
    r = free.find([str(f) for f in folders] or [str(shelf.root)], caches=how.pop("caches", False), **how)
    return (
        {os.path.relpath(x["path"], shelf.root).replace(os.sep, "/"): x for x in r["items"]},
        {os.path.relpath(x["path"], shelf.root).replace(os.sep, "/"): x["why"] for x in r["left"]},
        r,
    )


# What a tool made, beside the file that says which tool. All of these must be found.
MADE = {
    "shop/package.json": [
        "shop/node_modules/left/index.js",
        "shop/.next/cache.bin",
        "shop/.turbo/x.bin",
        "shop/packages/ui/node_modules/a/a.js",
    ],
    "shop/packages/ui/package.json": [],
    "api/pyproject.toml": [
        "api/.venv/lib/a.py",
        "api/src/__pycache__/a.pyc",
        "api/.pytest_cache/v",
        "api/.mypy_cache/m",
        "api/.ruff_cache/r",
        "api/.tox/py/x",
    ],
    "api/.venv/pyvenv.cfg": [],
    "phone/pubspec.yaml": ["phone/build/app/out.bin", "phone/.dart_tool/d.bin"],
    "phone/android/build.gradle.kts": [
        "phone/android/.gradle/8/x.bin",
        "phone/android/build/x.bin",
        "phone/android/.cxx/x.bin",
    ],
    "phone/ios/Podfile": ["phone/ios/Pods/P/p.m"],
    "engine/Cargo.toml": ["engine/target/debug/e.bin"],
    "bank/pom.xml": ["bank/target/b.class"],
    "desk/Desk.csproj": ["desk/bin/Debug/d.dll", "desk/obj/o.cache"],
    "sound/CMakeLists.txt": ["sound/build/s.o", "sound/cmake-build-debug/s.o"],
}
# The same names, but made by a person, or with nothing that says a tool made them. None of these may be offered.
OWN = [
    "notes/build/plan.txt",
    "house/target/list.txt",
    "party/venv/guests.txt",
    "photos/bin/2019.jpg",
    "old/node_modules/readme.txt",
    "shop/src/build/index.js",
    "shop/dist/app.js",
    "api/scripts/target/t.py",
    "phone/lib/out/a.dart",
    "engine/src/obj/o.rs",
]


def folder_of(path):
    parts = path.split("/")
    return "/".join(
        parts[: next(i for i, p in enumerate(parts) if p.lower() in free.MADE or p.startswith("cmake-build")) + 1]
    )


def test_it_finds_what_tools_made_and_nothing_a_person_made(shelf):
    for mark, made in MADE.items():
        shelf.put(mark, "[x]")
        for p in made:
            shelf.put(p)
    for p in OWN:
        shelf.put(p)
    before = shelf.files()
    found, left, r = look(shelf)
    assert set(found) == {folder_of(p) for made in MADE.values() for p in made} and not left
    assert r["all"] and r["sure"] and shelf.files() == before
    assert found["shop/node_modules"]["group"] == "fetch" and found["phone/build"]["group"] == "built"


# The same for less common tools: the file that says which one, what it made, and what else has to be there.
RARE = [
    ("Game/ProjectSettings/ProjectVersion.txt", ["Game/Library/a.bin", "Game/Temp/a.bin"], []),
    ("Game.uproject", ["Intermediate/a.bin", "DerivedDataCache/a.bin"], []),
    ("project.godot", [".godot/a.bin", ".import/a.bin"], []),
    ("composer.json", ["vendor/acme/a.php"], ["vendor/autoload.php"]),
    ("mix.exs", ["deps/a/a.ex", "_build/dev/a.beam", ".elixir_ls/a"], []),
    ("Package.swift", [".build/checkouts/a/a.swift"], [".build/checkouts/a/.git/HEAD"]),
    ("build.zig", ["zig-out/a", ".zig-cache/a"], []),
    ("stack.yaml", [".stack-work/a"], []),
    ("cabal.project", ["dist-newstyle/a"], []),
    ("build.sbt", ["target/a.class", ".bloop/a", ".metals/a"], []),
    (".terraform.lock.hcl", [".terraform/providers/a"], []),
    ("pixi.toml", [".pixi/envs/a"], []),
    ("deps.edn", [".cpcache/a"], []),
    ("elm.json", ["elm-stuff/a"], []),
    (
        "package.json",
        [".output/server/a.js", "coverage/a.html", ".vite/a"],
        [".output/nitro.json", "coverage/lcov.info"],
    ),
    ("requirements.txt", ["env/lib/a.py", "htmlcov/a.html"], ["env/pyvenv.cfg"]),
    ("pubspec.yaml", ["windows/flutter/ephemeral/a.dll"], ["windows/flutter/generated_plugins.cmake"]),
]


@pytest.mark.parametrize("mark, made, more", RARE, ids=[r[0] for r in RARE])
def test_less_common_tools_are_known_too(shelf, mark, made, more):
    for p in (mark, *more):
        shelf.put("it/" + p, "[x]")
    for p in made:
        shelf.put("it/" + p)
    top = "it/Game/" if mark.startswith("Game/") else "it/"
    want = (
        {top + p.removeprefix("Game/").split("/")[0] for p in made}
        if "windows/" not in made[0]
        else {"it/windows/flutter/ephemeral"}
    )
    found, left, _ = look(shelf)
    assert set(found) == want and not left


@pytest.mark.parametrize(
    "path",
    [
        "notes/Library/book.txt",
        "notes/vendor/contract.txt",
        "notes/deps/list.txt",
        "notes/coverage/insurance.txt",
        "notes/Temp/draft.txt",
        "notes/env/list.txt",
        "go/vendor/a/a.go",
        "node/src/.output/own.txt",
        "py/env/settings.py",
        "party/windows/curtains.txt",
        "game/Builds/game.exe",
        "game/Saved/Level.umap",
        "py/coverage/patient.bedgraph",
        "shop/vendor/contracts/signed.pdf",
        "ant/x/target/notes.md",
        "nx/.nx/version-plans/a.md",
    ],
)
def test_those_names_say_nothing_by_themselves(shelf, path):
    for mark in (
        "go/go.mod",
        "node/package.json",
        "py/pyproject.toml",
        "game/Game.uproject",
        "shop/composer.json",
        "ant/pom.xml",
        "ant/x/build.properties",
        "nx/nx.json",
        "nx/package.json",
    ):
        shelf.put(mark, "[x]")
    shelf.put(path)
    found, left, _ = look(shelf)
    assert not found and not left


def test_of_nx_only_the_cache_and_of_terraform_only_with_the_usual_workspace(shelf):
    for p in (
        "nx/package.json",
        "nx/nx.json",
        "nx/.nx/version-plans/a.md",
        "one/.terraform.lock.hcl",
        "two/.terraform.lock.hcl",
    ):
        shelf.put(p, "[x]")
    for p in ("nx/.nx/cache/a", "one/.terraform/providers/a", "two/.terraform/providers/a"):
        shelf.put(p)
    shelf.put("one/.terraform/environment", "live")
    found, left, _ = look(shelf)
    assert set(found) == {"nx/.nx/cache", "two/.terraform"} and "workspace" in left["one/.terraform"]


def test_a_link_proves_nothing_and_is_not_followed(shelf, monkeypatch):
    """In a repository of somebody else it can lead to another computer."""
    shelf.put("shop/composer.json", "{}")
    shelf.put("shop/nx.json", "{}")
    shelf.put("shop/vendor/a/a.php")
    shelf.put("shop/.nx/a")
    shelf.put("away/cache/a")
    shelf.put("away/autoload.php")
    try:
        os.symlink(shelf.root / "away/autoload.php", shelf.root / "shop/vendor/autoload.php")
        os.symlink(shelf.root / "away/cache", shelf.root / "shop/.nx/cache", target_is_directory=True)
    except OSError:
        pytest.skip("no links without a permission here")
    found, _, _ = look(shelf)
    assert not found


def test_a_new_kind_that_git_does_not_ignore_stays(shelf):
    shelf.put("shop/elm.json", "{}")
    shelf.put("shop/elm-stuff/a")
    shelf.put("shop/.gitignore", "other/\n")
    git = lambda *a: subprocess.run(  # noqa: E731
        ["git", "-c", "user.name=A", "-c", "user.email=a@example.com", "-c", "commit.gpgsign=false", *a],
        cwd=shelf.root / "shop",
        check=True,
        capture_output=True,
    )
    git("init", "-q")
    git("add", "elm.json", ".gitignore")
    git("commit", "-qm", "x")
    found, left, _ = look(shelf)
    assert not found and "Git does not ignore it" in left["shop/elm-stuff"]


def test_it_moves_in_one_piece_and_puts_back_every_byte(shelf):
    shelf.put("shop/package.json", "{}")
    shelf.put("shop/node_modules/a/a.js")
    shelf.put("shop/node_modules/a/b/c.js", b"x" * 5000)
    shelf.put("shop/src/own.js", "mine")
    found, _, _ = look(shelf)
    before = shelf.files()
    r = free.set_aside([found["shop/node_modules"]["key"]])
    assert r["folders"] == 1 and not r["skipped"] and r["places"][0]["to"] == str(shelf.root / P.CLEAR)
    assert (shelf.root / "_SetAside/shop/node_modules/a/b/c.js").is_file() and not (
        shelf.root / "shop/node_modules"
    ).exists()
    assert (shelf.root / "shop/src/own.js").read_text() == "mine"
    assert not free.work.load("free")["items"]
    [w] = free.waiting()
    assert (
        w["folders"] == 1
        and w["size"] == r["places"][0]["size"]
        and w["from"] == [str(shelf.root / "shop" / "node_modules")]
    )
    assert free.back(w["root"], w["run"]) == {"folders": 1, "skipped": []}
    assert shelf.files() == before and not free.waiting()


def test_the_same_folder_can_be_set_aside_twice(shelf):
    shelf.put("shop/package.json", "{}")
    for k in range(2):
        shelf.put("shop/node_modules/a.js", bytes([k]) * 5000)
        found, _, _ = look(shelf)
        assert free.set_aside([found["shop/node_modules"]["key"]])["folders"] == 1
    assert (shelf.root / "_SetAside/shop/node_modules/a.js").read_bytes()[0] == 0
    assert (shelf.root / "_SetAside/shop/node_modules (2)/a.js").read_bytes()[0] == 1
    found, left, _ = look(shelf)  # and what lies there is not offered again
    assert not found and not left


def test_what_went_back_and_away_again_counts_once(shelf):
    shelf.put("shop/package.json", "{}")
    shelf.put("shop/node_modules/a.js", bytes(5000))
    for _ in range(2):
        found, _, _ = look(shelf)
        free.set_aside([found["shop/node_modules"]["key"]])
        assert [w["folders"] for w in free.waiting()] == [1]
        w = free.waiting()[0]
        assert free.back(w["root"], w["run"])["folders"] == 1 and not free.waiting()


@pytest.mark.skipif(not shutil.which("git"), reason="needs git")
def test_a_repository_without_a_commit_has_nothing_that_git_keeps(shelf):
    shelf.put("new/package.json", "{}")
    shelf.put("new/node_modules/a.js")
    git = ["git", "-C", str(shelf.root / "new")]
    subprocess.run([*git, "init", "-q"], check=True)
    os.utime(shelf.root / "new/.git/HEAD", (OLD, OLD))
    assert set(look(shelf)[0]) == {"new/node_modules"}
    subprocess.run([*git, "add", "-f", "."], check=True)  # got ready for the first commit
    found, left, _ = look(shelf)
    assert not found and set(left) == {"new/node_modules"}


def test_the_page_finds_moves_and_puts_back(shelf, monkeypatch):
    from gmst import server

    monkeypatch.setattr(free, "_caches", list)
    app = server.App()

    def job(name, body):
        getattr(app, f"post_{name}")(body)
        end = time.time() + 20
        while app.job["state"] == "running" and time.time() < end:
            time.sleep(0.01)
        assert app.job["state"] == "done", app.job
        return app.job["result"]

    shelf.put("shop/package.json", "{}")
    shelf.put("shop/node_modules/a.js")
    shelf.calm()
    before = shelf.files()
    assert [p["path"] for p in app.post_freeplaces({"add": str(shelf.root)})["places"]] == [str(shelf.root)]
    job("free", {})
    d = app.get_free({})
    key = d["found"]["items"][0]["key"]
    assert d["sums"]["groups"][0]["n"] == 1 and d["drives"] and not d["waiting"]
    with pytest.raises(ValueError):
        app.post_setaside({"keys": [key], "folders": 2})
    assert job("setaside", {"keys": [key], "folders": 1})["folders"] == 1
    w = app.get_free({})["waiting"][0]
    assert job("freeback", {"root": w["root"], "run": w["run"]})["folders"] == 1
    assert shelf.files() == before
    app.post_freeplaces({"change": [{"path": str(shelf.root), "on": False}]})
    assert not app.get_free({})["places"][0]["on"]
    assert not app.post_freeplaces({"forget": [str(shelf.root)]})["places"]


def test_what_changed_since_the_look_stays(shelf):
    shelf.put("shop/package.json", "{}")
    shelf.put("shop/node_modules/a/a.js")
    found, _, _ = look(shelf)
    (shelf.root / "shop/node_modules/a/mine.txt").write_text("a patch by hand")
    r = free.set_aside([found["shop/node_modules"]["key"]])
    assert r["folders"] == 0 and "changed" in r["skipped"][0]["why"]
    assert (shelf.root / "shop/node_modules/a/mine.txt").is_file()


def test_a_project_in_use_is_left_out(shelf, monkeypatch):
    for name in ("quiet", "edited", "served"):
        shelf.put(f"{name}/package.json", "{}")
        shelf.put(f"{name}/node_modules/a.js")
    shelf.calm()
    shelf.put("edited/src/new.js", "x", NOW - 2 * 86400)
    server = [running.Program(7, "node", "\n" + running.plain(str(shelf.root / "served")) + "/\n")]
    monkeypatch.setattr(running, "programs", lambda: server)
    r = free.find([str(shelf.root)], caches=False)
    assert [x["home"] for x in r["items"]] == [str(shelf.root / "quiet")]
    why = {Path(x["home"]).name: x["why"] for x in r["left"]}
    assert "2 days ago" in why["edited"] and "node" in why["served"]
    # and one that starts between the look and the move stops the move
    server.append(running.Program(8, "vite", running.plain(str(shelf.root / "quiet" / "vite.js")) + "/"))
    got = free.set_aside([r["items"][0]["key"]])
    assert (
        got["folders"] == 0
        and "vite" in got["skipped"][0]["why"]
        and (shelf.root / "quiet/node_modules/a.js").is_file()
    )


def test_without_a_way_to_see_programs_nothing_moves(shelf, monkeypatch):
    shelf.put("shop/package.json", "{}")
    shelf.put("shop/node_modules/a.js")
    monkeypatch.setattr(running, "programs", lambda: None)
    found, _, r = look(shelf)
    assert found and not r["sure"]
    with pytest.raises(ValueError, match="psutil"):
        free.set_aside([found["shop/node_modules"]["key"]])
    assert (shelf.root / "shop/node_modules/a.js").is_file()


@pytest.mark.parametrize(
    "name",
    [
        ".env",
        ".env.local",
        "release.jks",
        "app-release.apk",
        "data.sqlite",
        "client_secret.json",
        "server.pem",
        "Setup.msi",
        "shop.mdf",
        "books.accdb",
        "prod.env",
        "a.realm",
        "AuthKey.p8",
        "installer.iss",
        "Shop.xcarchive/Info.plist",
    ],
)
def test_a_build_folder_with_what_may_be_the_only_copy_stays(shelf, name):
    shelf.put("phone/pubspec.yaml", "x")
    shelf.put("phone/build/out.bin")
    shelf.put(f"phone/build/deep/{name}", "x")
    found, left, _ = look(shelf)
    assert not found and name.split("/")[0] in left["phone/build"]


@pytest.mark.parametrize(
    "name",
    [
        "app-debug.apk",
        "app-debug-androidTest.apk",
        "build.db",
        "SecretsKt.class",
        "credentials.dart.js.map",
        "../app/intermediates/assets/public.pem",
    ],
)
def test_what_every_build_makes_again_does_not_hold_it_back(shelf, name):
    shelf.put("phone/pubspec.yaml", "x")
    shelf.put("phone/build/out.bin")
    shelf.put(f"phone/build/deep/{name}", "x")
    assert set(look(shelf)[0]) == {"phone/build"}


def test_names_like_that_inside_packages_do_not_matter(shelf):
    shelf.put("shop/package.json", "{}")
    shelf.put("shop/node_modules/tls/test/server.pem")
    found, _, _ = look(shelf)
    assert set(found) == {"shop/node_modules"}


@pytest.mark.skipif(not shutil.which("git"), reason="needs git")
def test_what_git_keeps_is_part_of_the_project(shelf):
    shelf.put("ios/Podfile", "x")
    shelf.put("ios/Pods/P/p.m")
    shelf.put("ios/sub/package.json", "{}")
    shelf.put("ios/sub/node_modules/a.js")
    repo = shelf.root / "ios"
    for args in (
        ["init", "-q"],
        ["add", "Podfile", "Pods", "sub/package.json"],
        ["-c", "user.name=a", "-c", "user.email=a@example.com", "commit", "-qm", "x"],
    ):
        subprocess.run(["git", "-C", str(repo), *args], check=True)
    found, left, _ = look(shelf, repo)
    assert set(found) == {"ios/sub/node_modules"} and "git keeps it" in left["ios/Pods"]


@pytest.mark.skipif(not shutil.which("git"), reason="needs git")
def test_the_worktrees_of_a_repository_are_looked_at_too(shelf):
    shelf.put("main/package.json", "{}")
    repo = shelf.root / "main"
    git = ["git", "-C", str(repo), "-c", "user.name=a", "-c", "user.email=a@example.com"]
    for args in (
        ["init", "-q"],
        ["add", "."],
        ["commit", "-qm", "x"],
        ["worktree", "add", "-q", "-b", "two", str(shelf.root / "two")],
    ):
        subprocess.run([*git, *args], check=True)
    shelf.put("two/node_modules/a.js")
    found, _, _ = look(shelf, repo)
    assert set(found) == {"two/node_modules"} and found["two/node_modules"]["home"] == str(shelf.root / "two")


def _door(at: Path, to: Path):
    at.parent.mkdir(parents=True, exist_ok=True)
    if P.WINDOWS:
        import _winapi

        _winapi.CreateJunction(str(to), str(at))
    else:
        at.symlink_to(to, target_is_directory=True)


def test_a_link_to_someones_own_files_keeps_a_folder_in_place(shelf):
    for name in ("one", "two"):
        shelf.put(f"{name}/package.json", "{}")
        shelf.put(f"{name}/node_modules/.pnpm/a/a.js")
    _door(shelf.root / "one/node_modules/a", shelf.root / "one/node_modules/.pnpm/a")  # as pnpm does
    shelf.put("mine/letter.txt", "x")
    _door(shelf.root / "two/node_modules/mine", shelf.root / "mine")
    found, left, _ = look(shelf)
    assert set(found) == {"one/node_modules"} and "link" in left["two/node_modules"]


def test_files_with_a_second_name_elsewhere_free_nothing(shelf):
    """pnpm and uv keep one file under two names: in their store, and in the project."""
    shelf.put("shop/package.json", "{}")
    shelf.put("shop/node_modules/own.js", b"x" * 40960)
    store = shelf.put("store/shared.js", b"y" * 409600)
    os.link(store, shelf.root / "shop/node_modules/shared.js")
    twice = shelf.put("shop/node_modules/twice.js", b"z" * 81920)
    os.link(twice, shelf.root / "shop/node_modules/again.js")
    x = look(shelf)[0]["shop/node_modules"]
    assert x["frees"] == 40960 + 81920 and x["size"] == x["frees"] + 409600


def test_caches_are_in_it_too_but_never_models_or_docker(shelf, monkeypatch):
    env = {"LOCALAPPDATA": str(shelf.root / "me/Local"), "APPDATA": str(shelf.root / "me/Roaming")}
    monkeypatch.setattr(mess, "world", lambda: (env, shelf.root / "me", "win32"))
    for p in ("me/Local/pip/Cache/w.whl", "me/Local/Docker/wsl/disk.vhdx", "me/.ollama/models/m.bin"):
        shelf.put(p)
    garbage = "me/Local/Temp/pytest-of-me/garbage-0ab0b71a-540f-4bc3-9c5d-af7587aacb66"
    shelf.put(f"{garbage}/x.bin")
    shelf.put("me/Local/Temp/pytest-of-me/pytest-3/x.bin")
    found, left, _ = look(shelf, shelf.root / "nothing", caches=True)
    assert set(found) == {"me/Local/pip/Cache", garbage} and not left
    r = free.set_aside([x["key"] for x in found.values()])
    assert r["folders"] == 2 and (shelf.root / "me/Local/Docker/wsl/disk.vhdx").is_file()


def test_repositories_are_found_without_being_told_where(shelf, monkeypatch):
    for p in (
        "code/shop/.git/HEAD",
        "code/deep/er/api/.git/HEAD",
        "code/shop/inner/.git/HEAD",
        ".cache/tool/.git/HEAD",
        "node_modules/x/.git/HEAD",
        "_SetAside/gone/.git/HEAD",
        "photos/a.jpg",
    ):
        shelf.put(p, "x")
    monkeypatch.setattr(P, "drives", lambda: [str(shelf.root)])
    monkeypatch.setattr(Path, "home", lambda: shelf.root / "nobody")
    assert [os.path.relpath(p, shelf.root).replace(os.sep, "/") for p in free.discover()] == [
        "code/deep/er/api",
        "code/shop",
    ]


def test_it_can_be_stopped(shelf):
    shelf.put("shop/package.json", "{}")
    with pytest.raises(free.Cancelled):
        free.find([str(shelf.root)], cancelled=lambda: True, caches=False)


def test_a_running_program_is_seen_in_its_folder(tmp_path):
    pytest.importorskip("psutil")
    here = tmp_path / "Some Project"
    here.mkdir()
    with subprocess.Popen(
        [sys.executable, "-c", "import sys; print(1, flush=True); sys.stdin.read()"],
        cwd=here,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as p:
        p.stdout.readline()
        now = running.programs()
        assert running.user(now, str(here)) and not running.user(now, str(tmp_path / "Some"))
        p.stdin.close()


def test_the_command_line_shows_moves_and_puts_back(shelf, capsys, monkeypatch):
    shelf.put("shop/package.json", "{}")
    shelf.put("shop/node_modules/a.js")
    shelf.calm()
    monkeypatch.setattr(free, "_caches", list)
    before = shelf.files()
    assert cli.main(["free", str(shelf.root)]) == 0
    said = capsys.readouterr().out
    assert "node_modules" in said and "gmst free --move" in said and shelf.files() == before
    assert cli.main(["free", "--move", "1", "--folders", "2"]) == 2  # not the number that would move
    assert shelf.files() == before
    assert cli.main(["free", "--move", "1", "--folders", "1"]) == 0
    assert "empty" in capsys.readouterr().out and not (shelf.root / "shop/node_modules").exists()
    assert cli.main(["free", "--back"]) == 0
    assert shelf.files() == before
    capsys.readouterr()
    assert cli.main(["free", str(shelf.root), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["items"][0]["id"] == "node_modules"


# ---- what an independent review found ----


def _git(folder, *args):
    subprocess.run(
        ["git", "-C", str(folder), "-c", "user.name=a", "-c", "user.email=a@example.com", *args],
        check=True,
        capture_output=True,
    )


def shop(shelf, name="shop"):
    shelf.put(f"{name}/package.json", "{}")
    shelf.put(f"{name}/node_modules/a.js")
    return f"{name}/node_modules"


def test_an_emptied_folder_takes_no_room_any_more(shelf):
    at = shop(shelf)
    free.set_aside([look(shelf)[0][at]["key"]])
    shutil.rmtree(shelf.root / "_SetAside/shop")
    assert not free.waiting() and not free.last()


@pytest.mark.skipif(not shutil.which("git"), reason="needs git")
def test_git_is_asked_from_a_folder_within_a_repository_too(shelf):
    shelf.put("mono/packages/app/pubspec.yaml", "x")
    shelf.put("mono/packages/app/build/a.bin")
    _git(shelf.root / "mono", "init", "-q")
    _git(shelf.root / "mono", "add", "-A")
    _git(shelf.root / "mono", "commit", "-qm", "x")
    found, left, _ = look(shelf, shelf.root / "mono/packages/app", shelf.root / "mono")
    assert not found and "git keeps it" in left["mono/packages/app/build"]


def test_a_repository_in_a_made_folder_keeps_it_in_place(shelf):
    shelf.put("api/pyproject.toml", "x")
    shelf.put("api/.venv/pyvenv.cfg", "x")
    shelf.put("api/.venv/src/mine/.git/HEAD")
    found, left, _ = look(shelf)
    assert not found and "“mine”" in left["api/.venv"]


@pytest.mark.skipif(not shutil.which("git"), reason="needs git")
@pytest.mark.parametrize(
    "rules, goes",
    [
        ("", False),
        ("build/\n", True),
        ("/phone/build\n", True),
        ("**/build/**\n", True),
        ("build/\n!phone/build/\n", False),
        ("# build\n", False),
        ("other/build\n", False),
        ("bu*d\n", True),
        ("build/*\n", False),
        ("/phone/build/*\n", True),
        ("/phone/build/*\n!/phone/build/own/\n", False),
        ("/phone/build/*\n!.gitkeep\n", False),
        ("a/*/build\n*/x/build\n", False),
        ("/*/build\n", True),
        ("**/phone/build\n", True),
        ("**/other/build\n", False),
        ("/phone/build/*/\n", False),
    ],
)
def test_a_plain_name_that_git_does_not_ignore_may_be_own_work(shelf, rules, goes):
    shelf.put("repo/phone/pubspec.yaml", "x")
    shelf.put("repo/phone/build/a.bin")
    shelf.put("repo/.gitignore", rules)
    _git(shelf.root / "repo", "init", "-q")
    _git(shelf.root / "repo", "add", ".gitignore", "phone/pubspec.yaml")
    _git(shelf.root / "repo", "commit", "-qm", "x")
    for p in ("HEAD", "logs/HEAD"):
        os.utime(shelf.root / "repo/.git" / p, (OLD, OLD))
    found, left, _ = look(shelf)
    assert set(found) == ({"repo/phone/build"} if goes else set()) and (
        goes or "does not ignore" in left["repo/phone/build"]
    )


def test_a_project_that_was_not_seen_whole_stays(shelf, monkeypatch):
    shop(shelf)
    shelf.put("shop/src/deep/er/new.js", "x")
    real, told = free._list, []

    def slow(folder, now):
        if folder.endswith("deep"):
            told.append(folder)
            monkeypatch.setattr(free, "FIND", -1)
            time.sleep(0.3)
        return real(folder, now)

    monkeypatch.setattr(free, "_list", slow)
    monkeypatch.setattr(free, "FIND", 0.15)
    found, left, r = look(shelf)
    assert told and not r["all"] and not found and "Time ran out" in left["shop/node_modules"]


@pytest.mark.parametrize(
    "change, why", [("shop/src/new.js", "project changed"), ("shop/node_modules/mine.txt", "Something in it changed")]
)
def test_what_changed_after_the_look_stays_even_with_a_date_in_the_future(shelf, change, why):
    at = shop(shelf)
    look(shelf)
    shelf.put(f"{at}/odd.js", "x", NOW + 9 * 86400)
    key = free.find([str(shelf.root)], caches=False)["items"][0]["key"]
    shelf.put(change, "mine", int(time.time()) - 5)
    r = free.set_aside([key])
    assert not r["folders"] and why in r["skipped"][0]["why"] and (shelf.root / at).is_dir()


def test_the_numbers_stay_when_one_has_gone(shelf, monkeypatch):
    monkeypatch.setattr(free, "_caches", list)
    for k, name in enumerate("abc"):
        shop(shelf, name)
        shelf.put(f"{name}/node_modules/b.js", bytes(300_000 * (3 - k)))
    shelf.calm()
    assert cli.main(["free", str(shelf.root)]) == 0
    assert (
        cli.main(["free", "--move", "1", "--folders", "1"]) == cli.main(["free", "--move", "2", "--folders", "1"]) == 0
    )
    assert (shelf.root / "c/node_modules").is_dir() and not (shelf.root / "b/node_modules").exists()
    shelf.put("b/node_modules/again.js")  # installed again, so this one cannot go back
    assert cli.main(["free", "--back"]) == 1 and not (shelf.root / "a/node_modules").exists()
    assert cli.main(["free", "--back", "all"]) == 1 and (shelf.root / "a/node_modules").is_dir()


def test_two_names_of_one_file_in_a_build_count_once(shelf):
    shelf.put("engine/Cargo.toml", "x")
    one = shelf.put("engine/target/debug/e.exe")
    os.link(one, shelf.root / "engine/target/debug/deps_e.exe")
    x = look(shelf)[0]["engine/target"]
    assert len(BIG) <= x["frees"] < 1.5 * len(BIG)


def test_it_does_not_set_itself_aside(shelf, monkeypatch):
    shelf.put("api/pyproject.toml", "x")
    shelf.put("api/.venv/pyvenv.cfg", "x")
    shelf.put("api/.venv/lib/a.py")
    monkeypatch.setattr(sys, "prefix", str(shelf.root / "api/.venv"))
    found, left, _ = look(shelf)
    assert not found and "itself" in left["api/.venv"]


def test_a_program_that_starts_during_the_last_check_is_seen(shelf, monkeypatch):
    at = shop(shelf)
    key = look(shelf)[0][at]["key"]
    real, now = free._changed, []

    def slow(*a):
        now.append(running.Program(1, "node", running.plain(str(shelf.root / "shop")) + "/"))
        return real(*a)

    monkeypatch.setattr(free, "_changed", slow)
    monkeypatch.setattr(running, "programs", lambda: list(now))
    r = free.set_aside([key])
    assert not r["folders"] and "node" in r["skipped"][0]["why"]
