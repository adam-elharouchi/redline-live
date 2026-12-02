"""Setup writes companies idempotently; the poller guard refuses unknown tickers (§2.1)."""

from __future__ import annotations

import psycopg
import pytest

from redline.edgar.setup import CompanyRow, WatchlistError, check_watchlist, write_companies

ROWS = [
    CompanyRow("NVDA", "0001045810", "NVIDIA CORP"),
    CompanyRow("GS", "0000886982", "GOLDMAN SACHS GROUP INC"),
]


def test_write_is_idempotent(conn: psycopg.Connection) -> None:
    write_companies(conn, ROWS)
    write_companies(conn, ROWS)
    count = conn.execute("SELECT count(*) AS n FROM companies").fetchone()
    assert count is not None and count["n"] == 2


def test_rerun_keeps_the_high_water_mark(conn: psycopg.Connection) -> None:
    write_companies(conn, ROWS)
    conn.execute("UPDATE companies SET high_water_accession = 'X' WHERE ticker = 'NVDA'")
    conn.commit()
    write_companies(conn, ROWS)
    row = conn.execute("SELECT high_water_accession FROM companies WHERE ticker = 'NVDA'")
    assert row.fetchone() == {"high_water_accession": "X"}


def test_guard_refuses_a_configured_ticker_without_a_row(conn: psycopg.Connection) -> None:
    write_companies(conn, ROWS)
    check_watchlist(conn, ["NVDA", "GS"])  # passes
    with pytest.raises(WatchlistError, match="no companies row for: ZETA"):
        check_watchlist(conn, ["NVDA", "GS", "ZETA"])
