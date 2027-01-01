"""ctx.py REPO OUT: the version N commits back; later commits are the questions; the files of code they changed, the answer. Saves what each side says."""
import json, math, os, re, subprocess, sys, time
from gmst import context, meaning, tools
repo, to = sys.argv[1:3]
N = int(os.environ.get("BACK", 400)); MOST = 45 if os.environ.get("LAYOUTS") else 120
def git(*a): return subprocess.run(["git", "-C", repo, *a], capture_output=True, text=True, encoding="utf8", errors="replace").stdout
line = git("log", "--first-parent", "--format=%H", f"-{N+1}").split()
old = line[-1]
BOT = re.compile(r"\[bot\]|renovate|dependabot|github-actions|crowdin|weblate", re.I)
OUT = re.compile(r"^(?:merge|bump|release|v?\d+\.\d+|revert|update (?:dependenc|changelog|readme)|chore\(deps|build\(deps|chore\(release)|\b(?:prettier|lint(?:ing|er)?|format(?:ting)?|typos?|translations?|l10n|i18n|bump|changelog|version)\b", re.I)
there = set(git("ls-tree", "-r", "--name-only", old).split("\n")); qs = []
for c in reversed(line[:-1]):
    who, _, text = git("show", "-s", "--format=%an <%ae>%x00%B", c).partition("\0")
    first = text.strip().split("\n")[0]
    if BOT.search(who) or OUT.search(first) or len(git("show", "-s", "--format=%P", c).split()) > 1: continue
    ch = [x.split("\t") for x in git("diff-tree", "-r", "--no-commit-id", "--name-status", "-M", c).split("\n") if x]
    code = [x[1] for x in ch if os.path.splitext(x[1])[1].lower() in context.KINDS]; allcode = [x for x in ch if os.path.splitext(x[-1])[1].lower() in context.KINDS]
    if not code or len(allcode) > 10: continue
    want = [p for p in code if p in there]
    q = context.said(text)
    q = "\n".join(l for l in q.split("\n") if l.strip() and not re.search(r"[\w-]+/[\w./-]+\.\w{1,5}\b|\b[\w-]+\.(?:py|tsx?|jsx?|dart|vue|html)\b", l) and not re.search(r"(?i)generated (?:with|by)|co-authored|🤖", l))
    if not want or len(q.split("\n")[0].split()) < 4: continue
    names = {os.path.basename(p) for p in want} | {n for p in want if re.search(r"[a-z][A-Z]|_|-", n := os.path.basename(p).split(".")[0])}
    if any(re.search(r"(?<!\w)" + re.escape(n) + r"(?!\w)", text) for n in names): continue
    qs.append((c, q[:1500], want))
t = time.time(); place = context.Place(repo, old); took = time.time() - t
if len(qs) > MOST: qs = [qs[i * len(qs) // MOST] for i in range(MOST)]
LOADS = place.found.get("loads", {}); BACK_ = {}
for a_, some_ in LOADS.items():
    for b_ in some_: BACK_.setdefault(b_, []).append(a_)
out = []; import contextlib, io; from gmst import code_cli
def edits(c, want):
    """Of each file, the lines of the version that is asked about where the change was made. Found by what stood there, as other changes came in between."""
    found, path, last = {}, None, None
    had = {p: git("show", f"{old}:{p}").split("\n") for p in want}
    for l in git("diff-tree", "-p", "-U1", "--no-commit-id", "-r", c).split("\n"):
        if l.startswith("--- "): path = l[6:] if l[6:] in had else None; last = None; continue
        if l.startswith("+++ ") or path is None: continue
        if l.startswith("@@"): near = int(re.match(r"@@ -(\d+)", l)[1]); last = None; at = near; continue
        if l[:1] == "+":
            if last: found.setdefault(path, set()).add(last)
            continue
        if l[:1] not in "- ": continue
        same = [n for n, x in enumerate(had[path], 1) if x == l[1:]] if len(l.strip()) > 6 else []
        here = min(same, key=lambda n: abs(n - at)) if same else None
        if l[:1] == "-" and here: found.setdefault(path, set()).add(here)
        last = (l[:1] == " " and here) or last; at += 1
    return found
def seen(found, some, near=3):
    """Share of the changed files where a line that was changed is among these: some, of each file its (first, last) lines."""
    return sum(any(a - near <= n <= b + near for n in ns for a, b in some.get(p, [])) for p, ns in found.items()) / len(found) if found else None
L = lambda a, b, c: ((a),) * 4 + ((b),) * 3 + ((c),) * 3
LAYOUTS = {"now": (context.SHOWN, 40, 2.5), "a": (L((3, 5), (2, 5), (1, 5)), 40, 2.5), "b": (((3, 5),) * 3 + ((2, 4),) * 3 + ((1, 3),) * 4, 40, 2.5), "c": (((3, 5),) * 4 + ((1, 5),) * 6, 40, 2.5), "d": (((3, 4),) * 4 + ((2, 4),) * 3 + ((1, 4),) * 3, 40, 2.5), "e": (((3, 5),) * 3 + ((2, 5),) * 4, 40, 2.5), "f": (((3, 5),) * 4 + ((2, 3),) * 6, 40, 2.5), "g": (((4, 5),) * 2 + ((3, 4),) * 2 + ((1, 4),) * 6, 40, 2.5)} if os.environ.get("LAYOUTS") else {}
def shown(q, want):
    got = context.answer(place, q); b = io.StringIO()
    with contextlib.redirect_stdout(b): code_cli._where(got)
    order_ = {f["path"]: n for n, f in enumerate(got["files"])}; cut = lambda some, n: sorted(some, key=lambda p: order_.get(p, 99))[:n]
    BES = {f["path"] for f in got["files"]} | set(got.get("also", [])) | {x["path"] for f in got["files"] for x in f.get("with", [])} | {p for f in got["files"] if "with" not in f for k, n in (("users", 5), ("uses", 5), ("tests", 3), ("along", 3)) for p in cut(f.get(k, []), n)}
    t = b.getvalue() + "\n".join(got.get("also", [])); w = set(want); full = {f["path"] for f in got["files"] if "code" in f}
    return {"size": len(b.getvalue()), "listed": len(w & {f["path"] for f in got["files"]}) / len(w), "code": len(w & full) / len(w), "named": sum(p in t for p in w) / len(w), "beside": len(w & BES) / len(w), "guess": float(bool(got.get("strange"))), "none": float(not got["files"]),
            "lines": seen(EDITS, {f["path"]: [(n, n) for e in f["code"] for n, _ in e["lines"]] for f in got["files"] if "code" in f}),
            "point": seen(EDITS, {f["path"]: [(n, n) for e in f.get("code", []) for n, _ in e["lines"]] + [(e["line"], e["end"]) for e in f.get("code", []) if e["in"]] + ([(e["line"], e["end"]) for e in f["makes"]] if "code" in f else [(f["best"][0],) * 2] if f["best"] else []) for f in got["files"]})}
if os.environ.get("PLAIN"): meaning.ready = lambda: False
for c, q, want in qs:
    want = [p for p in want if p in place.at]
    if not want: continue
    EDITS = edits(c, want)
    t = time.time(); s = place.sides(q); got = place.rank(q, s); took1 = time.time() - t
    context.BODY = 1; plain = place.sides(q); context.BODY = 0.4  # the two to compare with: words in the files, and words in the log, each word alike
    order = lambda d: [place.files[i] for i, _ in sorted(d.items(), key=lambda x: -x[1])[:10]]
    near = {place.at[y] for i, _ in got[:10] for y in [*LOADS.get(place.files[i], []), *BACK_.get(place.files[i], [])] if y in place.at}
    keep = near | set().union(*(sorted(v, key=lambda i: -v[i])[:60] for v in s.values())) | {place.at[p] for p in want}
    keep = sorted(keep); out.append({"c": c, "q": q, "want": want, "edits": {k: sorted(v) for k, v in EDITS.items()}, "s": round(took1, 3), "shown": shown(q, want), "layouts": {k: (setattr(context, "SHOWN", v[0]), setattr(context, "STEP", v[1]), setattr(context, "GAP", v[2]), shown(q, want))[3] for k, v in LAYOUTS.items()},  "gmst": [place.files[i] for i, _ in got[:10]], "bm25": order(plain["text"]), "log": order(plain["before"]), "files": [place.files[i] for i in keep], "sides": {k: [round(v.get(i, 0), 4) for i in keep] for k, v in s.items()}, "size": [place.long[i] for i in keep]})
if os.environ.get("MISSED"):  # one file of a change is left out: is it found from the others?
    rows = []
    for x in out:
        w = [place.at[p] for p in x["want"]]
        if len(w) < 2: continue
        for hide in [*w, None]:  # None: nothing is missing
            known = tuple(i for i in w if i != hide); s = place.sides(x["q"]); got = [(i, v) for i, v in place.rank(x["q"], s, known) if i not in known]
            alone = [i for i, _ in place.rank(x["q"]) if i not in known]
            at = lambda some: some.index(hide) if hide in some else 999
            raw = lambda i: {"pair": round(sum(place.pairs[k][i] / (1 + place.all[k]) for k in known), 4), "times": round(max(place.pairs[k][i] for k in known), 3), "test": max(place.tests(k).get(i, 0) for k in known), "uses": sum(i in place.loads.get(k, ()) for k in known), "used": sum(k in place.loads.get(i, ()) for k in known), "by": len(place.loaded.get(i, ()))}
            rows.append({"c": x["c"], "hide": hide is not None, "at": at([i for i, _ in got]), "alone": at(alone), "role": hide is not None and context.work.role(place.files[hide]), "top": [{"y": i == hide, "score": round(v, 3), **{k: round(z.get(i, 0), 3) for k, z in s.items()}, **raw(i), "istest": i in place.checks} for i, v in got[:12]]})
    json.dump(rows, open(to.replace("ctx_", "miss_"), "w")); h = [r for r in rows if r["hide"]]
    print("MISSED", repo.split("/")[-1], len(h), {k: [round(100 * sum(r[k] < n for r in h) / max(1, len(h)), 1) for n in (1, 3, 5, 10)] for k in ("at", "alone")})
def mean(k): return [round(100 * sum(len(set(x[k][:n]) & set(x["want"])) / (len(x["want"]) if n > 1 else 1) for x in out) / max(1, len(out)), 1) for n in (10, 1)]
json.dump({"repo": repo, "old": old, "files": len(place.files), "past": len(place.past), "loads": LOADS, "all": place.files, "uses": {place.files[i]: {place.files[j]: n for j, n in c.items()} for i, c in place.uses.items()}, "took": round(took), "qs": out}, open(to, "w"))
print("RESULT", repo.split("/")[-1], len(out), "questions", len(place.files), "files", len(place.past), "changes; ready in", round(took), "s; found@10, first@1: gmst", mean("gmst"), "bm25", mean("bm25"), "log", mean("log"))

print("SHOWN", repo.split("/")[-1], {k: round((lambda v: sum(v) / max(1, len(v)))([x["shown"][k] for x in out if x["shown"][k] is not None]), 3) for k in ("size", "listed", "code", "named", "beside", "guess", "none", "lines", "point")})

# Semble (github.com/MinishLab/semble) on the same questions: files in the order it gives them, and how many it shows in as many letters as gmst used
if os.environ.get("SEMBLE"):
    from semble import SembleIndex
    subprocess.run(["git", "-C", repo, "checkout", "-q", "--force", old], check=True)
    t = time.time(); index = SembleIndex.from_path(repo); ready = time.time() - t; rows = []
    for x in out:
        t = time.time(); r = index.search(x["q"], top_k=60); took = time.time() - t; w = set(x["want"]); order, room, used = [], x["shown"]["size"], 0; saw = set(); spans = {}
        for one in r:
            p = one.chunk.file_path.replace("\\", "/")
            if p.startswith("work/"): p = p.split("/", 2)[2]
            if p not in order: order.append(p)
            used += len(one.chunk.content) + 60
            if used <= room: saw.add(p); spans.setdefault(p, []).append((one.chunk.start_line, one.chunk.end_line))
        five = {one.chunk.file_path.replace("\\", "/") for one in r[:5]}
        rows.append({"c": x["c"], "order": order[:30], "at10": len(w & set(order[:10])) / len(w), "at1": float(bool(order) and order[0] in w), "at25": len(w & set(order[:25])) / len(w), "room": len(w & saw) / len(w), "lines": seen({k: set(v) for k, v in x["edits"].items()}, spans), "usual": len(w & five) / len(w), "usual_size": sum(len(one.chunk.content) + 60 for one in r[:5]), "s": took})
    json.dump(rows, open(to.replace("ctx_", "semble_"), "w"))
    print("SEMBLE", repo.split("/")[-1], round(ready, 1), "s;", {k: round((lambda v: sum(v) / max(1, len(v)))([y[k] for y in rows if y[k] is not None]), 3) for k in ("at10", "at1", "at25", "room", "lines", "usual", "usual_size", "s")}, "sample", rows[0]["order"][:2] if rows else "")

for k in LAYOUTS:
    print("LAYOUT", repo.split("/")[-1], k, {m: round((lambda v: sum(v) / max(1, len(v)))([x["layouts"][k][m] for x in out if x["layouts"][k][m] is not None]), 3) for m in ("size", "listed", "code", "lines", "point")})
