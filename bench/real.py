"""real.py REPO OUT: past changes that brought their own tests. Kept: those whose tests fail on the version before and pass on the version after, with no new file and no new name that only the tests know."""
import json, os, re, subprocess, sys, time
from gmst import context, work
repo, to = os.path.abspath(sys.argv[1]), sys.argv[2]
WANT, LOOK, TILL = int(os.environ.get("WANT", 6)), 250, time.time() + 1320
JS = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".mts"); log = lambda *a: print(*a, flush=True)
def sh(c, cwd=repo, t=400):
    try: r = subprocess.run(c, cwd=cwd, shell=isinstance(c, str), capture_output=True, text=True, encoding="utf8", errors="replace", timeout=t, env={**os.environ, "CI": "1", "DO_NOT_TRACK": "1", "HUSKY": "0"}); return r.returncode, r.stdout + r.stderr
    except subprocess.TimeoutExpired: return 124, "timeout"
def git(*a): return subprocess.run(["git", "-C", repo, *a], capture_output=True, text=True, encoding="utf8", errors="replace").stdout
def base(path):
    """The nearest folder above a test with a package.json that knows vitest or jest: (folder, tool)."""
    d = os.path.dirname(path)
    while True:
        f = os.path.join(repo, d, "package.json")
        if os.path.exists(f):
            t = open(f, encoding="utf8").read()
            for k in ("vitest", "jest"):
                if f'"{k}"' in t or f"{k} " in t: return d, k
        if not d: return None
        d = os.path.dirname(d)
def install(py):
    if py:
        if os.path.exists(repo + "/uv.lock"): return sh("uv sync --all-extras --all-groups", t=600)
        sh("[ -d .venv ] || uv venv -p 3.12 .venv")
        some = [f for f in ("requirements.txt", "requirements-dev.txt", "requirements/dev.txt", "requirements/test.txt", "test/requirements.txt") if os.path.exists(f"{repo}/{f}")]
        a = sh("uv pip install -p .venv pytest pytest-asyncio pytest-mock " + " ".join("-r " + f for f in some), t=600); b = sh("uv pip install -p .venv -e .", t=600) if os.path.exists(repo + "/pyproject.toml") else (0, ""); return (a[0], a[1] + b[1])
    for f, c in (("pnpm-lock.yaml", "corepack pnpm install --no-frozen-lockfile"), ("yarn.lock", "corepack yarn install"), ("bun.lock", "npx -y bun install"), ("bun.lockb", "npx -y bun install"), ("package-lock.json", "npm ci || npm install --legacy-peer-deps")):
        if os.path.exists(f"{repo}/{f}"): return sh("yes | " + c, t=600)
    return sh("npm install --legacy-peer-deps", t=600)
def run(tests):
    if tests[0].endswith(".py"):
        return sh(("uv run --no-sync " if os.path.exists(repo + "/uv.lock") else ".venv/bin/") + ("python -m pytest" if os.path.exists(repo + "/uv.lock") else "python -m pytest") + " -q -x --no-header -p no:cacheprovider " + " ".join(tests))
    out = 0, ""
    for d, tool in {base(t) for t in tests}:
        mine = [os.path.relpath(t, d or ".") for t in tests if base(t) == (d, tool)]; quoted = " ".join(f"'{m}'" for m in mine)
        r = sh(f"npx {'vitest run' if tool == 'vitest' else 'jest --ci'} {quoted}", os.path.join(repo, d)); out = max(out[0], r[0]), out[1] + r[1]
    return out
PASSED = re.compile(r"\d+ (?:passed|passing)")
def clean(c): git("reset", "-q", "--hard"); git("clean", "-fdq", "-e", "node_modules", "-e", ".venv"); git("checkout", "-q", "--force", c)
def main():
    kept, tried, last = [], 0, None
    for c in git("log", "--no-merges", "--format=%H", f"-{LOOK}").split():
        if len(kept) == WANT or time.time() > TILL or tried > 25: break
        ch = [x.split("\t") for x in git("diff-tree", "-r", "--no-commit-id", "--name-status", "-M", c).split("\n") if x]
        code = [x for x in ch if os.path.splitext(x[-1])[1].lower() in context.KINDS]
        tests = [x[-1] for x in code if work.role(x[-1]) == "test" and re.search(r"(?:^|/)test_[^/]*\.py$|_test\.py$|\.(?:test|spec)\.[jt]sx?$", x[-1])]
        src = [x for x in code if work.role(x[-1]) != "test"]
        q = context.said(git("show", "-s", "--format=%B", c)); first = q.split("\n")[0]
        if not tests or not 1 <= len(src) <= 5 or any(x[0] != "M" for x in src) or len(first.split()) < 4 or len({t.endswith(".py") for t in tests}) > 1: continue
        if any("e2e" in t or "playwright" in t for t in tests): continue
        tests = [t for t in tests if not t.endswith(JS) or base(t)] if tests[0].endswith(JS) else tests
        if not tests: continue
        old = git("rev-parse", c + "^").strip(); tried += 1; clean(old)
        before = "\n".join(git("show", f"{old}:{x[-1]}") for x in src); after = "\n".join(git("show", f"{c}:{x[-1]}") for x in src)
        asks = "\n".join(l[1:] for l in git("diff", "-U0", old, c, "--", *tests).split("\n") if l.startswith("+"))
        fresh = {w for w in re.findall(r"\b[A-Za-z_]\w{3,}\b", asks) if w in after and w not in before and not git("grep", "-lw", w, old)}
        if fresh: log("new names", c[:9], first[:60], sorted(fresh)[:4]); continue
        lock = git("rev-parse", *(f"{old}:{f}" for f in ("package.json", "pnpm-lock.yaml", "yarn.lock", "package-lock.json", "uv.lock", "requirements.txt", "pyproject.toml") if git("ls-tree", old, f)))
        if lock != last:
            r = install(tests[0].endswith(".py")); last = lock
            if r[0]: log("install", r[0], r[1][-300:].replace("\n", " / "))
        git("checkout", "-q", c, "--", *tests); a = run(tests)
        git("checkout", "-q", c, "--", *[x[-1] for x in src]); b = run(tests)
        ok = a[0] not in (0, 124) and b[0] == 0 and PASSED.search(b[1]); log("KEPT" if ok else "no", c[:9], first[:70], "before", a[0], "after", b[0], "" if ok else b[1][-200:].replace("\n", " / "))
        if ok: kept.append({"c": c, "old": old, "q": q[:1500], "src": [x[-1] for x in src], "tests": tests})
    json.dump({"repo": repo, "tried": tried, "kept": kept}, open(to, "w")); log("RESULT", os.path.basename(repo), len(kept), "of", tried)
if __name__ == "__main__": main()
