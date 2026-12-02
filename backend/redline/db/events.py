"""Event rows for the SSE stream (DESIGN.md §8.2).

Every event insert first takes the same transaction-level advisory lock, so events commit
in id order and the API's `id > last_seen` poll never skips a late commit. Call this only
inside an open transaction: the lock is released when that transaction ends.
"""

from __future__ import annotations

from typing import Any

import psycopg
from psycopg.types.json import Jsonb

EVENTS_LOCK = 0x5244_4556  # pg_advisory_xact_lock key shared by every event writer


def insert_event(
    conn: psycopg.Connection,
    filing_id: int,
    status: str,
    payload: dict[str, Any],
    replay_run_id: int | None = None,
) -> None:
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (EVENTS_LOCK,))
    conn.execute(
        """
        INSERT INTO events (filing_id, replay_run_id, type, status, payload)
        VALUES (%s, %s, 'filing.status', %s, %s)
        """,
        (filing_id, replay_run_id, status, Jsonb(payload)),
    )
