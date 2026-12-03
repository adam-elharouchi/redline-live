"""One shared polling loop that fans events out to every open SSE stream (DESIGN.md §8.1).

The loop runs `SELECT … FROM events WHERE id > last_seen ORDER BY id` every POLL_INTERVAL_S
and puts each row on every subscriber's queue whose *view* it belongs to (live: rows with
`replay_run_id IS NULL`; a replay view: rows of that run). Because every event writer takes
the §8.2 advisory lock, ids commit in order and `id > last_seen` never skips a late commit
(tested in I6).

Tests drive `poll_once` by hand instead of starting the thread.
"""

from __future__ import annotations

import logging
import queue
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import psycopg

log = logging.getLogger("redline.broker")

POLL_INTERVAL_S = 2.0  # §8.1 (Claude-chosen, approved)
LIVE = None  # the live view's replay_run_id


@dataclass(frozen=True)
class Event:
    id: int
    filing_id: int
    replay_run_id: int | None
    status: str
    payload: dict[str, Any]
    created_at: str

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> Event:
        return cls(
            int(row["id"]),
            int(row["filing_id"]),
            row["replay_run_id"],
            str(row["status"]),
            dict(row["payload"]),
            row["created_at"].isoformat(),
        )

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "filing_id": self.filing_id,
            "replay_run_id": self.replay_run_id,
            "status": self.status,
            "payload": self.payload,
            "created_at": self.created_at,
        }


EVENT_COLUMNS = "id, filing_id, replay_run_id, status, payload, created_at"


def view_sql(replay_run_id: int | None) -> tuple[str, tuple[Any, ...]]:
    """The §9.3 filter: live queries take `replay_run_id IS NULL`, replay views one run."""
    if replay_run_id is None:
        return "replay_run_id IS NULL", ()
    return "replay_run_id = %s", (replay_run_id,)


def events_after(conn: psycopg.Connection, after: int, replay_run_id: int | None) -> list[Event]:
    where, params = view_sql(replay_run_id)
    rows = conn.execute(
        f"SELECT {EVENT_COLUMNS} FROM events WHERE id > %s AND {where} ORDER BY id",
        (after, *params),
    ).fetchall()
    return [Event.from_row(r) for r in rows]


def max_event_id(conn: psycopg.Connection) -> int:
    row = conn.execute("SELECT coalesce(max(id), 0) AS m FROM events").fetchone()
    assert row is not None
    return int(row["m"])


class Subscriber:
    def __init__(self, replay_run_id: int | None) -> None:
        self.replay_run_id = replay_run_id
        self.queue: queue.Queue[Event] = queue.Queue()

    def accepts(self, event: Event) -> bool:
        return event.replay_run_id == self.replay_run_id


class EventBroker:
    def __init__(
        self, connect: Callable[[], psycopg.Connection], poll_interval: float = POLL_INTERVAL_S
    ) -> None:
        self._connect = connect
        self.poll_interval = poll_interval
        self.last_seen: int | None = None  # None until the first poll reads max(id)
        self._subs: set[Subscriber] = set()
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # ----- subscriptions -----

    def subscribe(self, replay_run_id: int | None) -> Subscriber:
        sub = Subscriber(replay_run_id)
        with self._lock:
            self._subs.add(sub)
        return sub

    def unsubscribe(self, sub: Subscriber) -> None:
        with self._lock:
            self._subs.discard(sub)

    @property
    def subscriber_count(self) -> int:
        with self._lock:
            return len(self._subs)

    # ----- polling -----

    def publish(self, event: Event) -> None:
        with self._lock:
            subs = list(self._subs)
        for sub in subs:
            if sub.accepts(event):
                sub.queue.put(event)

    def poll_once(self, conn: psycopg.Connection) -> list[Event]:
        """One §8.1 poll. The first call only records the current max id: streams that open
        later get their history from `events_after`, not from the broker."""
        if self.last_seen is None:
            self.last_seen = max_event_id(conn)
            return []
        rows = conn.execute(
            f"SELECT {EVENT_COLUMNS} FROM events WHERE id > %s ORDER BY id", (self.last_seen,)
        ).fetchall()
        events = [Event.from_row(r) for r in rows]
        for event in events:
            self.publish(event)
            self.last_seen = event.id
        return events

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                with self._connect() as conn:
                    while not self._stop.is_set():
                        self.poll_once(conn)
                        self._stop.wait(self.poll_interval)
            except psycopg.Error as exc:  # reconnect after a database hiccup
                log.warning("event poll failed: %s", exc)
                self._stop.wait(self.poll_interval)

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="event-broker", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
