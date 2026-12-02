"""Integration-test fixtures: a fresh, migrated database per test (needs Postgres).

Locally:  docker compose up -d db && docker compose run --rm backend pytest tests/integration
CI:       a postgres:17 service container; DATABASE_URL points at it.

Each test gets its own throwaway database (CREATE DATABASE … / DROP DATABASE …), so tests
never see each other's rows and can run in any order.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from urllib.parse import urlsplit, urlunsplit

import psycopg
import pytest

from redline.config import database_url
from redline.db.connection import connect
from redline.db.migrate import migrate

pytestmark = pytest.mark.integration


def _with_db(url: str, name: str) -> str:
    parts = urlsplit(url)
    return urlunsplit(parts._replace(path=f"/{name}"))


@pytest.fixture
def db_url() -> Iterator[str]:
    admin_url = database_url()
    name = f"redline_test_{uuid.uuid4().hex[:10]}"
    try:
        admin = psycopg.connect(admin_url, autocommit=True, prepare_threshold=None)
    except psycopg.OperationalError as exc:  # pragma: no cover - environment problem
        if os.environ.get("REQUIRE_DB"):  # CI: a missing database must fail, not skip
            raise
        pytest.skip(f"Postgres not reachable at DATABASE_URL: {exc}")
    with admin:
        admin.execute(f'CREATE DATABASE "{name}"')
    url = _with_db(admin_url, name)
    with connect(url) as conn:
        migrate(conn)
    yield url
    with psycopg.connect(admin_url, autocommit=True, prepare_threshold=None) as admin:
        admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.fixture
def conn(db_url: str) -> Iterator[psycopg.Connection]:
    with connect(db_url) as c:
        yield c
