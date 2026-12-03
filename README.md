# Redline Live

**Watches EDGAR for a watchlist's 10-Ks and, within 20 minutes of acceptance, shows which risk disclosures changed since last year, as a lawyer's redline with margin notes.**

Live: **https://redline-live.onrender.com** · Replay of 2026-02-25 at 60×: `/?replay=<run_id>` (started from the CLI, see below)

![Demo: a replay starts, filings land as the lead and rows with their ledes, hovering TRMB shows the marked galley, the 10-K opens as a redline with margin notes](docs/demo.gif)

## How it works

```mermaid
flowchart LR
    EDGAR[(SEC EDGAR<br/>submissions JSON + documents)]
    Poller[Poller thread<br/>every 15 min, 5 req/s]
    Filings[(Postgres<br/>filings = job queue<br/>documents cache)]
    Worker[Worker thread<br/>SKIP LOCKED claim]
    Diffs[(diffs + events<br/>one transaction)]
    SSE[Flask /api/stream<br/>Server-Sent Events]
    Browser[Browser<br/>feed + redline]

    EDGAR -->|new 10-K accepted| Poller
    Poller -->|INSERT filing RECEIVED| Filings
    Filings -->|claim| Worker
    Worker -->|fetch current + prior, parse Item 1A, match, mark, tag| Diffs
    Diffs -->|events table polled every 2 s| SSE
    SSE -->|EventSource, Last-Event-ID resume| Browser
```

- **Detection.** A poller sweeps each watchlist company's EDGAR submissions JSON every 15 minutes, behind a thread-safe limiter that holds the whole process under 5 requests per second. A new 10-K becomes a `filings` row in state `RECEIVED`. The filing row is the job (ADR-0001), so a second sweep over the same data inserts nothing.
- **Processing.** A worker claims one filing at a time with `SELECT … FOR UPDATE SKIP LOCKED`, fetches the current and prior-year documents (each stored once in `documents`, never fetched twice), extracts Item 1A, and writes the diff, the counts and the `READY` event in one transaction. A worker killed mid-job is reclaimed by heartbeat and the job is retried, not lost.
- **Matching and marks.** Risk blocks are matched first, then paragraphs inside matched blocks, by word-set overlap with one-to-many assignment (ADR-0003). Word-level marks come from a sequence diff on normalized tokens, so typography-only changes produce nothing.
- **Severity.** Rule-based, no model: `NEW RISK` and `REMOVED` only for whole unmatched blocks; `SOFTENED` and `STRENGTHENED` from a modal ladder on the inserted versus deleted words (`SOFTENED: "will" → "can"`); everything else `REWORDED`. The rules are in [docs/severity.md](docs/severity.md).
- **The desk.** Beside the redline, a reader states a position (`NONE · LONG · SHORT`) and a risk tolerance and asks about the filing; a model (Gemini, or Claude) answers from a brief of the rule-tagged changes alone, streamed as it is written, with no trade instruction and a `NOT INVESTMENT ADVICE` footer (ADR-0009). It is the one place a model writes, and it never touches the marks, the counts or the ledes. Off, with a note, when neither `GEMINI_API_KEY` nor `ANTHROPIC_API_KEY` is set.
- **Delivery.** The browser loads `/api/feed` once, then follows `/api/stream?after=<id>`. One broker thread polls the `events` table every 2 seconds and fans out to every open stream; a dropped connection resumes from `Last-Event-ID` with the missed events replayed in order (ADR-0005). Replay rows carry a `replay_run_id`, are filtered out of the live view, and are always labelled `REPLAY · 60× · 2026-02-25`.

Everything runs in one Render free web service: gunicorn with one gthread worker, and the poller, worker and broker as threads started after fork (ADR-0002, ADR-0007). A GitHub Actions ping every 10 minutes keeps it awake.

## Design docs

- [DESIGN.md](DESIGN.md): the approved design, section by section (problem, ingestion, data model, jobs, parsing, diff, severity, delivery, replay, hosting, testing, failure modes, cut list).
- [CLAUDE.md](CLAUDE.md): working rules, design system, pinned versions and the Definition of done.
- ADRs:
  - [ADR-0001](docs/adr/0001-job-queue-in-postgres.md): the filing row is the job; the queue lives in Postgres, at-least-once
  - [ADR-0002](docs/adr/0002-hosting-layout.md): one Render free web service runs API, SSE, poller and worker; kept awake by a scheduled ping
  - [ADR-0003](docs/adr/0003-paragraph-matching.md): two-level matching (risk blocks, then paragraphs) with word-set overlap and one-to-many assignment
  - [ADR-0004](docs/adr/0004-severity-error-preference.md): minimize false alarms; accept missed changes
  - [ADR-0005](docs/adr/0005-sse-delivery.md): Server-Sent Events with Last-Event-ID resume, fed by polling the events table
  - [ADR-0006](docs/adr/0006-edgar-detection.md): detect filings with per-company submissions JSON; fail over to the latest-filings feed
  - [ADR-0007](docs/adr/0007-tuesday-scope-cut.md): Tuesday scope cut, which parts of the approved design shipped
  - [ADR-0008](docs/adr/0008-watchlist-view.md): the default view is the watchlist set as a printed wire page, with a hover preview
  - [ADR-0009](docs/adr/0009-the-desk.md): the desk answers a reader's questions from the filing's tagged changes, for a stated position and risk tolerance
- [docs/severity.md](docs/severity.md): the exact tagging rules with real examples · [docs/tasks.md](docs/tasks.md): the session log with what was verified when.

## Commands

Local Postgres runs in Docker; the backend needs Python 3.13 (or run it in the compose `backend` service).

```bash
# database
docker compose up -d db                          # postgres:17 on :5432

# backend (from backend/; or prefix each with `docker compose run --rm backend` from the root)
pip install -e ".[dev]"
python -m redline.db.migrate                     # apply migrations
python -m redline.edgar.setup                    # watchlist tickers → CIKs
python -m redline.edgar.poller --once            # one poll cycle
python -m redline.jobs.worker                    # process pending jobs
flask --app redline.api.app run --port 5001      # API + SSE
python -m redline.replay                         # replay 2026-02-25 at 60× (--date, --start HH:MM, --seed-from-fixtures, --dry-run)
python -m redline.eval                           # Item 1A parser against hand labels (CI fails under 9/10)
pytest                                           # unit + integration (needs the database)
ruff check . && ruff format --check .

# production shape (what Render runs)
gunicorn -c gunicorn.conf.py --workers 1 --worker-class gthread --threads 16 \
  --bind 0.0.0.0:$PORT "redline.api.app:create_app()"

# frontend (from frontend/)
npm ci && npx playwright install chromium
npm run dev                                      # http://localhost:5173, proxies /api to :5001
npm test && npm run typecheck && npm run lint && npm run build
SHOTS_BASE_URL=https://redline-live.onrender.com SHOTS_QUERY='?replay=3' npm run shots   # screenshots/{390,768,1440}-{feed,preview,redline,empty}.png
```

Environment: `DATABASE_URL` (Postgres; on Supabase use the session pooler, the client sets `prepare_threshold=None`) and `EDGAR_USER_AGENT` (your name and contact, see below); optionally `GEMINI_API_KEY` (or `ANTHROPIC_API_KEY`) to turn the desk on and `DESK_MODEL` (default `gemini-2.5-flash`, or `claude-opus-5-5` on the Claude path). `backend/.env.example` lists them; `.env` is never committed.

## MCP server

`python -m redline.mcp_server` (from `backend/`, needs `pip install -e ".[mcp]"`) speaks the Model Context Protocol over stdio and exposes two read-only tools on the live data; replay rows are never visible through it.

- `get_redline(ticker)`: the latest live 10-K redline for a watchlist ticker. Counts, summary, and every changed paragraph with word marks as text (deletions `[-…-]`, insertions `{+…+}`), its tag and margin note.
- `list_new_risks(since)`: live 10-Ks accepted since a date whose redline has `NEW RISK` blocks, with each block's heading and opening text.

Claude Desktop or Claude Code config (the server reads `DATABASE_URL` from `backend/.env`):

```json
{ "mcpServers": { "redline-live": { "command": "python", "args": ["-m", "redline.mcp_server"], "cwd": "/path/to/redline/backend" } } }
```

## Known limitations

The tagger is tuned to **minimize false alarms** at the cost of missed changes (ADR-0004), because a wrong tag that moves a portfolio is worse than a quiet one. Known misses:

- A genuinely new risk added as a paragraph or bullet *inside* an existing block shows as `REWORDED`, with a bar and marks but no margin note. (TRMB's 2026 tariff bullet is an example.)
- A new paragraph made mostly of boilerplate can be absorbed as a modification of an existing one.
- Dropping or adding an intensifier such as "materially" is `REWORDED`; only modal verbs move the severity.
- A negated modal ("may not") can flip the direction of a `SOFTENED`/`STRENGTHENED` tag.
- `CHANGES` counts therefore understate change for some filings.

Scope cut for the deadline (ADR-0007): 10-K only (10-Qs are ignored); detection via submissions JSON only; replays are started from the CLI, one at a time, and only the last five runs are kept; the `MOVED` note is not shown; screenshots run locally, not in CI.

Hosting (ADR-0002): one free instance with no inbound traffic sleeps after 15 minutes; the keep-awake ping covers that, but a missed ping delays detection by about a minute. The 20-minute target is the 15-minute poll plus processing.

## EDGAR attribution and fair access

Filing data comes from the U.S. Securities and Exchange Commission's EDGAR system (https://www.sec.gov/edgar). This project follows the SEC's fair-access policy: every request carries a `User-Agent` with a real name and contact address (`EDGAR_USER_AGENT`), the client never exceeds 5 requests per second across the whole process, and each document is fetched once and cached. Redline Live is not affiliated with or endorsed by the SEC. Severity tags are produced by fixed rules and are not investment advice.
