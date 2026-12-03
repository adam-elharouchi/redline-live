"""I3, I4, I5: the worker's claim, attempts and final transaction against real Postgres."""

from __future__ import annotations

import threading

import psycopg
import pytest

from redline.db.connection import connect
from redline.edgar.poller import insert_filing_with_event
from redline.edgar.submissions import Filing
from redline.jobs import worker
from tests.integration.helpers import (
    CUR,
    CUR_DOC,
    NVDA_FILINGS,
    add_company,
    count,
    mock_client,
    seed_documents,
    submissions,
)


def queue_nvda(conn: psycopg.Connection) -> int:
    company_id = add_company(conn, mark="2025-12-31T00:00:00+00:00")
    filing = Filing(CUR, "10-K", "2026-02-25", "2026-02-25T21:36:12.000Z", CUR_DOC, "2026-01-25")
    filing_id = insert_filing_with_event(conn, company_id, "NVDA", filing)
    assert filing_id is not None
    return filing_id


def status_of(conn: psycopg.Connection, filing_id: int) -> dict:
    row = conn.execute(
        "SELECT status, attempts, status_reason FROM filings WHERE id = %s", (filing_id,)
    ).fetchone()
    assert row is not None
    return row


def test_i4_two_threads_never_claim_the_same_filing(db_url: str, conn: psycopg.Connection) -> None:
    """DESIGN.md §4.6: SELECT … FOR UPDATE SKIP LOCKED inside the claim's transaction."""
    company_id = add_company(conn, mark="2025-12-31T00:00:00+00:00")
    for i in range(10):
        f = Filing(
            f"0001045810-26-{i:06d}", "10-K", "2026-02-25", "2026-02-25T21:00:00.000Z", "x", ""
        )
        insert_filing_with_event(conn, company_id, "NVDA", f)
    claimed: list[list[int]] = [[], []]
    start = threading.Barrier(2)

    def grab(slot: int) -> None:
        with connect(db_url) as c:
            start.wait()
            while (job := worker.claim(c)) is not None:
                claimed[slot].append(job["id"])

    threads = [threading.Thread(target=grab, args=(i,)) for i in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    every = claimed[0] + claimed[1]
    assert len(every) == 10
    assert len(set(every)) == 10  # no filing claimed twice


def test_i5_crash_before_commit_leaves_no_diff_or_event(
    conn: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """DESIGN.md §4.3: diff + READY + event are one transaction. A crash inside it leaves
    none of them; the retry then completes exactly once."""
    filing_id = queue_nvda(conn)
    seed_documents(conn)
    real_insert_event = worker.insert_event

    def crash_on_ready(c, fid, status, payload, replay_run_id=None):  # type: ignore[no-untyped-def]
        if status == "READY":
            raise RuntimeError("simulated crash inside the final transaction")
        real_insert_event(c, fid, status, payload, replay_run_id)

    monkeypatch.setattr(worker, "insert_event", crash_on_ready)
    with mock_client(submissions(NVDA_FILINGS)) as client:
        with pytest.raises(RuntimeError, match="simulated crash"):
            worker.run_once(conn, client)
        assert status_of(conn, filing_id)["status"] == "DIFFING"  # stuck, like a dead worker
        assert count(conn, "SELECT 1 FROM diffs") == 0
        assert count(conn, "SELECT 1 FROM events WHERE status = 'READY'") == 0

        monkeypatch.setattr(worker, "insert_event", real_insert_event)
        monkeypatch.setenv("WORKER_STALE_SECONDS", "0")  # the dead attempt is stale at once
        assert worker.run_once(conn, client) is True
    assert status_of(conn, filing_id)["status"] == "READY"
    assert count(conn, "SELECT 1 FROM diffs") == 1
    assert count(conn, "SELECT 1 FROM events WHERE status = 'READY'") == 1
    # Session 5: a real diff. The synthetic 10-Ks differ only in the fiscal year on each of
    # the 14 risk paragraphs → 14 REWORDED, nothing in the feed summary (severity.md).
    diff = conn.execute("SELECT * FROM diffs WHERE filing_id = %s", (filing_id,)).fetchone()
    assert diff["rules_version"] == 1 and diff["reworded_count"] == 14
    assert (diff["added_count"], diff["removed_count"]) == (0, 0)
    assert diff["result"]["summary"] == "NO MATERIAL CHANGES"
    ev = conn.execute(
        "SELECT payload FROM events WHERE status = 'READY' AND filing_id = %s", (filing_id,)
    ).fetchone()
    assert ev["payload"]["changes"] == "NO MATERIAL CHANGES"
    assert ev["payload"]["counts"]["reworded"] == 14
    assert count(conn, "SELECT 1 FROM filings WHERE status = 'BASELINE'") == 1


def test_i3_always_crashing_filing_fails_after_exactly_three_attempts(
    conn: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """DESIGN.md §4.5: attempts go up on claim, so a crash counts even though the worker
    never reaches its error handler. After 3 attempts: FAILED with the §12 reason."""
    filing_id = queue_nvda(conn)
    monkeypatch.setenv("WORKER_STALE_SECONDS", "0")
    for attempt in (1, 2, 3):
        job = worker.claim(conn)  # the worker claims, then "dies" before doing anything
        assert job is not None and job["attempts"] == attempt
    with mock_client(submissions(NVDA_FILINGS)) as client:
        assert worker.run_once(conn, client) is True  # 4th claim: give up, don't process
    final = status_of(conn, filing_id)
    assert final["status"] == "FAILED"
    assert final["status_reason"] == "FAILED: WORKER CRASH · 3 ATTEMPTS"
    assert count(conn, "SELECT 1 FROM events WHERE status = 'FAILED'") == 1
    assert count(conn, "SELECT 1 FROM diffs") == 0


def test_heartbeat_is_visible_to_other_processes_mid_job(
    db_url: str, conn: psycopg.Connection
) -> None:
    """Regression (2026-12-02, found by I5): with autocommit off, a bare SELECT left an
    implicit transaction open, so heartbeats stayed uncommitted and other workers saw a
    healthy job as dead. DESIGN.md §4.4 relies on heartbeats being visible immediately."""
    filing_id = queue_nvda(conn)
    with connect(db_url) as worker_conn, connect(db_url) as observer:
        job = worker.claim(worker_conn)
        assert job is not None
        worker_conn.execute("SELECT 1")  # a bare read, like process()'s company lookup
        before = observer.execute(
            "SELECT heartbeat_at FROM filings WHERE id = %s", (filing_id,)
        ).fetchone()
        worker.heartbeat(worker_conn, filing_id)
        after = observer.execute(
            "SELECT heartbeat_at FROM filings WHERE id = %s", (filing_id,)
        ).fetchone()
    assert before is not None and after is not None
    assert after["heartbeat_at"] > before["heartbeat_at"]
