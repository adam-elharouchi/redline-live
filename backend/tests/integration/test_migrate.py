"""Migrations apply once, record their version, and are a no-op the second time."""

from __future__ import annotations

import psycopg

from redline.db.migrate import migrate

EXPECTED_TABLES = {
    "companies",
    "documents",
    "replay_runs",
    "filings",
    "diffs",
    "events",
    "poll_runs",
    "schema_migrations",
}


def test_schema_has_every_design_table_and_no_rate_limit_table(conn: psycopg.Connection) -> None:
    rows = conn.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"
    ).fetchall()
    tables = {r["table_name"] for r in rows}
    assert tables == EXPECTED_TABLES  # ADR-0007: no edgar_rate_limit


def test_second_run_is_a_no_op(conn: psycopg.Connection) -> None:
    assert migrate(conn) == []
    versions = [r["version"] for r in conn.execute("SELECT version FROM schema_migrations")]
    assert versions == ["0001"]


def test_accession_unique_key_treats_null_replay_runs_as_equal(conn: psycopg.Connection) -> None:
    """§3.2 / §9.3: UNIQUE NULLS NOT DISTINCT, so two live rows can't share an accession."""
    conn.execute(
        "INSERT INTO companies (ticker, cik, name) VALUES ('NVDA', '0001045810', 'NVIDIA')"
    )
    insert = """
        INSERT INTO filings (company_id, accession_number, form, accepted_at, status)
        VALUES (1, '0001045810-26-000021', '10-K', now(), 'RECEIVED')
        ON CONFLICT ON CONSTRAINT filings_accession_run_key DO NOTHING
        RETURNING id
    """
    assert conn.execute(insert).fetchone() is not None
    assert conn.execute(insert).fetchone() is None  # duplicate live row skipped
    conn.commit()
