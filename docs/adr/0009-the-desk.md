# ADR-0009: The desk, a reader's questions answered from the filing's changes

- **Status:** Accepted
- **Date:** 2026-12-03
- **Author:** Adam El Harouchi (decision), Claude (write-up)
- **DESIGN.md section:** §9 (frontend), CLAUDE.md "Layout" and "Do NOT build"
- **Precedence:** amends the "no LLM" line in CLAUDE.md's Do NOT build list, for this one feature.

## Context
After the wire page shipped, Adam asked for "an AI you can talk to that gives you insights and
recommendations based off of what your position in the market is and the risk tolerance is".
CLAUDE.md forbids LLM summaries and LLM-based severity, for a reason that still holds: a wrong
tag that moves a portfolio is worse than a quiet one, and the redline must stay something a
reader can check against the filing. The desk is built so that rule stays true.

## Decision
A **desk** beside the redline (`frontend/src/components/Desk.tsx`, `backend/redline/api/desk.py`).

- **The reader states a position** (`NONE · LONG · SHORT`) and a **risk tolerance**
  (`LOW · MEDIUM · HIGH`), kept in this browser (`localStorage`, no accounts), and asks a
  question about this filing; three questions are offered per position to start.
- **The model reads a brief, not the filing.** `desk.brief()` renders the redline's own
  tagged changes as text: counts, then each NEW RISK / REMOVED block (heading and up to two
  paragraphs) and each SOFTENED / STRENGTHENED paragraph with its marks written as
  `[-deleted-]` and `{+inserted+}`, windowed around the first mark. REWORDED is left out (no
  change in meaning). The brief is capped at ~28k characters.
- **The answer is written from the brief alone.** The system prompt makes the desk a reader
  of filings, not an adviser: quote the filing's words, name changes by tag and heading, read
  them through the stated position and tolerance, say what to watch and what would confirm or
  weaken the reading, and give no trade instruction, target, buy or sell. If the brief does not
  support an answer, it says so. The UI's footer reads `NOT INVESTMENT ADVICE · THE DESK READS
  THE MARKS, IT DOES NOT MAKE THEM`.
- **Model and transport.** Gemini when `GEMINI_API_KEY` is set (`gemini-2.5-flash` by
  default, over `streamGenerateContent?alt=sse` with the project's `httpx`, no SDK), else
  Claude when `ANTHROPIC_API_KEY` is set (`claude-opus-5-5`, effort `low`, server-side
  refusal fallbacks on). `DESK_MODEL` overrides either. The same system prompt and the same
  brief go to both. A refusal or safety block is shown as `The desk declined this question.`
  `POST /api/filings/<id>/desk` streams `text/plain` as the answer is written; the browser
  renders it in serif paragraphs, with `THE DESK IS READING THE REDLINE…` while it waits (no
  spinners). Up to 8 prior exchanges travel with each question.
- **Off without a key.** `GET /api/desk` reports `{available, provider, model}`; with neither
  key the route is 503 and the pane reads `THE DESK IS OFFLINE · NO API KEY CONFIGURED ON
  THIS SERVER`. The Anthropic SDK is imported on first use only.
- **What does not change.** Severity, the ledes, the counts, the previews and the redline are
  rule-based as before; the desk never writes into them. No accounts: the profile is the
  browser's. No alerts.
- **Layout (same change):** the redline's text no longer stops at 68ch; it fills the page with
  the 200 px note gutter at its right, and from 1280 px the desk takes the right third
  (`minmax(40ch, 30%)`) on the darker paper with the 3 px accent rule, sticky. Narrower, the
  desk follows the text.

## Consequences
- A new dependency (`anthropic==2.17.0`, used only on the Claude path) and a new environment
  variable on Render (`GEMINI_API_KEY`, Adam's choice on 2026-12-03; or `ANTHROPIC_API_KEY`;
  optional `DESK_MODEL`). Each question costs tokens: roughly the brief
  (up to ~7k tokens) plus the answer.
- The desk can be wrong in ways the rules cannot: it is a reading of the brief, labelled as
  such. The brief it read is reproducible from the redline JSON, so a wrong answer can be
  traced to its input.
- Tests: `backend/tests/unit/test_desk.py` (brief, validation, conversation shape, the route
  with a fake client), `frontend/tests/unit/desk.test.ts`.
