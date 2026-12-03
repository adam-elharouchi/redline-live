"""MCP server (CLAUDE.md stretch #1): `python -m redline.mcp_server` speaks MCP over stdio and
exposes two read-only tools on the LIVE data (never replay rows, CLAUDE.md non-negotiable):

    get_redline(ticker)   the latest READY 10-K redline for one watchlist ticker
    list_new_risks(since) every live 10-K accepted since a date whose redline has NEW RISK
                          blocks, with those blocks' headings and opening text

The SQL lives in plain functions that take a connection, so the integration tests call them
without a client; the `mcp` import happens in `build_server()` so the rest of the backend
(and CI's unit run) never needs the optional dependency installed.

Claude Desktop / Claude Code config (DATABASE_URL from backend/.env):
    {"mcpServers": {"redline-live": {"command": "python", "args": ["-m", "redline.mcp_server"],
                                     "cwd": "<repo>/backend"}}}
"""

from __future__ import annotations

import logging
import sys
from datetime import UTC, date, datetime
from typing import Any

import psycopg

from redline.api.feed import feed_row, redline_for
from redline.db.connection import connect

log = logging.getLogger("redline.mcp")

LIVE = "f.replay_run_id IS NULL"
NEW_RISK = "NEW RISK"
EXCERPT_CHARS = 280


# ---------- text rendering ----------


def marked_text(paragraph: dict[str, Any]) -> str:
    """Word marks as text a model can read: deletions in [-…-], insertions in {+…+}."""
    out: list[str] = []
    for s in paragraph["spans"]:
        text = s["text"]
        if s["op"] == "delete":
            out.append(f"[-{text}-]")
        elif s["op"] == "insert":
            out.append(f"{{+{text}+}}")
        else:
            out.append(text)
    return " ".join(out)


def plain_text(paragraph: dict[str, Any]) -> str:
    return " ".join(s["text"] for s in paragraph["spans"])


def compact_block(block: dict[str, Any]) -> dict[str, Any] | None:
    """A block with only its changed paragraphs; None when nothing in it changed."""
    paragraphs = [
        {
            "kind": p["kind"],
            "tag": block["tag"] or p["tag"],
            "note": p["note"],
            "text": marked_text(p),
        }
        for p in block["paragraphs"]
        if block["tag"] is not None or any(s["op"] != "equal" for s in p["spans"])
    ]
    if not paragraphs:
        return None
    return {"heading": block["heading"], "tag": block["tag"], "paragraphs": paragraphs}


# ---------- queries (live view only) ----------


def latest_ready_filing_id(conn: psycopg.Connection, ticker: str) -> int | None:
    row = conn.execute(
        f"""
        SELECT f.id FROM filings f JOIN companies c ON c.id = f.company_id
        WHERE c.ticker = %s AND f.form = '10-K' AND f.status = 'READY' AND {LIVE}
        ORDER BY f.accepted_at DESC, f.id DESC LIMIT 1
        """,
        (ticker.upper(),),
    ).fetchone()
    return int(row["id"]) if row else None


def get_redline_data(conn: psycopg.Connection, ticker: str) -> dict[str, Any]:
    ticker = ticker.strip().upper()
    known = conn.execute("SELECT 1 FROM companies WHERE ticker = %s", (ticker,)).fetchone()
    if known is None:
        return {"error": f"{ticker} is not on the watchlist"}
    filing_id = latest_ready_filing_id(conn, ticker)
    if filing_id is None:
        return {"error": f"no live 10-K redline for {ticker} yet"}
    data = redline_for(conn, filing_id)
    assert data is not None and data["redline"] is not None
    result = data["redline"]
    blocks = [b for b in (compact_block(blk) for blk in result["blocks"]) if b is not None]
    return {
        "filing": data["filing"],
        "prior": data["prior"],
        "computed_at": data["computed_at"],
        "counts": result["counts"],
        "summary": result["summary"],
        "rules_version": result["rules_version"],
        "marks": "deletions in [-…-], insertions in {+…+}; unchanged paragraphs omitted",
        "blocks": blocks,
        "url": f"/filings/{filing_id}",
    }


def parse_since(since: str) -> datetime:
    """A date (2026-02-25) or an ISO datetime; a bare date means midnight UTC."""
    value = since.strip()
    try:
        return datetime.combine(date.fromisoformat(value), datetime.min.time(), UTC)
    except ValueError:
        pass
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def list_new_risks_data(conn: psycopg.Connection, since: str) -> dict[str, Any]:
    try:
        since_at = parse_since(since)
    except ValueError:
        return {"error": f"since must be a date or ISO datetime, got {since!r}"}
    rows = conn.execute(
        f"""
        SELECT f.id, c.ticker, c.name AS company, f.form, f.accession_number, f.accepted_at,
               f.period_of_report, f.status, f.status_reason, f.replay_run_id,
               f.prev_filing_id, f.updated_at, d.added_count, d.removed_count,
               d.softened_count, d.strengthened_count, d.reworded_count, d.rules_version,
               d.result
        FROM filings f
        JOIN companies c ON c.id = f.company_id
        JOIN diffs d ON d.filing_id = f.id
        WHERE f.status = 'READY' AND f.accepted_at >= %s AND d.added_count > 0 AND {LIVE}
        ORDER BY f.accepted_at DESC, f.id DESC
        """,
        (since_at,),
    ).fetchall()
    filings = []
    for row in rows:
        new_blocks = [
            {
                "heading": b["heading"],
                "excerpt": excerpt(b),
            }
            for b in row["result"]["blocks"]
            if b["tag"] == NEW_RISK
        ]
        filings.append(
            {"filing": feed_row(row), "new_risks": new_blocks, "url": f"/filings/{row['id']}"}
        )
    return {"since": since_at.isoformat(), "filings": filings}


def excerpt(block: dict[str, Any]) -> str:
    text = " ".join(plain_text(p) for p in block["paragraphs"] if p["kind"] != "heading")
    return text if len(text) <= EXCERPT_CHARS else text[: EXCERPT_CHARS - 1] + "…"


# ---------- server ----------


def build_server() -> Any:
    from mcp.server.mcpserver import MCPServer

    server = MCPServer(
        "redline-live",
        instructions=(
            "Redline Live watches SEC EDGAR for a watchlist's 10-Ks and diffs Item 1A risk "
            "factors against the prior year. Live data only; severity tags are rule-based "
            "(ADR-0004: tuned to minimize false alarms) and are not investment advice."
        ),
    )

    @server.tool()
    def get_redline(ticker: str) -> dict[str, Any]:
        """The latest live 10-K Item 1A redline for a watchlist ticker: counts, summary and
        every changed paragraph with word marks (deletions [-…-], insertions {+…+}), tag and
        margin note."""
        with connect() as conn:
            return get_redline_data(conn, ticker)

    @server.tool()
    def list_new_risks(since: str) -> dict[str, Any]:
        """Live 10-Ks accepted since a date (YYYY-MM-DD or ISO datetime) whose redline has
        NEW RISK blocks, with each block's heading and opening text."""
        with connect() as conn:
            return list_new_risks_data(conn, since)

    return server


def main() -> int:
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)  # stdout is the MCP channel
    build_server().run("stdio")
    return 0


if __name__ == "__main__":
    sys.exit(main())
