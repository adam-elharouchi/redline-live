"""Feed snapshot and redline queries (DESIGN.md §3.6, §8.3, §9.3). Pure SQL + shaping.

Every query takes the view (live: `replay_run_id IS NULL`; replay: one run id) so replay
rows can never appear as live data (CLAUDE.md non-negotiable).
"""

from __future__ import annotations

from typing import Any

import psycopg

from redline.api.broker import max_event_id, view_sql
from redline.diff.severity import feed_summary

FEED_SQL = """
SELECT f.id, c.ticker, c.name AS company, f.form, f.accession_number, f.accepted_at,
       f.period_of_report, f.status, f.status_reason, f.replay_run_id, f.prev_filing_id,
       f.updated_at,
       d.added_count, d.removed_count, d.softened_count, d.strengthened_count,
       d.reworded_count, d.rules_version
FROM filings f
JOIN companies c ON c.id = f.company_id
LEFT JOIN diffs d ON d.filing_id = f.id
WHERE f.status <> 'BASELINE' AND f.{view}
ORDER BY f.accepted_at DESC, f.id DESC
LIMIT %s
"""

FEED_LIMIT = 200


def feed_row(row: dict[str, Any]) -> dict[str, Any]:
    counts = None
    changes = None
    if row["rules_version"] is not None:
        counts = {
            "added": row["added_count"],
            "removed": row["removed_count"],
            "softened": row["softened_count"],
            "strengthened": row["strengthened_count"],
            "reworded": row["reworded_count"],
        }
        changes = feed_summary(counts)
    return {
        "id": row["id"],
        "ticker": row["ticker"],
        "company": row["company"],
        "form": row["form"],
        "accession": row["accession_number"],
        "accepted_at": row["accepted_at"].isoformat(),
        "period_of_report": row["period_of_report"].isoformat()
        if row["period_of_report"]
        else None,
        "status": row["status"],
        "status_reason": row["status_reason"],
        "replay_run_id": row["replay_run_id"],
        "has_prior": row["prev_filing_id"] is not None,
        "counts": counts,
        "changes": changes,
        "updated_at": row["updated_at"].isoformat(),
    }


def feed_snapshot(conn: psycopg.Connection, replay_run_id: int | None) -> dict[str, Any]:
    """§8.3 first load: the rows AND the current max event id from ONE snapshot, so the
    browser can open the stream at `after=<id>` with nothing lost or doubled (I8)."""
    where, params = view_sql(replay_run_id)
    with conn.transaction():
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        last_event_id = max_event_id(conn)
        rows = conn.execute(FEED_SQL.format(view=where), (*params, FEED_LIMIT)).fetchall()
    return {
        "rows": [feed_row(r) for r in rows],
        "last_event_id": last_event_id,
        "replay_run_id": replay_run_id,
    }


def redline_for(conn: psycopg.Connection, filing_id: int) -> dict[str, Any] | None:
    """One filing's redline: the diffs.result JSON plus the feed row. None if no such filing."""
    row = conn.execute(
        FEED_SQL.replace("WHERE f.status <> 'BASELINE' AND f.{view}", "WHERE f.id = %s"),
        (filing_id, 1),
    ).fetchone()
    if row is None:
        return None
    diff = conn.execute(
        "SELECT result, computed_at FROM diffs WHERE filing_id = %s", (filing_id,)
    ).fetchone()
    return {
        "filing": feed_row(row),
        "redline": diff["result"] if diff else None,
        "computed_at": diff["computed_at"].isoformat() if diff else None,
    }
