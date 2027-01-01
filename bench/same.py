"""Does the new walk through the code come to the same answer as the old one? same.py REPO OUT"""
import importlib.util, json, os, sys, time
from gmst import drop, git, unused
here = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("gmst.old_unused", os.path.join(here, "old_unused.py")); old = importlib.util.module_from_spec(spec); sys.modules[spec.name] = old; spec.loader.exec_module(old)
new, prev = (unused.Repo._walk, unused.Repo._tell), (old.Repo._walk, old.Repo._tell); assert "Walk" not in prev[0].__code__.co_names and "Idle" in new[1].__code__.co_names and "Idle" not in prev[1].__code__.co_names
repo, out = sys.argv[1:3]; commit = git.commit(repo, "HEAD"); got = {}; seen = {}
for name, (walk, tell) in (("old", prev), ("new", new)):
    sets = []
    def kept(self, begin, known, walk=walk, sets=sets):
        r = walk(self, begin, known); sets.append(sorted(r)); return r
    unused.Repo._walk, unused.Repo._tell = kept, tell; t = time.time()
    u = drop.Version(repo, commit).uses(lambda **_: None, lambda: False, seen); t = time.time(); idle = u.look()
    got[name] = json.dumps([idle, u.offered, sets], default=str, sort_keys=True); print(name, len(idle), "unused", len(u.offered), "offered", len(sets), "walks", sum(map(len, sets)), "reached", round(time.time() - t, 1), "s", flush=True)
same = got["old"] == got["new"]; print("SAME" if same else "DIFFERENT"); json.dump({"same": same, "letters": len(got["new"])}, open(out, "w")); sys.exit(not same)
