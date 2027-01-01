"""blocks.py REPO OUT: in each file that a change touched, which block of it? Of every block what speaks for it, and whether it was the one."""
import os, sys, json, re, math, time
sys.argv = [sys.argv[0], *sys.argv[1:3]]
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "ctx.py"), encoding="utf8").read()
exec(compile(src.split("out = []; import contextlib")[0], "ctx", "exec"))  # the same questions
exec(compile("def edits(" + src.split("def edits(")[1].split("def seen(")[0], "ctx", "exec"))
from gmst import before, tools
import numpy as np
if len(qs) > 80: qs = [qs[i * len(qs) // 80] for i in range(80)]
STEP = 20
def plain(s): return " ".join(re.sub(r"[^A-Za-z0-9]+", " ", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", s)).split())
files = {}
def file(p):
    if p in files: return files[p]
    i = place.at[p]; lines = git("show", f"{old}:{p}").split("\n"); items = [e for e in place.found["items"] if e["path"] == p and e["line"]]
    own = [None] * (len(lines) + 1)
    for e in sorted(items, key=lambda e: -(e["end"] - e["line"])):
        for n in range(e["line"], min(e["end"], len(lines)) + 1): own[n] = e if e["kind"] != "class" else own[n] if own[n] and own[n]["kind"] != "class" else None
    blocks = []; n = 1
    while n <= len(lines):
        e = own[n]; m = n
        while m < len(lines) and own[m + 1] is e and m - n < STEP - 1: m += 1
        blocks.append((n, m, e)); n = m + 1
    by = {}; ids = {}; cur = None; when = {}
    for l in git("blame", "-p", "-w", old, "--", p).split("\n"):
        if m := re.match(r"([0-9a-f]{40}) \d+ (\d+)", l): cur = m[1]; by[int(m[2])] = cur
        elif l.startswith("committer-time "): when[cur] = int(l.split()[1])
    words = [set(w for w in context._words(x[:600])) for x in lines]
    text = [plain(" ".join(lines[a - 1:b]))[:700] for a, b, _ in blocks]
    vec = meaning.read([((e["name"] + ". ") if e else "") + t for (a, b, e), t in zip(blocks, text)]) if meaning.ready() else None
    files[p] = lines, blocks, by, when, words, vec
    return files[p]
full = {x[0]: k for k, x in enumerate(place.past)}
def at(sha):
    if sha not in at.had: at.had[sha] = next((full[sha[:n]] for n in range(7, 14) if sha[:n] in full), None)
    return at.had[sha]
at.had = {}
rows = []; t0 = time.time(); N0 = ["terms", "rare", "file", "dense", "name", "index", "fit", "means", "like", "likemax", "fresh", "young", "commits", "long", "func", "first", "takes"]
for c, q, want in qs:
    if time.time() - t0 > 900: break
    want = [p for p in want if p in place.at]; found = {p: {n for n in ns} for p, ns in edits(c, want).items()}
    if not found: continue
    place.rank(q); asked = place.asked; fit = {(e["path"], e["line"]): e["fit"] for e in before.rank(place.found, q[:600], place.index)}
    idx = {(place.found["items"][k]["path"], place.found["items"][k]["line"]): s for s, k, _ in place.index.ask(q, 400)}
    v = meaning.question(q.split("\n")[0][:300]) if meaning.ready() else None
    for p, ns in found.items():
        lines, blocks, by, when, words, vec = file(p)
        ns = {n for n in ns if not context._TAKES.match(lines[n - 1])}
        if not ns or len(blocks) < 3: continue
        often = {}
        for w in words:
            for x in w & asked.keys(): often[x] = often.get(x, 0) + 1
        count = {w: asked[w] / (1 + math.log(k)) for w, k in often.items()}; most = sum(count.values()) or 1; X = []; y = []
        newest = max(when.values(), default=0)
        for k, (a, b, e) in enumerate(blocks):
            here = set().union(*words[a - 1:b]) & asked.keys(); key = (p, e["line"]) if e else None
            who = [by.get(n) for n in range(a, b + 1)]; ks = {at(w) for w in set(who) if w} - {None}; likes = [place.like.get(j, 0) for j in ks]
            title = set(tools.terms(e["name"])) if e else set(); ages = [(place.now - when.get(w, 0)) / 86400 for w in set(who) if w] or [9999]
            X.append([sum(count[w] for w in here) / most, sum(asked[w] for w in here) / (sum(asked.values()) or 1), sum(sum(count[w] for w in words[n - 1] & asked.keys()) for n in range(a, b + 1)) / most / (b - a + 1),
                      max((sum(count[w] for w in words[n - 1] & asked.keys()) for n in range(a, b + 1)), default=0) / most, sum(asked[w] for w in title & asked.keys()) / (sum(asked[w] for w in title & asked.keys()) + 3 * len(title - asked.keys()) + 1) if title else 0,
                      idx.get(key, 0) / (max(idx.values(), default=1) or 1), fit.get(key, 0), float(vec[k] @ v) if vec is not None and v is not None else 0,
                      sum(likes), max(likes, default=0), 0.5 ** (min(ages) / 90), float(max(when.get(w, 0) for w in who if w) == newest) if any(who) else 0, math.log1p(len(ks)), math.log1p(b - a + 1), float(bool(e)), float(k == 0), sum(bool(context._TAKES.match(lines[n - 1])) for n in range(a, b + 1)) / (b - a + 1)])
            y.append(int(any(a <= n <= b for n in ns)))
        if any(y): rows.append({"c": c, "p": p, "x": [[round(z, 4) for z in r] for r in X], "y": y, "b": [[a, b, e["line"] if e else 0] for a, b, e in blocks]})
json.dump({"names": N0, "rows": rows}, open(to, "w"))
print("RESULT blocks", repo, len(rows), "files,", round(time.time() - t0), "s, meant", meaning.ready())
