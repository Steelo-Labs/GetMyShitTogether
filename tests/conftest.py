import os
from pathlib import Path

import pytest

from gmst import dupes, mess, plan, scan
from gmst import paths as P
from gmst.store import Store


@pytest.fixture(autouse=True)
def own_home(tmp_path, monkeypatch):
    monkeypatch.setenv("GMST_HOME", str(tmp_path / "home"))
    for k in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        monkeypatch.delenv(k, raising=False)
    P.synced_dirs.cache_clear()
    monkeypatch.setattr(
        mess, "world", lambda: ({}, tmp_path / "nobody", "win32")
    )  # never the real caches of whoever runs this
    # On Windows pytest works inside AppData, which the tool rightly refuses.
    monkeypatch.setattr(P, "SYSTEM_DIRS", P.SYSTEM_DIRS - {"appdata"})
    # On a Mac it works inside /private, which belongs to the system as well.
    refused = P.is_posix_system
    monkeypatch.setattr(P, "is_posix_system", lambda root: tmp_path not in (root, *root.parents) and refused(root))
    yield
    P.synced_dirs.cache_clear()


class Drive:
    """A small made-up drive."""

    def __init__(self, root: Path):
        self.root = root
        root.mkdir()
        self.store = Store(root)

    def put(self, path: str, data: bytes | str = "", when: int = 1_600_000_000) -> Path:
        p = self.root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data.encode() if isinstance(data, str) else data)
        os.utime(p, (when, when))
        return p

    def files(self) -> dict[str, bytes]:
        """All but the lists that the tool writes about its own moves."""
        return {
            k: p.read_bytes()
            for p in self.root.rglob("*")
            if p.is_file() and not (k := p.relative_to(self.root).as_posix()).startswith(P.LOG + "/")
        }

    def look(self, **settings) -> dict[str, str]:
        """Scan and plan. Returns {from: to}."""
        self.store.set("settings", settings)
        scan.scan(self.store)
        dupes.find(self.store)
        plan.make(self.store)
        return self.moves()

    def moves(self) -> dict[str, str]:
        return {r["src"]: r["dst"] for r in self.store.rows("SELECT src,dst FROM moves")}


@pytest.fixture
def drive(tmp_path):
    d = Drive(tmp_path / "drive")
    yield d
    d.store.close()
