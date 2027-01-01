"""The counts of gmst compare for one version of one repository, to set beside those of others: score.py REPO OUT [VERSION]"""
import json, sys, time
from gmst import compare, drop, git
from gmst.scan import Progress
if sys.platform == "win32":
    import ctypes; ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)
t = time.time()
repo, out, said = sys.argv[1], sys.argv[2], (sys.argv[3:] or ["HEAD"])[0]
got = compare._counts(drop.Version(repo, git.commit(repo, said)), {}, lambda **_: None, lambda: False)
json.dump(got | {"commit": git.commit(repo, said), "took": round(time.time() - t, 1)}, open(out, "w"))
print(got, round(time.time() - t, 1), "s")
