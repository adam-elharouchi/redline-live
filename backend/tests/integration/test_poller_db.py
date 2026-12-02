"""I1 and I11: the poller against real Postgres, EDGAR mocked."""

from __future__ import annotations

import psycopg

from redline.edgar.poller import sweep
from tests.integration.helpers import (
    CUR,
    NVDA_FILINGS,
    add_company,
    count,
    mock_client,
    submissions,
)


def test_i1_polling_twice_creates_zero_duplicates(conn: psycopg.Connection) -> None:
    """DESIGN.md §3.2: UNIQUE (accession_number, replay_run_id) NULLS NOT DISTINCT +
    ON CONFLICT DO NOTHING, filing + RECEIVED event in one transaction.

    The second sweep runs after the high-water mark is rewound, i.e. as if the first run
    crashed after inserting but before advancing the mark: the insert must be a no-op.
    """
    add_company(conn, mark="2025-12-31T00:00:00+00:00")  # before the 2026 10-K
    with mock_client(submissions(NVDA_FILINGS)) as client:
        first = sweep(conn, client, ["NVDA"])
        conn.execute("UPDATE companies SET high_water_accepted_at = '2025-12-31T00:00:00+00:00'")
        conn.commit()
        second = sweep(conn, client, ["NVDA"])
    assert first.status == second.status == "OK"
    assert first.new_filings == [CUR]  # only the new 10-K: not the 8-K, not last year's
    assert second.new_filings == []
    assert count(conn, "SELECT 1 FROM filings") == 1
    assert count(conn, "SELECT 1 FROM events WHERE status = 'RECEIVED'") == 1
    assert count(conn, "SELECT 1 FROM poll_runs WHERE status = 'OK'") == 2


def test_i11_first_poll_creates_no_work_for_history(conn: psycopg.Connection) -> None:
    """DESIGN.md §2.7: per-company high-water mark on first sight."""
    add_company(conn, mark=None)
    with mock_client(submissions(NVDA_FILINGS)) as client:
        result = sweep(conn, client, ["NVDA"])
    assert result.first_sight == ["NVDA"]
    assert count(conn, "SELECT 1 FROM filings") == 0
    assert count(conn, "SELECT 1 FROM events") == 0
    mark = conn.execute("SELECT high_water_accession FROM companies").fetchone()
    assert mark == {"high_water_accession": CUR}  # the newest filing, now "seen"
