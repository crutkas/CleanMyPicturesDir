"""Persistent SQLite cache for file hashes and EXIF so rescans are fast."""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Optional


SCHEMA = """
CREATE TABLE IF NOT EXISTS files (
    path       TEXT PRIMARY KEY,
    size       INTEGER NOT NULL,
    mtime_ns   INTEGER NOT NULL,
    sha256     TEXT,
    phash      TEXT,
    dhash      TEXT,
    width      INTEGER,
    height     INTEGER,
    taken_ts   INTEGER,
    taken_src  TEXT,
    camera     TEXT,
    is_image   INTEGER NOT NULL,
    embedding  BLOB,
    embed_model TEXT
);
CREATE INDEX IF NOT EXISTS idx_files_size   ON files(size);
CREATE INDEX IF NOT EXISTS idx_files_sha    ON files(sha256);
CREATE INDEX IF NOT EXISTS idx_files_taken  ON files(taken_ts);
"""

# Lightweight migration for databases created by earlier versions.
MIGRATIONS = [
    "ALTER TABLE files ADD COLUMN embedding BLOB",
    "ALTER TABLE files ADD COLUMN embed_model TEXT",
]


class Cache:
    def __init__(self, db_path: Path):
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(db_path))
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.executescript(SCHEMA)
        for stmt in MIGRATIONS:
            try:
                self.conn.execute(stmt)
            except sqlite3.OperationalError:
                pass  # already applied
        self.conn.commit()

    def get(self, path: str) -> Optional[sqlite3.Row]:
        self.conn.row_factory = sqlite3.Row
        cur = self.conn.execute("SELECT * FROM files WHERE path = ?", (path,))
        return cur.fetchone()

    def upsert(self, row: dict) -> None:
        cols = ",".join(row.keys())
        placeholders = ",".join(["?"] * len(row))
        updates = ",".join(f"{k}=excluded.{k}" for k in row.keys() if k != "path")
        sql = (
            f"INSERT INTO files ({cols}) VALUES ({placeholders}) "
            f"ON CONFLICT(path) DO UPDATE SET {updates}"
        )
        self.conn.execute(sql, tuple(row.values()))

    def commit(self) -> None:
        self.conn.commit()

    def all_rows(self):
        self.conn.row_factory = sqlite3.Row
        return list(self.conn.execute("SELECT * FROM files"))

    def close(self) -> None:
        self.conn.commit()
        self.conn.close()
