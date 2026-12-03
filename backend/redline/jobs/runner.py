"""The poller and worker loops as background threads inside the web process (DESIGN.md §10.1,
ADR-0002 option A, ADR-0007: one gunicorn process).

`JobRunner.start()` is called once per worker process after fork (gunicorn.conf.py
`post_worker_init`), never at import and never under `--preload`, so the threads, their
database connections and the EDGAR client all belong to the process that serves requests.
`stop()` is wired to SIGTERM: it sets the stop flag, lets the loops finish their current
step (a sweep or one job) for up to `join_timeout`, then returns. Anything still mid-job
when the process exits is reclaimed by the heartbeat rules (§2.5, §4.4).

Both loops share one rate-limited EDGAR client, so the 5 req/s cap (CLAUDE.md) holds across
poller and worker together.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from typing import Any

import psycopg

from redline.db.connection import connect
from redline.edgar import poller
from redline.edgar.client import EdgarClient, client_from_settings
from redline.jobs import worker

log = logging.getLogger("redline.runner")

ERROR_BACKOFF_S = 30.0  # after an unexpected exception in a loop (DB down, …)


class JobRunner:
    def __init__(
        self,
        *,
        poll_interval: float = poller.POLL_INTERVAL_S,
        idle_sleep: float = worker.IDLE_SLEEP_S,
        error_backoff: float = ERROR_BACKOFF_S,
        connect_fn: Callable[[], psycopg.Connection] = connect,
        client_factory: Callable[[], EdgarClient] = client_from_settings,
        sweep: Callable[[psycopg.Connection, EdgarClient], Any] = poller.sweep,
        run_once: Callable[[psycopg.Connection, EdgarClient], bool] = worker.run_once,
    ) -> None:
        self.poll_interval = poll_interval
        self.idle_sleep = idle_sleep
        self.error_backoff = error_backoff
        self._connect = connect_fn
        self._client_factory = client_factory
        self._sweep = sweep
        self._run_once = run_once
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self._client: EdgarClient | None = None
        self._lock = threading.Lock()

    # ---------- lifecycle ----------

    @property
    def running(self) -> bool:
        return any(t.is_alive() for t in self._threads)

    def start(self) -> None:
        """Start the two loops once. A second call while they run is a no-op."""
        with self._lock:
            if self.running:
                return
            self._stop.clear()
            self._client = self._client_factory()
            self._threads = [
                threading.Thread(target=self._poll_loop, name="redline-poller", daemon=True),
                threading.Thread(target=self._work_loop, name="redline-worker", daemon=True),
            ]
            for t in self._threads:
                t.start()
            log.info("job threads started (pid %s)", _pid())

    def stop(self, join_timeout: float = 5.0) -> None:
        """Ask both loops to stop and wait up to `join_timeout` for them to finish."""
        with self._lock:
            if not self._threads:
                return
            self._stop.set()
            deadline = time.monotonic() + join_timeout
            for t in self._threads:
                t.join(max(0.0, deadline - time.monotonic()))
            still = [t.name for t in self._threads if t.is_alive()]
            if self._client is not None:
                self._client.close()
                self._client = None
            self._threads = []
            if still:
                log.warning("job threads still busy at exit: %s (heartbeat reclaims)", still)
            else:
                log.info("job threads stopped")

    # ---------- loops ----------

    def _poll_loop(self) -> None:
        assert self._client is not None
        while not self._stop.is_set():
            started = time.monotonic()
            wait = self.poll_interval
            try:
                with self._connect() as conn:
                    r = self._sweep(conn, self._client)
                log.info(
                    "poll run %s %s: %d new filing(s)",
                    getattr(r, "run_id", "?"),
                    getattr(r, "status", "?"),
                    len(getattr(r, "new_filings", ())),
                )
            except Exception:
                log.exception("poller loop error")
                wait = self.error_backoff
            self._stop.wait(max(0.0, wait - (time.monotonic() - started)))

    def _work_loop(self) -> None:
        assert self._client is not None
        conn: psycopg.Connection | None = None
        try:
            while not self._stop.is_set():
                try:
                    if conn is None or conn.closed:
                        conn = self._connect()
                    if self._run_once(conn, self._client):
                        continue  # drain the queue before sleeping
                    self._stop.wait(self.idle_sleep)
                except Exception:
                    log.exception("worker loop error")
                    if conn is not None:
                        try:
                            conn.close()
                        finally:
                            conn = None
                    self._stop.wait(self.error_backoff)
        finally:
            if conn is not None:
                conn.close()


def _pid() -> int:
    import os

    return os.getpid()
