"""Watchlist resolution (DESIGN.md §2.1), pure part."""

import pytest

from redline.edgar.setup import CompanyRow, WatchlistError, resolve_watchlist

TICKERS = {
    "0": {"cik_str": 1045810, "ticker": "NVDA", "title": "NVIDIA CORP"},
    "1": {"cik_str": 886982, "ticker": "GS", "title": "GOLDMAN SACHS GROUP INC"},
}


def test_resolves_and_pads_ciks() -> None:
    assert resolve_watchlist(TICKERS, ["nvda", "GS"]) == [
        CompanyRow("NVDA", "0001045810", "NVIDIA CORP"),
        CompanyRow("GS", "0000886982", "GOLDMAN SACHS GROUP INC"),
    ]


def test_every_missing_ticker_is_named() -> None:
    with pytest.raises(WatchlistError, match="WBD, XYZ"):
        resolve_watchlist(TICKERS, ["NVDA", "WBD", "XYZ"])
