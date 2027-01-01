"""judged.py REPO OUT: what agents made of real past jobs, judged by the tests that came with the real change. bench/jobs.json: id, repo, old, c, src, tests, arms {name: diff}."""
import json, os, subprocess, sys
import real
from real import clean, git, install, log, run, repo
to = sys.argv[2]; name = os.path.basename(repo); rows = []; last = None
for j in json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "jobs.json"), encoding="utf8")):
    if j["repo"] != name: continue
    clean(j["old"]); lock = [git("rev-parse", f"{j['old']}:{f}") for f in ("package.json", "pnpm-lock.yaml", "yarn.lock", "package-lock.json", "uv.lock", "requirements.txt", "pyproject.toml")]
    if lock != last: r = install(j["tests"][0].endswith(".py")); last = lock; r[0] and log("install", r[0], r[1][-300:])
    true = git("diff", "--binary", j["old"], j["c"], "--", *j["src"])
    for arm, diff in {"nothing": "", "real": true, **j["arms"]}.items():
        clean(j["old"]); applied = None
        if diff.strip():
            p = subprocess.run(["git", "-C", repo, "apply", "--whitespace=nowarn", "-"], input=diff.encode(), capture_output=True); applied = p.returncode == 0
            if not applied: log(j["id"], arm, "does not apply", p.stderr.decode()[-300:])
        changed = [l[3:] for l in git("status", "--porcelain", "-uall").split("\n") if l]
        git("checkout", "-q", j["c"], "--", *j["tests"])
        code, said = run(j["tests"])
        if code: code, said = run(j["tests"])  # once more, so that a slow machine is no failure
        rows.append({"id": j["id"], "arm": arm, "ok": code == 0, "applied": applied, "changed": changed, "said": said[-1500:]}); log(j["id"], arm, "PASSED" if code == 0 else "failed", changed[:6])
json.dump(rows, open(to, "w"))
