import json, sys
from gmst import first, job, work
first.everything([{"path": sys.argv[1], "version": "HEAD"}], True)
f = work.load("found"); out = {"n": f["all"], "twice": f["twice"], "apart": f["apart"], "files": [x["path"] for x in f["files"]], "briefs": {}}
for k in ("helpers", "twice", "same", "silent"):
    for part in (1, 2):
        try: out["briefs"][f"{k}{part}"] = job.brief(job.pick([k], part), full=True)
        except Exception as e: out["briefs"][f"{k}{part}"] = repr(e)
json.dump(out, open(sys.argv[2], "w")); print(f["all"])
