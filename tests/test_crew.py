"""Several processes give what one gives, in the same order."""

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
