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
        # Status bar (CLAUDE.md layout): watchlist count, last completed poll, and the
        # §10.5 replay control: the RUNNING run a live viewer can join.
        # Each company's newest 10-K on file in any status (its BASELINE too), live rows
        # only: the watchlist's WATCHING block says when the next one is roughly due.
        companies = conn.execute(
            """
            SELECT c.ticker, c.name,
                   (SELECT max(f.accepted_at) FROM filings f
                    WHERE f.company_id = c.id AND f.form = '10-K'
                      AND f.replay_run_id IS NULL) AS last_10k_at
            FROM companies c ORDER BY c.ticker
            """
        ).fetchall()
        tickers = [r["ticker"] for r in companies]
        # The empty live feed points first-time visitors at the latest finished replay.
        latest = conn.execute(
            "SELECT id FROM replay_runs WHERE status = 'FINISHED' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        poll = conn.execute(
            "SELECT max(finished_at) AS t FROM poll_runs WHERE status = 'OK'"
        ).fetchone()
        active = conn.execute(
            "SELECT id FROM replay_runs WHERE status = 'RUNNING' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        run = None
        if replay_run_id is not None:
            run = conn.execute(
                "SELECT id, replay_date, start_time_et, speed, status FROM replay_runs "
                "WHERE id = %s",
                (replay_run_id,),
            ).fetchone()
    return {
        "rows": [feed_row(r) for r in rows],
        "last_event_id": last_event_id,
        "replay_run_id": replay_run_id,
        "watchlist": len(tickers),
        "tickers": tickers,
        # The watchlist view lists every company, filed or not (ADR-0008).
        "companies": [
            {
                "ticker": r["ticker"],
                "name": r["name"],
                "last_10k_at": r["last_10k_at"].isoformat() if r["last_10k_at"] else None,
            }
            for r in companies
        ],
        "last_poll_at": poll["t"].isoformat() if poll and poll["t"] else None,
        "active_run_id": int(active["id"]) if active else None,
        "latest_replay_run_id": int(latest["id"]) if latest else None,
        "replay": replay_json(run),
    }


def replay_json(run: dict[str, Any] | None) -> dict[str, Any] | None:
    """The replay_runs row behind a replay view: what the `REPLAY · 60× · 2026-02-25` banner
    shows (DESIGN.md §9.3). None when the run doesn't exist (deleted by cleanup)."""
    if run is None:
        return None
    return {
        "id": run["id"],
        "replay_date": run["replay_date"].isoformat(),
        "start_time_et": run["start_time_et"].strftime("%H:%M"),
        "speed": run["speed"],
        "status": run["status"],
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
    prior = None
    if row["prev_filing_id"] is not None:
        p = conn.execute(
            "SELECT accession_number, form, accepted_at FROM filings WHERE id = %s",
            (row["prev_filing_id"],),
        ).fetchone()
        if p is not None:  # the redline header's `vs 10-K 2025-04-25`
            prior = {
                "accession": p["accession_number"],
                "form": p["form"],
                "accepted_at": p["accepted_at"].isoformat(),
            }
    return {
        "filing": feed_row(row),
        "prior": prior,
        "redline": diff["result"] if diff else None,
        "computed_at": diff["computed_at"].isoformat() if diff else None,
    }
