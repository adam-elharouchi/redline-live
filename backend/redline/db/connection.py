"""Postgres connections (DESIGN.md §3.7).

Every connection is opened with prepare_threshold=None: the Supabase transaction pooler
doesn't support server-side prepared statements, and psycopg would otherwise start
preparing repeated queries after 5 executions. Local Postgres and CI use the same setting,
so a pooler-incompatible query fails in tests, not in production.
"""

from __future__ import annotations

import psycopg
from psycopg.rows import dict_row

from redline.config import database_url


def connect(url: str | None = None, *, autocommit: bool = True) -> psycopg.Connection:
    """autocommit=True on purpose (found 2026-12-02 by test I5).

    With autocommit off, any bare SELECT opens an implicit transaction that stays open, and
    every later `with conn.transaction()` becomes a mere savepoint inside it: nothing
    commits until the connection closes. Heartbeats would be invisible to other processes
    (a healthy worker would be reclaimed as dead) and now() would freeze. With autocommit
    on, each `with conn.transaction()` is a real BEGIN/COMMIT.
    """
    return psycopg.connect(
        url or database_url(),
        prepare_threshold=None,
        autocommit=autocommit,
        row_factory=dict_row,
    )
