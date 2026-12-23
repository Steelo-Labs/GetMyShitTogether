"""The index: one SQLite file per scanned root, kept in the tool's own folder."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from .paths import workspace

SCHEMA = """
CREATE TABLE IF NOT EXISTS files(
  path TEXT PRIMARY KEY, name TEXT, ext TEXT, kind TEXT, size INT, mtime INT,
  state TEXT,            -- ok | pinned | cloud | sorted | beside
  gen INT, partial TEXT, full TEXT, text TEXT, year INT);
CREATE INDEX IF NOT EXISTS files_size ON files(size);
CREATE INDEX IF NOT EXISTS files_full ON files(full);
CREATE TABLE IF NOT EXISTS units(path TEXT PRIMARY KEY, why TEXT, size INT, count INT, gen INT);
CREATE TABLE IF NOT EXISTS keepers(path TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS overrides(path TEXT PRIMARY KEY, folder TEXT);
CREATE TABLE IF NOT EXISTS judged(
  path TEXT PRIMARY KEY, size INT, mtime INT, recipe TEXT, folder TEXT, conf REAL, why TEXT);
CREATE TABLE IF NOT EXISTS moves(
  src TEXT PRIMARY KEY, dst TEXT, job TEXT,  -- dupe | tidy | review
  folder TEXT, conf REAL, why TEXT, size INT, mtime INT, keeper TEXT);
CREATE INDEX IF NOT EXISTS moves_folder ON moves(folder);
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
"""


class Store:
    def __init__(self, root: Path):
        self.root = root
        self.dir = workspace(root)
        self.db = sqlite3.connect(self.dir / "index.sqlite", check_same_thread=False, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;" + SCHEMA)

    def get(self, key: str, default=None):
        row = self.db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def set(self, key: str, value) -> None:
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (key, json.dumps(value)))

    def rows(self, sql: str, args=()) -> list[sqlite3.Row]:
        return self.db.execute(sql, args).fetchall()

    def close(self) -> None:
        self.db.close()
