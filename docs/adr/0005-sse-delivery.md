# ADR-0005: Server-Sent Events with Last-Event-ID resume, fed by polling the events table

- **Status:** Accepted
- **Date:** 2026-11-30
- **Author:** Adam El Harouchi (drafted by Claude from the design review; Adam to rewrite)
- **DESIGN.md section:** §8

## Context
Status changes (RECEIVED → PARSING → DIFFING → READY) must reach every open browser, and a browser that drops for minutes must get exactly the events it missed. The worker writes event rows in Postgres in the same transaction as READY (ADR-0001). The API runs on Render free (ADR-0002), behind proxies, on Supabase's pooled connections, where `LISTEN` doesn't work in transaction mode. CLAUDE.md pins the browser's native `EventSource` and pitches the project as real-time streaming.

## Options considered
### How the API learns about new events
- **Poll the events table** every N s with one shared loop: simplest, works through any pooler, adds ≤ N s delay.
- **LISTEN/NOTIFY:** instant, but needs a direct non-pooled connection, and notifications are lost while the API is down.
- **NOTIFY as a wake-up + the table as source of truth:** fast and correct, most code.

### How browsers receive events
- **SSE:** one-way, native reconnect and `Last-Event-ID`, matches CLAUDE.md; each stream holds a gunicorn thread.
- **Browser polls REST:** simplest server, Render can sleep; contradicts CLAUDE.md and weakens "streaming."
- **WebSockets:** two-way isn't needed; extra library not in the pinned stack; no built-in resume.

## Decision
We chose **table polling + SSE**:
- **Ordering:** every event insert takes the same `pg_advisory_xact_lock`, so ids commit in order and `id > last_seen` never skips one.
- **First load:** REST snapshot plus the max event id, read in one transaction, then `/api/stream?after=<id>`.
- **Reconnect:** `Last-Event-ID`.
- **Keepalive:** a `: ping` comment every ~20 s.
- **UI:** a disconnected status text replaces `● LIVE` while the stream is down.

## Consequences
- What gets easier: resume is part of the protocol; any number of API instances each poll the same table, so every browser gets every event.
- What gets harder: every event-writing path must take the advisory lock (tested in I6); concurrent viewers ≤ gunicorn workers × threads.
- What we're explicitly accepting as a risk: up to N s of added delay; Render probably never sleeps while a tab is open (keepalive traffic).

## How we'd know this was wrong
I7 (resume) or I8 (snapshot handoff) fails. Or browsers show missing or duplicated rows after reconnecting. Or viewers queue because threads run out during the demo.
