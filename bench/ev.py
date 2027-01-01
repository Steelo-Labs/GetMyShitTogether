"""ev.py REPO OUT: what there is to see for each finding in bench/ev.json of this repository, for somebody who judges it."""
import json, os, subprocess, sys
repo, out = sys.argv[1], sys.argv[2]; n = os.path.basename(repo)
g = lambda *a: subprocess.run(["git", "-C", repo, *a], capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
def show(c, p, l, m=14):
    t = g("show", f"{c}:{p}").split("\n"); return [x[:150] for x in t[max(0, l - 2) : l + m]]
rows = []
for x in json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "ev.json"))):
    if x["repo"] != n: continue
    last = x["name"].rsplit(".", 1)[-1] or os.path.basename(x["path"]).rsplit(".", 1)[0]
    x["uses"] = [u.split(":", 1)[1][:170] for u in g("grep", "-nwF", "-I", last, x["c"]).split("\n") if u][:14]
    x["before"] = [u.split(":", 1)[1][:170] for u in g("grep", "-nwF", "-I", last, x["old"]).split("\n") if u][:6]
    x["code"] = show(x["c"], x["path"], x["line"])
    x["there"] = [[a["path"], a["name"], show(x["c"], a["path"], a["line"])] for a in (x["also"] or [])[:1]]
    rows.append(x)
json.dump(rows, open(out, "w"), indent=0); print(len(rows))
