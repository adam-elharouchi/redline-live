"""Watchlist setup (DESIGN.md §2.1): resolve tickers to CIKs once, store them in `companies`.

    python -m redline.edgar.setup

- Fetches company_tickers.json once (1 EDGAR request) and writes one `companies` row per
  watchlist ticker in config. Re-running is safe: existing rows are updated, not duplicated.
- Fails (exit 1, nothing written) if any configured ticker isn't in the SEC file, e.g. WBD,
  which is why it was dropped from the watchlist on 2026-12-01.
- check_watchlist() is what the poller calls at startup: it refuses to run if a configured
  ticker has no `companies` row, i.e. the config was edited without re-running setup.
"""

from __future__ import annotations

import sys
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

import psycopg

from redline.config import WATCHLIST
from redline.db.connection import connect
from redline.edgar.submissions import pad_cik, tickers_url


class WatchlistError(RuntimeError):
    """A configured ticker can't be resolved (setup) or has no companies row (poller)."""


@dataclass(frozen=True)
class CompanyRow:
    ticker: str
    cik: str
    name: str


def resolve_watchlist(tickers_json: dict[str, Any], watchlist: Iterable[str]) -> list[CompanyRow]:
    """Pure: company_tickers.json + watchlist → rows, or WatchlistError naming every miss."""
    by_ticker = {str(r["ticker"]).upper(): r for r in tickers_json.values()}
    rows, missing = [], []
    for ticker in watchlist:
        row = by_ticker.get(ticker.upper())
        if row is None:
            missing.append(ticker)
        else:
            rows.append(CompanyRow(ticker.upper(), pad_cik(row["cik_str"]), str(row["title"])))
    if missing:
        raise WatchlistError(
            f"not in the SEC ticker file: {', '.join(missing)}. "
            "Remove them from WATCHLIST in redline/config.py (or check the ticker)."
        )
    return rows


def write_companies(conn: psycopg.Connection, rows: list[CompanyRow]) -> int:
    """Upsert in one transaction. High-water marks (§2.7) are never touched here."""
    with conn.transaction():
        for r in rows:
            conn.execute(
                """
                INSERT INTO companies (ticker, cik, name) VALUES (%s, %s, %s)
                ON CONFLICT (ticker) DO UPDATE SET cik = EXCLUDED.cik, name = EXCLUDED.name
                """,
                (r.ticker, r.cik, r.name),
            )
    return len(rows)


def check_watchlist(conn: psycopg.Connection, watchlist: Iterable[str] = WATCHLIST) -> None:
    """Poller startup guard (§2.1): every configured ticker must have a companies row."""
    wanted = {t.upper() for t in watchlist}
    have = {r["ticker"] for r in conn.execute("SELECT ticker FROM companies")}
    missing = sorted(wanted - have)
    if missing:
        raise WatchlistError(
            f"no companies row for: {', '.join(missing)}. "
            "Run `python -m redline.edgar.setup` after editing the watchlist."
        )


def main() -> int:
    from redline.edgar.client import client_from_settings

    try:
        with client_from_settings() as client:
            rows = resolve_watchlist(client.get_json(tickers_url()), WATCHLIST)
    except WatchlistError as exc:
        print(f"setup failed: {exc}", file=sys.stderr)
        return 1
    with connect() as conn:
        n = write_companies(conn, rows)
    for r in rows:
        print(f"{r.ticker:<5} {r.cik}  {r.name}")
    print(f"{n} companies written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
