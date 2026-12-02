# Redline Live — Session plan (Sessions 3–6)

> Claude Code: read this file at the start of every session, together with CLAUDE.md, DESIGN.md, docs/severity.md, docs/tasks.md and every ADR.
> **Precedence when they disagree:** ADR-0007 (Tuesday scope cut) > DESIGN.md > docs/tasks.md > this file.
> Run each session's prompt exactly. Stop at every "stop" for Adam to run and check the result.

## Budget
- Sessions 1–2 (design + review): **3 h used**.
- Remaining: **~17 h** to ship by **Friday, December 4, 2026**.

| Session | When | Focus | Hours |
|---|---|---|---|
| 3 | Tue | tasks.md, design fixes, EDGAR client, parser, eval harness, CI | 4 |
| 4 | Wed | Schema, poller, worker, crash recovery | 4 |
| — | Wed night | **Adam only:** threshold sweep labels + 10 real severity examples | 1.5 |
| 5 | Thu | Diff, severity, events + SSE, replay | 4 |
| 6 | Fri | UI, deploy, README, ship | 4 |

**Thursday-night gate:** if the Session 5 checkpoint isn't green, apply DESIGN.md §13 in order (after ADR-0007's cuts). Friday becomes UI + deploy only. The date doesn't move.

## Scope assumed (ADR-0007, recommended cuts)
If ADR-0007 says otherwise, ADR-0007 wins.
- **Detection:** A only (submissions JSON). No C failover, no index-page document path.
- **Process model:** one gunicorn process, `--workers 1 --worker-class gthread --threads 16`. The EDGAR limiter is a **thread-safe in-process** 5 req/s limiter. No `edgar_rate_limit` table, no I10, no I12. Keep the `poll_runs` heartbeat to cover redeploy overlap.
- **`rules_version`:** column kept, no background recompute. Reprocessing happens via CLI.
- **Replay:** one run at a time, no cooldown, no storage guard. Starting a run deletes replay runs older than the last 5 (only rows where `replay_run_id IS NOT NULL`).
- **MOVED margin notes:** cut.

## Design fixes (must be in DESIGN.md before any code)
1. **§4.4 heartbeat:** `heartbeat_at` is refreshed between every pipeline step and before every EDGAR call, so a slow but alive worker is never reclaimed.
2. **§3 connections:** every psycopg connection uses `prepare_threshold=None`, because the Supabase transaction pooler doesn't support server-side prepared statements.
3. **§1.3 / §5.4 watchlist:** CRM confirmed as a 10-K filed on 2026-02-25, or swapped for CRL/ZETA/OBK/DRVN in both the watchlist and the eval fixtures.

---

## Session 3 · Tue · tasks.md + parser + eval harness · 4 h

**Adam before starting (~45 min, no Claude Code):**
- Write ADR-0007 and do the ownership pass on every *(Claude-chosen, approved)* value.
- Apply the 3 design fixes above.
- Confirm or swap CRM.
- For each fixture, open the current-year 10-K and paste the expected Item 1A text into `backend/tests/eval/labels.json`. Note which breakage it shows (TOC trap, split heading, cross-reference, Item 1C end).

**Checkpoint:** `docs/tasks.md` approved; U9/U10/U11/U1/U3/U4 pass; `python -m redline.eval` ≥ 7/10 in CI; each miss has a named cause.

**Prompt:**
```
Read docs/sessions.md first, then CLAUDE.md, DESIGN.md, docs/severity.md and every ADR in docs/adr/ (including ADR-0007).

Step 1 — tasks.md (Plan Mode, no code):
Generate docs/tasks.md from DESIGN.md with ADR-0007 applied: ordered tasks grouped into Sessions 3–6, each citing its DESIGN.md section and test IDs (U#/I#), with an acceptance check and a time estimate. Respect the hour budget in docs/sessions.md and flag any session that's over. Wait for my approval.

Step 2 — design fixes check:
Confirm the 3 "Design fixes" in docs/sessions.md are in DESIGN.md. If any is missing, stop and tell me which.

Step 3 — implement, stopping after each item for me to run it:
1. backend scaffold: pyproject.toml with the pinned versions from CLAUDE.md, ruff config, pytest config, docker-compose.yml (postgres:17), .env.example.
2. EDGAR client (§2.5): User-Agent from EDGAR_USER_AGENT; thread-safe in-process 5 req/s limiter; 60 s timeout; 5xx/timeout retried twice with jittered backoff (~1 s, ~2 s); 429 honors Retry-After; 403 raises a RunAborted error that ends the run. Tests U9 (real clock + httpx MockTransport, 15 requests, no 1-second window above 5), U10, U11.
3. scripts/fetch_fixtures.py: downloads every fixture pair listed in tests/eval/labels.json through the client into tests/fixtures/filings/, skips existing files, and writes tests/fixtures/manifest.json (ticker, CIK, accession with dashes, form, acceptanceDateTime, primaryDocument, prior accession).
4. parse/item1a.py + parse/paragraphs.py per §5.1–5.2, and the §5.5 content check. Pure functions. Tests U1, U3, U4. If a real fixture breaks a case DESIGN.md doesn't cover, stop and ask me.
5. parse/tenq.py per §5.3 (phrase list + "except" rule). Test U5. If ADR-0007 cut 10-Q, skip this.
6. redline/eval.py per §5.4: ≥95% word overlap = correct; prints a per-filing table and the overall score; exits non-zero below EVAL_THRESHOLD (7 today).
7. .github/workflows/ci.yml: ruff check + format check, pytest (unit only for now), eval.

Finish by showing the eval table with failures grouped by cause, then commit: "session-3: edgar client, item 1a parser, eval harness, ci".
```

---

## Session 4 · Wed · Schema + poller + worker · 4 h

**Checkpoint:** eval ≥ 9/10 in CI; I1, I2, I3, I4, I5, I11 pass against Postgres in CI.

**Prompt:**
```
Read docs/sessions.md, then CLAUDE.md, DESIGN.md (§2, §3, §4, §11, §12), docs/tasks.md and ADR-0001, ADR-0006, ADR-0007.

Explain-back first: ask me 3 questions about the Session 3 code (EDGAR client, item1a parser, eval), including one "what happens when…". Don't continue until all 3 are answered.

Then, stopping after each item:
1. Eval: show the failure groups. Fix only the largest group, max 45 minutes. Raise EVAL_THRESHOLD to 9 in CI. If we can't reach 9, list which tickers to drop from the watchlist and wait for my decision.
2. Migrations: turn my §3 CREATE TABLE statements into numbered SQL files with ADR-0007 applied (no edgar_rate_limit table). redline/db/migrate.py applies them in order and records applied versions. Every connection uses prepare_threshold=None. Don't change my schema; if you think it's wrong, explain and wait.
3. Setup command per §2.1: fetch company_tickers.json once, write the companies rows for the watchlist in config; the poller refuses to start if a configured ticker has no row.
4. Poller per §2 (detector A only): poll_runs row with heartbeat (a run is dead after 4 min); per-company high-water mark on first sight (§2.7); 10-K/10-Q only; idempotent insert of filing + RECEIVED event in one transaction using my §3.2 SQL, including pg_advisory_xact_lock before the event insert; a 403 ends the run; `python -m redline.edgar.poller --once` runs one sweep.
5. Worker per §4: my exact claim query (§4.6) with FOR UPDATE SKIP LOCKED; attempts +1 on claim; FAILED after 3 with the §12 reason strings; next_attempt_at = now() + 4 min on temporary failure; heartbeat refreshed between every step and before every EDGAR call; previous comparable filing per §3.5 (BASELINE rows, NO PRIOR 10-K). For now the pipeline is fetch → parse → content check; diffing comes in Session 5. Stub DIFFING → READY with an empty diff so the state machine is testable end to end. `python -m redline.jobs.worker` runs the loop.
6. Integration tests with a Postgres service in CI: I1 (double poll → zero duplicates), I2 (worker as a subprocess with the stale threshold ~2 s via config, stalled by a hanging local test server, SIGKILL, second worker → READY), I3 (always-crashing filing → FAILED after exactly 3), I4 (two threads claiming → no double claim), I5 (crash before commit → no diff or event; retry succeeds once), I11 (first poll creates no work for history). Before writing each test, tell me which DESIGN.md answer it proves.

Commit: "session-4: schema, poller, worker, crash recovery".
```

---

## Wednesday night · Adam only · 1.5 h (Session 5 depends on it)
1. **Threshold sweep labels (ADR-0003):** in 1–2 fixture pairs, list which old paragraph corresponds to which new paragraph. Save as `backend/tests/eval/matches.json`.
2. **Severity examples (docs/severity.md):** fill the 10-row table with real before/after quotes from the fixture pairs: 2 each of NEW RISK, REMOVED, SOFTENED, STRENGTHENED, REWORDED. If no real SOFTENED exists that the ladder catches, write that down; it's evidence for ADR-0004.
3. Pick the **3 filing pairs** you'll check by hand on Thursday (Definition of done).
   **Chosen 2026-12-02: UHS, WTW, TRMB** (FY2024 vs FY2025 10-Ks, all in `backend/tests/fixtures/filings/`).

---

## Session 5 · Thu · Diff + severity + SSE + replay · 4 h

**Checkpoint:**
- U6, U7, U8, U12, I6, I7, I8, I9 pass.
- ADR-0003's threshold table is filled in from the sweep.
- `curl -N` on the stream shows replay events at 60×.
- Adam has checked 3 redlines by hand.
- Run one full live replay to warm the documents cache.

**⚠ Thursday-night gate applies.**

**Prompt:**
```
Read docs/sessions.md, then CLAUDE.md, DESIGN.md (§6, §7, §8, §9, §11), docs/severity.md, ADR-0003, ADR-0004, ADR-0005, ADR-0007 and docs/tasks.md.

Explain-back first: 3 questions on the Session 4 poller/worker code, including one failure question ("the worker is killed right after X — what happens?"). Don't continue until all 3 are answered.

Then, stopping after each item:
1. diff/match.py per §6.1–6.5: two-level matching (risk blocks, then paragraphs inside matched blocks; no-headings fallback = one block); exact hash first, then Jaccard on word sets built once; one-to-many assignment. Pure functions. Test U6 with: identical sections, one paragraph added, one removed, one reworded, a paragraph split in two, two blocks swapped.
2. Threshold sweep: a script that runs the matcher at 0.3–0.9 against tests/eval/matches.json and prints false and missed matches per threshold. Show me the table; I pick the threshold and update ADR-0003. Don't pick it for me.
3. diff/marks.py per §6.6: difflib on normalized word tokens; one-to-many diffs the old paragraph against the new ones joined in order. Test U7 (typography-only changes produce zero marks).
4. diff/severity.py implementing docs/severity.md exactly (modal ladder on inserted vs deleted tokens only). Test U8 uses the 10 real examples in severity.md as cases. If an example doesn't produce its expected tag, show me; don't change the rules.
5. Wire the diff into the worker: replace the Session 4 stub. Diff + READY + event commit in one transaction; the diffs row stores the counts and result jsonb; the CHANGES text follows severity.md "Feed summary".
6. Events + SSE per §8: GET /api/feed returns rows + max event id in one transaction; GET /api/stream?after=<id> plus Last-Event-ID; one shared polling loop every 2 s pushes to all streams; `: ping` every 20 s; `event: reset` for an unusable id; live queries filter replay_run_id IS NULL, replay views filter by run. Tests I6 (late commits never skipped; every event writer takes the lock), I7 (resume sends exactly the missed events), I8 (no gap at the snapshot/stream handoff).
7. replay.py per §9 with ADR-0007 applied: replay_runs row; the scheduler inserts RECEIVED rows at strict 60× from the manifest's default start time; same worker, events and SSE; one run at a time; starting a run deletes replay runs older than the last 5; `--seed-from-fixtures` loads committed fixture HTML into documents so CI makes zero EDGAR requests. Tests U12 and I9.
8. Generate redlines for the 3 filing pairs I name and print a readable summary of each so I can check them against the filings.

Commit: "session-5: diff, severity, sse resume, replay".
```

---

## Session 6 · Fri · UI + deploy + ship · 4 h

**Order matters: deploy before polish.**

**Checkpoint:** live URL serving the feed; replay works on the live URL; CI green on `main`; every Definition-of-done box in CLAUDE.md ✅; README and LinkedIn post drafted.

**Prompt:**
```
Read docs/sessions.md, then CLAUDE.md (Design system, BANNED list, Definition of done), DESIGN.md §8 and §10, ADR-0002, ADR-0005, ADR-0007 and docs/tasks.md.

Explain-back first: 3 questions on the Session 5 diff, severity, SSE and replay code. Don't continue until all 3 are answered.

Then, strictly in this order, stopping after each:
1. Frontend scaffold with the pinned versions from CLAUDE.md, tokens.css exactly as specified, and the Vite dev proxy to :5001.
2. Static spec: Feed, FeedRow, StatusBar, Redline, Paragraph and MarginNote with hard-coded data taken from one real redline generated in Session 5. Run npm run shots, read every PNG, write exactly 3 ranked issues against the anchors and BANNED list, fix them, and show me before wiring anything.
3. Wire up: an EventSource client feeding one reducer; first load via /api/feed then /api/stream?after=<id>; rows update status in place with the single 600 ms flash; `RECONNECTING…` while disconnected; the `REPLAY · 60× · 2026-02-25` banner for replay views (/?replay=<run_id>); handle `event: reset` by refetching the snapshot. Replay control per §10.5 with ADR-0007 applied (start, or WATCH REPLAY IN PROGRESS). Vitest the reducer.
4. Flask serves the built frontend. gunicorn: --workers 1 --worker-class gthread --threads 16. The poller and worker threads start once per worker process after fork (not at import, not with --preload) and stop cleanly on SIGTERM.
5. Deploy per ADR-0002: Supabase (pooled connection string, prepare_threshold=None, run migrations), the Render web service deploying only after CI passes on main, and the GitHub Actions keep-awake ping every ~10 min. Give me the exact steps that need my accounts and do everything else. Then verify on the live URL: the feed loads, a replay runs end to end, and SSE reconnects after a page sleep.
6. Run the screenshot loop on feed and redline at 390/768/1440 against the deployed app or seeded replay; fix the top 3 issues.
7. README: one-line pitch; docs/demo.gif path; Mermaid architecture diagram (EDGAR → poller → filings table/queue → worker → diffs + events → SSE → browser); 5 bullets on how it works; links to DESIGN.md and every ADR; commands; known limitations from ADR-0004; EDGAR attribution.
8. Walk the CLAUDE.md Definition of done and report each box ✅ or ❌ with evidence (test name, URL, file).

Do not start the MCP server unless every box is ✅. If they are, build stretch #1 per CLAUDE.md: `python -m redline.mcp_server` exposing get_redline(ticker) and list_new_risks(since), reading from the live data only.

Commit: "session-6: ui, deploy, readme".
```

---

## After Session 6 (Adam)
- Record docs/demo.gif: start a replay → rows tick in → click a 10-K → redline with margin notes. About 20 seconds.
- Post the LinkedIn draft.
- Send the retro (what slowed you down, where Claude Code helped or needed correcting, what you'd change) plus hours used, to close Week 2 in the build log.
