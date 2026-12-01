# ADR-0007: Tuesday scope cut — fit the approved design into the remaining hours

- **Status:** Proposed (Claude-drafted 2026-11-30; Adam to confirm or edit, then mark Accepted)
- **Date:** 2026-11-30
- **Author:** Adam El Harouchi (drafted by Claude)
- **DESIGN.md section:** §2, §3, §4, §5.3, §6.4, §8.4, §10, §11, §12, §13
- **Precedence:** per docs/sessions.md, this ADR overrides DESIGN.md, docs/tasks.md and docs/sessions.md where they disagree.

## Context
The design approved on 2026-11-30 estimates at **21.55 h** of work (docs/tasks.md draft) against **~17 h** left before Friday, December 4, 2026. The date doesn't move. Every session is over budget:

| | Budget | Estimate |
|---|---|---|
| S3 | 4.0 | 4.10 |
| S4 | 4.0 | 4.65 |
| S5 | 4.0 | 4.90 |
| S6 | 4.0 | 4.55 |
| Wed night | 1.5 | 1.60 |
| Pre-work | 0.75 | 1.75 |

DESIGN.md §13 already ranks what to cut. The Definition of done and the CLAUDE.md non-negotiables can't be cut.

## Options considered
### Option A: Only the cuts assumed in docs/sessions.md
- How it works: drop C failover, the Postgres rate-limit table, the background recompute, the replay cooldown and storage guard, and MOVED.
- Pros: keeps every test and feature that isn't infrastructure.
- Cons: still ~4.5 h over; S5 ends Thursday night without its checkpoint.
- Cost: 21.55 h.

### Option B: Option A + DESIGN.md §13 applied now through step 5.2
- How it works: also cut non-DoD tests, polish, 10-Q detection and the public replay button, in §13's order.
- Pros: follows Adam's own ranking; nothing that changes a tag is cut; every Definition-of-done item stays.
- Cons: still ~2.9 h over (docs/tasks.md regenerated with this option).
- Cost: ~19.9 h.

### Option C: Option B + §13 steps 5.3–5.4 now (greedy 1:1 matching, single-level paragraphs)
- How it works: simplify the matcher before writing it.
- Pros: ~19.15 h; Session 5 almost fits.
- Cons: more false NEW RISK/REMOVED on split and merged paragraphs, which works against ADR-0004 (false alarms are worse); ADR-0003 rewritten.
- Cost: ~18.5 h.

## Decision
We chose **Option B**, with §13 steps 5.3–5.4 **pre-authorized as the Thursday-night gate fallback** rather than cut now. Tagging accuracy is what the user trusts (ADR-0004), so the matcher is the last thing cut, not the first.

### Cut now
| Area | Approved design | After this ADR | Supersedes |
|---|---|---|---|
| Detection | A main, C failover after 3 failures in a sweep; filing-index-page document path | **A only** (submissions JSON, `primaryDocument`). A `data.sec.gov` outage delays detection; nothing is lost (EDGAR history) | DESIGN §2.2–§2.4; ADR-0006 failover parts |
| Process model | Several gunicorn processes made safe by a shared Postgres limiter | **One process:** `--workers 1 --worker-class gthread --threads 16`. EDGAR limiter is **thread-safe in-process**, 5 req/s. No `edgar_rate_limit` table. `poll_runs` heartbeat kept for redeploy overlap | DESIGN §3.1 (table), §3.6, §10.1 |
| Recompute | Worker recomputes outdated `rules_version` diffs in the background | **`rules_version` column kept; reprocessing is a CLI command** that resets chosen filings to RECEIVED. No READY → DIFFING transition | DESIGN §3.4, §4.1 (READY → DIFFING), §4.6 (second claim query) |
| 10-Q | Phrase-list "no material changes" detection | **10-K only** in the feed. 10-Qs are ignored like 8-Ks (§13 step 5.1) | DESIGN §2.6, §5.3 |
| MOVED | Margin note for blocks moved > 5 positions | **Cut** | DESIGN §6.4 (note only; matching still ignores position) |
| Stream polish | `RECONNECTING…` status text; `: ping` every 20 s | **Cut** (§13 step 3). `EventSource` still reconnects and resumes with `Last-Event-ID`; idle streams closed by proxies reconnect the same way | DESIGN §8.4 |
| Replay access | Public start button, one run at a time, 30-min cooldown, 400 MB storage guard | **Started from the CLI only** (`python -m redline.replay`), against the deployed DB. Browsers watch at `/?replay=<run_id>`. One run at a time. Starting a run deletes replay runs older than the last 5 (only rows with non-NULL `replay_run_id`). No cooldown, no storage guard (§13 step 5.2) | DESIGN §10.5, §12 row 11 |
| CI extras | Playwright smoke + screenshots in CI | **Local only** (§13 step 2) | DESIGN §11.4 |
| Tests | 24 tests | **Kept:** DoD U2, U9, U10, I1, I2, I7; core units U1, U3, U4, U6, U7, U8; **I9 reduced** to "no replay row in the live feed/stream" + "cleanup deletes only replay rows". **Cut:** U5, U11, U12, I3, I4, I5, I6, I8, I10, I11, I12 (§13 step 2) | DESIGN §11.1 |

### Pre-authorized at the Thursday-night gate (not cut now)
If the Session 5 checkpoint isn't green on Thursday night:
1. one-to-many → greedy 1:1 matching;
2. two-level → single-level paragraph matching.

ADR-0003 gets a note if either is used.

### Unchanged
- Everything in the Definition of done and the CLAUDE.md non-negotiables: User-Agent, 5 req/s, never fetching a document twice, replay always marked, eval ≥ 9/10 in CI, no duplicates on a double poll, crash recovery, SSE resume, deployed URL with CI green, README.
- The filing-row-as-job queue, `SKIP LOCKED`, heartbeat reclaim, one-transaction final write and serialized event inserts (ADR-0001, ADR-0005).
- Two-level, one-to-many matching (ADR-0003) and the severity rules (ADR-0004).

## Consequences
- What gets easier: one process and one limiter; no failover path or index-page parsing; no second claim query; ~2.3 h less test code.
- What gets harder: nothing new to build. DESIGN.md sections listed above need a "superseded by ADR-0007" note so code and docs agree.
- What we're explicitly accepting as a risk:
  - **The plan is still ~2.9 h over 17 h** (Option B ≈ 19.9 h), mostly Adam's pre-work (+0.9 h) and Sessions 5–6. The Thursday-night gate is the release valve.
  - A `data.sec.gov` outage delays detection past 20 min.
  - The status bar can show `● LIVE` during a disconnect.
  - Untested: poison-filing FAILED path (I3), concurrent claims (I4), crash-before-commit (I5), late-commit ordering (I6), snapshot handoff (I8), first-run high-water mark (I11). Their code still exists and follows DESIGN.md.
  - Visitors can't start a replay themselves.
  - Database growth from replay is bounded only by "keep last 5 runs."

## How we'd know this was wrong
- Session 3 or 4 ends more than 30 min over budget → apply the pre-authorized matcher fallbacks early.
- The deployed feed misses or duplicates a filing that a cut test (I4, I6, I8, I11) would have caught → restore that test first.
- Hours left over on Friday → restore in reverse order: 10-Q detection, `RECONNECTING…` text, I11, I6.
