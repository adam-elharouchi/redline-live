# ADR-0001: The filing row is the job; the queue lives in Postgres, at-least-once

- **Status:** Accepted
- **Date:** 2026-11-30
- **Author:** Adam El Harouchi (drafted by Claude from the design review; Adam to rewrite)
- **DESIGN.md section:** §4 (also §3.2)

## Context
Every detected filing must be parsed and diffed exactly once in effect, even if the worker dies mid-job or two pollers insert the same filing. The budget is ≤ $5/week, there's no free always-on worker on Render, and Postgres (Supabase free) is already required. With about 20 hours to ship, every extra moving part costs time we don't have.

## Options considered
### Option A: Separate `jobs` table, inserted in the same transaction as the filing
- How it works: insert the filing and, only if it's new, insert its job, both in one transaction.
- Pros: clean separation between permanent records and processing state.
- Cons: two tables to keep consistent; only atomic if the queue is in the same database.
- Cost: ~1 h more than C.

### Option B: Filing insert alone + a repair query each run
- How it works: any filing without a job gets one on the next poller run (`INSERT … WHERE NOT EXISTS`, `UNIQUE(jobs.filing_id)`).
- Pros: also repairs orphans from paths we didn't anticipate.
- Cons: an orphan waits up to one 15-min interval, which eats the 20-min target.
- Cost: ~1 h more than C.

### Option C: The filing row is the job
- How it works: `filings` carries status (RECEIVED → PARSING → DIFFING → READY / FAILED / BASELINE), attempts, heartbeat and next-attempt columns.
- Pros: a filing can never exist without its work, so there's no gap to repair. One table, one claim query.
- Cons: processing state is mixed into a permanent record.
- Cost: lowest.

(Redis or an in-process queue were not considered further: Redis adds a paid or extra service and breaks single-transaction atomicity; in-process loses work on every Render restart.)

## Decision
We chose **Option C** because it removes the "filing inserted, job missing" failure entirely at zero extra infrastructure, inside the free tier and the 20-hour budget. Processing is **at-least-once**:
- the final step (diff + READY + event) is one transaction, so a repeated run is harmless;
- claims use `FOR UPDATE SKIP LOCKED`;
- a crashed claim is reclaimed when its heartbeat is older than 4 min;
- attempts go up on claim (max 3), so a filing that crashes the worker can't loop forever.

## Consequences
- What gets easier: idempotent polling (`ON CONFLICT DO NOTHING` on `(accession_number, replay_run_id)`); crash recovery is one claim query; the feed status and the job status are the same column.
- What gets harder: `filings` has many columns; every query that lists filings must also filter BASELINE rows and replay rows.
- What we're explicitly accepting as a risk:
  - a filing that always crashes the worker takes ~24 min to reach FAILED;
  - if no worker is running, nothing reclaims stale rows;
  - the database is a single point of failure for queue, events and rate limiting.

## How we'd know this was wrong
Integration tests I1 (double poll = zero duplicates), I2 (killed worker → READY), I3 (poison filing → FAILED after 3) or I4 (no double claim) fail. Or in production a filing stays in PARSING longer than 10 minutes with a live worker.
