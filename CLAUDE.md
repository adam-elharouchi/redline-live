# Redline Live — CLAUDE.md

## Purpose
Redline Live watches SEC EDGAR for new filings from a watchlist of up to 15 companies. When one of them files a 10-K (or a 10-Q with real risk-factor changes), it:
1. extracts Item 1A (Risk Factors),
2. diffs it paragraph by paragraph against the previous filing,
3. tags each change by severity,
4. streams the result to every open browser.

The screen reads like a wire service. Clicking a row opens a legal-style redline of the filing.

**Demo moment (under 60 seconds):** start replay mode on a real historical filing day at 60× speed. Filings tick into the feed live, a 10-K row reads `6 ADDED · 2 REMOVED · 11 SOFTENED`, and clicking it opens the redline.

**Portfolio line:** "I built an event-driven pipeline that watches SEC EDGAR, parses unstructured filings, and streams risk-language changes to analysts in real time."

**Level:** L4 (background jobs + streaming). **Deadline:** shipped Friday, December 4, 2026.

---

## Collaboration mode (read first, every session)

Adam designs and Claude reviews, then implements. This is the main purpose of the week, not a formality.

### Who writes what
| Adam writes | Claude writes (only after Adam approves the relevant DESIGN.md section) |
|---|---|
| `DESIGN.md` (every section) | Implementation code |
| Every ADR in `docs/adr/` | Tests, fixtures loader, CI config |
| The first draft of the SQL schema | Refactors Adam asks for |
| The severity rules (`docs/severity.md`) | Frontend components from the approved spec |
| Hand labels in `backend/tests/eval/labels.json` | README prose, which Adam edits |

### Plan Mode review protocol
- **Do not propose an architecture.** Read `DESIGN.md` and review it.
- Ask **one question at a time**, with at most 3 per round, then wait for the answer.
- Every question targets one of: correctness, failure modes, rate limits/cost, data integrity, testability, or the Friday deadline.
- Challenge **at least one decision in every section**, even ones that look fine. Make Adam defend it.
- **Never answer your own question.** If Adam says "I don't know", lay out 2–3 options with concrete trade-offs and **no recommendation**. Adam picks one and writes an ADR.
- When a section survives review, say so explicitly: `§4 Jobs: APPROVED`. Write no code for a section until it's approved.
- When every section is approved, convert `DESIGN.md` into an ordered task list in `docs/tasks.md` (task, acceptance check, estimated time). Every task must cite the DESIGN.md section it implements.

### During implementation
- Before writing non-trivial code, state which DESIGN.md section it implements.
- If the code needs a decision DESIGN.md doesn't cover, **stop and ask**. Do not decide silently.
- If the implementation reveals a design flaw, stop, explain it, and have Adam update DESIGN.md or write an ADR before continuing.

### Explain-back (the start of every session after Session 1)
- Ask Adam 3 questions about code written in the previous session. Mix them: "what happens when…", "why does this line…", "how would you test…".
- If an answer is wrong or vague, walk through the code, then have Adam re-explain it in his own words. Write no new code until all 3 are answered.

---

## Tech stack (pin these exact versions)

### Backend (Python)
| Package | Version | Role |
|---|---|---|
| Python | 3.13 | Runtime |
| flask | 3.1.3 | API + SSE endpoint |
| gunicorn | 27.0.1 | Production server. SSE needs threaded workers (`--worker-class gthread`) |
| psycopg[binary] | 3.3.9 | Postgres driver. Plain SQL, no ORM |
| httpx | 0.29.0 | EDGAR HTTP client |
| lxml | 6.2.1 | HTML parsing for filings |
| beautifulsoup4 | 4.15.0 | HTML cleanup on top of lxml |
| python-dotenv | 1.2.4 | Local env vars |
| mcp | 2.3.0 | MCP server, the Friday stretch goal (cut first) |
| pytest | 9.2.0 | Tests |
| ruff | 0.17.6 | Lint + format |

Database: Postgres 17. Locally via `docker compose`; hosted provider decided in DESIGN.md §10.
Migrations: numbered plain-SQL files in `backend/redline/db/migrations/`, applied by `python -m redline.db.migrate`. No Alembic.

### Frontend (TypeScript)
| Package | Version | Role |
|---|---|---|
| Node | 22 LTS | Runtime |
| vite / @vitejs/plugin-react | 8.4.0 / 6.3.0 | Dev server + build |
| react / react-dom | 19.3.1 | UI |
| typescript | 6.0.3 | Do NOT upgrade to 7.x: typescript-eslint 8.74 supports `<6.1.0` only |
| @types/react / @types/react-dom | 19.3.3 / 19.3.0 | Types |
| vitest | 5.1.2 | Unit tests (diff rendering, event reducer) |
| @playwright/test | 1.65.1 | Screenshot loop + smoke test |
| eslint / @eslint/js / typescript-eslint / eslint-plugin-react-hooks / globals | 10.16.0 / 10.0.1 / 8.74.0 / 7.1.1 / 17.14.0 | Lint |
| prettier | 3.10.1 | Format |
| @fontsource/source-serif-4 | 5.3.1 | Filing text in the redline view |
| @fontsource/ibm-plex-mono | 5.3.0 | Wire feed, labels, timestamps, margin notes |

No CSS framework, no component library, no icon library. Use the browser's native `EventSource` for SSE.

---

## Starting folder layout (DESIGN.md may change it; if it does, update this section)
```
redline-live/
├── CLAUDE.md
├── DESIGN.md                    # Adam writes
├── README.md
├── docker-compose.yml           # local postgres:17
├── docs/
│   ├── adr/0000-template.md
│   ├── severity.md              # Adam writes the rules
│   └── tasks.md                 # generated from approved DESIGN.md
├── backend/
│   ├── pyproject.toml
│   ├── redline/
│   │   ├── config.py            # env, watchlist, EDGAR user agent
│   │   ├── edgar/               # client (rate limit + UA), ticker→CIK, poller
│   │   ├── parse/               # Item 1A extraction, paragraph splitting
│   │   ├── diff/                # paragraph matching, severity tagging
│   │   ├── jobs/                # job processing (shape decided in DESIGN.md §4)
│   │   ├── db/                  # migrations/, migrate.py, queries
│   │   ├── api/                 # flask app, REST + SSE
│   │   ├── replay.py
│   │   └── mcp_server.py        # stretch goal
│   └── tests/
│       ├── unit/
│       ├── integration/         # needs local postgres
│       ├── fixtures/filings/    # 10 real 10-K HTML files + prior-year pairs
│       └── eval/labels.json     # Adam's hand-labeled Item 1A boundaries
├── frontend/
│   ├── src/
│   │   ├── styles/tokens.css
│   │   ├── lib/                 # event stream client, reducers, diff rendering helpers
│   │   └── components/          # Feed, FeedRow, Redline, Paragraph, MarginNote, StatusBar
│   └── tests/{unit,visual}/
└── .github/workflows/ci.yml
```

---

## Commands
```bash
# database
docker compose up -d db                          # local postgres:17 on :5432

# backend (from backend/)
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
python -m redline.db.migrate                     # apply migrations
python -m redline.edgar.poller --once            # one poll cycle
python -m redline.jobs.worker                    # process pending jobs
flask --app redline.api.app run --port 5001      # API + SSE locally
python -m redline.replay --date YYYY-MM-DD --speed 60
python -m redline.eval                           # parser accuracy against labels.json
pytest                                           # unit + integration
ruff check . && ruff format --check .

# frontend (from frontend/)
npm install
npx playwright install chromium                  # once
npm run dev                                      # http://localhost:5173, proxies /api to :5001
npm test
npm run typecheck
npm run lint
npm run shots                                    # screenshots/{390,768,1440}-{feed,redline,empty}.png
npm run build
```
**Running the backend in Docker (Adam's machine has no Python 3.13; chosen 2026-12-01).** From the repo root, prefix any backend command above with `docker compose run --rm backend`:
```bash
docker compose build backend                                   # once, and after pyproject.toml changes
docker compose run --rm backend pytest
docker compose run --rm backend sh -c "ruff check . && ruff format --check ."
docker compose run --rm backend python -m redline.eval
```
The `backend` service mounts `backend/`, so edits apply without rebuilding. It reads `backend/.env`, and it reaches Postgres at `db:5432`.

CI runs on every push: ruff, pytest (Postgres service container), `python -m redline.eval` (fails under 9/10), and frontend typecheck/lint/test/build.

---

## Non-negotiable external rules
- **EDGAR fair access.** Every request sends `User-Agent: RedlineLive/1.0 (<Adam's email>)`, set via the `EDGAR_USER_AGENT` env var. The SEC caps automated traffic at 10 requests/second; this project self-limits to **5 requests/second** in the HTTP client and tests that limit.
- **Never fetch the same filing document twice.** Cache raw documents (where is decided in DESIGN.md §3).
- **Replay data must never appear as live data.** Every replayed event is marked, and the UI shows a `REPLAY · 60×` banner.
- **Secrets** live only in env vars. `.env` is gitignored, with `.env.example` committed.

---

## Design system (read before writing any UI)

### The anchors
- **Feed = a newswire terminal.** Dense rows, mono type, timestamps first, no decoration. Three adjectives: **terse, live, exact.**
- **Redline view = a lawyer's markup of a printed filing.** Serif body text on paper, deletions struck through, insertions underlined, and the reviewer's notes in the margin.

### Tokens (`frontend/src/styles/tokens.css`)
```css
:root {
  --paper: #f7f4ec;
  --ink: #1a1a1a;
  --graphite: #6e6a60;
  --rule: #d9d3c4;
  --accent: #b3261e;              /* UI accent: live indicator, focus, active row */

  /* diff semantics: data colors, used ONLY for diff marks */
  --diff-insert: #1f4e8c;         /* inserted text: double underline */
  --diff-delete: #b3261e;         /* deleted text: strikethrough */
  --diff-modified: #b07d12;       /* left margin bar on modified paragraphs */

  --font-body: "Source Serif 4", serif;
  --font-mono: "IBM Plex Mono", monospace;

  --text-xs: 0.75rem;  --text-sm: 0.875rem; --text-md: 1rem;
  --text-lg: 1.25rem;  --text-xl: 1.75rem;  --text-2xl: 2.5rem;
  --tracking-label: 0.08em;

  --s-1: 4px; --s-2: 8px; --s-3: 12px; --s-4: 16px; --s-5: 24px;
  --s-6: 32px; --s-7: 48px; --s-8: 64px;

  --radius: 0;
  --hairline: 1px solid var(--rule);
  --dur: 120ms;
  --ease: cubic-bezier(0.2, 0, 0, 1);
}
```

### Layout
- **Watchlist (default view, ADR-0008):** a printed wire page. The newest filing in the view leads: `LATEST · FILED <date> <time> ET`, the company name in Source Serif 4 at `--text-lg`, its counts set as the redline's marks (`1 ADDED` double-underlined blue, `3 REMOVED` struck red, `3 STRENGTHENED` with the ochre bar), and a one-line rule-based lede in italic serif (`Added: … · Removed: … · Strengthened: "may" → "can"`). The other filings follow as rows (ticker · name and lede · marks), newest first; companies with nothing filed sit in a three-column `WATCHING` block (`GS · DUE ~FEB`). Data stays mono; the filing's own words are serif.
  - STATUS moves through `RECEIVED → PARSING → DIFFING → READY` (or `FAILED`), updating in place as the row's lede.
  - A new filing flashes its lead or row once, 600 ms `--paper` → `#efe7d2`. No sliding.
  - ≥ 1024 px: the preview pane beside the list, on `#efe7d2` with a 3 px `--accent` rule, sticky. Hovering a filing shows the marked galley: the changed sentences with their strike / double-underline marks and the reviewer's note under each, then `READ THE FULL REDLINE →`. Clicking a READY filing opens the redline.
  - Narrower: tapping a filing opens the same galley under it.
- **Masthead (top):** `Redline` in Source Serif 4 at `--text-xl` with `● LIVE` beside it (or `REPLAY · 60× · 2026-02-26`, or `RECONNECTING…`), a 2 px ink rule, then the dateline under a 1 px rule: `THURSDAY, 3 DECEMBER 2026 · LAST POLL 14:45 ET` left, `ITEM 1A, 10-K VS PRIOR 10-K · 12 COMPANIES WATCHED` right.
- **Redline view:**
  - The filing text in Source Serif 4 fills the page, with margin notes in a 200 px right gutter; from 1280 px the desk (ADR-0009) sits beside it on `#efe7d2` with the 3 px `--accent` rule, sticky; narrower it follows the text.
  - Margin notes are mono `--text-xs`, for example `NEW RISK`, `REMOVED`, `SOFTENED: "could" → "may"`.
  - Header line: `NVDA · 10-K · FILED 2026-02-25 · vs 10-K 2025-02-26`.
  - A summary strip lists counts by severity; clicking a count filters to those paragraphs.
- **Mobile:** the watchlist's marks drop under the lede; the WATCHING block is one column. The redline moves margin notes inline, above each paragraph.

### Copy voice
Wire-service terse. Examples: `6 ADDED · 2 REMOVED · 11 SOFTENED`, `NO MATERIAL CHANGES`, `PARSE FAILED: ITEM 1A NOT FOUND`. No exclamation marks or marketing copy.

### BANNED — do not produce any of these
- Inter, Roboto, Arial, system-ui or Poppins as a visible typeface
- Gradients of any kind; purple/indigo anywhere
- Cards with rounded corners or blurred shadows; `border-radius` > 0
- Dashboard tiles, KPI cards or charts. This is a feed and a document, not a dashboard.
- Emoji, icon libraries, spinners. Status is text (`PARSING…`).
- Toasts, modals for content, skeleton shimmer, slide-in animations
- Green/red "trading app" styling for the diff
- Gray-50/slate default backgrounds
- Centered body text

### Screenshot critique loop (mandatory after any UI change)
1. Run `npm run shots` against the backend running in replay mode with seeded data (feed, preview, redline, empty).
2. Open every PNG with the Read tool.
3. Write exactly 3 ranked issues against the anchors, the BANNED list, the spacing scale and mobile layout.
4. Fix them, re-run, and only then report done.

---

## Coding conventions
- **Python:** type hints everywhere. Pure functions in `parse/` and `diff/` (no DB, no network) so they're trivially testable. All SQL is parameterized. Every network call has a timeout and goes through the rate-limited client.
- **TypeScript:** `strict: true`, `noUncheckedIndexedAccess: true`, no `any`. The SSE stream feeds one reducer; components stay thin.
- Every bug fix comes with a test that fails before the fix.
- Commit after each session checkpoint, e.g. `session-3: poller idempotent + crash recovery test`.

---

## Definition of done (Friday)
- [ ] `DESIGN.md` written by Adam, every section marked APPROVED in review; at least 4 ADRs committed
- [ ] `python -m redline.eval` ≥ 9/10 on hand-labeled fixtures, enforced in CI
- [ ] Running the poller twice in a row creates zero duplicate filings or jobs (integration test)
- [ ] Killing the worker mid-job leaves that job to be retried, not lost or stuck (integration test)
- [ ] The diff is correct on 3 filing pairs Adam has checked by hand
- [ ] Replay streams events to the browser, and a dropped connection resumes without missing events (test or recorded proof)
- [ ] EDGAR client sends the User-Agent and never exceeds 5 req/s (unit test)
- [ ] Deployed: a live URL serving the feed; CI green on `main`
- [ ] README: demo GIF, architecture diagram, links to DESIGN.md and the ADRs, commands, EDGAR attribution
- [ ] Screenshot loop run on feed and redline at 3 widths; nothing from the BANNED list appears
- [ ] LinkedIn post drafted

## Stretch, in this order (only after every box above is checked)
1. MCP server: `get_redline(ticker)` and `list_new_risks(since)`, runnable via `python -m redline.mcp_server`
2. 10-Q Item 1A diffs (beyond the "no material changes" detection)

## Do NOT build
- User accounts, auth, or per-user watchlists (one watchlist in config)
- Email, SMS, Slack or push alerts
- Any filing section other than Item 1A
- LLM summaries or LLM-based severity. Severity is rule-based per `docs/severity.md`. (The desk, ADR-0009, is the one place a model writes: it answers a reader's question from the brief of rule-tagged changes, and never touches the marks, the ledes or the counts.)
- Comparing arbitrary years (only consecutive filings of the same form)
- Charts, dashboards or analytics pages
- Full-text search across filings
- Backfilling more than the previous filing per company
