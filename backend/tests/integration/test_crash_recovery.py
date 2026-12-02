"""I2 (Definition of done): killing the worker mid-job leaves the job to be retried, not
lost or stuck. DESIGN.md §4.4 + §11.2.

A real worker subprocess talks to a local HTTP server standing in for EDGAR. The server
hangs on the submissions request, so the worker sits inside an EDGAR call with the job in
PARSING. We SIGKILL it (no cleanup code runs), let the server answer normally, and start a
second worker with a ~2 s stale threshold (config, not test-only code). It must reclaim
the job and take it to READY.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import psycopg
import pytest

from tests.integration.helpers import NVDA_FILINGS, UA, seed_documents, submissions
from tests.integration.test_worker_db import queue_nvda, status_of

STALE_S = 2


class FakeEdgar(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), Handler)
        self.hang = threading.Event()
        self.hang.set()
        self.release = threading.Event()


class Handler(BaseHTTPRequestHandler):
    server: FakeEdgar

    def do_GET(self) -> None:  # noqa: N802 (http.server API)
        if self.server.hang.is_set():
            self.server.release.wait(timeout=120)  # stall until the test lets go
            return
        body = json.dumps(submissions(NVDA_FILINGS)).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture
def fake_edgar() -> Iterator[FakeEdgar]:
    server = FakeEdgar()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server
    server.release.set()
    server.shutdown()


def worker_env(db_url: str, server: FakeEdgar) -> dict[str, str]:
    base = f"http://127.0.0.1:{server.server_address[1]}"
    return {
        **os.environ,
        "DATABASE_URL": db_url,
        "EDGAR_USER_AGENT": UA,
        "EDGAR_DATA_BASE": base,
        "EDGAR_WWW_BASE": base,
        "WORKER_STALE_SECONDS": str(STALE_S),
    }


def wait_for(predicate, timeout: float = 30.0) -> None:  # type: ignore[no-untyped-def]
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.1)
    raise AssertionError("condition not reached in time")


def test_i2_killed_worker_job_is_reclaimed_and_reaches_ready(
    db_url: str, conn: psycopg.Connection, fake_edgar: FakeEdgar
) -> None:
    filing_id = queue_nvda(conn)
    seed_documents(conn)
    env = worker_env(db_url, fake_edgar)

    first = subprocess.Popen([sys.executable, "-m", "redline.jobs.worker"], env=env)
    try:
        wait_for(lambda: status_of(conn, filing_id)["status"] == "PARSING")
        time.sleep(0.5)  # it is now blocked inside the EDGAR call
        os.kill(first.pid, signal.SIGKILL)  # a real crash: no except/finally runs
        first.wait(timeout=10)
    finally:
        if first.poll() is None:
            first.kill()
    assert status_of(conn, filing_id) == {
        "status": "PARSING",  # left behind by the dead worker: not lost, not done
        "attempts": 1,
        "status_reason": None,
    }

    fake_edgar.hang.clear()  # EDGAR answers again
    fake_edgar.release.set()
    time.sleep(STALE_S + 0.5)  # let the dead worker's heartbeat go stale

    second = subprocess.run(
        [sys.executable, "-m", "redline.jobs.worker", "--once"], env=env, timeout=60
    )
    assert second.returncode == 0
    final = status_of(conn, filing_id)
    assert final["status"] == "READY"
    assert final["attempts"] == 2  # the crashed attempt counted
