import json, sys, time
from gmst import tools, work
t = time.time()
tools.look([{"path": sys.argv[1], "version": "HEAD"}])
d = work.load("debt")
json.dump({k: d.get(k, []) for k in ("unused", "tested", "offered", "silent", "tangle", "busy")}, open(sys.argv[2], "w"))
print(round(time.time() - t, 1), "s")
