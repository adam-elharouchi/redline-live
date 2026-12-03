"""U12: replay timing — strict 60× from the start time; the §9.4 start rule (pure)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from redline.edgar.submissions import Filing
from redline.replay import (
    ET,
    ReplayFiling,
    default_start,
    filings_on,
    load_manifest,
    schedule,
)


def rf(ticker: str, accepted: str) -> ReplayFiling:
    cur = Filing(f"{ticker}-cur", "10-K", "2026-02-25", accepted, "x.htm", "")
    prior = Filing(f"{ticker}-prior", "10-K", "2025-02-25", "2025-02-25T20:00:00.000Z", "y.htm", "")
    return ReplayFiling(ticker, "0000000001", cur, prior, ("a", "b"))


def test_schedule_is_strict_60x_from_the_start() -> None:
    start = datetime(2026, 2, 25, 21, 3, tzinfo=UTC)
    plan = schedule(
        start,
        [
            rf("A", "2026-02-25T21:05:30.000Z"),  # +150 s real → 2.5 s
            rf("B", "2026-02-25T22:03:00.000Z"),  # +3600 s → 60 s
            rf("C", "2026-02-25T22:22:00.000Z"),  # +79 min → 79 s (still fires, after the minute)
            rf("Z", "2026-02-25T13:00:00.000Z"),  # before the start: never appears
        ],
    )
    assert [(round(d, 2), f.ticker) for d, f in plan] == [(2.5, "A"), (60.0, "B"), (79.0, "C")]


def test_default_start_is_two_minutes_before_the_busiest_hour() -> None:
    t = lambda h, m: datetime(2026, 2, 25, h, m, tzinfo=UTC)  # noqa: E731
    acc = [
        t(13, 0),
        t(14, 31),
        t(15, 30),
        t(16, 32),
        t(21, 5),
        t(21, 20),
        t(21, 21),
        t(21, 42),
        t(22, 22),
    ]
    assert default_start(acc) == t(21, 3)  # 21:05–22:05 holds 4 filings; 22:22 is outside


def test_default_start_tie_goes_to_the_earliest_window() -> None:
    t = lambda h, m: datetime(2026, 2, 25, h, m, tzinfo=UTC)  # noqa: E731
    assert default_start([t(10, 0), t(10, 30), t(15, 0), t(15, 30)]) == t(9, 58)


def test_the_committed_manifest_gives_nine_filings_on_the_replay_day() -> None:
    """CRL filed 2026-02-18 (DESIGN.md §1.3), so the CI replay covers 9 fixture filings."""
    filings = filings_on(load_manifest(), datetime(2026, 2, 25).date())
    assert [f.ticker for f in filings] == [
        "ZETA",
        "ALKS",
        "WTW",
        "AVY",
        "MELI",
        "TRMB",
        "UHS",
        "NVDA",
        "GS",
    ]
    start = default_start([f.accepted_at for f in filings])
    assert start.astimezone(ET).strftime("%H:%M") == "16:03"
    plan = schedule(start, filings)
    assert [f.ticker for _, f in plan] == ["MELI", "TRMB", "UHS", "NVDA", "GS"]
    assert plan[-1][0] < 80 and plan[0][0] == (filings[4].accepted_at - start) / timedelta(
        seconds=60
    )
