-- 0001_initial.sql: schema from DESIGN.md §3.1 (Adam's CREATE TABLE statements), verbatim,
-- with ADR-0007 applied: no edgar_rate_limit table (the EDGAR limiter is in-process).
-- Applied by: python -m redline.db.migrate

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
