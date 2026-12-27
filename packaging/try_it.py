"""Tidy code from start to end with the packed app: python packaging/try_it.py EMPTY_FOLDER THE_APP...

The app brings its own Python and its own libraries. This shows that the npm and the Python of a project still run from in there."""

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

PORT = 48177
base, app = Path(sys.argv[1]).resolve(), sys.argv[2:]
shop = base / "shop"
FILES = {
    "package.json": '{"scripts": {"test": "node scripts/check-links.mjs"}}\n',
    "package-lock.json": '{"name": "shop", "lockfileVersion": 3, "requires": true, "packages": {}}\n',
    "scripts/check-links.mjs": "// Checks that no link in the shop leads nowhere\nconsole.log('links');\n",
    "scripts/check-stock.py": '"""Checks that every shelf is full."""\nprint("stock")\n',
    "tests/test_stock.py": "import subprocess\nimport sys\n\n\ndef test_stock():\n    assert subprocess.run([sys.executable, 'scripts/check-stock.py'], capture_output=True, text=True).stdout.strip() == 'stock'\n",
}
for path, text in FILES.items():
    (shop / path).parent.mkdir(parents=True, exist_ok=True)
    (shop / path).write_bytes(text.encode())
for words in (["init", "-q"], ["add", "."], ["-c", "user.name=a", "-c", "user.email=a@example.org", "commit", "-qm", "A shop"]):
    subprocess.run(["git", *words], cwd=shop, check=True)


def call(name: str, body: dict | None = None) -> dict:
    ask = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/{name}", json.dumps(body).encode() if body is not None else None, {"X-GMST-Token": "try"})
    with urllib.request.urlopen(ask, timeout=60) as answer:
        return json.loads(answer.read())


def job(name: str, body: dict) -> dict:
    call(name, body)
    until = time.time() + 300
    while (now := call("job"))["state"] == "running":
        assert time.time() < until, now
        time.sleep(0.5)
    assert now["state"] == "done", now
    return now["result"]


run = subprocess.Popen([*app, "ui", "--no-browser", "--port", str(PORT)], env=os.environ | {"GMST_TOKEN": "try", "GMST_HOME": str(base / "home")})
try:
    for _ in range(120):
        try:
            call("state")
            break
        except (urllib.error.URLError, ConnectionError):
            assert run.poll() is None, "the app ended"
            time.sleep(0.5)
    repo = call("repos", {"add": str(shop)})["repos"][0]["path"]
    moves = [{"from": f"scripts/{n}", "to": f"scripts/check/{n}"} for n in ("check-links.mjs", "check-stock.py")]
    print(job("tidy", {"repo": repo, "moves": moves}))
    runs = [r["id"] for r in call("try")["runs"] if r["on"]]
    got = job("try", {"repo": repo, "runs": runs, "setup": True})
    print(json.dumps(got, indent=1))
    assert got["verdict"] == "ready" and got["changed"] == [] and [s["after"] for s in got["steps"]] == ["passed"] * 4
    assert (base / "shop-tidy-1/scripts/check/check-stock.py").is_file() and (shop / "scripts/check-stock.py").is_file()
finally:
    run.terminate()
