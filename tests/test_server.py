"""The page's API: the whole journey, and who may not use it."""

import http.client
import json
import re
import shutil
import subprocess
import threading
import time
from http.server import ThreadingHTTPServer

import pytest
from test_branch import ask, commit

from gmst import git, server


@pytest.fixture
def page(drive):
    app = server.App()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), None)
    srv.RequestHandlerClass = server.handler(app, "secret", srv.server_port)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def call(path, body=None, token="secret", host=None):
        c = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=10)
        c.request(
            "POST" if body is not None else "GET",
            path,
            json.dumps(body) if body is not None else None,
            {"X-GMST-Token": token, "Host": host or f"127.0.0.1:{srv.server_port}"},
        )
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, json.loads(data) if "json" in r.getheader("Content-Type") else data

    def job(name, body=None):
        status, out = call(f"/api/{name}", body or {})
        assert status == 200, out
        for _ in range(400):
            j = call("/api/job")[1]
            if j["state"] != "running":
                return j
            time.sleep(0.02)
        raise AssertionError("the job hangs")

    def yes(**change):
        """Carry out the plan as the page shows it."""
        p = call("/api/plan")[1]
        return job(
            "apply", {"plan": p["id"], "files": p["moves"], "parts": ["dupe", "clear", "tidy", "review"]} | change
        )

    call.job, call.yes = job, yes
    yield call
    srv.shutdown()
    srv.server_close()


def test_the_whole_journey(drive, page):
    drive.put("Downloads/a.jpg", b"1" * 300)
    drive.put("Desktop/a (1).jpg", b"1" * 300)
    drive.put("Downloads/song.mp3", "x")
    before = drive.files()
    assert page("/api/open", {"path": str(drive.root)})[0] == 200
    assert page.job("scan")["state"] == "done"
    assert page("/api/dupes")[1]["copies"] == 1
    p = page("/api/plan")[1]
    assert p["moves"] == 3 and not p["stale"]
    # A change makes the plan stale, and a stale plan cannot be carried out.
    page("/api/override", {"paths": ["Downloads/song.mp3"], "folder": "stay"})
    every = {"parts": ["dupe", "clear", "tidy", "review"]}
    assert page.job("apply", {"plan": p["id"], "files": 3} | every)["state"] == "failed"
    assert drive.files() == before
    page.job("replan")
    new = page("/api/plan")[1]["id"]
    for wrong in (
        {},
        {"files": 2},
        {"plan": new},
        {"plan": new, "files": 2},
        {"plan": new, "files": 99} | every,
        {"plan": p["id"], "files": 2} | every,
    ):
        assert page.job("apply", wrong)["state"] == "failed"
    assert drive.files() == before
    done = page.job("apply", {"plan": new, "files": 2} | every)
    assert done["result"]["moved"] == 2 and "Downloads/song.mp3" in drive.files()
    run = page("/api/runs")[1]["runs"][0]
    assert run["undoable"] == 2
    assert page.job("undo", {"run": run["run"]})["state"] == "failed"  # how many were shown is part of the yes
    assert page.job("undo", {"run": run["run"], "files": 2})["result"]["moved"] == 2
    assert {k: v for k, v in drive.files().items() if "manifest" not in k} == before
    assert page("/api/runs")[1]["runs"][0]["undoable"] == 0


def test_a_folder_can_be_left_alone_from_the_page(drive, page):
    drive.put("Dad/Downloads/a.jpg", "1")
    page("/api/open", {"path": str(drive.root)})
    page.job("scan")
    assert page("/api/plan")[1]["moves"] == 1
    page("/api/alone", {"path": "Dad"})
    assert page("/api/plan")[1]["stale"]
    page.job("replan")
    p = page("/api/plan")[1]
    assert p["moves"] == 0 and p["alone"] == ["Dad"]
    assert page("/api/alone", {"path": str(drive.root)})[0] == 400


def test_the_copy_to_keep_can_be_chosen(drive, page):
    drive.put("Rome/a.jpg", b"1" * 300)
    drive.put("Desktop/b.jpg", b"1" * 300)
    page("/api/open", {"path": str(drive.root)})
    page.job("scan")
    g = page("/api/dupes")[1]["groups"][0]
    assert g["keep"] == "Rome/a.jpg"
    group = [g["keep"], *g["extra"]]
    assert page("/api/keep", {"keep": ["Desktop/b.jpg"], "group": group})[0] == 200
    page.job("replan")
    assert drive.moves()["Rome/a.jpg"] == "_Duplicates/Rome/a.jpg"
    # both can be kept, and one always is
    page("/api/keep", {"keep": ["Desktop/b.jpg", "Rome/a.jpg"], "group": group})
    page.job("replan")
    assert "Rome/a.jpg" not in drive.moves() and page("/api/dupes")[1]["aside"]["n"] == 0
    page("/api/keep", {"keep": ["Rome/a.jpg"], "group": group})
    page.job("replan")
    assert drive.moves()["Desktop/b.jpg"] == "_Duplicates/Desktop/b.jpg" and "Rome/a.jpg" not in drive.moves()
    for keep in ([], ["Rome/other.jpg"]):
        assert page("/api/keep", {"keep": keep, "group": group})[0] == 400


def test_one_folder_can_be_kept_in_every_set_and_that_can_be_taken_back(drive, page):
    for x in "abc":
        drive.put(f"Phone/{x}.jpg", x.encode() * 300)
        drive.put(f"Desktop/{x} (1).jpg", x.encode() * 300)
    drive.put("Desktop/d.jpg", b"d" * 300)
    drive.put("Downloads/d.jpg", b"d" * 300)
    page("/api/open", {"path": str(drive.root)})
    page.job("scan")
    first = page("/api/dupes")[1]
    assert {"folder": "Desktop", "n": 4} in first["places"] and first["all"] == 4
    assert page("/api/dupes?find=phone")[1]["total"] == 3 and page("/api/dupes?find=nowhere")[1]["groups"] == []
    before = page("/api/keepin", {"folder": "Desktop"})[1]["before"]
    assert before["sets"] == 4 and all(g["keep"].startswith("Desktop/") for g in page("/api/dupes")[1]["groups"])
    page("/api/keepers", {"before": before})
    assert page("/api/dupes")[1]["groups"] == first["groups"]


def test_many_files_can_be_changed_at_once_and_that_can_be_taken_back(drive, page):
    for i in range(90):  # more than one page of them
        drive.put(f"Downloads/song {i}.mp3", str(i))
    drive.put("Downloads/other.mp3", "x")
    page("/api/open", {"path": str(drive.root)})
    page.job("scan")
    folder = drive.store.rows("SELECT folder FROM moves WHERE src='Downloads/other.mp3'")[0][0]
    page("/api/override", {"paths": ["Downloads/song 1.mp3"], "folder": "clear"})
    before = page("/api/override", {"every": {"folder": folder, "find": "SONG"}, "folder": "stay"})[1]["before"]
    assert len(before) == 90 and ["Downloads/song 1.mp3", "clear"] in before
    page.job("replan")
    assert list(drive.moves()) == ["Downloads/other.mp3"]
    page("/api/override", {"restore": before})
    page.job("replan")
    assert len(drive.moves()) == 91 and drive.moves()["Downloads/song 1.mp3"].startswith("_SetAside/")


def test_what_a_moved_file_taught_can_still_be_forgotten(drive, page):
    drive.put("Downloads/scan.pdf", "1")
    page("/api/open", {"path": str(drive.root)})
    page.job("scan")
    page("/api/override", {"paths": ["Downloads/scan.pdf"], "folder": "health"})
    page.job("replan")
    assert page.yes()["state"] == "done"
    assert page("/api/changed")[1]["files"] == [{"path": "Downloads/scan.pdf", "folder": "health"}]
    page.job("replan")
    assert len(drive.store.rows("SELECT 1 FROM lessons")) == 1
    page("/api/override", {"paths": ["Downloads/scan.pdf"], "folder": None})
    page.job("replan")
    assert page("/api/changed")[1]["files"] == [] == drive.store.rows("SELECT 1 FROM lessons")


def test_a_folder_that_is_not_there_gets_a_way_out(drive, page):
    code, said = page("/api/open", {"path": str(drive.root / "gone" / "deeper")})
    assert code == 400 and said["instead"] == str(drive.root)


@pytest.mark.parametrize("kw", [{"token": "wrong"}, {"token": ""}, {"host": "evil.example"}])
def test_strangers_get_nothing(drive, page, kw):
    assert page("/api/state", **kw)[0] == 403
    assert page("/api/open", {"path": str(drive.root)}, **kw)[0] == 403


@pytest.mark.parametrize(
    "path", ["/../server.py", "/..%2fserver.py", "/..\\server.py", "/C:/Windows/win.ini", "/nope.js"]
)
def test_only_the_page_itself_is_served(page, path):
    assert page(path)[0] == 404


def test_a_page_in_the_folder_we_are_in_is_not_served(page, tmp_path, monkeypatch):
    """On Windows C:notes.js is notes.js in the folder that the tool was started in, when the tool itself lies on another drive."""
    (tmp_path / "notes.js").write_text("mine")
    monkeypatch.chdir(tmp_path)
    assert page(f"/{tmp_path.drive or 'C:'}notes.js")[0] == 404


def test_bad_input_is_explained(drive, page):
    assert page("/api/map")[0] == 400
    assert "no folder" in page("/api/open", {"path": str(drive.root / "none")})[1]["error"]
    page("/api/open", {"path": str(drive.root)})
    assert "this computer" in page("/api/settings", {"model_url": "http://example.com"})[1]["error"]
    assert page("/api/recipe", {"folders": [{"id": "a", "path": "../.."}]})[0] == 400
    assert page("/api/undo", {"run": "../../x"})[0] == 200
    assert page("/api/nonsense", {})[0] == 404


def test_the_window_has_every_script():
    """In a window the page is one text. A script that is forgotten there leaves an empty window, and the browser does not show it."""
    from gmst import window

    page, asked = window.page(), set()
    for file in server.UI.glob("*.js"):
        for some, part in re.findall(r'^import \{([^}]+)\} from "\./(\w+)\.js";', file.read_text("utf-8"), re.M):
            made, used = (
                page.index(f"\nconst from_{part} = (() =>"),
                page.index(f"\nconst {{{some.replace(' as ', ': ')}}} = from_{part};"),
            )
            assert made < used, (file.name, part)  # a script is there before the first that needs it
            hands_on = re.search(r"\nreturn \{ (.*) \};\n\}\)\(\);", page[made:])[1].split(", ")
            assert {name.split(" as ")[0].strip() for name in some.split(",")} <= set(hands_on), (file.name, part)
            asked.add(part)
    assert {"tidy", "code", "say"} <= asked
    assert not re.search(r"^(?:import|export) ", page, re.M)
    if node := shutil.which("node"):
        script = re.search(r'<script type="module"[^>]*>(.*)</script>', page, re.S)[1]
        said = subprocess.run(
            [node, "--check", "--input-type=module", "-"],
            input=script,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        assert not said.returncode, said.stderr


@pytest.mark.skipif(not shutil.which("node"), reason="Node is not here")
def test_how_long_ago():
    ask_it = "import { ago } from './say.js'; const now = Date.now() / 1000; console.log(JSON.stringify([0, 13, 23, 25, 37, 60, 24 * 59, 24 * 90, 24 * 800].map((h) => ago(now - h * 3600))))"
    said = subprocess.run(
        ["node", "--input-type=module", "-e", ask_it],
        cwd=server.UI,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout
    assert json.loads(said) == [
        "today",
        "today",
        "today",
        "yesterday",
        "yesterday",
        "3 days ago",
        "59 days ago",
        "3 months ago",
        "2 years ago",
    ]


@pytest.mark.skipif(not git.there(), reason="git is not here")
def test_one_repository_at_a_time(page, tmp_path):
    """The parts of work mode for one repository. All of it is made up."""
    call, job = page, page.job
    helper = "function priceOf(item, count) {\n  const net = item.price * count;\n  const tax = Math.round(net * 0.2 * 100) / 100;\n  if (count > 10) {\n    return net + tax - item.price;\n  }\n  return net + tax;\n}\n"
    shop = tmp_path / "shop"
    commit(
        shop,
        {
            "package.json": json.dumps({"scripts": {"test": "node -e 0", "ship": "npm publish"}}),
            "README.md": "Run `npm run test`. Release with `npm run ship`.\n",
            **{
                f"tests/{t}.test.mjs": f"import test from 'node:test';\n{helper}test('x', () => priceOf({{ price: 2 }}, 3));\n"
                for t in ("cart", "stock")
            },
            "src/a/a.mjs": "import { c } from '../b/c.mjs';\nexport const a = c;\n",
            "src/b/b.mjs": "import { d } from '../a/d.mjs';\nexport const b = d;\n",
            "src/b/c.mjs": "export const c = 1;\n",
            "src/a/d.mjs": "export const d = 1;\n",
        },
    )
    for name in ("everyday", "before", "new", "fix", "untangle"):
        assert (
            call(f"/api/{name}")[1]["found"] is None and call(f"/api/{name}", {"repo": str(shop), "q": "x"})[0] == 400
        )  # not one of theirs yet
    repo = call("/api/repos", {"add": str(shop)})[1]["repos"][0]["path"]
    assert job("everyday", {"repo": repo})["state"] == "done"
    d = call("/api/everyday")[1]["found"]
    assert {e["name"]: e["warns"][:23] for e in d["items"]} == {"test": "", "ship": "may change what is live"} and d[
        "files"
    ]["md"].startswith("# Commands")
    assert call("/api/everyday?q=publish")[1]["found"]["items"][0]["name"] == "ship"
    assert call("/api/before", {"repo": repo, "q": " "})[0] == 400
    assert (
        job("before", {"repo": repo, "q": "the price of an item"})["state"] == "done"
        and call("/api/before")[1]["found"]["question"] == "the price of an item"
    )
    ask(shop, "switch", "-qc", "more")
    commit(
        shop,
        {
            "tests/page.test.mjs": f"import test from 'node:test';\n{helper}test('y', () => priceOf({{ price: 1 }}, 1));\n"
        },
    )
    assert job("new", {"repo": repo})["state"] == "done" and [
        x["name"] for x in call("/api/new")[1]["found"]["found"]
    ] == ["priceOf"]
    assert (
        job("untangle", {"repo": repo})["result"] == {"circles": 1} and call("/api/untangle")[1]["found"]["wrong"] == 1
    )
    assert job("fix", {"repo": repo})["result"] == {"fixes": 1}
    f = call("/api/fix")[1]["found"]
    assert f["fixes"][0]["name"] == "priceOf" and call("/api/try?of=fix")[1]["runs"][0]["say"] == "npm run test"
    assert call("/api/tryfix", {"repo": repo, "runs": [], "plan": "another"})[0] == 400
    j = job("tryfix", {"repo": repo, "runs": [], "plan": f["id"]})
    assert j["state"] == "done" and j["result"]["verdict"] == "untested" and len(j["result"]["fixes"]) == 1
    assert (
        call("/api/fix")[1]["tried"]["plan"] == f["at"] and not call("/api/tidy")[1]["tried"]
    )  # each has its own result
