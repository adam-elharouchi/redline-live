# ADR-0002: One Render free web service runs API, SSE, poller and worker; kept awake by a scheduled ping

- **Status:** Accepted
- **Date:** 2026-11-30
- **Author:** Adam El Harouchi
- **DESIGN.md section:** §10

## Context
Five things need a home: poller (every 15 min), worker (long-running, reclaims stale jobs), API/SSE, frontend, database. The constraints:
- budget ≤ $5/week;
- Render has no free background worker;
- Render's free web service sleeps after 15 min without inbound traffic;
- GitHub Actions schedules are ≥ 5 min apart and can be delayed;
- the database is Supabase free;
- the 20-min detection target (§1.2) needs polling to keep running when nobody has the page open.

## Options considered
### Option A: Everything in one Render web service
- How it works: gunicorn (`gthread`) serves Flask (API, SSE, built frontend); the poller and worker loops run as background threads.
- Pros: one deploy target, one config, $0.
- Cons: when the free instance sleeps, polling and processing sleep too; several gunicorn processes start several pollers and workers (safe only because of heartbeats, `SKIP LOCKED` and the shared limiter); every redeploy kills in-flight jobs.
- Cost: $0, plus a keep-awake ping or ~$7/month Starter.

### Option B: GitHub Actions runs the poller and drains the worker every 15 min; Render free serves the API
- How it works: a scheduled workflow polls once, processes until the queue is empty, exits.
- Pros: $0; the API sleeping is harmless.
- Cons: schedule delays eat the 20-min target; stale jobs only reclaimed on the next run; strict-60× replay needs a long-running process somewhere else.
- Cost: $0.

### Option C: Paid Render background worker + scheduled poller + free API
- How it works: an always-on worker (~$7/month ≈ $1.75/week) runs the worker loop and replay.
- Pros: reliable reclaim; a home for replay.
- Cons: three deploy targets to configure in a 20-hour week.
- Cost: ~$1.75/week.

## Decision
We chose **Option A on the free tier, with a GitHub Actions keep-awake ping every ~10 minutes**, because it keeps the cost at $0/week and gives one place to deploy and debug inside the Friday deadline. The ping keeps the poller and worker threads alive so the 20-min target holds with no visitors. Deploys happen only after CI passes on `main`.

## Render service settings (as configured 2026-12-03)
- Root directory `backend`; build `pip install -e . && cd ../frontend && npm ci && npm run build`; start `python -m redline.db.migrate && python -m redline.edgar.setup && gunicorn -c gunicorn.conf.py --workers 1 --worker-class gthread --threads 16 --bind 0.0.0.0:$PORT "redline.api.app:create_app()"`; health check `/healthz`; auto-deploy after CI checks pass; build filters `backend/**` and `frontend/**` (once included paths exist, only matching changes build).
- Env: `DATABASE_URL` (Supabase pooler), `EDGAR_USER_AGENT`, `PYTHON_VERSION`, `NODE_VERSION=22.23.5`, and `GUNICORN_CMD_ARGS="--access-logfile -"`. The last one matters: Render's default `GUNICORN_CMD_ARGS` is `--preload --access-logfile - --bind=…`, and `--preload` loads the app (and starts the broker thread) in the master before fork, so the worker would have a dead broker and no job threads. `gunicorn.conf.py` refuses to start under `--preload` for that reason.

## Consequences
- What gets easier: one deploy, one set of env vars, one log stream; replay has a long-running home.
- What gets harder: background threads inside a web server need careful startup and shutdown; multi-process safety must be tested (I12).
- What we're explicitly accepting as a risk:
  - a delayed ping lets the service sleep until the next ping (~1 min wake);
  - GitHub disables scheduled workflows in public repos after **60 days** without repository activity (re-enable with `gh workflow enable`);
  - Render grants **750 free instance hours per workspace per month**; one service 24/7 uses ~720–744 h, so this must be the workspace's only free service, and exhausting the hours suspends it until next month. Render's terms on keep-awake pinging weren't confirmed; community answers say it only consumes hours;
  - every SSE stream holds a gunicorn thread.

## How we'd know this was wrong
`poll_runs` shows gaps longer than 20 minutes during EDGAR hours. Or Render suspends or limits the service for exceeding free hours. Or the keep-awake workflow is disabled. Any of these means moving the worker to Option C (~$1.75/week, still within budget).
