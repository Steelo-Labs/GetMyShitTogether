"""hist.py REPO OUT: what each step of the main line left behind: new things nobody uses, old things it made idle, and jobs it did a second time."""
import json, os, re, subprocess, sys, time
from gmst import added, before, git, telling, twice
repo, out = os.path.abspath(sys.argv[1]), sys.argv[2]
LIMIT, STEPS = float(os.environ.get("HIST_SECONDS", 1150)), int(os.environ.get("HIST_STEPS", 150))
AGENT = re.compile(r"co-authored-by:[^\n]*(claude|cursor|copilot|codex|devin|gemini|aider|amp\b|windsurf|openhands|jules|factory|qwen|deepseek|kimi|opencode)|generated with[^\n]*(claude|codex|cursor|opencode)|claude\.ai/code|noreply@anthropic|cursoragent|🤖", re.I)
g = lambda *a: subprocess.run(["git", "-C", repo, *a], capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
line = g("log", "--first-parent", f"-{STEPS + 1}", "--format=%H").split()[::-1]
t0, steps, state = time.time(), [], None
def things(look):
    return {(e["path"], e["name"]): e for e in look["items"] if e["kind"] not in ("command", "script") and e.get("followed")}
def short(e):
    return {k: e.get(k) for k in ("path", "line", "end", "name", "kind", "role", "idle", "n", "does", "open")}
old = before.look(repo, line[0]); was = things(old)
for a, b in zip(line, line[1:]):
    if time.time() - t0 > LIMIT: break
    files = [f.split("\t")[-1] for f in g("diff", "--name-status", "--no-renames", a, b).splitlines()]
    code = [f for f in files if os.path.splitext(f)[1] in (".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".dart", ".vue", ".svelte")]
    if not code:
        continue
    t = time.time()
    look = before.look(repo, b); now = things(look)
    gone = {n.rsplit(".", 1)[-1] for _, n in was.keys() - now.keys()}
    fresh = [k for k in now.keys() - was.keys() if k[1].rsplit(".", 1)[-1] not in gone]
    blobs = {p: x for p, x, _ in git.files(repo, b)}
    read = lambda _, some: [raw.decode("utf-8", "replace").replace("\r\n", "\n") for raw in git.read(repo, [blobs[p] for p in some])]
    mine = {k for k in fresh if now[k]["role"] in ("product", "tool")}
    pairs, copies = [], []
    if mine and len(mine) < 400:
        pairs = [{"sure": x["sure"], "one": short(x["items"][0][1]), "two": short(x["items"][1][1])} for x in twice.find([look], read, True, only=mine)]
        try:
            copies = [{k: x[k] for k in ("path", "line", "name", "lines", "times")} | {"also": x["also"][:3]} for x in added.look(repo, a, b)["found"]]
        except ValueError as e:
            copies = [str(e)]
    said = g("log", "--format=%an%n%ae%n%B", f"{a}..{b}")
    steps.append({
        "from": a, "to": b, "at": int(g("log", "-1", "--format=%ct", b) or 0), "title": g("log", "-1", "--format=%s", b).strip()[:160],
        "agent": bool(AGENT.search(said)), "files": len(files), "code": len(code), "commits": len(g("log", "--format=%H", f"{a}..{b}").split()),
        "plus": sum(int(x.split("\t")[0]) for x in g("diff", "--numstat", a, b).splitlines() if x[0].isdigit() and x.split("\t")[-1] in code),
        "new": [short(now[k]) for k in fresh],
        "orphans": [short(now[k]) | {"was": was[k]["n"]} for k in now.keys() & was.keys() if now[k]["idle"] and not was[k]["idle"]],
        "pairs": pairs, "copies": copies, "took": round(time.time() - t, 1)})
    old, was = look, now
end = {f"{p}\t{n}": [e["idle"], e["n"]] for (p, n), e in was.items()}
names = {n.rsplit(".", 1)[-1] for _, n in was}
for i, s in enumerate(steps):
    s["left"] = len(steps) - 1 - i
    for e in s["new"] + s["orphans"]:
        e["end"] = end.get(f"{e['path']}\t{e['name']}") or (["moved", 0] if e["name"].rsplit(".", 1)[-1] in names else ["gone", 0])
json.dump({"steps": steps, "items": len(was), "idle": sum(bool(v[0]) for v in end.values())}, open(out, "w"))
new = [e for s in steps for e in s["new"] if e["role"] in ("product", "tool")]
print(len(steps), "steps", sum(s["agent"] for s in steps), "by agents; new", len(new), "idle", sum(bool(e["idle"]) for e in new), "orphans", sum(len(s["orphans"]) for s in steps), "pairs", sum(len(s["pairs"]) for s in steps), "copies", sum(len(s["copies"]) for s in steps), round(time.time() - t0), "s")
