"""EDGAR poller (DESIGN.md §2, detector A only per ADR-0007).

    python -m redline.edgar.poller --once     # one sweep, then exit
    python -m redline.edgar.poller            # sweep every POLL_INTERVAL_S (15 min)

One sweep:
1. Refuse to start if a configured ticker has no `companies` row (§2.1).
2. Start a `poll_runs` row (RUNNING, heartbeat). If another run is RUNNING with a fresh
   heartbeat, skip this one; a RUNNING row whose heartbeat is older than 4 min is dead and
   marked FAILED (§2.5). The check-and-insert is serialized by an advisory lock.
3. For each company: refresh the heartbeat, fetch its submissions JSON.
   - First sight (no high-water mark): record the newest filing as already seen and create
     no work, so history never floods the feed (§2.7, test I11).
   - Otherwise every 10-K accepted after the high-water mark becomes a RECEIVED filing,
     inserted together with its RECEIVED event in one transaction (§3.2, §8.2).
4. 403 → RunAborted: stop immediately, run FAILED (next scheduled run retries).
   Other request failures are counted; ADR-0007 removed the C failover, so the sweep
   continues and the run is FAILED if 3 or more requests failed (feeds the §2.5 banner).
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime

import psycopg

from redline.config import WATCHLIST
from redline.db.connection import connect
from redline.db.events import insert_event
from redline.edgar.client import EdgarClient, EdgarError, RunAborted
from redline.edgar.setup import check_watchlist
from redline.edgar.submissions import Filing, recent_filings, submissions_url

log = logging.getLogger("redline.poller")

FEED_FORMS: tuple[str, ...] = ("10-K",)  # ADR-0007: 10-K only (add "10-Q" to restore)
POLL_INTERVAL_S = 15 * 60  # DESIGN.md §2.3
STALE_AFTER = "4 minutes"  # §2.5: a run whose heartbeat is older is dead
FAILED_REQUESTS_LIMIT = 3  # §2.3: 3 failed requests make the run FAILED
RUN_LOCK = 0x5244_504C  # pg_advisory_xact_lock key: serializes poll-run start


def parse_accepted(value: str) -> datetime:
    """EDGAR acceptanceDateTime, e.g. '2026-02-25T16:36:12.000Z', → aware datetime."""
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def insert_filing_with_event(
    conn: psycopg.Connection,
    company_id: int,
    ticker: str,
    filing: Filing,
    replay_run_id: int | None = None,
    prev_filing_id: int | None = None,
) -> int | None:
    """§3.2: idempotent insert of a RECEIVED filing + its RECEIVED event, one transaction.

    Returns the new filing id, or None if this accession was already recorded.
    `prev_filing_id` is set only by replay (§9.2), which knows the pair from its manifest;
    live detection leaves it NULL and the worker resolves the pair from EDGAR.
    """
    accepted = parse_accepted(filing.acceptance_datetime)
    with conn.transaction():
        row = conn.execute(
            """
            INSERT INTO filings (company_id, accession_number, form, accepted_at,
                                 period_of_report, status, replay_run_id, prev_filing_id)
            VALUES (%s, %s, %s, %s, %s, 'RECEIVED', %s, %s)
            ON CONFLICT ON CONSTRAINT filings_accession_run_key DO NOTHING
            RETURNING id
            """,
            (
                company_id,
                filing.accession,
                filing.form,
                accepted,
                filing.report_date or None,
                replay_run_id,
                prev_filing_id,
            ),
        ).fetchone()
        if row is None:
            return None
        insert_event(  # takes the §8.2 events lock inside this transaction
            conn,
            int(row["id"]),
            "RECEIVED",
            {
                "ticker": ticker,
                "form": filing.form,
                "accession": filing.accession,
                "accepted_at": accepted.isoformat(),
            },
            replay_run_id,
        )
        return int(row["id"])


@dataclass
class SweepResult:
    run_id: int | None
    status: str  # "OK" | "FAILED" | "SKIPPED"
    new_filings: list[str] = field(default_factory=list)  # accession numbers
    first_sight: list[str] = field(default_factory=list)  # tickers whose mark was just set
    failed_requests: int = 0
    error: str | None = None


def start_run(conn: psycopg.Connection) -> int | None:
    """Create a RUNNING poll_runs row, or return None if a live run already exists."""
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (RUN_LOCK,))
        conn.execute(
            f"""
            UPDATE poll_runs SET status = 'FAILED', finished_at = now(),
                   error = 'dead: heartbeat older than {STALE_AFTER}'
            WHERE status = 'RUNNING' AND heartbeat_at < now() - interval '{STALE_AFTER}'
            """
        )
        live = conn.execute("SELECT id FROM poll_runs WHERE status = 'RUNNING'").fetchone()
        if live is not None:
            return None
        row = conn.execute(
            "INSERT INTO poll_runs (status, detector) VALUES ('RUNNING', 'A') RETURNING id"
        ).fetchone()
        assert row is not None
        return int(row["id"])


def heartbeat(conn: psycopg.Connection, run_id: int, requests: int) -> None:
    with conn.transaction():
        conn.execute(
            "UPDATE poll_runs SET heartbeat_at = now(), requests = %s WHERE id = %s",
            (requests, run_id),
        )


def finish_run(conn: psycopg.Connection, run_id: int, result: SweepResult, requests: int) -> None:
    with conn.transaction():
        conn.execute(
            """
            UPDATE poll_runs SET status = %s, finished_at = now(), heartbeat_at = now(),
                   requests = %s, error = %s
            WHERE id = %s
            """,
            (result.status, requests, result.error, run_id),
        )


def poll_company(
    conn: psycopg.Connection, client: EdgarClient, company: dict, result: SweepResult
) -> None:
    filings = recent_filings(client.get_json(submissions_url(company["cik"])))
    if not filings:
        return
    newest = max(filings, key=lambda f: f.acceptance_datetime)
    if company["high_water_accepted_at"] is None:
        # §2.7 first sight: everything that exists now counts as already seen.
        with conn.transaction():
            conn.execute(
                """
                UPDATE companies SET high_water_accession = %s, high_water_accepted_at = %s
                WHERE id = %s
                """,
                (newest.accession, parse_accepted(newest.acceptance_datetime), company["id"]),
            )
        result.first_sight.append(company["ticker"])
        return
    mark: datetime = company["high_water_accepted_at"]
    fresh = sorted(
        (
            f
            for f in filings
            if f.form in FEED_FORMS and parse_accepted(f.acceptance_datetime) > mark
        ),
        key=lambda f: f.acceptance_datetime,
    )
    for filing in fresh:
        if insert_filing_with_event(conn, company["id"], company["ticker"], filing) is not None:
            result.new_filings.append(filing.accession)
    # Advance the mark after the inserts: a crash in between just re-inserts next time,
    # which ON CONFLICT turns into a no-op.
    newest_at = parse_accepted(newest.acceptance_datetime)
    if newest_at > mark:
        with conn.transaction():
            conn.execute(
                """
                UPDATE companies SET high_water_accession = %s, high_water_accepted_at = %s
                WHERE id = %s
                """,
                (newest.accession, newest_at, company["id"]),
            )


def sweep(
    conn: psycopg.Connection, client: EdgarClient, watchlist: Sequence[str] = WATCHLIST
) -> SweepResult:
    check_watchlist(conn, watchlist)
    run_id = start_run(conn)
    if run_id is None:
        log.info("another poll run is still alive; skipping this one")
        return SweepResult(None, "SKIPPED")
    result = SweepResult(run_id, "OK")
    requests = 0
    companies = conn.execute(
        """
        SELECT id, ticker, cik, high_water_accepted_at FROM companies
        WHERE ticker = ANY(%s) ORDER BY ticker
        """,
        (list(watchlist),),
    ).fetchall()
    try:
        for company in companies:
            heartbeat(conn, run_id, requests)  # §4.4: refreshed before every EDGAR call
            requests += 1
            try:
                poll_company(conn, client, company, result)
            except RunAborted:
                raise
            except EdgarError as exc:
                result.failed_requests += 1
                log.warning("%s: %s", company["ticker"], exc)
    except RunAborted as exc:
        result.status, result.error = "FAILED", f"403: {exc}"
    else:
        if result.failed_requests >= FAILED_REQUESTS_LIMIT:
            result.status = "FAILED"
            result.error = f"{result.failed_requests} failed requests"
    finish_run(conn, run_id, result, requests)
    return result


def main(argv: Sequence[str] | None = None) -> int:
    from redline.edgar.client import client_from_settings

    parser = argparse.ArgumentParser(description="Redline EDGAR poller")
    parser.add_argument("--once", action="store_true", help="run one sweep and exit")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # one line per sweep, not per request
    with client_from_settings() as client, connect() as conn:
        while True:
            started = time.monotonic()
            r = sweep(conn, client)
            log.info(
                "run %s %s: %d new filing(s), first sight %s, %d failed request(s)%s",
                r.run_id,
                r.status,
                len(r.new_filings),
                ",".join(r.first_sight) or "-",
                r.failed_requests,
                f", error: {r.error}" if r.error else "",
            )
            if args.once:
                return 0 if r.status != "FAILED" else 1
            time.sleep(max(0.0, POLL_INTERVAL_S - (time.monotonic() - started)))


if __name__ == "__main__":
    sys.exit(main())
