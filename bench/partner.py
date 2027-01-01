"""partner.py REPO OUT: for each question, the first ten files, and of each the files that hang together with it in any way: which of those changed too, and which does the answer show today."""
import os, sys, re, json, math, collections
src = open(os.path.join(os.path.dirname(__file__), "ctx.py"), encoding="utf8").read(); exec(src[: src.index("if len(qs) > MOST")])
from gmst import git as G, work
qs = [qs[i * len(qs) // 80] for i in range(80)] if len(qs) > 80 else qs
ADDRESS = re.compile(r"""["'`](?:\$\{[^}`]*\}|https?://[^/"'`\s]+)?(/[\w\-./:${}<>*\[\]()]{2,90})(?=["'`?#])""")
FILE = re.compile(r"\.(?:png|jpe?g|svg|gif|ico|css|js|mjs|tsx?|jsx?|py|dart|html?|json|md|ya?ml|txt|woff2?|webp|mp[34]|sh|vue|pdf|xml|csv)$", re.I)
def plain(a):
    a = re.sub(r"\$\{[^}]*\}|\{[^}]*\}|<[^>]*>|\[[^\]]*\]|:\w+", "*", a).rstrip("/")
    return a if a.count("/") and not a.startswith("//") and ".." not in a and not FILE.search(a) and len(a) > 3 and re.search(r"[a-z]{2}", a) else None
def route(p):
    m = re.search(r"(?:^|/)app/(.*?)/?(?:route|page)\.[tj]sx?$", p) or re.search(r"(?:^|/)pages/(.+?)(?:/index)?\.[tj]sx?$", p)
    return plain("/" + "/".join(x for x in m[1].split("/") if x and not x.startswith(("(", "@")))) if m else None
has = collections.defaultdict(set)
for i, raw in zip(range(len(place.files)), G.read(repo, place.blobs)):
    for m in ADDRESS.finditer(raw.decode("utf-8", "replace")):
        if a := plain(m[1]): has[a].add(i)
    if a := route(place.files[i]): has[a].add(i)
addr = collections.defaultdict(collections.Counter)
for a, some in has.items():
    if 1 < len(some) <= 40:
        for i in some:
            for j in some:
                if i != j: addr[i][j] += 1 / math.log2(1 + len(some))
rows = []; lost = collections.Counter()
for c, q, want in qs:
    w = {place.at[p] for p in want if p in place.at}
    if not w: continue
    best = place.rank(q); likely = dict(best); pos = {i: n for n, (i, _) in enumerate(best, 1)}; high = best[0][1] if best else 0
    names = {place.at[f["path"]]: n for n, f in enumerate(context.answer(place, q)["files"], 1)}
    ent = []
    for i in [i for i, n in names.items() if n <= 10]:
        T, L, B, P = place.tests(i), place.loads.get(i, []), place.loaded.get(i, []), place.pairs.get(i, {})
        by = lambda some, n: sorted(some, key=lambda j: -likely.get(j, -99))[:n]; cut = lambda some, n: sorted(some, key=lambda j: names.get(j, 99))[:n]
        now = set(cut(place.users(i), 5)) | set(cut(by(L, 999), 5)) | set(cut([j for j, n in T.items() if n > 0.05], 3)) | {j for j in [x for x, _ in best[:3]] if j != i and P.get(j, 0) > 0}
        now = {j for j, _ in place.partners(i, likely)} if hasattr(place, 'partners') else now
        cand = now | set(by(L, 30)) | set(by(B, 15)) | set(list(T)[:6]) | set(sorted(P, key=lambda j: -P[j])[:12]) | set(by(P, 8)) | {j for j, _ in addr[i].most_common(8)} | set(place.users(i)[:12]) | {j for j in w if j != i and (j in L or j in B or j in T or P.get(j) or addr[i][j])}
        cand.discard(i)
        ent.append({"i": i, "y": i in w, "n": names[i], "all": place.all[i], "nl": len(L), "nb": len(B), "c": [[j, int(j in w), int(j in now), pos.get(j, 999), round(likely.get(j, -99) - high, 2), int(j in L), int(j in B), len(place.loaded.get(j, [])), len(place.loads.get(j, [])), place.uses[i][j] if i in place.uses else 0, place.uses[j][i] if j in place.uses else 0, round(P.get(j, 0), 2), place.all[j], T.get(j, 0), round(addr[i][j], 2), int(place.files[i].rpartition("/")[0] == place.files[j].rpartition("/")[0]), int(j in place.checks)] for j in cand]})
    rows.append({"c": c, "w": sorted(w), "names": names, "ent": ent, "miss": {j: [pos.get(j, 999), max((round(place.pairs[i][j], 2) for i in w if i != j and i in place.pairs), default=0), int(any(j in place.loads.get(i, ()) or i in place.loads.get(j, ()) for i in w if i != j)), round(max((addr[i][j] for i in w if i != j), default=0), 2)] for j in w}})
json.dump({"repo": repo, "files": place.files, "addresses": len(has), "linked": sum(map(len, addr.values())), "q": rows}, open(to, "w"))
print("PARTNER", repo.split("/")[-1], len(rows), "questions", len(has), "addresses")
