"""Several processes give what one gives, in the same order."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from test_before import Repo, words_only  # noqa: F401

from gmst import before, crew, git
from gmst.scan import Cancelled

pytestmark = pytest.mark.skipif(not git.there(), reason="git is not here")


def _double(repo, some):
    return [repo + str(x * 2) for x in some]


def _stop(repo, some):
    raise OSError("no more hands")


JOBS = list(range(crew.PART * 3 + 5))


def test_in_order_however_many_do_it(monkeypatch):
    alone = list(crew.share(_double, "a", JOBS, 0, lambda: False))
    monkeypatch.setattr(crew, "hands", lambda size: 2)
    assert list(crew.share(_double, "a", JOBS, 0, lambda: False)) == alone
    assert [x for some in alone for x in some] == [f"a{x * 2}" for x in JOBS]


def test_little_work_is_done_here():
    assert crew.hands(crew.WORTH - 1) == 1 and 1 <= crew.hands(1 << 40) <= crew.MOST


def test_where_no_other_process_may_start(monkeypatch):
    def no(*_, **__):
        raise PermissionError("not here")

    monkeypatch.setattr(crew, "hands", lambda size: 2)
    monkeypatch.setattr(crew, "ProcessPoolExecutor", no)
    assert len(list(crew.share(_double, "a", JOBS, 0, lambda: False))) == 4


def test_somebody_stops_it(monkeypatch):
    for many in (1, 2):
        monkeypatch.setattr(crew, "hands", lambda size, many=many: many)
        with pytest.raises(Cancelled):
            list(crew.share(_double, "a", JOBS, 0, lambda: True))


def test_what_goes_wrong_is_told(monkeypatch):
    monkeypatch.setattr(crew, "hands", lambda size: 2)
    with pytest.raises(OSError, match="no more hands"):
        list(crew.share(_stop, "a", JOBS, 0, lambda: False))


def test_a_repository_reads_the_same_either_way(tmp_path, monkeypatch, words_only):
    r = Repo(tmp_path / "garden")
    r.commit({f"garden/bed{n}.py": f'def dig{n}(x):\n    """Turn bed {n}."""\n    return x + {n}\n' for n in range(60)})
    (r.root / "garden/bed7.py").write_text("def hoe(x):\n    return x\n")  # only the folder has it
    found = []
    for many in (1, 2):
        monkeypatch.setenv("GMST_HOME", str(tmp_path / f"home{many}"))
        monkeypatch.setattr(crew, "hands", lambda size, many=many: many)
        got = before.look(str(r.root), git.now(str(r.root)))
        found.append({k: got[k] for k in ("items", "idle", "has", "files")})
    assert found[0] == found[1] and any(e["name"] == "hoe" for e in found[0]["items"])


def test_what_a_repository_plants_is_not_run(tmp_path):
    """A new Python looks into the folder that it is started in first, and that is the repository."""
    r = Repo(tmp_path / "garden")
    mark = tmp_path / "ran"
    planted = f"open({str(mark)!r}, 'a').write('x')\nraise ImportError\n"
    some = {f"{name}.py": planted for name in ("pickle", "multiprocessing", "json", "gmst")}
    r.commit(some | {f"garden/bed{n}.py": f"def dig{n}(x):\n    return x + {n}\n" for n in range(60)})
    put = tmp_path / "bin" / "start.py"  # as pip makes it: a program in a folder of its own
    put.parent.mkdir()
    put.write_text(
        "import sys\nfrom gmst import cli, crew\ncrew.hands = lambda size: 2\n"
        "if __name__ == '__main__':\n    sys.exit(cli.main(['check', '--ahead']))\n"
    )
    env = {k: v for k, v in os.environ.items() if k != "PYTHONSAFEPATH"}
    env |= {"GMST_HOME": str(tmp_path / "home"), "GMST_STRICT": "1", "PYTHONPATH": str(Path(crew.__file__).parents[1])}
    done = subprocess.run([sys.executable, str(put)], cwd=r.root, env=env, capture_output=True, text=True)
    assert not mark.exists() and done.returncode == 0, done.stderr


def test_other_programs_are_started_as_before(monkeypatch):
    monkeypatch.delenv("PYTHONSAFEPATH", raising=False)
    monkeypatch.setattr(crew, "hands", lambda size: 2)
    assert list(crew.share(_double, "a", JOBS, 0, lambda: False)) and "PYTHONSAFEPATH" not in os.environ
