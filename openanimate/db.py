from __future__ import annotations

import sqlite3
from pathlib import Path

from openanimate.config import get_db_path

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    type TEXT NOT NULL,
    provider_request_id TEXT,
    input_hash TEXT NOT NULL,
    status TEXT NOT NULL,
    estimated_cost_usd REAL NOT NULL DEFAULT 0,
    output_path TEXT,
    error TEXT,
    endpoint TEXT,
    target_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_jobs_dedupe ON jobs (project_id, type, input_hash);
CREATE INDEX IF NOT EXISTS idx_jobs_project ON jobs (project_id);

CREATE TABLE IF NOT EXISTS spending (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id TEXT NOT NULL,
    job_id TEXT,
    amount_usd REAL NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_spending_project ON spending (project_id);

CREATE TABLE IF NOT EXISTS renders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id TEXT NOT NULL,
    output_name TEXT NOT NULL,
    output_path TEXT,
    status TEXT NOT NULL,
    width INTEGER,
    height INTEGER,
    fps INTEGER,
    frame_count INTEGER,
    duration_seconds REAL,
    cost_usd REAL NOT NULL DEFAULT 0,
    render_seconds REAL NOT NULL DEFAULT 0,
    error TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_renders_project ON renders (project_id, id);
"""

JOB_EXTRA_COLUMNS = {"endpoint": "TEXT", "target_id": "TEXT"}


def connect(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    init_db(conn)
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    existing = {row["name"] for row in conn.execute("PRAGMA table_info(jobs)")}
    for name, column_type in JOB_EXTRA_COLUMNS.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE jobs ADD COLUMN {name} {column_type}")
    conn.commit()
