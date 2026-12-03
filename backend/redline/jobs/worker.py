"""Worker: claims RECEIVED filings and takes them to READY (DESIGN.md §3.5, §4, §12).

    python -m redline.jobs.worker            # loop forever (sleep when the queue is empty)
    python -m redline.jobs.worker --once     # drain the queue, then exit
    python -m redline.jobs.worker --reset ACCESSION   # reprocess one filing (ADR-0007)

One job, with the heartbeat refreshed between every step and before every EDGAR call (§4.4):
  claim (§4.6) → fetch submissions + document → parse Item 1A + content check (§5)
  → previous comparable filing (§3.5: BASELINE row, or READY "NO PRIOR 10-K")
  → DIFFING → redline (§6–§7, pure) → diff row + READY + event in ONE transaction (§4.3).

Replay (§9.2) inserts its RECEIVED rows with `prev_filing_id` already set, from its
manifest. When both documents are in the `documents` cache (`--seed-from-fixtures`), the
worker takes `cached_pair` and makes no EDGAR request at all; otherwise it resolves the pair
from EDGAR exactly like a live filing.

Failures (§4.5, §12):
- EDGAR trouble is temporary: back to RECEIVED, next_attempt_at = now() + 4 min.
- A crash leaves the row in PARSING/DIFFING; once its heartbeat is stale the claim query
  takes it again with status_reason 'WORKER CRASH'.
- attempts goes up on every claim, so after 3 the filing becomes
  FAILED "FAILED: <REASON> · 3 ATTEMPTS", even if each attempt crashed the worker.
- Parse failures are final at once: "PARSE FAILED: ITEM 1A NOT FOUND" / "PARSE SUSPECT: …".
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from collections.abc import Sequence
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from redline.db.connection import connect
from redline.db.events import insert_event
from redline.diff.redline import Redline, build_redline
from redline.diff.severity import RULES_VERSION
from redline.edgar.client import EdgarClient, EdgarError, EdgarHTTPError, RunAborted
from redline.edgar.poller import parse_accepted
from redline.edgar.submissions import (
    Filing,
    document_url,
    filings_from_columns,
    find_filing_pair,
    older_filing_files,
    older_filings_url,
    recent_filings,
    submissions_url,
)
from redline.parse.item1a import PARSE_FAILED, Item1ANotFound, content_check, extract_item1a
from redline.parse.paragraphs import split_paragraphs

log = logging.getLogger("redline.worker")

MAX_ATTEMPTS = 3  # §4.5
RETRY_DELAY = "4 minutes"  # §4.5 fixed wait between attempts
IDLE_SLEEP_S = 5.0


def stale_seconds() -> int:
    """§2.5/§4.4: 4 min in production. Tests (I2) set WORKER_STALE_SECONDS≈2."""
    return int(os.environ.get("WORKER_STALE_SECONDS", "240"))


# Adam's §4.6 claim query. Two additions: the stale threshold is a parameter (I2), and a
# reclaimed stale row gets status_reason 'WORKER CRASH' (so a crash-every-time filing
# ends as "FAILED: WORKER CRASH · 3 ATTEMPTS"). The right-hand side of SET sees the OLD row.
CLAIM_SQL = """
WITH c AS (
  SELECT id FROM filings
  WHERE (status = 'RECEIVED' AND (next_attempt_at IS NULL OR next_attempt_at <= now()))
     OR (status IN ('PARSING','DIFFING')
         AND heartbeat_at < now() - make_interval(secs => %(stale)s))
  ORDER BY accepted_at
  LIMIT 1
  FOR UPDATE SKIP LOCKED
)
UPDATE filings f
SET status = 'PARSING', attempts = f.attempts + 1, claimed_at = now(), heartbeat_at = now(),
    status_reason = CASE WHEN f.status IN ('PARSING','DIFFING') THEN 'WORKER CRASH'
                         ELSE f.status_reason END,
    updated_at = now()
FROM c WHERE f.id = c.id
RETURNING f.*
"""


class PermanentFailure(Exception):
    """A final, non-retryable outcome (§12 wire-voice reason in args[0])."""


def claim(conn: psycopg.Connection) -> dict[str, Any] | None:
    with conn.transaction():
        return conn.execute(CLAIM_SQL, {"stale": stale_seconds()}).fetchone()


def heartbeat(conn: psycopg.Connection, filing_id: int) -> None:
    with conn.transaction():
        conn.execute("UPDATE filings SET heartbeat_at = now() WHERE id = %s", (filing_id,))


def _payload(job: dict[str, Any], **extra: Any) -> dict[str, Any]:
    return {
        "ticker": job["ticker"],
        "form": job["form"],
        "accession": job["accession_number"],
        **extra,
    }


def set_status(
    conn: psycopg.Connection, job: dict[str, Any], status: str, reason: str | None = None
) -> None:
    """Change status and emit the matching event, in one transaction."""
    with conn.transaction():
        conn.execute(
            "UPDATE filings SET status = %s, status_reason = %s, updated_at = now() WHERE id = %s",
            (status, reason, job["id"]),
        )
        insert_event(conn, job["id"], status, _payload(job, reason=reason), job["replay_run_id"])


def fail_final(conn: psycopg.Connection, job: dict[str, Any], reason: str) -> None:
    set_status(conn, job, "FAILED", reason)
    log.warning("%s %s FAILED: %s", job["ticker"], job["accession_number"], reason)


def fail_temporary(conn: psycopg.Connection, job: dict[str, Any], reason: str) -> None:
    """§4.5: retry later, or give up once this was the 3rd attempt."""
    if job["attempts"] >= MAX_ATTEMPTS:
        fail_final(conn, job, f"FAILED: {reason} · {MAX_ATTEMPTS} ATTEMPTS")
        return
    with conn.transaction():
        conn.execute(
            f"""
            UPDATE filings SET status = 'RECEIVED', status_reason = %s,
                   next_attempt_at = now() + interval '{RETRY_DELAY}', updated_at = now()
            WHERE id = %s
            """,
            (reason, job["id"]),
        )
        insert_event(
            conn, job["id"], "RECEIVED", _payload(job, reason=reason), job["replay_run_id"]
        )
    log.info("%s %s: %s, retry in %s", job["ticker"], job["accession_number"], reason, RETRY_DELAY)


def get_document(conn: psycopg.Connection, client: EdgarClient, cik: str, filing: Filing) -> str:
    """The shared documents cache first: never fetch the same filing document twice."""
    row = conn.execute(
        "SELECT raw_html FROM documents WHERE accession_number = %s", (filing.accession,)
    ).fetchone()
    if row is not None:
        return str(row["raw_html"])
    url = document_url(cik, filing)
    html = client.get_text(url)
    with conn.transaction():
        conn.execute(
            """
            INSERT INTO documents (accession_number, cik, document_url, raw_html)
            VALUES (%s, %s, %s, %s) ON CONFLICT (accession_number) DO NOTHING
            """,
            (filing.accession, cik, url, html),
        )
    return html


def cached_document(conn: psycopg.Connection, accession: str) -> str | None:
    row = conn.execute(
        "SELECT raw_html FROM documents WHERE accession_number = %s", (accession,)
    ).fetchone()
    return None if row is None else str(row["raw_html"])


def cached_pair(conn: psycopg.Connection, job: dict[str, Any]) -> tuple[str, str] | None:
    """(current html, prior html) when the pair is pre-resolved and both are cached."""
    if job["prev_filing_id"] is None:
        return None
    prior = conn.execute(
        "SELECT accession_number FROM filings WHERE id = %s", (job["prev_filing_id"],)
    ).fetchone()
    html = cached_document(conn, job["accession_number"])
    prior_html = cached_document(conn, prior["accession_number"]) if prior else None
    if html is None or prior_html is None:
        return None
    return html, prior_html


def item1a_text(html: str) -> str:
    """Extract + §5.5 content check. Raises PermanentFailure with the §12 string."""
    try:
        extraction = extract_item1a(html)
    except Item1ANotFound as exc:
        raise PermanentFailure(PARSE_FAILED) from exc
    suspect = content_check(extraction, len(split_paragraphs(extraction.blocks)))
    if suspect:
        raise PermanentFailure(suspect)
    return extraction.text


def load_filings(
    conn: psycopg.Connection, client: EdgarClient, job: dict[str, Any]
) -> tuple[Filing, Filing | None]:
    """The job's own Filing (for its document name) and the previous one of the same form."""
    heartbeat(conn, job["id"])
    subs = client.get_json(submissions_url(job["cik"]))
    filings = recent_filings(subs)
    current = next((f for f in filings if f.accession == job["accession_number"]), None)
    if current is None:
        raise PermanentFailure("FAILED: FILING NOT IN EDGAR SUBMISSIONS")
    _, prior = find_filing_pair(filings, current.form, current.filing_date)
    for name in older_filing_files(subs) if prior is None else []:
        heartbeat(conn, job["id"])
        filings += filings_from_columns(client.get_json(older_filings_url(name)))
        _, prior = find_filing_pair(filings, current.form, current.filing_date)
        if prior is not None:
            break
    return current, prior


def ensure_baseline(
    conn: psycopg.Connection, client: EdgarClient, job: dict[str, Any], prior: Filing
) -> int:
    """§3.5: the previous filing as a BASELINE row (never claimed, never in the feed)."""
    found = conn.execute(
        """
        SELECT id, item_1a_text FROM filings
        WHERE accession_number = %s AND replay_run_id IS NOT DISTINCT FROM %s
        """,
        (prior.accession, job["replay_run_id"]),
    ).fetchone()
    if found is not None and found["item_1a_text"]:
        return int(found["id"])
    heartbeat(conn, job["id"])
    try:
        text = item1a_text(get_document(conn, client, job["cik"], prior))
    except PermanentFailure as exc:
        raise PermanentFailure(f"{exc.args[0]} (PRIOR {prior.form})") from exc
    with conn.transaction():
        if found is not None:
            conn.execute("UPDATE filings SET item_1a_text = %s WHERE id = %s", (text, found["id"]))
            return int(found["id"])
        row = conn.execute(
            """
            INSERT INTO filings (company_id, accession_number, form, accepted_at,
                                 period_of_report, status, item_1a_text, replay_run_id)
            VALUES (%s, %s, %s, %s, %s, 'BASELINE', %s, %s)
            ON CONFLICT ON CONSTRAINT filings_accession_run_key DO NOTHING
            RETURNING id
            """,
            (
                job["company_id"],
                prior.accession,
                prior.form,
                parse_accepted(prior.acceptance_datetime),
                prior.report_date or None,
                text,
                job["replay_run_id"],
            ),
        ).fetchone()
        if row is None:  # inserted concurrently by another worker
            row = conn.execute(
                """
                SELECT id FROM filings
                WHERE accession_number = %s AND replay_run_id IS NOT DISTINCT FROM %s
                """,
                (prior.accession, job["replay_run_id"]),
            ).fetchone()
        assert row is not None
        return int(row["id"])


def finish_ready(
    conn: psycopg.Connection,
    job: dict[str, Any],
    prev_id: int | None,
    reason: str | None,
    redline: Redline | None = None,
) -> None:
    """§4.3: diff row + READY + event in ONE transaction. A crash before commit leaves none.

    The event payload carries the counts and the §7.4 CHANGES text, so the feed row can be
    updated from the event alone (§8.1).
    """
    extra: dict[str, Any] = {"reason": reason}
    with conn.transaction():
        if prev_id is not None and redline is not None:
            c = redline.counts
            conn.execute(
                """
                INSERT INTO diffs (filing_id, prev_filing_id, rules_version, added_count,
                                   removed_count, softened_count, strengthened_count,
                                   reworded_count, result)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (filing_id) DO UPDATE SET
                       prev_filing_id = EXCLUDED.prev_filing_id,
                       rules_version = EXCLUDED.rules_version,
                       added_count = EXCLUDED.added_count,
                       removed_count = EXCLUDED.removed_count,
                       softened_count = EXCLUDED.softened_count,
                       strengthened_count = EXCLUDED.strengthened_count,
                       reworded_count = EXCLUDED.reworded_count,
                       result = EXCLUDED.result, computed_at = now()
                """,
                (
                    job["id"],
                    prev_id,
                    RULES_VERSION,
                    c["added"],
                    c["removed"],
                    c["softened"],
                    c["strengthened"],
                    c["reworded"],
                    Jsonb(redline.to_json()),
                ),
            )
            extra.update(counts=c, changes=redline.summary)
        conn.execute(
            """
            UPDATE filings SET status = 'READY', status_reason = %s, prev_filing_id = %s,
                   next_attempt_at = NULL, updated_at = now()
            WHERE id = %s
            """,
            (reason, prev_id, job["id"]),
        )
        insert_event(conn, job["id"], "READY", _payload(job, **extra), job["replay_run_id"])


def process(conn: psycopg.Connection, client: EdgarClient, job: dict[str, Any]) -> None:
    company = conn.execute(
        "SELECT ticker, cik FROM companies WHERE id = %s", (job["company_id"],)
    ).fetchone()
    assert company is not None
    job = {**job, **company}
    if job["attempts"] > MAX_ATTEMPTS:
        fail_final(conn, job, f"FAILED: {job['status_reason'] or 'UNKNOWN'} · 3 ATTEMPTS")
        return
    try:
        pair = cached_pair(conn, job)
        if pair is not None:
            html, prior_html = pair
            prev_id = int(job["prev_filing_id"])
            text = item1a_text(html)
            with conn.transaction():
                conn.execute(
                    "UPDATE filings SET item_1a_text = %s WHERE id = %s", (text, job["id"])
                )
            has_text = conn.execute(
                "SELECT item_1a_text IS NOT NULL AS t FROM filings WHERE id = %s", (prev_id,)
            ).fetchone()
            if not (has_text and has_text["t"]):
                try:
                    prior_text = item1a_text(prior_html)
                except PermanentFailure as exc:
                    raise PermanentFailure(f"{exc.args[0]} (PRIOR {job['form']})") from exc
                with conn.transaction():
                    conn.execute(
                        "UPDATE filings SET item_1a_text = %s WHERE id = %s", (prior_text, prev_id)
                    )
        else:
            current, prior = load_filings(conn, client, job)
            heartbeat(conn, job["id"])
            html = get_document(conn, client, job["cik"], current)
            heartbeat(conn, job["id"])
            text = item1a_text(html)
            with conn.transaction():
                conn.execute(
                    "UPDATE filings SET item_1a_text = %s WHERE id = %s", (text, job["id"])
                )
            if prior is None:
                finish_ready(conn, job, None, f"NO PRIOR {job['form']}")
                return
            prev_id = ensure_baseline(conn, client, job, prior)
            heartbeat(conn, job["id"])
            prior_html = get_document(conn, client, job["cik"], prior)  # cache hit: just fetched
        set_status(conn, job, "DIFFING")
        heartbeat(conn, job["id"])
        redline = build_redline(prior_html, html)  # pure; a crash here is reclaimed as DIFFING
        finish_ready(conn, job, prev_id, None, redline)
        log.info("%s %s READY: %s", job["ticker"], job["accession_number"], redline.summary)
    except PermanentFailure as exc:
        fail_final(conn, job, exc.args[0])
    except RunAborted:
        fail_temporary(conn, job, "EDGAR 403")
    except EdgarHTTPError as exc:
        fail_temporary(conn, job, f"EDGAR {exc.status_code}")
    except EdgarError:
        fail_temporary(conn, job, "EDGAR UNAVAILABLE")


def run_once(conn: psycopg.Connection, client: EdgarClient) -> bool:
    """Claim and process one job. Returns False when the queue had nothing to claim."""
    job = claim(conn)
    if job is None:
        return False
    process(conn, client, job)
    return True


def reset(conn: psycopg.Connection, accession: str) -> int:
    """ADR-0007: reprocessing is a CLI command. Puts matching live filings back in the queue."""
    with conn.transaction():
        rows = conn.execute(
            """
            UPDATE filings SET status = 'RECEIVED', attempts = 0, next_attempt_at = NULL,
                   status_reason = NULL, updated_at = now()
            WHERE accession_number = %s AND status <> 'BASELINE' AND replay_run_id IS NULL
            RETURNING id
            """,
            (accession,),
        ).fetchall()
    return len(rows)


def main(argv: Sequence[str] | None = None) -> int:
    from redline.edgar.client import client_from_settings

    parser = argparse.ArgumentParser(description="Redline worker")
    parser.add_argument("--once", action="store_true", help="drain the queue, then exit")
    parser.add_argument("--reset", metavar="ACCESSION", help="put a filing back in the queue")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    with connect() as conn:
        if args.reset:
            print(f"{reset(conn, args.reset)} filing(s) reset to RECEIVED")
            return 0
        with client_from_settings() as client:
            while True:
                if run_once(conn, client):
                    continue
                if args.once:
                    return 0
                time.sleep(IDLE_SLEEP_S)


if __name__ == "__main__":
    sys.exit(main())
