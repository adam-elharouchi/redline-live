# Redline Live — Design

> **Author:** Adam El Harouchi · **Reviewer:** Claude Code (Plan Mode) · **Status:** ALL SECTIONS APPROVED IN REVIEW (2026-11-30)
>
> **Drafting note:** drafted by Claude from the decisions Adam made during the 2026-11-30 design review. The remaining values (thresholds, N values, status texts, cut order) were then chosen by Claude and **approved by Adam on 2026-11-30**; they're marked *(Claude-chosen, approved)* so they're easy to revisit. Adam still rewrites every section in his own words before it counts as done (CLAUDE.md: "DESIGN.md written by Adam").
>
> `TODO(data)` marks the only open items: facts that need EDGAR or the fixture filings to answer. They become tasks in `docs/tasks.md`.
>
> **Superseded by ADR-0007 (accepted 2026-12-01).** Where this file and ADR-0007 disagree, ADR-0007 wins. Affected sections:
> - §2.2–§2.4: detection is **A only**, with no C failover and no index-page path.
> - §3.1 and §3.6: **no `edgar_rate_limit` table**; instead a thread-safe in-process 5 req/s limiter, one gunicorn process.
> - §3.4, §4.1 and §4.6: no background `rules_version` recompute, and no READY → DIFFING transition; reprocessing is done by a CLI command.
> - §2.6 and §5.3: the feed is **10-K only**. `parse/tenq.py` is still built, because Adam kept it for now.
> - §6.4: MOVED notes are cut.
> - §8.4: no `RECONNECTING…` text and no `: ping` keepalive.
> - §10.5 and §12 row 11: replay is started from the **CLI only**, with no cooldown and no storage guard; it keeps the last 5 runs.
> - §11.1 and §11.4: the test list follows ADR-0007, plus U11 and U5, which Adam kept. Playwright runs locally, not in CI.

---

## Known constraints (facts, not decisions)

| Constraint | Fact |
|---|---|
| EDGAR rate limit | Max 10 requests/second total across all machines; this project self-limits to 5 req/s, shared across every process |
| EDGAR identity | Every request must declare a User-Agent with a name and contact email |
| EDGAR rate-limit signal | Over-limit traffic gets an IP block that lifts automatically after **10 minutes**; continuing to exceed the rate during the block extends it (SEC block page). Third-party tooling reports the block as **HTTP 403**, so a 403 can't be assumed to mean "bad User-Agent". The 15-min poll interval is longer than the block, so the next run starts clean |
| EDGAR hours | Filings accepted Monday–Friday, 6:00 a.m.–10:00 p.m. ET. Filings accepted after 5:30 p.m. ET get the next business day's filing date |
| EDGAR APIs | `data.sec.gov/submissions/CIK##########.json` (per-company history incl. `acceptanceDateTime`, `primaryDocument`); `www.sec.gov/cgi-bin/browse-edgar?action=getcurrent` (latest-filings Atom feed, undocumented, paged at ≤100 entries); `www.sec.gov/files/company_tickers.json` (ticker→CIK); filing index pages and documents under `sec.gov/Archives/edgar/data/`; daily index files (dates only, published after the day ends) |
| 10-K seasonality | Most 10-Ks are filed in February–March. Expect almost none from a typical watchlist in early December |
| Render free web service | Spins down after 15 min without **inbound** traffic (HTTP requests and WebSocket messages count; server→client SSE pings don't); about 1 min to wake up. **750 free instance hours per workspace per calendar month**; a spun-down service uses none. One service 24/7 ≈ 720–744 h, so it fits only if it's the **only** free service in the workspace (the frontend is served by Flask, not a second service). Hours exhausted → free services suspended until next month. Render's terms on keep-awake pinging weren't confirmed; community answers say it simply consumes hours |
| Render background worker | No free instance type |
| Render cron job | Billed per minute while running (fractions of a cent per run) |
| Supabase free Postgres | 500 MB database per project; 2 active free projects. Projects are **paused after 7 days of low activity** (warning email about a week before); no automatic backups on Free. The design uses only the **pooled** connection: no `LISTEN` and no session-level locks (both break in transaction mode); transaction-level advisory locks and `SKIP LOCKED` work |
| GitHub Actions schedule | Free for public repos; shortest interval is every 5 min; runs can be delayed under load. In public repos, scheduled workflows are **automatically disabled after 60 days with no repository activity** (re-enable from the Actions tab or `gh workflow enable`) |
| Budget | ≤ $5/week total |
| Time | ~20 hours, shipped Friday, December 4, 2026 |

---

## §1 Problem and user · Status: ☑ APPROVED

1. **User.** A credit/risk analyst who monitors a cross-sector list of companies (counterparties or portfolio names). Today, when one of them files a 10-K, they open the new and previous filings and read Item 1A side by side, or check EDGAR and alerts by hand, looking for newly disclosed or changed risks.
2. **Useful means:** the analyst sees **which risk disclosures changed within 20 minutes of a 10-K being accepted on EDGAR**, so they can act before the market prices the change in.
   - **Why 20 minutes** *(Claude-chosen, approved)*: 10-Ks often land late in the trading day or after the close, and the analyst needs the risk changes in hand before the evening news cycle and the next open. A tighter target would need sub-5-minute polling and paid always-on hosting (§10); 60 minutes would let news summaries reach the market first.
   - **What makes them stop using it:** a wrong tag that leads to an unnecessary, costly portfolio move. False information is the worst failure (this drives §6.3 and §7.4).
3. **Watchlist (12 companies):** NVDA, GS, MELI, WTW, TRMB, AVY, UHS, CRL, ALKS, ZETA, OBK, DRVN.
   - **WBD removed (2026-12-01):** it isn't in the SEC's `company_tickers.json`, so the poller setup can't resolve it (§2.1).
   - **Not every company filed on the replay day.** EDGAR shows **10 of the 12** filed a 10-K on 2026-02-25: NVDA, GS, MELI, WTW, TRMB, AVY, UHS, ALKS, ZETA and OBK. **CRL** filed 2026-02-18, and **DRVN** filed late, on 2026-05-19. Adam kept both for live monitoring (decision 2026-12-01); they just don't appear in the 2/25 replay.
   - **Why these:** every one filed a 10-K on **2026-02-25**, the replay day (§9), so the 60-second demo has several filings close together. Each also has a prior-year 10-K to diff against.
   - **CRM removed (2026-12-01):** Adam checked EDGAR. CRM's 2026-02-25 filing was an **8-K**; its 10-K came on 2026-03-02, so it isn't part of the replay day. ZETA replaces CRM in the fixture list (§5.4).
   - TODO(data): record each filing's **acceptance time** (from `acceptanceDateTime`) in the replay manifest, not only the date.

---

## §2 EDGAR ingestion · Status: ☑ APPROVED

1. **Ticker → CIK.** A setup command fetches `company_tickers.json` once and writes one `companies` row (ticker, CIK, name) per watchlist entry. Rerun only when the watchlist changes. At startup the poller checks that every ticker in config has a row and stops with a clear error if not. One CIK may have two tickers (e.g. class A/B shares), so CIK isn't unique.
2. **Detection: A main, C failover** (ADR-0006).
   - **A (main):** per-company submissions JSON on `data.sec.gov`. Never misses a watched filing while the endpoint works.
   - **C (failover):** the latest-filings Atom feed on `www.sec.gov`, filtered to watched CIKs and forms. Used only when A's host fails.
   - A 403 or 429 blocks both endpoints, so C is not a fix for rate blocks.
3. **Requests and interval.**
   - A sweeps every **15 min**: 12 requests, about 3 s at 4.5 req/s, about 770 requests/day over 16 EDGAR hours.
   - Target budget: 15 min interval + scheduler/wake delay + processing ≤ 20 min, so **under 5 min of slack**. Accepted risk.
   - Each sweep starts on A. If **3 requests fail within one sweep**, that sweep switches to C.
4. **Primary document.**
   - Normal path: A's `primaryDocument` field.
   - Failover path: the filing index page (`{accession}-index.htm`), choosing the row whose **Type** is `10-K` or `10-Q`. 2 requests per filing (index + document).
5. **Errors (bounded retries).**
   - **5xx / timeout:** per-request timeout **60 s**; up to **2 retries** with backoff (≈1 s, then 2 s, with jitter); then it counts as one failure toward failover.
   - **429:** respect `Retry-After`, pause the client; no failover.
   - **403:** end the current run immediately (sending more requests extends an SEC block); the next scheduled run, 15 min later, retries after the 10-min block has lifted. No failover. EDGAR's full history means filings are delayed, never lost.
   - **Runs:** each run is a `poll_runs` row with a **heartbeat**. A new run waits while the previous run is alive; a run is dead once its heartbeat is older than **4 min** (> 60 s × 3 attempts + backoff).
   - **Visibility:** after **3 consecutive failed runs**, the status bar shows `POLLER DOWN · LAST POLL HH:MM ET` *(Claude-chosen, approved)* (no email/Slack: CLAUDE.md bans alerts).
   - Accepted risks: with the 60 s timeout, failover can take ~9 min (3 failing companies × ~3 min); the banner can take up to ~45 min to appear.
6. **Forms.**
   - Feed rows: **10-K** (redline) and **10-Q** ("no material changes" check, §5.3).
   - Ignored: 8-K, NT 10-K (no Item 1A), **10-K/A** (accepted risk: an Item 1A change made in an amendment is missed).
7. **First-run rule: per-company high-water mark.** The first time the poller sees a company, it records that company's newest filing as already seen and creates no work. Only newer filings become work. Accepted risk: a filing made just before first sight is never processed.

---

## §3 Data model · Status: ☑ APPROVED

> Draft SQL (Claude-drafted from review decisions; Adam owns the final schema per CLAUDE.md). Postgres 17.

1. **Tables.**

```sql
CREATE TABLE companies (
    id                      serial PRIMARY KEY,
    ticker                  text NOT NULL UNIQUE,
    cik                     char(10) NOT NULL,          -- not unique: one CIK can have two tickers
    name                    text NOT NULL,
    high_water_accession    text,                       -- §2.7 first-run rule
    high_water_accepted_at  timestamptz
);

-- Shared raw-document cache, keyed by accession: live and every replay run reuse it,
-- so no filing document is ever fetched twice (CLAUDE.md, §9.3).
CREATE TABLE documents (
    accession_number  text PRIMARY KEY,               -- normalized WITH dashes: 0001045810-26-000012
    cik               char(10) NOT NULL,
    document_url      text NOT NULL,
    raw_html          text NOT NULL,
    fetched_at        timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE replay_runs (
    id             bigserial PRIMARY KEY,
    replay_date    date NOT NULL,                     -- 2026-02-25
    start_time_et  time NOT NULL,                     -- §9.4
    speed          integer NOT NULL DEFAULT 60,
    status         text NOT NULL CHECK (status IN ('RUNNING','FINISHED','FAILED')),
    started_at     timestamptz NOT NULL DEFAULT now(),
    finished_at    timestamptz
);

-- The filing row IS the job (§3.2, §4).
CREATE TABLE filings (
    id                bigserial PRIMARY KEY,
    company_id        integer NOT NULL REFERENCES companies(id),
    accession_number  text NOT NULL,
    form              text NOT NULL CHECK (form IN ('10-K','10-Q')),
    accepted_at       timestamptz NOT NULL,           -- stored in UTC
    period_of_report  date,
    replay_run_id     bigint REFERENCES replay_runs(id),  -- NULL = live
    status            text NOT NULL CHECK (status IN
                        ('RECEIVED','PARSING','DIFFING','READY','FAILED','BASELINE')),
    status_reason     text,                           -- uppercase wire-voice text for the feed
    attempts          integer NOT NULL DEFAULT 0,
    claimed_at        timestamptz,
    heartbeat_at      timestamptz,
    next_attempt_at   timestamptz,
    item_1a_text      text,
    prev_filing_id    bigint REFERENCES filings(id),
    created_at        timestamptz NOT NULL DEFAULT now(),
    updated_at        timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT filings_accession_run_key
        UNIQUE NULLS NOT DISTINCT (accession_number, replay_run_id)
);

CREATE TABLE diffs (
    id              bigserial PRIMARY KEY,
    filing_id       bigint NOT NULL UNIQUE REFERENCES filings(id),
    prev_filing_id  bigint NOT NULL REFERENCES filings(id),
    rules_version   integer NOT NULL,                 -- §3.4
    added_count     integer NOT NULL,
    removed_count   integer NOT NULL,
    softened_count  integer NOT NULL,
    strengthened_count integer NOT NULL,
    reworded_count  integer NOT NULL,
    result          jsonb NOT NULL,                   -- blocks, paragraphs, tags, word marks, MOVED notes
    computed_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE events (
    id             bigserial PRIMARY KEY,             -- SSE `id:`; inserts serialized (§8.2)
    filing_id      bigint NOT NULL REFERENCES filings(id),
    replay_run_id  bigint REFERENCES replay_runs(id), -- replay marker (CLAUDE.md non-negotiable)
    type           text NOT NULL,                     -- e.g. 'filing.status'
    status         text NOT NULL,
    payload        jsonb NOT NULL,                    -- ticker, form, accepted_at, counts, reason
    created_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE poll_runs (
    id            bigserial PRIMARY KEY,
    started_at    timestamptz NOT NULL DEFAULT now(),
    heartbeat_at  timestamptz NOT NULL DEFAULT now(),
    finished_at   timestamptz,
    status        text NOT NULL CHECK (status IN ('RUNNING','OK','FAILED')),
    detector      text NOT NULL CHECK (detector IN ('A','C')),
    requests      integer NOT NULL DEFAULT 0,
    error         text
);

-- One row: the shared 5 req/s EDGAR limiter for every process (§3.5).
CREATE TABLE edgar_rate_limit (
    id            integer PRIMARY KEY CHECK (id = 1),
    next_slot_at  timestamptz NOT NULL
);
```

2. **Idempotent insert.** The unique key is `(accession_number, replay_run_id) NULLS NOT DISTINCT`. Accession numbers are stored **with dashes** (`0001045810-26-000012`, the submissions-JSON format) *(Claude-chosen, approved)*; archive-URL forms without dashes are normalized before any insert or lookup. The poller inserts the filing and its RECEIVED event in one transaction:

```sql
BEGIN;
INSERT INTO filings (company_id, accession_number, form, accepted_at, status, replay_run_id)
VALUES (%(company_id)s, %(accession)s, %(form)s, %(accepted_at)s, 'RECEIVED', NULL)
ON CONFLICT ON CONSTRAINT filings_accession_run_key DO NOTHING
RETURNING id;
-- only if a row came back:
SELECT pg_advisory_xact_lock(%(EVENTS_LOCK)s);    -- §8.2
INSERT INTO events (filing_id, replay_run_id, type, status, payload) VALUES (...);
COMMIT;
```

   - A duplicate from A and C, or from an overlapping run, is silently skipped.
   - Because the filing row is the job, a filing can never exist without its work.
3. **Storage.**
   - Raw HTML lives in `documents`; extracted Item 1A text lives in `filings.item_1a_text`. Paragraphs aren't stored; they're recomputed from Item 1A with the same pure function.
   - One raw 10-K ≈ 1–2 MB (TODO(data): measure GS, likely larger). 12 companies × 2 filings ≈ **24–48 MB** of 500 MB, plus 10-Qs and replay rows (§12 row 11).
4. **Diffs are computed once and saved**, with a `rules_version`. When the severity rules change, the **worker** finds diffs whose version is older than current and recomputes them in the background (READY → DIFFING → READY, re-streamed).
5. **Previous comparable filing.** The worker looks for the same company's previous filing of the same form. If it isn't stored, the worker fetches it on demand from EDGAR and stores it as a **BASELINE** row (no feed row, never claimed). If no previous filing exists on EDGAR, the filing still reaches READY with the reason `NO PRIOR 10-K` (or `NO PRIOR 10-Q`) *(Claude-chosen, approved)*.
6. **Shared rate limiter.** Poller and worker both call EDGAR, so every request first claims a slot from `edgar_rate_limit` with an atomic `UPDATE` (slots 200 ms apart = 5 req/s across all processes). Accepted risk: if the database is down or paused, all EDGAR calls stop too.
7. **Connections** *(design fix, docs/sessions.md)*: every psycopg connection is opened with `prepare_threshold=None`, because the Supabase transaction pooler doesn't support server-side prepared statements. This applies to the app, the migration runner and the tests alike.

---

## §4 Background jobs · Status: ☑ APPROVED

1. **Job = filing row.** States and allowed transitions:

| From | To | When |
|---|---|---|
| (insert) | RECEIVED | Poller (or replay scheduler) inserts a new filing |
| (insert) | BASELINE | Worker stores a previous filing fetched on demand; terminal, never claimed |
| RECEIVED | PARSING | Worker claims it (attempts + 1) |
| PARSING | DIFFING | Item 1A extracted and passes the content check |
| DIFFING | READY | Diff, READY and event committed in one transaction |
| PARSING / DIFFING | RECEIVED | Temporary failure (EDGAR timeout, 5xx), or heartbeat stale (crash) |
| PARSING | FAILED | Permanent: `PARSE FAILED: ITEM 1A NOT FOUND`, or the suspicious-extraction check (§5.5) |
| PARSING / DIFFING | FAILED | Attempts exhausted (3) |
| READY | DIFFING | `rules_version` outdated; worker recomputes |

2. **Queue in Postgres** (ADR-0001). It follows from "filing row = job," which makes it impossible to have a filing without its work.
3. **At-least-once.** The worker computes everything in memory, then in **one transaction** saves the diff, sets READY and inserts the event. A crash before commit leaves nothing behind, so the retry starts clean. A crash after commit means the work is done.
4. **Heartbeat refresh** *(design fix, docs/sessions.md)*: the worker sets `heartbeat_at = now()` **between every pipeline step** (fetch → parse → content check → diff → commit) **and immediately before every EDGAR call**. The longest gap between refreshes is then one EDGAR call with its retries (≤ 60 s × 3 + backoff ≈ 3 min), always under the 4-min stale threshold, so a slow but alive worker is never reclaimed.

   **Worker dies mid-parse:**
   1. The row stays in PARSING with its last heartbeat.
   2. Once the heartbeat is older than **4 min**, it's stale.
   3. The next time any worker looks for work, its claim query picks up the stale row.
   4. It's processed again from the start; attempts + 1.
   5. It reaches READY, or FAILED after 3 attempts.
   - Accepted risk: if no worker is running, nothing reclaims. With the §10 layout the worker runs inside the web service, which the keep-awake ping keeps up.
5. **Retries.**
   - The attempt count goes up **when a worker claims the filing**, so a crash (e.g. out of memory) counts as an attempt and a poison filing can't loop forever.
   - **3 attempts**, then FAILED with an uppercase one-line reason, e.g. `FAILED: EDGAR TIMEOUT · 3 ATTEMPTS` (exact strings in §12).
   - Wait between attempts: **4 min** fixed (`next_attempt_at = now() + 4 min`), matching the heartbeat threshold *(Claude-chosen, approved)*.
   - Accepted risks: a filing that crashes the worker every time takes ~24 min to reach FAILED; one temporary failure can push a fresh filing past 20 min.
6. **No double claims:** `SELECT … FOR UPDATE SKIP LOCKED` plus the update, in one transaction. The same query reclaims stale rows and finds outdated READY rows.

```sql
WITH c AS (
  SELECT id FROM filings
  WHERE (status = 'RECEIVED' AND (next_attempt_at IS NULL OR next_attempt_at <= now()))
     OR (status IN ('PARSING','DIFFING') AND heartbeat_at < now() - interval '4 minutes')
  ORDER BY accepted_at
  LIMIT 1
  FOR UPDATE SKIP LOCKED
)
UPDATE filings f
SET status = 'PARSING', attempts = f.attempts + 1, claimed_at = now(), heartbeat_at = now()
FROM c WHERE f.id = c.id
RETURNING f.*;
-- if attempts > 3 after this claim: set FAILED with reason instead of processing.
-- outdated READY rows (diff.rules_version < current) are claimed by a second, analogous query → DIFFING.
```

---

## §5 Parsing Item 1A · Status: ☑ APPROVED

1. **Boundaries: text pattern.**
   - Convert HTML to text and normalize: `&nbsp;` → space, collapse whitespace, unify quotes and dashes.
   - Find every match of a pattern like `item\s*1a\.?\s*[-—:.]?\s*risk\s+factors` (case-insensitive).
   - **Start:** the first match followed by more than **2,000 characters** of text before the next item heading *(Claude-chosen, approved)*. Shorter matches are the table of contents and are skipped.
   - **End:** the next **Item 1B, 1C or 2** heading after the start.
   - Breakages handled:
     - (a) the table of contents repeats "Item 1A";
     - (b) headings split across tags or written with `&nbsp;`;
     - (c) body cross-references ("see Item 1A, Risk Factors");
     - (d) Item 1C (Cybersecurity) now sits between 1B and 2.
   - Financial statements are out of scope (CLAUDE.md).
2. **Paragraphs.**
   - A bold risk heading is merged with its **first** body paragraph; later body paragraphs are separate units.
   - **Each bullet is its own paragraph.** Reason: it improves matching of short list items. (The original reason, "a new bullet becomes NEW RISK," no longer holds after §7.1.)
   - Tables are flattened to text.
   - Category headers ("Risks Related to Our Industry") are stored as a **label** on each paragraph, shown in the redline, **never diffed**.
3. **10-Q: phrase list.**
   - Normalize Part II Item 1A and match it against a list of known "no material changes" wordings.
   - Match → `NO MATERIAL CHANGES`.
   - No match, or a match plus "except" → `RISK FACTORS UPDATED` *(Claude-chosen, approved)*.
   - No LLM, no alerts. Full 10-Q diffs are stretch goal #2.
4. **Eval.**
   - 10 fixtures from the watchlist, committed under `backend/tests/fixtures/filings/` with prior-year pairs.
   - `backend/tests/eval/labels.json` lists the fixtures (ticker, filing date, breakage notes) and points each one at a plain-text file in `backend/tests/eval/labels/<TICKER>.txt` holding the expected Item 1A text. Plain-text files avoid escaping thousands of quotes and newlines inside JSON. Accession numbers are filled in by `scripts/fetch_fixtures.py` in Session 3.
   - **Correct = ≥ 95% word overlap.** CI fails below 9/10.
   - Accepted risk: a passing extraction can still miss ~10 of ~200 paragraphs.
   - **Fixtures** *(Claude-chosen, approved)*: the FY2025 10-Ks of NVDA, GS, ZETA, MELI, WTW, CRL, TRMB, AVY, UHS, ALKS, each with its prior-year 10-K. All were filed 2026-02-25 except CRL (2026-02-18); the eval doesn't depend on the filing day. ZETA replaced CRM on 2026-12-01. CRL replaced WBD the same day, because WBD isn't in the SEC's ticker file (see §1.3). Fetched by `scripts/fetch_fixtures.py`; 20 files, ~98 MB. Large, mid and small filers across six sectors, so heading styles vary.
   - TODO(data): after opening each fixture, record which breakage it shows (TOC trap, split heading, cross-reference, Item 1C end). If a breakage has no fixture, swap in OBK (filed 2026-02-25). DRVN's FY2025 10-K came late, on 2026-05-19.
5. **Failure UI.**
   - Not found → FAILED, `PARSE FAILED: ITEM 1A NOT FOUND`.
   - **Content check:** another item heading inside the extraction, or fewer than **10 paragraphs** → FAILED with `PARSE SUSPECT: EXTRACTION FAILED CHECK` *(Claude-chosen, approved)*. A smaller reporting company that legally omits risk factors also lands here; that's acceptable for this watchlist, which has none.
   - Accepted risk: the check reuses the extractor's heading detection, so a bug there can hide from both.

---

## §6 Diff · Status: ☑ APPROVED

1. **Unit: two levels** (ADR-0003).
   - Match **risk blocks** (heading to heading) first, then **paragraphs inside matched blocks**.
   - Fallback when a filing has no bold risk headings: the whole section is one block.
2. **Matching.**
   - Exact hash first (most paragraphs are identical).
   - Then **word-set overlap (Jaccard)** on normalized words, with each paragraph's word set built once.
   - Threshold: **0.5**, confirmed by the ADR-0003 sweep (UHS hand labels, 2026-12-02): 6 false and 2 missed matches out of 87, all explained in the ADR. Both levels use the same value.
3. **Modified vs removed + added: one-to-many.**
   - An old paragraph may match every new paragraph above the threshold (which handles splits). Anything unmatched is added or removed (§7.1).
   - Accepted risk: a genuinely new paragraph made mostly of boilerplate can be absorbed as "modified."
4. **Reordering.**
   - Matching ignores position, so moved text still matches.
   - A block whose position changed by more than **5 blocks** *(Claude-chosen, approved)* gets a **MOVED margin note only**; it isn't counted in the CHANGES summary.
5. **Cost.**
   - Normal filing: 50 × 50 block pairs + 50 × (4 × 4) paragraph pairs ≈ **3,300** comparisons.
   - No-headings fallback: 200 × 200 = **40,000**.
   - Both run well under 1 s in Python if word sets are built once. EDGAR fetches, not diffing, dominate the 20-min budget.
6. **Word-level marks.**
   - Word-level diff (`difflib` on word tokens) after normalizing quotes, dashes and whitespace, so typography changes are never edits.
   - One-to-many: old P is diffed against **Q1 + Q2 joined in order**.
   - Deletions get strikethrough, insertions a double underline.

---

## §7 Severity · Status: ☑ APPROVED (rules in `docs/severity.md`)

1. **Tags.**
   - **NEW RISK:** a whole unmatched risk block in this year's filing.
   - **REMOVED:** a whole unmatched block in last year's filing.
   - **SOFTENED / STRENGTHENED:** a matched (modified) paragraph whose modal moved down or up the ladder (§7.2).
   - **REWORDED:** a modified paragraph with no modal change, **or** an unmatched paragraph or bullet inside a matched block.
   - **MOVED** is a margin note, not a tag.
2. **Signals: modal ladder only**, applied to the words §6.6 marked as inserted or deleted. Margin notes name the signal, e.g. `SOFTENED: "could" → "may"`. Ladder in `docs/severity.md`.
   - Documented limitations:
     - intensifier changes ("materially" dropped) come out REWORDED;
     - negation ("may not") can flip the direction.
3. **Examples:** TODO(data): 2 real before/after examples per tag from the fixture pairs, in `docs/severity.md`. They have to be quoted from the filings, never invented. They become unit tests.
4. **Feed summary** *(Claude-chosen, approved)*: the CHANGES column shows ADDED, REMOVED, SOFTENED and STRENGTHENED (zero counts omitted); REWORDED appears only in the redline's summary strip. None of the four → `NO MATERIAL CHANGES`.
5. **Worse error: false alarms** (ADR-0004). §1.2, §6.3, §7.1 and §7.2 all lean toward fewer false tags and accept some misses.

---

## §8 Real-time delivery · Status: ☑ APPROVED

1. **Hops:**
   1. The worker commits READY + event row (one transaction).
   2. One shared loop in the API polls `SELECT … FROM events WHERE id > last_seen ORDER BY id` every **2 s** *(Claude-chosen, approved)*.
   3. It pushes each event to every open SSE stream (`id:` = event id).
   4. The browser's `EventSource` receives it.
   5. One reducer updates the feed row.
2. **Event schema:** `id, filing_id, replay_run_id (replay marker), type, status, payload (ticker, form, accepted_at, counts, reason), created_at`.
   - IDs come from a sequence. **Every event insert first takes the same `pg_advisory_xact_lock`**, so events commit in ID order and `id > last_seen` never skips a late commit.
3. **Resume and first load.**
   - **First load:** `GET /api/feed` returns the rows **and** the current max event id, read in one transaction. Then the browser opens `/api/stream?after=<id>`.
   - **Reconnect:** `EventSource` sends `Last-Event-ID`, and the server replays every event after it.
   - **Unusable id** *(Claude-chosen, approved)*: if `Last-Event-ID` is below the smallest stored id for that view or belongs to a deleted replay run, the server sends one `event: reset`; the browser refetches the snapshot and reopens the stream from its cursor.
4. **Drops.**
   - Redeploy or sleep cuts the streams; `EventSource` reconnects by itself and nothing is lost (events are in Postgres).
   - While disconnected, the status bar replaces `● LIVE` with `RECONNECTING…` *(Claude-chosen, approved)*.
   - The server sends an SSE comment (`: ping`) every ~20 s so proxies don't close idle streams. These are outbound, so they don't keep Render awake; the GitHub Actions ping does (§10.2).
5. **Two instances:** each polls the same table independently, so every browser gets every event. The cost is one polling loop per instance.
6. **Why SSE:** one-way server→browser is all this needs; native `EventSource` gives reconnect and `Last-Event-ID` resume; it matches CLAUDE.md and the L4 "streaming" goal. ADR-0005.
   - Concurrency cap: each open stream holds a gunicorn `gthread` thread, so concurrent viewers ≤ workers × threads.

---

## §9 Replay mode · Status: ☑ APPROVED

1. **Data.**
   - Day **2026-02-25**, the **10** watchlist 10-Ks filed that day (CRL and DRVN filed on other days; see §1.3), timed by each filing's `acceptanceDateTime` from the submissions JSON (the daily index has dates only).
   - *Built (2026-12-03):* `replay.py` takes its filings from the fixture manifest, so the replay covers the **9 fixture companies that filed that day** (OBK is not a fixture; CRL is, but filed 2026-02-18). With the §9.4 start of **16:03 ET**, 5 of them fire in the demo (MELI +2 s, TRMB +17 s, UHS +18 s, NVDA +39 s, GS +79 s); ZETA, ALKS, WTW and AVY were accepted in the morning, before the start, so they never appear. Each replay RECEIVED row is inserted with its prior's BASELINE row and `prev_filing_id` already set from the manifest, which is what lets a seeded worker make zero EDGAR requests.
   - Documents and previous filings are **fetched live through the real rate-limited client** and cached in `documents`, keyed by accession and shared with live, so a second replay fetches nothing.
   - Eval fixtures are a separate path (committed files, §11.4).
   - Accepted risk: the first replay needs EDGAR to be reachable. Run one full replay before Friday to warm the cache.
2. **Same pipeline.** Replay replaces **detection only**: a replay scheduler inserts RECEIVED rows (with `replay_run_id`) at scaled times. Worker, events, API and SSE run unchanged.
3. **Isolation.**
   - Every replay run gets a `replay_runs` row; its filings and events carry that `replay_run_id`, while live rows have NULL.
   - Unique key `(accession_number, replay_run_id) NULLS NOT DISTINCT`, so replay can be re-run and can't collide with live baselines.
   - Every live query filters `replay_run_id IS NULL`; replay views filter by run.
   - The UI shows `REPLAY · 60× · 2026-02-25` in place of `● LIVE`.
4. **60× = strict.**
   - One real hour = one demo minute, starting at a chosen time. **Rule** *(Claude-chosen, approved)*: the start time is 2 minutes before the first acceptance in the 60-minute window containing the most of the 10 filings.
   - *Done (2026-12-03):* computed at run time from the manifest's acceptance times (`replay.default_start`, U12) and recorded in `replay_runs.start_time_et`; for the committed manifest it is **16:03 ET**. `--start HH:MM` overrides it.
   - The banner is literally true.
   - Accepted risks: only filings within ~1 hour of the start appear in the 60-second demo; the worker still runs at 1×, so close filings visibly queue in PARSING.

---

## §10 Hosting and cost · Status: ☑ APPROVED

1. **Layout** (ADR-0002):
   - **One Render free web service** runs gunicorn (`gthread`) with Flask (API, SSE, built frontend), plus the poller loop (every 15 min) and the worker loop as background threads.
   - **Supabase free** Postgres.
   - Several gunicorn processes would each start pollers and workers; the poll-run heartbeat, `SKIP LOCKED` and the shared Postgres limiter make that safe (tested, §11 I12).
2. **Sleep.**
   - A **GitHub Actions keep-awake ping** every ~10 min stops the service from sleeping, so polling continues with no visitors.
   - Accepted risks: a delayed ping lets the service sleep until the next ping (~1 min wake); scheduled workflows can be disabled after repo inactivity; a redeploy kills in-flight jobs (the heartbeat recovers them).
3. **Cost: $0/week.** Render free + Supabase free + Actions (public repo). Free-tier limits relied on: Render's monthly hours, Supabase's 500 MB and inactivity pause (the poller's traffic prevents the pause). No paid APIs; LLM explanations are out of scope (CLAUDE.md).
4. **Deploy:** Render deploys only after CI passes on `main`.
5. **Replay access.**
   - A public "start replay" control.
   - **One run at a time, 30-min global cooldown**, both enforced through `replay_runs` in Postgres so they survive restarts and sleep.
   - Browsers watch a run at `/?replay=<run_id>`.
   - **Second visitor** *(Claude-chosen, approved)*: while a run is active, the start control becomes `WATCH REPLAY IN PROGRESS` and links to `/?replay=<run_id>`, so they join the same run. During the cooldown it reads `REPLAY AVAILABLE IN MM MIN`.
   - Old runs are cleaned up per §12 row 11.

---

## §11 Testing · Status: ☑ APPROVED

1. **Tests** (DoD = Definition-of-done item):

| # | Unit test (pure, no DB or network) |
|---|---|
| U1 | Item 1A extraction: TOC skip, split headings and `&nbsp;`, cross-references, end at 1B/1C/2 |
| U2 | Eval ≥ 95% overlap on ≥ 9/10 fixtures (`python -m redline.eval`, CI) — DoD |
| U3 | Content check flags TOC-only and overshoot extractions |
| U4 | Paragraph split rules (heading + first paragraph, bullets, tables, category label) |
| U5 | 10-Q phrase list, including "except" |
| U6 | Matching: hash, Jaccard threshold, one-to-many, two-level + fallback |
| U7 | Word marks: normalization means no false edits; one-to-many joined diff |
| U8 | Severity ladder against the 10 real examples in `severity.md` |
| U9 | Rate limiter ≤ 5/s: real clock + httpx mock transport, 15 requests — DoD |
| U10 | EDGAR client sends the User-Agent on every request — DoD |
| U11 | Retry policy: 5xx/timeout retries, `Retry-After`, 403 ends the run |
| U12 | Replay timing: strict 60× from the start time |

| # | Integration test (real Postgres) |
|---|---|
| I1 | Polling twice creates zero duplicate filings or jobs — DoD |
| I2 | Killed worker's filing is reclaimed and reaches READY — DoD |
| I3 | A filing that always crashes the worker ends FAILED after exactly 3 attempts |
| I4 | Two threads claiming with `SKIP LOCKED`: no filing claimed twice |
| I5 | Crash before commit leaves no diff or event; the retry succeeds once |
| I6 | Late-committing event ids are never skipped; every event writer takes the lock |
| I7 | SSE `Last-Event-ID` resume sends exactly the missed events — DoD |
| I8 | No gap at the snapshot/cursor handoff |
| I9 | Replay twice → rows both times; no replay row in the live feed or stream; second run fetches nothing; cleanup deletes only non-NULL `replay_run_id` rows |
| I10 | Shared Postgres limiter ≤ 5/s across 2 real processes (2 × 15 claims, Postgres timestamps) |
| I11 | High-water mark: first poll creates no work for historical filings |
| I12 | Several gunicorn processes don't double-poll or double-process |

2. **Crash test (I2):**
   1. Start the worker as a subprocess with the stale threshold set to ~2 s **through config**.
   2. Stall it mid-parse with a **hanging local test server** (no test-only code in production).
   3. Wait for PARSING, then `SIGKILL`.
   4. Start a second worker and assert READY.
   - A fake-clock unit test proves the production 4-min threshold.
3. **Rate limiter:**
   - U9: real clock, mock HTTP, assert no 1-s window has more than 5 requests.
   - I10: two real processes.
   - A slow CI machine can only make requests slower, so neither test fails falsely.
4. **CI vs manual.**
   - **CI:** ruff; pytest with a Postgres service; eval (fails < 9/10); frontend typecheck/lint/test/build; **Playwright smoke test + screenshots** against Postgres + the app + replay data **seeded from the committed fixtures**, PNGs uploaded as artifacts.
   - **Seed** *(Claude-chosen, approved)*: `python -m redline.replay --seed-from-fixtures` loads the committed fixture HTML into the `documents` cache (keyed by accession from the fixture manifest), then starts a replay run. Every fetch then hits the cache, so CI makes **zero** EDGAR requests. The CI replay covers the fixture companies that filed on the replay day (9; see §9.1).
   - **Manual:** the 3 hand-checked filing pairs; the screenshot critique (read the PNGs, write 3 ranked issues).

---

## §12 Failure modes · Status: ☑ APPROVED

| # | Failure | How detected | What the user sees | Recovery |
|---|---|---|---|---|
| 1 | `data.sec.gov` down | 3 failed requests in one sweep | Nothing unusual | Sweep fails over to C; filing index page for documents; next sweep tries A again |
| 2 | EDGAR 403/429 | Status code | After 3 consecutive failed runs: `POLLER DOWN · LAST POLL HH:MM ET` | 429 `Retry-After`; 403 ends the run, and the next run (after the 10-min SEC block) retries; nothing lost |
| 3 | Worker killed mid-job | Heartbeat > 4 min old | Row in `PARSING…` for a few minutes | Worker reclaims → RECEIVED, attempts + 1; after 3: `FAILED: <REASON> · 3 ATTEMPTS`, e.g. `FAILED: EDGAR TIMEOUT · 3 ATTEMPTS`, `FAILED: WORKER CRASH · 3 ATTEMPTS` |
| 4 | Item 1A not found | No pattern match | `PARSE FAILED: ITEM 1A NOT FOUND` | Final; fix the parser, add a fixture |
| 5 | Wrong-but-successful extraction | Content check | `PARSE SUSPECT: EXTRACTION FAILED CHECK` | Final; fix the parser, add a fixture |
| 6 | No previous 10-K | Worker finds none on EDGAR | READY with `NO PRIOR 10-K` | None needed |
| 7 | SSE drop | `EventSource` error state | `RECONNECTING…` instead of `● LIVE` | Auto reconnect + `Last-Event-ID` replay; unusable id → `reset` event and a fresh snapshot |
| 8 | Supabase down or paused | DB calls fail | `DATA UNAVAILABLE · RETRYING` | Poller and worker threads log, back off (30 s, doubling to 5 min), retry; EDGAR history means nothing is lost. A 7-day pause can't happen while the poller runs |
| 9 | Render asleep / ping delayed | Old "last poll" in the status bar | Old last-poll time; ~1 min cold start | Next ping or visit wakes it; poller catches up from EDGAR history |
| 9b | Render free hours exhausted | Render suspends the service | Site unreachable | Only one free service in the workspace (24/7 ≈ 720–744 of 750 h); if suspended, move to Starter ($7/month, within budget) |
| 9c | Keep-awake workflow auto-disabled (60 days without repo activity) | Pings stop; `poll_runs` gaps | Old last-poll time | Re-enable with `gh workflow enable`; irrelevant before Friday |
| 10 | First replay while EDGAR is unreachable | Fetch errors during replay | Replay rows stall or FAILED | Warm the cache before Friday; later runs use the cache |
| 11 | Storage approaching 500 MB | Replay start checks `pg_database_size()`; above **400 MB** it refuses | `REPLAY UNAVAILABLE: STORAGE LIMIT` | Starting a replay deletes replay runs older than the last **5**, matching only non-NULL `replay_run_id`. Estimate: one run ≈ 13 × (Item 1A text ~0.2 MB + diff JSON ~0.3 MB) + baselines ≈ **10 MB**, so 5 runs ≈ 50 MB + ~56 MB raw HTML + live rows ≈ 150 MB, well under 400. TODO(data): measure a real run and correct the estimate |

---

## §13 Friday cut list · Status: ☑ APPROVED

Cut in this order if Thursday night arrives and the core isn't green:

1. MCP server (stretch, default first).
2. **CI/test extras:** Playwright + screenshots in CI (run locally instead), and the non-DoD tests (keep the 7 DoD tests and the core unit tests).
3. **Polish:** MOVED margin notes; `RECONNECTING…` text + keepalive (fall back to default `EventSource` behavior).
4. **Resilience:** `rules_version` background recompute (reprocess by hand); C failover (A only; a `data.sec.gov` outage just delays detection).
5. **Scope, in this order:**
   1. 10-Q detection (10-Ks only in the feed);
   2. public replay button (CLI-started replay only);
   3. one-to-many → greedy 1:1;
   4. two-level matching → single-level paragraph matching.

*(Steps 3–5 are Claude-chosen, approved.)* Reasoning: cut what the analyst and the demo notice least first. Steps 3–4 don't change a single tag; step 5 changes accuracy, so its matching changes come last.

**Never cut:** User-Agent + 5 req/s limit, never fetching a document twice, replay always marked, eval ≥ 9/10 in CI, no duplicates on double poll, crash recovery, SSE resume, deployed URL with CI green, README.
