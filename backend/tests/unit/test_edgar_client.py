"""EDGAR client tests: U9 (≤ 5 req/s), U10 (User-Agent), U11 (retry policy). DESIGN.md §2.5."""

from __future__ import annotations

import random
import threading
import time

import httpx
import pytest

from redline.edgar.client import (
    EdgarClient,
    EdgarHTTPError,
    EdgarUnavailable,
    RateLimiter,
    RunAborted,
    parse_retry_after,
)

UA = "RedlineLive/1.0 (test@redline.test)"
URL = "https://data.sec.gov/submissions/CIK0001045810.json"


def max_requests_in_any_window(times: list[float], window: float = 1.0) -> int:
    """Largest number of requests whose timestamps fall inside any [t, t + window)."""
    times = sorted(times)
    best = 0
    for i, start in enumerate(times):
        best = max(best, sum(1 for t in times[i:] if t - start < window))
    return best


class Recorder:
    """MockTransport handler that records real-clock arrival times and headers."""

    def __init__(self, responses: list[object] | None = None) -> None:
        self.times: list[float] = []
        self.user_agents: list[str | None] = []
        self._responses = list(responses or [])
        self._lock = threading.Lock()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        with self._lock:
            self.times.append(time.monotonic())
            self.user_agents.append(request.headers.get("User-Agent"))
            nxt = self._responses.pop(0) if self._responses else httpx.Response(200, json={})
        if isinstance(nxt, Exception):
            raise nxt
        assert isinstance(nxt, httpx.Response)
        return nxt


class FakeSleep:
    """Records backoff / Retry-After waits instead of sleeping (the limiter stays real)."""

    def __init__(self) -> None:
        self.calls: list[float] = []

    def __call__(self, seconds: float) -> None:
        self.calls.append(seconds)


def make_client(recorder: Recorder, sleep: FakeSleep | None = None) -> EdgarClient:
    return EdgarClient(
        UA,
        transport=httpx.MockTransport(recorder),
        sleep=sleep or FakeSleep(),
        rng=random.Random(42),
    )


# ---------- U9: rate limit, real clock ----------


def test_u9_fifteen_requests_never_exceed_five_per_second() -> None:
    rec = Recorder()
    with make_client(rec) as client:
        for _ in range(15):
            client.get(URL)
    assert len(rec.times) == 15
    assert max_requests_in_any_window(rec.times) <= 5


def test_u9_limit_holds_across_threads() -> None:
    rec = Recorder()
    with make_client(rec) as client:
        threads = [
            threading.Thread(target=lambda: [client.get(URL) for _ in range(5)]) for _ in range(3)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    assert len(rec.times) == 15
    assert max_requests_in_any_window(rec.times) <= 5


def test_u9_six_slots_span_more_than_a_second_with_margin() -> None:
    """Deterministic regression test for the 2026-12-01 U9 failure.

    With 1 ms of margin, 6 slots spanned 1.005 s, so a few ms of network jitter put
    6 arrivals inside one second. The span must leave room for jitter (≥ 1.09 s).
    """
    now = [0.0]
    slots: list[float] = []

    def fake_sleep(seconds: float) -> None:
        now[0] += seconds

    limiter = RateLimiter(5, clock=lambda: now[0], sleep=fake_sleep)
    for _ in range(6):
        limiter.acquire()
        slots.append(now[0])
    assert slots[5] - slots[0] >= 1.09


# ---------- U10: User-Agent ----------


def test_u10_every_request_sends_the_configured_user_agent() -> None:
    rec = Recorder([httpx.Response(503), httpx.Response(200, json={})])
    with make_client(rec) as client:
        client.get(URL)
        client.get(URL)
    assert rec.user_agents == [UA, UA, UA]  # including the retried request


@pytest.mark.parametrize("bad", ["", "   ", "RedlineLive/1.0", "RedlineLive/1.0 (you@example.com)"])
def test_u10_user_agent_without_email_is_rejected(bad: str) -> None:
    with pytest.raises(ValueError):
        EdgarClient(bad)


# ---------- U11: retry policy ----------


def test_u11_5xx_is_retried_twice_with_jittered_backoff() -> None:
    rec = Recorder([httpx.Response(503), httpx.Response(502), httpx.Response(200, json={"ok": 1})])
    sleep = FakeSleep()
    with make_client(rec, sleep) as client:
        assert client.get_json(URL) == {"ok": 1}
    assert len(rec.times) == 3
    assert len(sleep.calls) == 2
    assert 0.75 <= sleep.calls[0] <= 1.25  # ~1 s
    assert 1.5 <= sleep.calls[1] <= 2.5  # ~2 s


def test_u11_persistent_5xx_raises_unavailable_after_three_attempts() -> None:
    rec = Recorder([httpx.Response(500)] * 3)
    with make_client(rec) as client, pytest.raises(EdgarUnavailable):
        client.get(URL)
    assert len(rec.times) == 3


def test_u11_timeouts_are_retried_like_5xx() -> None:
    rec = Recorder([httpx.ReadTimeout("slow"), httpx.Response(200, json={})])
    with make_client(rec) as client:
        client.get(URL)
    assert len(rec.times) == 2


def test_u11_429_honors_retry_after() -> None:
    rec = Recorder([httpx.Response(429, headers={"Retry-After": "7"}), httpx.Response(200)])
    sleep = FakeSleep()
    with make_client(rec, sleep) as client:
        client.get(URL)
    assert sleep.calls == [7.0]
    assert len(rec.times) == 2


def test_u11_403_aborts_the_run_without_retrying() -> None:
    rec = Recorder([httpx.Response(403), httpx.Response(200)])
    sleep = FakeSleep()
    with make_client(rec, sleep) as client, pytest.raises(RunAborted):
        client.get(URL)
    assert len(rec.times) == 1
    assert sleep.calls == []


def test_u11_404_is_not_retried() -> None:
    rec = Recorder([httpx.Response(404), httpx.Response(200)])
    with make_client(rec) as client, pytest.raises(EdgarHTTPError) as err:
        client.get(URL)
    assert err.value.status_code == 404
    assert len(rec.times) == 1


def test_parse_retry_after_forms() -> None:
    assert parse_retry_after("12") == 12.0
    assert parse_retry_after(None) is None
    assert parse_retry_after("not a date") is None
    assert parse_retry_after("99999") == 600.0  # capped
    assert parse_retry_after("Wed, 21 Oct 2015 07:28:00 GMT", now=1445412480.0 - 30) == 30.0
