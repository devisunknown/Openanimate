from __future__ import annotations

from openanimate import db


def test_db_creates_jobs_spending_and_renders_tables(isolated_home) -> None:
    conn = db.connect()
    try:
        tables = {
            row["name"]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        assert {"jobs", "spending", "renders"} <= tables
        job_columns = {row["name"] for row in conn.execute("PRAGMA table_info(jobs)")}
        assert {
            "id",
            "project_id",
            "type",
            "provider_request_id",
            "input_hash",
            "status",
            "estimated_cost_usd",
            "output_path",
            "error",
            "endpoint",
            "target_id",
        } <= job_columns
        render_columns = {row["name"] for row in conn.execute("PRAGMA table_info(renders)")}
        assert {
            "id",
            "project_id",
            "output_name",
            "output_path",
            "status",
            "width",
            "height",
            "fps",
            "frame_count",
            "duration_seconds",
            "cost_usd",
            "render_seconds",
            "error",
            "created_at",
        } <= render_columns
        assert (isolated_home / "openanimate.db").is_file()
    finally:
        conn.close()


def test_db_connect_is_repeatable(isolated_home) -> None:
    first = db.connect()
    first.close()
    second = db.connect()
    second.close()
    assert (isolated_home / "openanimate.db").is_file()


def test_db_migrates_old_jobs_table(tmp_path) -> None:
    import sqlite3

    legacy_path = tmp_path / "legacy.db"
    conn = sqlite3.connect(legacy_path)
    conn.execute(
        """
        CREATE TABLE jobs (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            type TEXT NOT NULL,
            provider_request_id TEXT,
            input_hash TEXT NOT NULL,
            status TEXT NOT NULL,
            estimated_cost_usd REAL NOT NULL DEFAULT 0,
            output_path TEXT,
            error TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.commit()
    conn.close()

    migrated = db.connect(legacy_path)
    try:
        columns = {row["name"] for row in migrated.execute("PRAGMA table_info(jobs)")}
        assert {"endpoint", "target_id"} <= columns
    finally:
        migrated.close()
