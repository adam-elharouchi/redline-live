"""Rate-limited EDGAR HTTP client (DESIGN.md §2.5, ADR-0007).

Every request to SEC hosts goes through this client:

- sends the configured User-Agent (name + contact email, SEC fair-access rule);
- never exceeds 5 requests/second across all threads in the process (ADR-0007: one
  gunicorn process, thread-safe in-process limiter);
- 60 s timeout per request;
- 5xx and timeouts: up to 2 retries with jittered backoff (~1 s, then ~2 s);
- 429: waits for Retry-After (and pauses every thread), then retries within the same
  2-retry budget;
- 403: raises RunAborted immediately. EDGAR signals rate blocks with 403, and more
  requests extend the block, so the current run must stop.
"""

from __future__ import annotations

import random
import threading
import time
from collections.abc import Callable
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

DEFAULT_MAX_RPS = 5.0
# Slots are spaced so that max_rps requests take WINDOW_SAFETY seconds, not 1.0 s. The gap
# between a slot being granted and the request reaching EDGAR varies by a few ms; with 1 ms
# of margin that jitter let 6 arrivals land inside one second (U9 caught it, 2026-12-01).
# At 1.1 s, about 100 ms of accumulated jitter would be needed to break the limit.
WINDOW_SAFETY_S = 1.1
DEFAULT_TIMEOUT_S = 60.0
MAX_RETRIES = 2
BACKOFF_BASE_S = (1.0, 2.0)  # ~1 s before retry 1, ~2 s before retry 2
JITTER = 0.25  # each backoff is base * uniform(1 - JITTER, 1 + JITTER)
MAX_RETRY_AFTER_S = 600.0  # never honor an absurd Retry-After


class EdgarError(Exception):
    """Base class for EDGAR client errors."""


class RunAborted(EdgarError):
    """EDGAR answered 403. End the current poll run; the next scheduled run retries."""


class EdgarUnavailable(EdgarError):
    """5xx / timeout / 429 persisted after every retry. Counts as one failed request."""


class EdgarHTTPError(EdgarError):
    """A non-retryable 4xx other than 403 (e.g. 404 for a wrong URL)."""

    def __init__(self, status_code: int, url: str) -> None:
        super().__init__(f"EDGAR returned {status_code} for {url}")
        self.status_code = status_code
        self.url = url


class RateLimiter:
    """Thread-safe limiter: request slots are spaced WINDOW_SAFETY_S / max_rps apart.

    Spacing (rather than a token bucket) means any max_rps + 1 consecutive requests span
    at least WINDOW_SAFETY_S seconds, so no 1-second window holds more than max_rps
    arrivals even with network jitter. That is what U9 asserts.
    """

    def __init__(
        self,
        max_rps: float = DEFAULT_MAX_RPS,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if max_rps <= 0:
            raise ValueError("max_rps must be positive")
        self._interval = WINDOW_SAFETY_S / max_rps
        self._clock = clock
        self._sleep = sleep
        self._lock = threading.Lock()
        self._next_slot = 0.0

    def acquire(self) -> None:
        """Block until this caller may send one request."""
        with self._lock:
            now = self._clock()
            slot = max(now, self._next_slot)
            self._next_slot = slot + self._interval
        wait = slot - now
        if wait > 0:
            self._sleep(wait)

    def pause(self, seconds: float) -> None:
        """Push every future slot back by `seconds` (used for 429 Retry-After)."""
        with self._lock:
            self._next_slot = max(self._next_slot, self._clock() + seconds)


def parse_retry_after(value: str | None, now: float | None = None) -> float | None:
    """Retry-After is either delta-seconds or an HTTP date. Returns seconds to wait."""
    if not value:
        return None
    value = value.strip()
    if value.isdigit():
        seconds = float(value)
    else:
        try:
            when = parsedate_to_datetime(value).timestamp()
        except (TypeError, ValueError):
            return None
        seconds = when - (time.time() if now is None else now)
    return max(0.0, min(seconds, MAX_RETRY_AFTER_S))


class EdgarClient:
    """Synchronous, thread-safe EDGAR client. Share one instance per process."""

    def __init__(
        self,
        user_agent: str,
        *,
        max_rps: float = DEFAULT_MAX_RPS,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        transport: httpx.BaseTransport | None = None,
        limiter: RateLimiter | None = None,
        sleep: Callable[[float], None] = time.sleep,
        rng: random.Random | None = None,
    ) -> None:
        from redline.config import ConfigError, validate_user_agent

        try:
            user_agent = validate_user_agent(user_agent)
        except ConfigError as exc:  # placeholder or missing email: never contact EDGAR
            raise ValueError(str(exc)) from exc
        self.user_agent = user_agent
        self._limiter = limiter or RateLimiter(max_rps)
        self._sleep = sleep  # used for backoff and Retry-After waits
        self._rng = rng or random.Random()
        self._http = httpx.Client(
            headers={"User-Agent": user_agent, "Accept-Encoding": "gzip, deflate"},
            timeout=timeout_s,
            transport=transport,
            follow_redirects=True,
        )

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> EdgarClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _backoff(self, retry_number: int) -> float:
        base = BACKOFF_BASE_S[retry_number - 1]
        return base * self._rng.uniform(1 - JITTER, 1 + JITTER)

    def get(self, url: str) -> httpx.Response:
        """GET with rate limiting and the retry policy. Returns a 2xx response."""
        last_problem = "no attempt made"
        for attempt in range(MAX_RETRIES + 1):
            self._limiter.acquire()
            try:
                response = self._http.get(url)
            except httpx.TimeoutException as exc:
                last_problem = f"timeout ({type(exc).__name__})"
            else:
                status = response.status_code
                if status < 400:
                    return response
                if status == 403:
                    raise RunAborted(f"EDGAR returned 403 for {url}; ending this run")
                if status == 429:
                    last_problem = "429 Too Many Requests"
                    wait = parse_retry_after(response.headers.get("Retry-After"))
                    if attempt < MAX_RETRIES:
                        wait = wait if wait is not None else self._backoff(attempt + 1)
                        self._limiter.pause(wait)
                        self._sleep(wait)
                        continue
                    break
                if status >= 500:
                    last_problem = f"HTTP {status}"
                else:
                    raise EdgarHTTPError(status, url)
            if attempt < MAX_RETRIES:
                self._sleep(self._backoff(attempt + 1))
        raise EdgarUnavailable(
            f"EDGAR unavailable for {url} after {MAX_RETRIES} retries: {last_problem}"
        )

    def get_json(self, url: str) -> Any:
        return self.get(url).json()

    def get_text(self, url: str) -> str:
        return self.get(url).text


def client_from_settings() -> EdgarClient:
    from redline.config import load_settings

    return EdgarClient(load_settings().edgar_user_agent)
