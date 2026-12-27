"""The index: one SQLite file per scanned root, kept in the tool's own folder."""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

from .paths import another, identity, workspace

SCHEMA = """
CREATE TABLE IF NOT EXISTS files(
  path TEXT PRIMARY KEY, name TEXT, ext TEXT, kind TEXT, size INT, mtime INT,
  state TEXT,            -- ok | pinned | cloud | sorted | beside
  gen INT, partial TEXT, full TEXT, text TEXT, year INT);
CREATE TABLE IF NOT EXISTS totals(  -- the files directly in each folder, so that the map need not count them all again
  folder TEXT, kind TEXT, size INT, n INT, PRIMARY KEY(folder, kind)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS units(path TEXT PRIMARY KEY, why TEXT, size INT, count INT, gen INT);
CREATE TABLE IF NOT EXISTS spare(  -- folders that a program can make again, or that hold only leftovers
  path TEXT PRIMARY KEY, why TEXT, size INT, count INT, newest INT, gen INT);
CREATE TABLE IF NOT EXISTS closed(  -- what is never sorted nor indexed: the system, programs and hidden things. Only their size, for the map
  path TEXT PRIMARY KEY, why TEXT, size INT, count INT, gen INT);
CREATE TABLE IF NOT EXISTS inside(  -- the folders in a whole or a closed folder, for the map. Each without the folders that have a row themselves
  path TEXT PRIMARY KEY, unit TEXT, size INT, n INT, gen INT) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS choices(path TEXT PRIMARY KEY, choice TEXT);  -- discard | keep
CREATE TABLE IF NOT EXISTS offers(  -- what could go: only a question, until there is a choice
  path TEXT PRIMARY KEY, grp TEXT, why TEXT, size INT, n INT, newest INT, whole INT);
CREATE TABLE IF NOT EXISTS looks(  -- what a photo looks like, for as long as its size and date stay the same
  path TEXT PRIMARY KEY, size INT, mtime INT, reads INT, w INT, h INT, taken INT, hash TEXT, grey BLOB, hues BLOB);
CREATE TABLE IF NOT EXISTS alike(path TEXT PRIMARY KEY, grp INT, rank INT);  -- sets of photos that look the same
CREATE TABLE IF NOT EXISTS keepers(path TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS overrides(path TEXT PRIMARY KEY, folder TEXT);
CREATE TABLE IF NOT EXISTS spent(path TEXT PRIMARY KEY, folder TEXT);  -- folders chosen for files that have moved: only their lesson counts
-- An answer was about one file. Another one that comes in its place is not that file.
DROP TRIGGER IF EXISTS other_file;
DROP TRIGGER IF EXISTS no_file;
CREATE TRIGGER IF NOT EXISTS file_changed AFTER UPDATE OF size, mtime ON files
  WHEN old.size IS NOT new.size OR old.mtime IS NOT new.mtime
  BEGIN DELETE FROM overrides WHERE path=old.path AND folder='clear'; DELETE FROM keepers WHERE path=old.path; END;
CREATE TRIGGER IF NOT EXISTS file_moved AFTER UPDATE OF path ON files WHEN old.path<>new.path
  BEGIN INSERT OR REPLACE INTO spent SELECT path, folder FROM overrides WHERE path=old.path AND folder NOT IN ('stay', 'clear');
        DELETE FROM overrides WHERE path=old.path; DELETE FROM keepers WHERE path=old.path; END;
CREATE TRIGGER IF NOT EXISTS file_gone AFTER DELETE ON files
  BEGIN INSERT OR REPLACE INTO spent SELECT path, folder FROM overrides WHERE path=old.path AND folder NOT IN ('stay', 'clear');
        DELETE FROM overrides WHERE path=old.path; DELETE FROM keepers WHERE path=old.path; END;
CREATE TABLE IF NOT EXISTS lessons(  -- what a file looked like that a person put in another folder, for the next one like it
  path TEXT PRIMARY KEY, folder TEXT, kind TEXT, text TEXT);
CREATE TABLE IF NOT EXISTS judged(
  path TEXT PRIMARY KEY, size INT, mtime INT, recipe TEXT, folder TEXT, conf REAL, why TEXT);
CREATE TABLE IF NOT EXISTS moves(
  src TEXT PRIMARY KEY, dst TEXT, job TEXT,  -- dupe | tidy | review | clear
  folder TEXT, conf REAL, why TEXT, size INT, mtime INT, keeper TEXT);
CREATE TABLE IF NOT EXISTS names(  -- what a group of files is called. by: you | flat (no folder of its own) | model
  key TEXT PRIMARY KEY, name TEXT, by TEXT, sig TEXT);
CREATE INDEX IF NOT EXISTS moves_folder ON moves(folder);
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
"""


# Added later. An index made before that gets the column when it is opened.
ADDED = [("units", "newest", "INT"),
         ("choices", "sig", "TEXT"),            # what it was like when the person said so
         ("files", "ino", "TEXT"),              # which file on the disk it is, noted when it was read
         ("files", "begins", "INT"),           # where on the disk it begins, when the drive's own list was read
         ("files", "taken", "INT"),             # when a photo says it was taken, in seconds. 0: it does not say
         ("looks", "crops", "BLOB"),            # the hashes of parts of a photo, to find a cropped copy
         ("looks", "points", "BLOB"),           # its sharpest corners, to find any part of it
         ("looks", "ms", "INT"),                # how long a film is. Only films have it
         ("alike", "how", "TEXT"),              # crop: a part of the first one of its set
         ("moves", "grp", "TEXT"),              # the group it is in: the folder that has, before anyone names it
         ("moves", "n", "INT DEFAULT 1"),       # how many files it stands for
         ("moves", "whole", "INT DEFAULT 0"),   # a folder, moved in one piece
         ("moves", "lead", "TEXT")]             # the file it belongs to, such as the photo of these edits


_opening = threading.Lock()  # making a new index is no job for two at once: SQLite does not wait its turn there


class Store:
    def __init__(self, root: Path, room: str = ""):
        """room: an index of its own beside the one of the plan, for a part of the tool that makes moves of its own."""
        with _opening:
            self._open(root, room)

    def _open(self, root: Path, room: str) -> None:
        self.root = root
        self.disk = identity(root)
        self.dir = workspace(root, self.disk, room)
        self.db = sqlite3.connect(self.dir / "index.sqlite", check_same_thread=False, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL; PRAGMA cache_size=-100000; PRAGMA mmap_size=2000000000;" + SCHEMA)
        missing = [a for a in ADDED if a[1] not in self._columns(a[0])]
        if missing:
            self.db.execute("BEGIN IMMEDIATE")  # the page and a job may both be the first to open it
            with self.db:
                for table, column, kind in missing:
                    if column not in self._columns(table):
                        self.db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
        self.index()

    def _columns(self, table: str) -> set[str]:
        return {r["name"] for r in self.rows(f"PRAGMA table_info({table})")}

    def index(self, there: bool = True) -> None:
        """A million new rows go in much faster when these are only made afterwards."""
        for c in ("size", "full", "ext"):
            self.db.execute(f"CREATE INDEX IF NOT EXISTS files_{c} ON files({c})" if there else f"DROP INDEX IF EXISTS files_{c}")

    def get(self, key: str, default=None):
        row = self.db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def set(self, key: str, value) -> None:
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (key, json.dumps(value)))

    def rows(self, sql: str, args=()) -> list[sqlite3.Row]:
        return self.db.execute(sql, args).fetchall()

    def check(self) -> None:
        """Is this still the disk that was open? A stick can be swapped for another one while a page is open."""
        if another(self.disk, identity(self.root)):
            raise ValueError("Another drive has this name now. Open it again, so that it is looked at first.")

    def close(self) -> None:
        self.db.close()
