"""MCP tools read the live view only (CLAUDE.md stretch #1, replay never leaks).

The data functions are exercised directly against a migrated database; the server wrapper is
checked through `MCPServer.list_tools/call_tool` when the optional `mcp` package is present.
"""

from __future__ import annotations

import json

import psycopg
import pytest

from redline.db.connection import connect
from redline.mcp_server import get_redline_data, list_new_risks_data, parse_since
from tests.integration.helpers import CUR, PRIOR, add_company

pytestmark = pytest.mark.integration

RESULT = {
    "rules_version": 1,
    "threshold": 0.5,
    "counts": {"added": 1, "removed": 0, "softened": 0, "strengthened": 1, "reworded": 0},
    "summary": "1 ADDED · 1 STRENGTHENED",
    "blocks": [
        {
            "heading": "Tariffs could raise our costs",
            "tag": "NEW RISK",
            "moved": False,
            "old": None,
            "new": 0,
            "paragraphs": [
                {
                    "kind": "heading",
                    "tag": None,
                    "note": None,
                    "spans": [{"op": "insert", "text": "Tariffs could raise our costs"}],
                    "old": None,
                    "new": [0],
                },
                {
                    "kind": "body",
                    "tag": None,
                    "note": None,
                    "spans": [{"op": "insert", "text": "New tariffs may increase supply costs."}],
                    "old": None,
                    "new": [1],
                },
            ],
        },
        {
            "heading": "Competition",
            "tag": None,
            "moved": False,
            "old": 0,
            "new": 1,
            "paragraphs": [
                {
                    "kind": "body",
                    "tag": None,
                    "note": None,
                    "spans": [{"op": "equal", "text": "Unchanged paragraph."}],
                    "old": 0,
                    "new": [2],
                },
                {
                    "kind": "body",
                    "tag": "STRENGTHENED",
                    "note": 'STRENGTHENED: "may" → "will"',
                    "spans": [
                        {"op": "equal", "text": "Competition"},
                        {"op": "delete", "text": "may"},
                        {"op": "insert", "text": "will"},
                        {"op": "equal", "text": "reduce margins."},
                    ],
                    "old": 1,
                    "new": [3],
                },
            ],
        },
    ],
}


def seed_ready(
    conn: psycopg.Connection,
    company_id: int,
    accession: str,
    accepted: str,
    replay_run_id: int | None = None,
    added: int = 1,
) -> int:
    """A BASELINE prior + a READY current filing with a diffs row, live or in a replay run."""
    prior = conn.execute(
        """
        INSERT INTO filings (company_id, accession_number, form, accepted_at, status,
                             replay_run_id)
        VALUES (%s, %s, '10-K', %s::timestamptz - interval '1 year', 'BASELINE', %s)
        RETURNING id
        """,
        (company_id, f"{accession}-p", accepted, replay_run_id),
    ).fetchone()
    assert prior is not None
    cur = conn.execute(
        """
        INSERT INTO filings (company_id, accession_number, form, accepted_at, status,
                             replay_run_id, prev_filing_id)
        VALUES (%s, %s, '10-K', %s, 'READY', %s, %s) RETURNING id
        """,
        (company_id, accession, accepted, replay_run_id, prior["id"]),
    ).fetchone()
    assert cur is not None
    conn.execute(
        """
        INSERT INTO diffs (filing_id, prev_filing_id, rules_version, added_count, removed_count,
                           softened_count, strengthened_count, reworded_count, result)
        VALUES (%s, %s, 1, %s, 0, 0, 1, 0, %s)
        """,
        (cur["id"], prior["id"], added, json.dumps(RESULT)),
    )
    return int(cur["id"])


def test_get_redline_returns_changed_paragraphs_with_marks(conn: psycopg.Connection) -> None:
    company = add_company(conn)
    fid = seed_ready(conn, company, CUR, "2026-02-25T21:36:12Z")

    out = get_redline_data(conn, "nvda")  # case-insensitive

    assert out["filing"]["id"] == fid
    assert out["filing"]["ticker"] == "NVDA"
    assert out["prior"]["accession"] == f"{CUR}-p"
    assert out["summary"] == "1 ADDED · 1 STRENGTHENED"
    assert out["url"] == f"/filings/{fid}"
    headings = [b["heading"] for b in out["blocks"]]
    assert headings == ["Tariffs could raise our costs", "Competition"]
    new_block = out["blocks"][0]
    assert new_block["tag"] == "NEW RISK"
    assert all(p["tag"] == "NEW RISK" for p in new_block["paragraphs"])
    competition = out["blocks"][1]["paragraphs"]
    assert len(competition) == 1, "the unchanged paragraph is omitted"
    assert competition[0]["text"] == "Competition [-may-] {+will+} reduce margins."
    assert competition[0]["note"] == 'STRENGTHENED: "may" → "will"'


def test_get_redline_errors_for_unknown_ticker_and_for_no_ready_filing(
    conn: psycopg.Connection,
) -> None:
    add_company(conn)
    assert "not on the watchlist" in get_redline_data(conn, "ZZZZ")["error"]
    assert "no live 10-K redline" in get_redline_data(conn, "NVDA")["error"]


def test_tools_never_see_replay_rows(conn: psycopg.Connection) -> None:
    company = add_company(conn)
    run = conn.execute(
        "INSERT INTO replay_runs (replay_date, start_time_et, speed, status) "
        "VALUES ('2026-02-25', '16:03', 60, 'FINISHED') RETURNING id"
    ).fetchone()
    assert run is not None
    seed_ready(conn, company, PRIOR, "2026-02-25T21:36:12Z", replay_run_id=run["id"])

    assert "no live 10-K redline" in get_redline_data(conn, "NVDA")["error"]
    assert list_new_risks_data(conn, "2026-01-01")["filings"] == []


def test_list_new_risks_filters_by_date_and_added_count(conn: psycopg.Connection) -> None:
    company = add_company(conn)
    old = seed_ready(conn, company, "0001045810-25-000001", "2025-02-25T21:00:00Z")
    recent = seed_ready(conn, company, CUR, "2026-02-25T21:36:12Z")
    quiet = seed_ready(conn, company, "0001045810-26-000099", "2026-03-01T12:00:00Z", added=0)

    out = list_new_risks_data(conn, "2026-02-25")

    assert out["since"] == "2026-02-25T00:00:00+00:00"
    ids = [f["filing"]["id"] for f in out["filings"]]
    assert ids == [recent]
    assert old not in ids and quiet not in ids
    risks = out["filings"][0]["new_risks"]
    assert risks == [
        {
            "heading": "Tariffs could raise our costs",
            "excerpt": "New tariffs may increase supply costs.",
        }
    ]
    assert out["filings"][0]["url"] == f"/filings/{recent}"


def test_list_new_risks_rejects_a_bad_date(conn: psycopg.Connection) -> None:
    assert "since must be" in list_new_risks_data(conn, "yesterday")["error"]
    assert parse_since("2026-02-25T21:36:12Z").isoformat() == "2026-02-25T21:36:12+00:00"


def test_server_exposes_both_tools_over_mcp(db_url: str, conn: psycopg.Connection) -> None:
    pytest.importorskip("mcp")
    import asyncio

    from redline import mcp_server

    company = add_company(conn)
    seed_ready(conn, company, CUR, "2026-02-25T21:36:12Z")
    mcp_server.connect = lambda: connect(db_url)  # the tools open their own connection
    server = mcp_server.build_server()

    tools = asyncio.run(server.list_tools())
    assert sorted(t.name for t in tools) == ["get_redline", "list_new_risks"]

    result = asyncio.run(server.call_tool("get_redline", {"ticker": "NVDA"}))
    payload = result[1] if isinstance(result, tuple) else result
    text = json.dumps(payload, default=str)
    assert "Tariffs could raise our costs" in text
    assert "{+will+}" in text

    result = asyncio.run(server.call_tool("list_new_risks", {"since": "2026-02-01"}))
    assert "Tariffs" in json.dumps(result[1] if isinstance(result, tuple) else result, default=str)
