"""I6, I7, I8: events, SSE resume and the snapshot/stream handoff (DESIGN.md §8).

I6  late-committing event ids are never skipped; every event writer takes the lock
I7  `Last-Event-ID` resume sends exactly the missed events
I8  no gap and no duplicate at the GET /api/feed → /api/stream?after= handoff
Plus: replay rows never reach the live view; an unusable cursor gets `event: reset`.
"""

from __future__ import annotations

import json
import re
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest

from redline.api.app import CONNECTED, PING, RESET, create_app, stream_events
from redline.api.broker import EventBroker
from redline.db.connection import connect
from redline.db.events import insert_event
from tests.integration.helpers import CUR, add_company

pytestmark = pytest.mark.integration

PACKAGE = Path(__file__).resolve().parents[2] / "redline"


def add_filing(
    conn: psycopg.Connection, company_id: int, accession: str, replay_run_id: int | None = None
) -> int:
    row = conn.execute(
        """
        INSERT INTO filings (company_id, accession_number, form, accepted_at, status,
                             replay_run_id)
        VALUES (%s, %s, '10-K', now(), 'RECEIVED', %s) RETURNING id
        """,
        (company_id, accession, replay_run_id),
    ).fetchone()
    assert row is not None
    return int(row["id"])


def emit(conn: psycopg.Connection, filing_id: int, status: str, run: int | None = None) -> None:
    with conn.transaction():
        insert_event(conn, filing_id, status, {"ticker": "NVDA", "status": status}, run)


def ids(chunks: Iterator[str] | list[str]) -> list[int]:
    return [int(m.group(1)) for c in chunks for m in re.finditer(r"^id: (\d+)$", c, re.M)]


@pytest.fixture
def connect_fn(db_url: str):
    return lambda: connect(db_url)


@pytest.fixture
def filing(conn: psycopg.Connection) -> int:
    return add_filing(conn, add_company(conn), CUR)


# ---------- I6 ----------


def test_i6_an_uncommitted_event_blocks_later_writers_so_ids_commit_in_order(
    db_url: str, conn: psycopg.Connection, filing: int
) -> None:
    """Writer A holds an open transaction with an event in it. Writer B must wait for A:
    otherwise B's higher id would commit first, the poller would advance past it, and A's
    id would be skipped forever."""
    broker = EventBroker(lambda: connect(db_url))
    broker.poll_once(conn)  # records max(id)

    a = connect(db_url, autocommit=False)
    a.execute("SELECT 1")  # open the transaction
    insert_event(a, filing, "PARSING", {"writer": "A"})  # takes the lock, id N+1, uncommitted

    b_done = threading.Event()

    def writer_b() -> None:
        with connect(db_url) as b:
            emit(b, filing, "DIFFING")  # blocks on the lock until A commits
        b_done.set()

    threading.Thread(target=writer_b, daemon=True).start()
    time.sleep(0.5)
    assert not b_done.is_set(), "B committed while A's transaction was open: lock not taken"
    assert broker.poll_once(conn) == []  # nothing visible yet, last_seen unchanged

    a.commit()
    a.close()
    assert b_done.wait(5)
    seen = broker.poll_once(conn)
    assert [e.payload.get("writer", e.status) for e in seen] == ["A", "DIFFING"]
    assert [e.id for e in seen] == sorted(e.id for e in seen)


def test_i6_every_event_writer_goes_through_insert_event() -> None:
    offenders = [
        str(p.relative_to(PACKAGE))
        for p in PACKAGE.rglob("*.py")
        if "INSERT INTO events" in p.read_text() and p.name != "events.py"
    ]
    assert offenders == [], offenders


# ---------- I7 ----------


def test_i7_resume_sends_exactly_the_missed_events(
    db_url: str, conn: psycopg.Connection, filing: int, connect_fn
) -> None:
    for status in ("RECEIVED", "PARSING", "DIFFING", "READY", "READY"):
        emit(conn, filing, status)
    all_ids = [r["id"] for r in conn.execute("SELECT id FROM events ORDER BY id").fetchall()]
    assert len(all_ids) == 5
    broker = EventBroker(connect_fn)
    broker.poll_once(conn)

    got = list(
        stream_events(connect_fn, broker, after=all_ids[1], replay_run_id=None, max_events=3)
    )
    assert ids(got) == all_ids[2:]
    assert broker.subscriber_count == 0  # unsubscribed on exit

    # Over HTTP: the Last-Event-ID header wins over ?after=
    app = create_app(connect_fn, broker, start_broker=False)
    client = app.test_client()
    resp = client.get(
        "/api/stream?after=0", headers={"Last-Event-ID": str(all_ids[2])}, buffered=False
    )
    assert resp.mimetype == "text/event-stream"
    body = resp.response
    chunks = [next(body), next(body), next(body)]  # ": connected" + 2 events
    resp.close()
    assert chunks[0].decode() == CONNECTED
    assert ids([c.decode() if isinstance(c, bytes) else c for c in chunks]) == all_ids[3:]
    payload = json.loads(chunks[1].decode().split("data: ", 1)[1])
    assert payload["status"] == "READY" and payload["payload"]["ticker"] == "NVDA"


# ---------- I8 ----------


def test_i8_snapshot_then_stream_has_no_gap_and_no_duplicate(
    db_url: str, conn: psycopg.Connection, filing: int, connect_fn
) -> None:
    emit(conn, filing, "RECEIVED")
    broker = EventBroker(connect_fn)
    broker.poll_once(conn)
    app = create_app(connect_fn, broker, start_broker=False)
    client = app.test_client()

    snap = client.get("/api/feed").get_json()
    cursor = snap["last_event_id"]
    assert [r["accession"] for r in snap["rows"]] == [CUR]
    assert snap["rows"][0]["status"] == "RECEIVED"

    # (1) committed after the snapshot, before the stream opened: must arrive first.
    emit(conn, filing, "PARSING")

    # (2) committed between the stream's subscribe and its catch-up read, AND pushed by the
    # broker: it is in the DB read and in the queue; it must be sent once.
    real_connect = connect_fn
    injected = threading.Event()

    def connect_and_inject() -> psycopg.Connection:
        if not injected.is_set():
            injected.set()
            emit(conn, filing, "DIFFING")
            broker.poll_once(conn)  # the shared loop pushes it to the already-subscribed stream
        return real_connect()

    got: list[str] = []
    gen = stream_events(connect_and_inject, broker, after=cursor, replay_run_id=None, max_events=3)
    assert next(gen) == CONNECTED  # the hello comment comes before any event
    got.append(next(gen))  # PARSING (from the catch-up read)
    got.append(next(gen))  # DIFFING (catch-up read; the queued copy is dropped by id)
    # (3) committed after the handoff: arrives through the broker only.
    emit(conn, filing, "READY")
    broker.poll_once(conn)
    got.append(next(gen))
    gen.close()

    statuses = [json.loads(c.split("data: ", 1)[1])["status"] for c in got]
    assert statuses == ["PARSING", "DIFFING", "READY"]
    assert ids(got) == sorted(set(ids(got))) and ids(got)[0] == cursor + 1


# ---------- views and reset ----------


def test_replay_events_never_reach_the_live_stream_or_feed(
    conn: psycopg.Connection, connect_fn
) -> None:
    company = add_company(conn)
    live = add_filing(conn, company, CUR)
    run = conn.execute(
        "INSERT INTO replay_runs (replay_date, start_time_et, status) "
        "VALUES ('2026-02-25', '16:00', 'RUNNING') RETURNING id"
    ).fetchone()["id"]
    replayed = add_filing(conn, company, CUR, replay_run_id=run)
    emit(conn, live, "RECEIVED")
    emit(conn, replayed, "RECEIVED", run)
    emit(conn, replayed, "READY", run)
    broker = EventBroker(connect_fn)
    broker.poll_once(conn)

    live_ids = ids(list(stream_events(connect_fn, broker, 0, None, max_events=1)))
    replay_ids = ids(list(stream_events(connect_fn, broker, 0, run, max_events=2)))
    assert len(live_ids) == 1 and len(replay_ids) == 2 and not set(live_ids) & set(replay_ids)

    app = create_app(connect_fn, broker, start_broker=False)
    client = app.test_client()
    assert [r["replay_run_id"] for r in client.get("/api/feed").get_json()["rows"]] == [None]
    rows = client.get(f"/api/feed?replay={run}").get_json()["rows"]
    assert [r["replay_run_id"] for r in rows] == [run]

    # the live stream also drops replay events pushed by the broker
    sub_gen = stream_events(connect_fn, broker, 10**9, None, max_events=1, stop=lambda: False)
    # (nothing after 10**9: the catch-up read is empty; feed it a live and a replay event)
    broker_sub = broker.subscribe(None)
    emit(conn, replayed, "FAILED", run)
    emit(conn, live, "PARSING")
    broker.poll_once(conn)
    assert [e.status for e in list(broker_sub.queue.queue)] == ["PARSING"]
    sub_gen.close()


def test_reset_for_a_deleted_replay_run_or_a_cursor_below_all_events(
    conn: psycopg.Connection, filing: int, connect_fn
) -> None:
    broker = EventBroker(connect_fn)
    assert list(stream_events(connect_fn, broker, 0, replay_run_id=12345, max_events=1)) == [RESET]
    emit(conn, filing, "RECEIVED")
    emit(conn, filing, "READY")
    conn.execute("DELETE FROM events WHERE id = (SELECT min(id) FROM events)")
    conn.execute("DELETE FROM events WHERE id = (SELECT min(id) FROM events)")
    emit(conn, filing, "READY")  # ids 1 and 2 are gone; a client at 0 or 1 can't resume
    assert list(stream_events(connect_fn, broker, 0, None, max_events=1)) != [RESET]  # 0 = fresh
    assert list(stream_events(connect_fn, broker, 1, None, max_events=1)) == [RESET]


def test_ping_comment_keeps_an_idle_stream_alive(conn: psycopg.Connection, connect_fn) -> None:
    broker = EventBroker(connect_fn)
    gen = stream_events(connect_fn, broker, 0, None, ping_interval=0.05)
    assert next(gen) == CONNECTED
    assert next(gen) == PING
    gen.close()
