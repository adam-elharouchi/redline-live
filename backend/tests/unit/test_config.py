"""Scaffold smoke test: config loads and rejects a missing EDGAR identity."""

import pytest

from redline import config


def test_watchlist_is_the_12_approved_tickers() -> None:
    assert len(config.WATCHLIST) == 12
    assert "CRM" not in config.WATCHLIST  # removed 2026-12-01 (DESIGN.md §1.3)
    assert "WBD" not in config.WATCHLIST  # removed 2026-12-01: not in the SEC ticker file


def test_missing_user_agent_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EDGAR_USER_AGENT", raising=False)
    with pytest.raises(config.ConfigError):
        config.load_settings()


def test_user_agent_without_email_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EDGAR_USER_AGENT", "RedlineLive/1.0")
    with pytest.raises(config.ConfigError):
        config.load_settings()


@pytest.mark.parametrize(
    "placeholder",
    ["RedlineLive/1.0 (you@example.com)", "RedlineLive/1.0 (Jane jane@EXAMPLE.com)"],
)
def test_placeholder_email_is_rejected(monkeypatch: pytest.MonkeyPatch, placeholder: str) -> None:
    """Regression: the .env.example placeholder passed the "@" check (2026-12-01)."""
    monkeypatch.setenv("EDGAR_USER_AGENT", placeholder)
    with pytest.raises(config.ConfigError, match="placeholder"):
        config.load_settings()


def test_settings_load(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EDGAR_USER_AGENT", "RedlineLive/1.0 (adam@redline.test)")
    monkeypatch.setenv("EVAL_THRESHOLD", "9")
    settings = config.load_settings()
    assert settings.edgar_user_agent == "RedlineLive/1.0 (adam@redline.test)"
    assert settings.eval_threshold == 9
