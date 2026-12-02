"""Environment-driven settings. Secrets live only in env vars (CLAUDE.md)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BACKEND_DIR / ".env")

# The watchlist (DESIGN.md §1.3). One list in config; no per-user watchlists.
# CRM dropped 2026-12-01 (its 2/25 filing was an 8-K); WBD dropped 2026-12-01 (not in the
# SEC ticker file). CRL and DRVN filed on other days, so they don't appear in the 2/25 replay.
WATCHLIST: tuple[str, ...] = (
    "NVDA",
    "GS",
    "MELI",
    "WTW",
    "TRMB",
    "AVY",
    "UHS",
    "CRL",
    "ALKS",
    "ZETA",
    "OBK",
    "DRVN",
)


class ConfigError(RuntimeError):
    """A required setting is missing or invalid."""


# The template value in .env.example. It contains an "@", so an "@" check alone let it
# through and 29 requests went to EDGAR without a real contact (2026-12-01).
PLACEHOLDER_EMAIL_MARKERS = ("you@example.com", "@example.com", "@example.org")


def validate_user_agent(user_agent: str) -> str:
    user_agent = user_agent.strip()
    if not user_agent or "@" not in user_agent:
        raise ConfigError(
            "EDGAR_USER_AGENT must be set to a name and contact email, "
            'e.g. "RedlineLive/1.0 (you@example.com)". See backend/.env.example.'
        )
    if any(marker in user_agent.lower() for marker in PLACEHOLDER_EMAIL_MARKERS):
        raise ConfigError(
            "EDGAR_USER_AGENT still has the placeholder email from .env.example. "
            "Put your real contact email in backend/.env before contacting EDGAR."
        )
    return user_agent


@dataclass(frozen=True)
class Settings:
    edgar_user_agent: str
    database_url: str
    eval_threshold: int


DEFAULT_DATABASE_URL = "postgresql://redline:redline@localhost:5432/redline"


def edgar_data_base() -> str:
    """data.sec.gov (submissions JSON). Overridable so tests can use a local server."""
    return os.environ.get("EDGAR_DATA_BASE", "https://data.sec.gov").rstrip("/")


def edgar_www_base() -> str:
    """www.sec.gov (ticker file, filing documents). Overridable for tests."""
    return os.environ.get("EDGAR_WWW_BASE", "https://www.sec.gov").rstrip("/")


def database_url() -> str:
    """DB URL alone: migrations and DB tooling must not require an EDGAR User-Agent."""
    return os.environ.get("DATABASE_URL", DEFAULT_DATABASE_URL)


def load_settings() -> Settings:
    user_agent = validate_user_agent(os.environ.get("EDGAR_USER_AGENT", ""))
    return Settings(
        edgar_user_agent=user_agent,
        database_url=database_url(),
        eval_threshold=int(os.environ.get("EVAL_THRESHOLD", "7")),
    )
