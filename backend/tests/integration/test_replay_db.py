"""I9: replay twice → rows both times; no replay row in the live feed or stream; the second
run fetches nothing (the worker makes zero EDGAR requests); cleanup deletes only rows with a
non-NULL replay_run_id (DESIGN.md §9, §11.1)."""

from __future__ import annotations

from datetime import UTC, datetime

import httpx
import psycopg
import pytest

from redline import replay
from redline.api.app import stream_events
from redline.api.broker import EventBroker
from redline.api.feed import feed_snapshot
from redline.db.connection import connect
from redline.db.events import insert_event
from redline.edgar.client import EdgarClient
from redline.jobs.worker import run_once
from tests.integration.helpers import CUR, add_company, count

pytestmark = pytest.mark.integration


def no_network_client() -> EdgarClient:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        raise AssertionError(f"EDGAR request during a seeded replay: {request.url}")

    client = EdgarClient(
        "RedlineLive/1.0 (test@redline.test)", transport=httpx.MockTransport(handler)
    )
    client.calls = calls  # type: ignore[attr-defined]
    return client


def two_fixture_filings() -> list[replay.ReplayFiling]:
    by = {f.ticker: f for f in replay.load_manifest()}
    return [by["UHS"], by["NVDA"]]  # small pair: the whole worker pipeline, twice


def run_replay(conn: psycopg.Connection, filings) -> tuple[int, list[int]]:
    start = datetime(2026, 2, 25, 21, 3, tzinfo=UTC)
    run_id = replay.start_run(conn, replay.REPLAY_DATE, start)
    ids = replay.run(conn, run_id, replay.schedule(start, filings), sleep=lambda s: None)
    return run_id, ids


def drain(conn: psycopg.Connection, client: EdgarClient) -> int:
    n = 0
    while run_once(conn, client):
        n += 1
    return n


def test_i9_replay_twice_live_untouched_zero_fetches_and_cleanup(
    db_url: str, conn: psycopg.Connection
) -> None:
    filings = two_fixture_filings()
    # A live filing + event that must survive everything below.
    live_company = add_company(conn)  # NVDA as a live company (same ticker the seed reuses)
    live_id = conn.execute(
        "INSERT INTO filings (company_id, accession_number, form, accepted_at, status) "
        "VALUES (%s, %s, '10-K', now(), 'READY') RETURNING id",  # READY: not a job
        (live_company, CUR),
    ).fetchone()["id"]
    with conn.transaction():
        insert_event(conn, live_id, "RECEIVED", {"ticker": "NVDA"})

    seeded = replay.seed_from_fixtures(conn, filings)
    assert seeded == 4  # 2 current + 2 prior documents
    assert replay.seed_from_fixtures(conn, filings) == 0  # idempotent

    client = no_network_client()
    run1, ids1 = run_replay(conn, filings)
    assert len(ids1) == 2
    assert drain(conn, client) == 2
    statuses = conn.execute(
        "SELECT status, status_reason FROM filings "
        "WHERE replay_run_id = %s AND status <> 'BASELINE'",
        (run1,),
    ).fetchall()
    assert [s["status"] for s in statuses] == ["READY", "READY"], statuses
    assert client.calls == []  # zero EDGAR requests
    diffs = conn.execute(
        "SELECT result->>'summary' AS s, reworded_count FROM diffs d "
        "JOIN filings f ON f.id = d.filing_id WHERE f.replay_run_id = %s",
        (run1,),
    ).fetchall()
    assert len(diffs) == 2 and all(d["reworded_count"] > 0 for d in diffs)

    # Second run: rows again (same accessions, new run id), still nothing fetched.
    run2, ids2 = run_replay(conn, filings)
    assert len(ids2) == 2 and run2 != run1
    assert drain(conn, client) == 2 and client.calls == []
    assert (
        count(conn, "SELECT 1 FROM filings WHERE replay_run_id = %s AND status = 'READY'", run2)
        == 2
    )

    # No replay row in the live feed or the live stream.
    live_feed = feed_snapshot(conn, None)
    assert [r["accession"] for r in live_feed["rows"]] == [CUR]
    assert all(r["replay_run_id"] is None for r in live_feed["rows"])
    broker = EventBroker(lambda: connect(db_url))
    live_chunks = [
        c
        for c in stream_events(lambda: connect(db_url), broker, 0, None, max_events=1)
        if not c.startswith(":")  # drop the ": connected" comment
    ]
    assert len(live_chunks) == 1 and '"replay_run_id": null' in live_chunks[0]
    assert count(conn, "SELECT 1 FROM events WHERE replay_run_id IS NULL") == 1
    run_feed = feed_snapshot(conn, run2)
    assert sorted(r["ticker"] for r in run_feed["rows"]) == ["NVDA", "UHS"]
    assert all(r["changes"] is not None for r in run_feed["rows"])

    # One run at a time.
    conn.execute("UPDATE replay_runs SET status = 'RUNNING' WHERE id = %s", (run2,))
    with pytest.raises(replay.ReplayBusy):
        replay.start_run(conn, replay.REPLAY_DATE, datetime(2026, 2, 25, 21, 3, tzinfo=UTC))
    conn.execute("UPDATE replay_runs SET status = 'FINISHED' WHERE id = %s", (run2,))

    # Cleanup: 7 runs → the oldest 2 go, with their filings, diffs and events; live rows stay.
    for _ in range(5):
        run_replay(conn, filings)
    assert count(conn, "SELECT 1 FROM replay_runs") == replay.KEEP_RUNS
    assert count(conn, "SELECT 1 FROM replay_runs WHERE id IN (%s, %s)", run1, run2) == 0
    assert count(conn, "SELECT 1 FROM filings WHERE replay_run_id IN (%s, %s)", run1, run2) == 0
    assert count(conn, "SELECT 1 FROM events WHERE replay_run_id IN (%s, %s)", run1, run2) == 0
    assert count(conn, "SELECT 1 FROM filings WHERE replay_run_id IS NULL") == 1
    assert count(conn, "SELECT 1 FROM events WHERE replay_run_id IS NULL") == 1
    assert count(conn, "SELECT 1 FROM documents") == 4  # the shared cache is never cleaned
