"""lost.py REPO OUT: does the new one find what 0.9.0 finds, how long do both take with nothing kept, and what does each step of a package for others leave without a use in it?"""
import json, os, subprocess, sys, tempfile, time
here = os.path.dirname(os.path.abspath(__file__)); OLD = os.path.join(os.path.dirname(here), "old")
g = lambda repo, *a: subprocess.run(["git", "-C", repo, *a], capture_output=True, text=True, encoding="utf-8", errors="replace").stdout

def one(repo, a, b, out):
    """The heavy part of gmst check, cold: both versions, and the copies between them."""
    from gmst import added, before
    t = time.time(); x = before.look(repo, a, slot=" before"); y = before.look(repo, b); z = added.look(repo, a, b); t = time.time() - t
    drop = lambda d: {k: v for k, v in d.items() if k not in ("order", "at", "took", "unasked", "repo", "model")}
    json.dump({"took": t, "said": json.dumps([drop(x), drop(y), z["found"]], sort_keys=True, default=sorted)}, open(out, "w"))

def main(repo, out):
    line = g(repo, "log", "--first-parent", "-161", "--format=%H").split()[::-1]
    a, b = line[max(0, len(line) - 21)], line[-1]; times, said, got = {"old": [], "new": []}, {}, {}
    for turn in range(3):  # by turns, so that what the disk has in its memory helps both
        for who in ("old", "new") if turn % 2 else ("new", "old"):
            with tempfile.TemporaryDirectory() as home:
                e = os.environ | {"GMST_HOME": home} | ({"PYTHONPATH": OLD} if who == "old" else {})
                f = os.path.join(home, "said.json"); subprocess.run([sys.executable, __file__, "one", repo, a, b, f], env=e, check=True)
                d = json.load(open(f)); times[who].append(round(d["took"], 2)); said.setdefault(who, set()).add(d["said"])
    same = said["old"] == said["new"] and len(said["new"]) == 1
    print("SAME" if same else "DIFFERENT", times, flush=True)
    if not same:
        x, y = (json.loads(sorted(said[w])[0]) for w in ("old", "new"))
        for i in (0, 1):
            for k in x[i]:
                if x[i][k] != y[i].get(k): print("  ", i, k, str([p for p in zip(x[i][k], y[i][k]) if p[0] != p[1]][:2] if isinstance(x[i][k], list) else "")[:1500])
        if x[2] != y[2]: print("   copies", str([p for p in zip(x[2], y[2]) if p[0] != p[1]][:2])[:1500])
    from gmst import before, git, left
    t0, steps, prev, names = time.time(), [], None, None
    for c in line:
        if time.time() - t0 > 900: break
        files = {p: x for p, x, _ in git.files(repo, c)}
        if prev and not any(left._ext(p) in left.work.CODE for p in {p for p, _ in files.items() ^ names.items()}): continue
        look = before.look(repo, c)
        if prev:
            was = left._Was(prev, look, names, files)
            for x in left._offered(look, was, []): steps.append(x | {"at": c})
        prev, names, got = look, files, {(p, n) for x in look["unasked"] for p, _, n, _ in left._rows(x)}
        last = c
    has = left._has(prev)
    for x in steps: x["end"] = "gone" if x["name"] and x["name"] not in has.get(x["path"], ()) or x["path"] not in names else "still" if (x["path"], x["name"]) in got else "used"
    print("steps to", last == line[-1], "package" if prev["unasked"] else "-", {(k, e): sum(x["new"] == k and x["end"] == e for x in steps) for k in (True, False) for e in ("gone", "still", "used")})
    json.dump({"same": same, "times": times, "rows": steps, "package": bool(prev["unasked"])}, open(out, "w"))

if __name__ == "__main__":
    one(*sys.argv[2:]) if sys.argv[1] == "one" else main(*sys.argv[1:])
