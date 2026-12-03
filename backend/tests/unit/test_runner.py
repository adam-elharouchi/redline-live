"""JobRunner (DESIGN.md §10.1): both loops start once, share one client, drain the queue
before sleeping, survive an exception, and stop on request within the join timeout."""

from __future__ import annotations

import threading
import time

from redline.jobs.runner import JobRunner


class FakeConn:
    closed = False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def close(self) -> None:
        self.closed = True


class FakeClient:
    closed = False

    def close(self) -> None:
        self.closed = True


def make(sweep, run_once, **kw) -> JobRunner:
    return JobRunner(
        poll_interval=kw.get("poll_interval", 0.05),
        idle_sleep=0.02,
        error_backoff=0.02,
        connect_fn=FakeConn,
        client_factory=FakeClient,
        sweep=sweep,
        run_once=run_once,
    )


def wait_until(pred, timeout: float = 2.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.01)
    return False


def test_start_runs_both_loops_and_stop_joins_them() -> None:
    sweeps: list[object] = []
    jobs: list[object] = []
    queue = [True, True, False]  # two jobs, then idle

    def sweep(conn, client):
        sweeps.append(client)

    def run_once(conn, client):
        jobs.append(client)
        return queue.pop(0) if queue else False

    r = make(sweep, run_once)
    r.start()
    r.start()  # second call is a no-op
    assert sum(1 for t in threading.enumerate() if t.name == "redline-poller") == 1
    assert wait_until(lambda: len(sweeps) >= 2 and len(jobs) >= 3)
    assert sweeps[0] is jobs[0]  # one shared EDGAR client (one 5 req/s limiter)
    t0 = time.monotonic()
    r.stop(join_timeout=2.0)
    assert time.monotonic() - t0 < 1.0
    assert not r.running
    assert sweeps[0].closed  # type: ignore[attr-defined]


def test_loops_survive_exceptions_and_keep_going() -> None:
    calls = {"sweep": 0, "job": 0}

    def sweep(conn, client):
        calls["sweep"] += 1
        if calls["sweep"] == 1:
            raise RuntimeError("edgar down")

    def run_once(conn, client):
        calls["job"] += 1
        if calls["job"] == 1:
            raise RuntimeError("db hiccup")
        return False

    r = make(sweep, run_once)
    r.start()
    try:
        assert wait_until(lambda: calls["sweep"] >= 2 and calls["job"] >= 2)
    finally:
        r.stop()


def test_stop_returns_after_join_timeout_when_a_step_is_slow() -> None:
    release = threading.Event()

    def sweep(conn, client):
        release.wait(5)  # a slow sweep in progress at SIGTERM

    r = make(sweep, lambda c, k: False, poll_interval=10)
    r.start()
    assert wait_until(lambda: r.running)
    t0 = time.monotonic()
    r.stop(join_timeout=0.2)
    assert 0.15 <= time.monotonic() - t0 < 1.0  # gave up waiting; heartbeat reclaims
    release.set()
