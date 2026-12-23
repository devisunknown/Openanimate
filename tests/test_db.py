from __future__ import annotations

from openanimate import db


def test_db_creates_jobs_and_spending_tables(isolated_home) -> None:
    conn = db.connect()
    try:
        tables = {
            row["name"]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        assert {"jobs", "spending"} <= tables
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
        } <= job_columns
        assert (isolated_home / "openanimate.db").is_file()
    finally:
        conn.close()


def test_db_connect_is_repeatable(isolated_home) -> None:
    first = db.connect()
    first.close()
    second = db.connect()
    second.close()
    assert (isolated_home / "openanimate.db").is_file()
