"""What developer programs leave behind: found, weighed, explained, and never touched."""

import os
import time
from pathlib import Path

import pytest
from test_server import page  # noqa: F401

from gmst import clear, cli, mess, scan
from gmst import paths as P

NOW = int(time.time())
OLD = NOW - 90 * 86400
BIG = os.urandom(21 << 20)
UUID = "0ab0b71a-540f-4bc3-9c5d-af7587aacb66"


@pytest.fixture
def pc(drive, monkeypatch):
    """A Windows computer with its user folder on the made-up drive. pc.env holds its settings."""
    drive.env = {
        "LOCALAPPDATA": str(drive.root / "me/AppData/Local"),
        "APPDATA": str(drive.root / "me/AppData/Roaming"),
    }
    monkeypatch.setattr(mess, "world", lambda: (drive.env, drive.root / "me", "win32"))

    def put(path, when=OLD, data=BIG):
        p = drive.put(path, data, when)
        for d in p.parents:
            if d == drive.root:
                break
            os.utime(d, (when, when))
        return p

    drive.old = put
    return drive


def look(pc):
    r = mess.look(pc.store)
    return {x["id"]: x for g in r["groups"] for x in g["items"]}, {x["id"]: x for x in r["left"]}, r


TEMP = "me/AppData/Local/Temp/pytest-of-me"


def test_it_finds_what_a_person_would_clear_by_hand(pc):
    pc.old("me/AppData/Roaming/Code/CachedExtensionVSIXs/a.vsix")
    pc.old("me/.gradle/wrapper/dists/gradle-8/x.zip")
    pc.old("me/AppData/Local/electron/Cache/e.zip")
    pc.old(f"{TEMP}/garbage-{UUID}/x/out.bin", NOW + 9 * 86400)  # a test that set its own clock
    pc.old(f"{TEMP}/pytest-12/x/out.bin")  # a run that pytest still keeps
    before = pc.files()
    found, left, r = look(pc)
    assert set(found) == {"Code", "gradle-tool", "electron", "pytest"} and not left
    assert (
        found["pytest"]["folders"] == 1
        and found["pytest"]["n"] == 1
        and found["pytest"]["path"].endswith("pytest-of-me")
    )
    assert [g["id"] for g in r["groups"]] == ["done", "again"]
    assert r["bytes"] == sum(x["size"] for x in found.values()) >= 4 * len(BIG)
    assert pc.files() == before


def test_caches_of_go_and_of_editors_are_found_but_never_the_local_history(pc):
    pc.old("me/AppData/Local/go-build/00/a")
    pc.old("me/go/pkg/mod/x/a.go")
    pc.old("me/AppData/Local/JetBrains/PyCharm2025.1/caches/a.dat")  # the local history needs this one
    pc.old("me/AppData/Local/JetBrains/PyCharm2025.1/index/a.dat")
    pc.old("me/AppData/Local/JetBrains/PyCharm2025.1/LocalHistory/changes.storageData")
    pc.old("me/AppData/Local/Google/AndroidStudio2025.1/index/a.dat")
    pc.old("me/AppData/Local/Google/Chrome/caches/a.dat")
    r = look(pc)[2]
    assert {
        x["path"].replace("\\", "/").split("/Local/")[-1].split("/me/")[-1] for g in r["groups"] for x in g["items"]
    } == {"go-build", "go/pkg/mod", "JetBrains/PyCharm2025.1/index", "Google/AndroidStudio2025.1/index"}


def test_a_cache_in_use_is_left_out_with_the_reason(pc):
    pc.old("me/AppData/Local/uv/cache/w.whl", NOW - 60)
    pc.old("me/AppData/Local/pip/Cache/w.whl", NOW + 40 * 86400)
    pc.old("me/AppData/Local/Docker/wsl/disk.vhdx")
    found, left, _ = look(pc)
    assert not found and set(left) == {"uv", "pip", "docker"}
    assert "needed" in left["uv"]["why"] and "future" in left["pip"]["why"] and "databases" in left["docker"]["why"]
    assert not any("command" in x for x in left.values())


def test_a_command_never_cleans_another_folder_than_the_one_shown(pc):
    """The caches moved to another folder, and the old ones stayed behind."""
    pc.env |= {
        "npm_config_cache": str(pc.root / "new/npm"),
        "PUB_CACHE": str(pc.root / "new/pub"),
        "PLAYWRIGHT_BROWSERS_PATH": str(pc.root / "new/pw"),
    }
    for p in (
        "me/AppData/Local/npm-cache/_cacache/a",
        "new/npm/_cacache/a",
        "me/AppData/Local/Pub/Cache/a",
        "new/pub/a",
        "me/AppData/Local/ms-playwright/a",
        "new/pw/a",
    ):
        pc.old(p)
    every = [x for g in mess.look(pc.store)["groups"] for x in g["items"]]
    assert len(every) == 6
    for x in every:
        old = f"{os.sep}me{os.sep}" in x["path"]
        assert bool(x["moved"]) == old
        if x["id"] == "npm":
            assert x["command"] == f'npm cache clean --force --cache "{os.path.dirname(x["path"])}"'
        else:  # these commands cannot name a folder, so they are only for the one in use
            assert bool(x["command"]) == (not old)


def test_no_command_for_a_path_that_a_shell_could_read_differently():
    p = mess.Place("a", "a", "again", Path("x"), "", command='clean "{path}"')
    assert mess._command(p, "/home/zoë/my cache (1)") == 'clean "/home/zoë/my cache (1)"'
    for bad in ("/a/$HOME", "/a/`x`", '/a/"; x "', "/a/%PATH%", "/a\nb", "/a/$(x)"):
        assert mess._command(p, bad) == ""


def test_only_places_in_the_opened_folder_and_no_links(pc, tmp_path):
    pc.env["PIP_CACHE_DIR"] = str(tmp_path / "elsewhere")
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "elsewhere/w.whl").write_bytes(BIG)
    try:
        (pc.root / "me/AppData/Local/uv").mkdir(parents=True)
        os.symlink(tmp_path / "elsewhere", pc.root / "me/AppData/Local/uv/cache", target_is_directory=True)
    except OSError:
        pytest.skip("no links here")
    assert not mess.any_here(pc.root)
    assert look(pc)[2]["n"] == 0


def test_what_was_not_counted_to_the_end_is_said_so(pc, monkeypatch):
    pc.old("me/AppData/Local/pip/Cache/w.whl")
    pc.old(f"{TEMP}/garbage-{UUID}/out.bin")
    real = mess._weigh
    monkeypatch.setattr(mess, "_weigh", lambda *a: (*real(*a)[:3], False))
    found, left, _ = look(pc)
    assert set(found) == {"pytest"} and not found["pytest"]["whole"]
    assert "could be checked" in left["pip"]["why"]


def test_it_never_gets_into_the_plan(pc, monkeypatch):
    monkeypatch.setattr(P, "SYSTEM_DIRS", P.SYSTEM_DIRS | {"appdata"})  # as it is outside the tests
    pc.old("me/AppData/Local/pip/Cache/w.whl")
    pc.old(f"{TEMP}/garbage-{UUID}/out.bin")
    look(pc)
    pc.look()
    assert not pc.moves() and not pc.store.rows("SELECT 1 FROM offers") and not pc.store.rows("SELECT 1 FROM choices")


def test_stop(pc):
    pc.old("me/AppData/Local/pip/Cache/w.whl")
    with pytest.raises(scan.Cancelled):
        mess.look(pc.store, cancelled=lambda: True)
    assert pc.store.get("mess") is None


def test_the_page_and_the_command_line(pc, page, capsys):
    pc.old("me/AppData/Local/pip/Cache/w.whl")
    page("/api/open", {"path": str(pc.root)})
    m = page("/api/mess")[1]
    assert m["here"] and m["last"] is None and m["free"] > 0
    assert page.job("mess")["state"] == "done"
    assert page("/api/mess")[1]["last"]["groups"][0]["items"][0]["name"] == "pip: downloaded packages"
    assert cli.main(["mess", str(pc.root)]) == 0
    said = capsys.readouterr().out
    assert "pip cache purge --cache-dir" in said and "Nothing was changed" in said


@pytest.mark.parametrize("system", ["win32", "darwin", "linux"])
def test_the_list_itself(system, tmp_path):
    every = mess.places({}, tmp_path, system)
    assert len(every) > 15
    assert {p.group for p in every} - {"done"} == {
        "again",
        "fetch",
        "leave",
    }  # “done” depends on what lies in the folder for temporary files
    for p in every:
        assert p.path.is_absolute() and p.about.endswith(".") and not (p.group == "leave" and p.command)
        assert p.path != tmp_path / ".gradle" and p.path != tmp_path / ".cargo"  # settings and keys lie in there


# ---- dates in the future, under Clear out ----


def offered(drive):
    return {i["path"]: g["id"] for g in clear.offers(drive.store)["groups"] for i in g["items"]}


def test_a_date_in_the_future_does_not_hide_leftovers(drive):
    drive.put("Stuff/cache/a.bin", b"x" * (2 << 20), OLD - 90 * 86400)
    drive.put("Stuff/cache/b.bin", b"x", NOW + 30 * 86400)
    drive.look()
    assert offered(drive) == {"Stuff/cache": "leftover"}


def test_no_usable_date_is_not_the_same_as_very_old(drive):
    drive.put("Stuff/cache/a.bin", b"x" * (2 << 20), NOW + 30 * 86400)
    drive.put("Ancient/a.xyz", b"x" * (51 << 20), NOW + 30 * 86400)
    drive.look()
    assert offered(drive) == {}


def test_a_future_date_in_an_old_folder_is_a_reason_to_doubt(drive):
    drive.put("Ancient/a.xyz", b"x" * (51 << 20), 1_300_000_000)
    drive.look()
    assert offered(drive) == {"Ancient": "old"}
    drive.put("Ancient/b.xyz", b"x", NOW + 30 * 86400)
    drive.look()
    assert offered(drive) == {}


def test_pytests_own_word_counts_and_its_live_folders_stay(drive):
    drive.put(f"tests/pytest-of-me/garbage-{UUID}/letter.pdf", b"x", NOW)
    drive.put("tests/pytest-of-me/pytest-3/letter.pdf", b"y", NOW)
    drive.put(f"tests/mine/garbage-{UUID}/letter.pdf", b"z", NOW)
    drive.look()
    assert offered(drive) == {f"tests/pytest-of-me/garbage-{UUID}": "leftover"}


def test_a_cache_in_a_plain_folder_is_not_offered_to_move(pc):
    """Many people keep their caches on another drive, where they look like any old folder."""
    pc.env["npm_config_cache"] = str(pc.root / "work/npm-cache")
    pc.old("work/npm-cache/_cacache/content/a.bin", OLD - 90 * 86400, BIG)
    pc.old("work/npm-cache/_cacache/stuck.part", OLD - 90 * 86400, b"x")
    pc.old("work/other-cache/a.bin", OLD - 90 * 86400, BIG)
    pc.look()
    assert offered(pc) == {"work/other-cache": "leftover"}
    assert set(look(pc)[0]) == {"npm"}


def test_a_pile_with_a_known_cache_in_it_does_not_go_whole(pc, monkeypatch):
    monkeypatch.setattr(clear, "PILE", (1 << 20, 5000))
    pc.old("work/my-scratch/a.bin")
    pc.look()
    assert offered(pc) == {"work/my-scratch": "pile"}
    pc.env["PIP_CACHE_DIR"] = str(pc.root / "work/my-scratch/pip")
    pc.old("work/my-scratch/pip/w.whl")
    pc.look()
    assert offered(pc) == {}


def test_opening_clear_out_does_not_list_a_temp_folder_that_cannot_matter(pc, tmp_path, monkeypatch):
    """That folder can hold a hundred thousand things: listing it took half a second each time the page was opened."""
    listed = []
    monkeypatch.setattr(mess, "thrown", lambda t: listed.append(t) or [])
    pc.env["TEMP"] = str(tmp_path / "temp of another drive")
    assert not mess.any_here(pc.root)
    assert all(pc.root in t.parents for t in listed)
    listed.clear()
    (pc.root / "me/.gradle/caches").mkdir(parents=True)
    assert mess.any_here(pc.root) and not listed  # one is enough to show the section


def test_a_cache_that_a_settings_file_moved_is_found(pc):
    new = (pc.root / "new").as_posix()
    pc.old("me/.npmrc", data=f"//registry.example.com/:_authToken=secret-word\ncache={new}/npm ; mine\n".encode())
    pc.old("me/AppData/Local/pnpm/config/config.yaml", data=f"storeDir: '{new}/pnpm'\n".encode())
    pc.old(
        "me/AppData/Roaming/pip/pip.ini", data=b"[global]\ncache-dir = //server/share/pip\n"
    )  # on another computer: never followed
    pc.old("me/AppData/Roaming/uv/uv.toml", data=f'cache-dir = "{new}/first"\ncache-dir = "{new}/uv"\n'.encode())
    for p in ("new/npm/_cacache/a", "me/AppData/Local/npm-cache/_cacache/a", "new/pnpm/a", "new/uv/a", "new/first/a"):
        pc.old(p)
    r = mess.look(pc.store)
    every = {
        (x["id"], os.path.relpath(x["path"], pc.root).replace(os.sep, "/")): x for g in r["groups"] for x in g["items"]
    }
    assert set(every) == {
        ("npm", "new/npm/_cacache"),
        ("npm", "me/AppData/Local/npm-cache/_cacache"),
        ("pnpm", "new/pnpm"),
        ("uv", "new/uv"),
    }
    assert every["npm", "me/AppData/Local/npm-cache/_cacache"]["moved"] and "secret-word" not in str(r)


def test_a_cache_behind_a_way_to_another_computer_is_not_touched(pc, monkeypatch):
    """Windows would sign in there by itself. The link lies above the cache, so looking at the cache alone does not show it."""
    pc.old("me/.npmrc", data=f"cache={(pc.root / 'link/npm').as_posix()}\n".encode())
    pc.old("link/npm/_cacache/a")
    monkeypatch.setattr(P, "WINDOWS", True)
    monkeypatch.setattr(P, "leads_away", lambda p, known="": "link" in Path(p).parts)
    asked, was = [], Path.is_dir
    monkeypatch.setattr(Path, "is_dir", lambda p, **kw: (asked.append(p), was(p, **kw))[1])
    assert not mess.look(pc.store)["n"] and not [p for p in asked if "link" in p.parts]


def test_without_a_folder_every_known_place_is_weighed(pc, capsys):
    pc.old("me/AppData/Local/pip/Cache/w.whl")
    assert cli.main(["mess"]) == 0
    assert "pip: downloaded packages" in capsys.readouterr().out
    assert cli.main(["mess", str(pc.root / "me/AppData/Local")]) == 0  # never sorted, so scan refuses it
    assert "pip: downloaded packages" in capsys.readouterr().out
    assert cli.main(["mess", str(pc.root / "nowhere")]) != 0
