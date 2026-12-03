"""Replay mode (DESIGN.md §9, ADR-0007: CLI only).

    python -m redline.replay                       # replay 2026-02-25 at 60× from the default start
    python -m redline.replay --seed-from-fixtures  # load the committed fixture HTML into the
                                                   # documents cache first: zero EDGAR requests
    python -m redline.replay --start 16:03         # another start (ET), same day
    python -m redline.replay --dry-run             # print the schedule and exit

Replay replaces *detection only* (§9.2): a scheduler inserts RECEIVED rows carrying the run's
`replay_run_id` at strict 60× (one real hour = one demo minute) from the start time; the
worker, events, API and SSE run unchanged. Run the worker alongside:

    python -m redline.jobs.worker

Data (§9.1): the filings in `tests/fixtures/manifest.json` accepted on the replay date,
timed by EDGAR's `acceptanceDateTime`. The manifest also names each filing's prior 10-K, so
the RECEIVED row is inserted with `prev_filing_id` pointing at a BASELINE row for it; with
the documents cached, the worker never calls EDGAR (§11.4 CI seed).

Start time (§9.4 rule, Claude-chosen, approved): 2 minutes before the first acceptance in the
60-minute window that contains the most filings. Filings accepted before the start never
appear (they were "already filed" when the demo begins); filings after the first hour still
fire, later than 60 s in.

Isolation (§9.3): every row carries the run id; live queries filter `replay_run_id IS NULL`.
One run at a time; starting a run deletes replay runs older than the last KEEP_RUNS, and only
rows with a non-NULL `replay_run_id` (I9).
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from datetime import time as dtime
from zoneinfo import ZoneInfo

import psycopg

from redline.config import BACKEND_DIR
from redline.db.connection import connect
from redline.edgar.poller import insert_filing_with_event, parse_accepted
from redline.edgar.submissions import Filing

log = logging.getLogger("redline.replay")

FIXTURES = BACKEND_DIR / "tests" / "fixtures"
MANIFEST = FIXTURES / "manifest.json"
REPLAY_DATE = date(2026, 2, 25)  # §9.1
SPEED = 60  # §9.4 strict 60×
KEEP_RUNS = 5  # ADR-0007
LEAD_MINUTES = 2  # §9.4 start rule
WINDOW = timedelta(hours=1)
DEAD_AFTER = timedelta(minutes=10)  # a RUNNING run older than this with no finish is dead
RUN_LOCK = 0x5244_5250  # pg_advisory_xact_lock: one run at a time
ET = ZoneInfo("America/New_York")


@dataclass(frozen=True)
class ReplayFiling:
    ticker: str
    cik: str
    current: Filing
    prior: Filing
    files: tuple[str, str]  # fixture file names (current, prior)

    @property
    def accepted_at(self) -> datetime:
        return parse_accepted(self.current.acceptance_datetime)


def _filing(d: dict) -> Filing:
    return Filing(
        d["accession"],
        d["form"],
        d["filing_date"],
        d["acceptance_datetime"],
        d["primary_document"],
        d.get("report_date", ""),
    )


def load_manifest(path=MANIFEST) -> list[ReplayFiling]:
    out = []
    for e in json.loads(path.read_text()):
        out.append(
            ReplayFiling(
                e["ticker"],
                e["cik"],
                _filing(e["current"]),
                _filing(e["prior"]),
                (e["current"]["file"], e["prior"]["file"]),
            )
        )
    return out


def filings_on(filings: Sequence[ReplayFiling], day: date) -> list[ReplayFiling]:
    return sorted((f for f in filings if f.accepted_at.date() == day), key=lambda f: f.accepted_at)


def default_start(acceptances: Sequence[datetime]) -> datetime:
    """§9.4: 2 min before the first acceptance in the 60-min window holding the most filings.
    Ties go to the earliest window."""
    if not acceptances:
        raise ValueError("no filings on the replay date")
    times = sorted(acceptances)
    best = max(times, key=lambda t: (sum(1 for u in times if t <= u < t + WINDOW), -t.timestamp()))
    return best - timedelta(minutes=LEAD_MINUTES)


def schedule(
    start: datetime, filings: Sequence[ReplayFiling], speed: int = SPEED
) -> list[tuple[float, ReplayFiling]]:
    """(seconds after the demo starts, filing), strict `speed`×; pre-start filings are skipped."""
    out = []
    for f in sorted(filings, key=lambda f: f.accepted_at):
        delay = (f.accepted_at - start).total_seconds() / speed
        if delay >= 0:
            out.append((delay, f))
    return out


# ---------- database ----------


def seed_from_fixtures(conn: psycopg.Connection, filings: Sequence[ReplayFiling]) -> int:
    """Load the committed fixture HTML into the documents cache and make sure each fixture
    company has a companies row. Idempotent; never overwrites a cached document."""
    n = 0
    with conn.transaction():
        for f in filings:
            conn.execute(
                "INSERT INTO companies (ticker, cik, name) VALUES (%s, %s, %s) "
                "ON CONFLICT (ticker) DO NOTHING",
                (f.ticker, f.cik, f.ticker),
            )
            for filing, file in zip((f.current, f.prior), f.files, strict=True):
                html = (FIXTURES / "filings" / file).read_text(errors="replace")
                row = conn.execute(
                    "INSERT INTO documents (accession_number, cik, document_url, raw_html) "
                    "VALUES (%s, %s, %s, %s) ON CONFLICT (accession_number) DO NOTHING RETURNING 1",
                    (filing.accession, f.cik, f"fixture:{file}", html),
                ).fetchone()
                n += row is not None
    return n


def cleanup_old_runs(conn: psycopg.Connection, keep: int = KEEP_RUNS) -> list[int]:
    """Delete replay runs older than the newest `keep`. Touches only rows whose replay_run_id
    is that run's: live rows (NULL) are never affected."""
    with conn.transaction():
        old = [
            r["id"]
            for r in conn.execute(
                "SELECT id FROM replay_runs ORDER BY id DESC OFFSET %s", (keep,)
            ).fetchall()
        ]
        for run_id in old:
            conn.execute("DELETE FROM events WHERE replay_run_id = %s", (run_id,))
            conn.execute(
                "DELETE FROM diffs WHERE filing_id IN "
                "(SELECT id FROM filings WHERE replay_run_id = %s)",
                (run_id,),
            )
            conn.execute(
                "UPDATE filings SET prev_filing_id = NULL WHERE replay_run_id = %s", (run_id,)
            )
            conn.execute("DELETE FROM filings WHERE replay_run_id = %s", (run_id,))
            conn.execute("DELETE FROM replay_runs WHERE id = %s", (run_id,))
    return old


class ReplayBusy(RuntimeError):
    """Another replay run is RUNNING (§10.5: one at a time)."""


def start_run(conn: psycopg.Connection, day: date, start: datetime) -> int:
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (RUN_LOCK,))
        conn.execute(
            "UPDATE replay_runs SET status = 'FAILED', finished_at = now() "
            "WHERE status = 'RUNNING' AND started_at < now() - %s",
            (DEAD_AFTER,),
        )
        live = conn.execute("SELECT id FROM replay_runs WHERE status = 'RUNNING'").fetchone()
        if live is not None:
            raise ReplayBusy(f"replay run {live['id']} is still RUNNING")
        row = conn.execute(
            "INSERT INTO replay_runs (replay_date, start_time_et, speed, status) "
            "VALUES (%s, %s, %s, 'RUNNING') RETURNING id",
            (day, start.astimezone(ET).time().replace(tzinfo=None), SPEED),
        ).fetchone()
        assert row is not None
        run_id = int(row["id"])
    cleanup_old_runs(conn)
    return run_id


def finish_run(conn: psycopg.Connection, run_id: int, status: str = "FINISHED") -> None:
    with conn.transaction():
        conn.execute(
            "UPDATE replay_runs SET status = %s, finished_at = now() WHERE id = %s",
            (status, run_id),
        )


def insert_replay_filing(conn: psycopg.Connection, run_id: int, f: ReplayFiling) -> int | None:
    """BASELINE row for the prior + RECEIVED row (with its event) pointing at it, for this run."""
    company = conn.execute("SELECT id FROM companies WHERE ticker = %s", (f.ticker,)).fetchone()
    if company is None:
        raise RuntimeError(f"no companies row for {f.ticker}; run --seed-from-fixtures or setup")
    with conn.transaction():
        prior = conn.execute(
            """
            INSERT INTO filings (company_id, accession_number, form, accepted_at,
                                 period_of_report, status, replay_run_id)
            VALUES (%s, %s, %s, %s, %s, 'BASELINE', %s)
            ON CONFLICT ON CONSTRAINT filings_accession_run_key DO UPDATE SET updated_at = now()
            RETURNING id
            """,
            (
                company["id"],
                f.prior.accession,
                f.prior.form,
                parse_accepted(f.prior.acceptance_datetime),
                f.prior.report_date or None,
                run_id,
            ),
        ).fetchone()
        assert prior is not None
    return insert_filing_with_event(conn, company["id"], f.ticker, f.current, run_id, prior["id"])


def run(
    conn: psycopg.Connection,
    run_id: int,
    plan: Sequence[tuple[float, ReplayFiling]],
    *,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> list[int]:
    """Fire the plan at its delays (strict 60×). Returns the inserted filing ids."""
    t0 = clock()
    inserted: list[int] = []
    try:
        for delay, f in plan:
            wait = t0 + delay - clock()
            if wait > 0:
                sleep(wait)
            fid = insert_replay_filing(conn, run_id, f)
            log.info(
                "+%5.1fs %s %s RECEIVED (run %s)", delay, f.ticker, f.current.accession, run_id
            )
            if fid is not None:
                inserted.append(fid)
    except Exception:
        # The failure may be the connection itself (a pooler dropping an idle session between
        # two filings). Marking FAILED on a dead connection would leave the run RUNNING forever,
        # which blocks the next run and keeps WATCH REPLAY IN PROGRESS on the live view.
        try:
            finish_run(conn, run_id, "FAILED")
        except psycopg.OperationalError:
            with connect() as fresh:
                finish_run(fresh, run_id, "FAILED")
        raise
    finish_run(conn, run_id)
    return inserted


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Redline replay (CLI only, ADR-0007)")
    parser.add_argument("--date", type=date.fromisoformat, default=REPLAY_DATE)
    parser.add_argument("--start", metavar="HH:MM", help="start time in ET (default: §9.4 rule)")
    parser.add_argument("--seed-from-fixtures", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="print the schedule only")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    filings = filings_on(load_manifest(), args.date)
    if not filings:
        print(f"no fixture filings accepted on {args.date}")
        return 1
    if args.start:
        hh, mm = (int(x) for x in args.start.split(":"))
        start = datetime.combine(args.date, dtime(hh, mm), tzinfo=ET)
    else:
        start = default_start([f.accepted_at for f in filings])
    plan = schedule(start, filings)
    print(f"REPLAY · {SPEED}× · {args.date} · start {start.astimezone(ET):%H:%M} ET")
    for delay, f in plan:
        print(f"  +{delay:5.1f}s  {f.ticker:<5} {f.accepted_at.astimezone(ET):%H:%M:%S} ET")
    skipped = [f.ticker for f in filings if f.accepted_at < start]
    if skipped:
        print(f"  before start (not replayed): {', '.join(skipped)}")
    if args.dry_run:
        return 0
    with connect() as conn:
        if args.seed_from_fixtures:
            n = seed_from_fixtures(conn, load_manifest())
            print(f"seeded {n} new document(s) from fixtures")
        try:
            run_id = start_run(conn, args.date, start)
        except ReplayBusy as exc:
            print(exc)
            return 1
        print(f"run {run_id}: watch at /?replay={run_id}")
        ids = run(conn, run_id, plan)
        print(f"run {run_id} FINISHED: {len(ids)} filing(s) inserted")
    return 0


if __name__ == "__main__":
    sys.exit(main())
