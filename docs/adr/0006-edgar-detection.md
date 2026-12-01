# ADR-0006: Detect filings with per-company submissions JSON; fail over to the latest-filings feed

- **Status:** Accepted
- **Date:** 2026-11-30
- **Author:** Adam El Harouchi (drafted by Claude from the design review; Adam to rewrite)
- **DESIGN.md section:** §2.2–§2.4

## Context
The poller must notice a new 10-K or 10-Q from any of 14 companies within the 20-minute target (§1.2), while staying under 5 requests/second (shared across processes) and sending the required User-Agent. EDGAR offers per-company submissions JSON (`data.sec.gov`), daily index files (published after the day ends), and an undocumented latest-filings Atom feed (`www.sec.gov`, ≤100 entries per page).

## Options considered
### Option A: Submissions JSON only (every 15 min)
- How it works: fetch all 14 companies' JSON each sweep.
- Pros: never misses a watched filing; structured (`acceptanceDateTime`, `primaryDocument`); one code path.
- Cons: downloads every full JSON each sweep (high bandwidth); depends on one host.
- Cost: 14 requests/sweep, ~900/day.

### Option B: Daily index
- How it works: one file per day listing every filing.
- Pros: 1 request.
- Cons: published after the day ends, so it can't meet a 20-minute target.

### Option C: Latest-filings feed only
- How it works: 1 request per poll, filtered to watched CIKs.
- Pros: cheap, any watchlist size.
- Cons: on a busy day more than a page of entries can arrive between polls, so filings scroll off unless you page through; undocumented; no primary-document name.

### Option D: Hybrid with a failsafe
- **C main, A sweep:** covers missed filings, but late catches break the target.
- **A main, C failover:** covers a `data.sec.gov` outage.

## Decision
We chose **A main, C failover**:
- A gives complete detection while it works.
- C covers the one failure A can't handle alone: `data.sec.gov` being down while `www.sec.gov` is up.
- Failover triggers after **3 failed requests in one sweep**; each sweep starts on A again (no saved state).
- On failover, the primary document comes from the filing index page (Type column), 2 requests per filing.
- Error handling: bounded retries, 60 s timeout, `Retry-After` on 429, a 403 ends the run.
- A per-company high-water mark stops the first run from treating history as new.

## Consequences
- What gets easier: normal detection is complete and structured; `primaryDocument` and acceptance times come free.
- What gets harder: two detection code paths and two document-location paths to build and test; dedupe relies on the `(accession_number, replay_run_id)` unique key.
- What we're explicitly accepting as a risk:
  - a 403 or 429 blocks both A and C;
  - failover can take ~9 min with the 60 s timeout;
  - C remains undocumented and can change without notice;
  - 15-min sweeps leave under 5 min of slack in the 20-min target.

## How we'd know this was wrong
`poll_runs` shows sweeps regularly failing over even though `data.sec.gov` is healthy, or detection later than 20 minutes during EDGAR hours. If C is never exercised in practice, §13 allows cutting it.
