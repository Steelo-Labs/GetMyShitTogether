"""tries.py REPO OUT: which functions give the same, with their code, and whether gmst finds them without running too."""
import json, subprocess, sys, time
from gmst import before, tried, twice, git
repo, to = sys.argv[1:3]; t = time.time(); got = tried.find(repo); took = time.time() - t
text = lambda p: subprocess.run(["git", "-C", repo, "show", "HEAD:" + p], capture_output=True, text=True, encoding="utf8", errors="replace").stdout.replace("\r\n", "\n").split("\n")
look = before.look(repo); ids = {p: b for p, b, _ in git.files(repo, look["commit"])}
seen = {frozenset((e["path"], e["line"]) for _, e in p["items"]) for p in twice.find([look], lambda at, ps: (x.decode("utf8", "replace").replace("\r\n", "\n") for x in git.read(repo, [ids[p] for p in ps])))}
for s in got["sets"]:
    k = [(e["path"], e["line"]) for e in s["items"]]; s["known"] = any(frozenset((a, b)) in seen for a in k for b in k if a != b)
    for e in s["items"]: e["code"] = "\n".join(text(e["path"])[e["line"] - 1 : e["end"]])[:3000]
got["took"] = round(took); json.dump(got, open(to, "w"))
same = [s for s in got["sets"] if s["same"] == s["of"]]
print("RESULT", repo.split("/")[-1], "read", got["read"], "tried", got["tried"], "same", len(same), "known", sum(s["known"] for s in same), "grown apart", len(got["sets"]) - len(same), "known", sum(s["known"] for s in got["sets"] if s["same"] < s["of"]), "in", round(took), "s")
