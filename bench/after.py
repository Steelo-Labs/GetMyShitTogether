"""after.py REPO OUT: what agents left behind on real past jobs, before anybody read it through: gmst check on each of their patches, and on the real change."""
import json, os, subprocess, sys, time
from gmst import left
repo, out = os.path.abspath(sys.argv[1]), sys.argv[2]; name = os.path.basename(repo); rows = []
g = lambda *a, **k: subprocess.run(["git", "-C", repo, *a], capture_output=True, **k).stdout
for j in json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "jobs.json"), encoding="utf8")):
    if j["repo"] != name: continue
    real = g("diff", "--binary", j["old"], j["c"]).decode("utf-8", "surrogateescape")
    for arm, diff in {"real": real, **j["arms"]}.items():
        g("reset", "-q", "--hard"); g("clean", "-fdq"); g("checkout", "-q", "--detach", j["old"])
        p = subprocess.run(["git", "-C", repo, "apply", "--whitespace=nowarn", "-"], input=diff.encode("utf-8", "surrogateescape"), capture_output=True)
        t = time.time(); got = left.look(repo, j["old"])
        rows.append({"id": j["id"], "arm": arm, "applied": p.returncode == 0, "took": round(time.time() - t, 1), "got": got})
        print(j["id"], arm, p.returncode, round(time.time() - t, 1), "s", {k: len(got[k]) for k in ("changed", "unused", "idle", "twice", "same")}, flush=True)
        print(left.text(got), flush=True)
json.dump(rows, open(out, "w"))
