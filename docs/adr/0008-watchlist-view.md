# ADR-0008: The default view is the watchlist, set as a printed wire page

- **Status:** Accepted
- **Date:** 2026-12-03 (amended the same day after Adam's second review: "too basic")
- **Author:** Adam El Harouchi (decision), Claude (write-up)
- **DESIGN.md section:** §9 (frontend), CLAUDE.md "Layout"
- **Precedence:** overrides the CLAUDE.md feed layout and DESIGN.md §9 where they disagree.

## Context
The first deployed feed was a newswire table of filings: `TIME (ET) · TICKER · FORM · STATUS ·
CHANGES`. With no live 10-K yet it was an empty table under a header, and even with rows a
visitor could not tell what the app watches, what a row would lead to, or what "1 ADDED · 3
REMOVED" meant without opening the redline. Adam's review on 2026-12-03: it reads like a
portfolio of unexplained tickers. What he asked for: every watched company listed, hovering one
previews what changed in its latest 10-K, clicking it opens the full redline.

## Decision
The default view at `/` (and `/?replay=<id>`) is a **watchlist set as a printed wire page**:
the data of a newswire, the typography of the redline.

- **Masthead:** the wordmark `Redline` in Source Serif 4 at `--text-xl`, the mode beside it
  (`● LIVE`, `REPLAY · 60× · 2026-02-25`, `RECONNECTING…`), a 2 px ink rule, and a dateline
  under a 1 px rule: `THURSDAY, 3 DECEMBER 2026 · LAST POLL 14:45 ET` on the left,
  `ITEM 1A, 10-K VS PRIOR 10-K · 12 COMPANIES WATCHED` on the right. A replay view's dateline
  reads `THE 10-Ks ACCEPTED ON 2026-02-25, FROM 16:03 ET, AT 60× · NOT LIVE DATA · ← LIVE FEED`.
- **The lead:** the newest filing in this view, at the top: kicker `LATEST · FILED <date>
  <time> ET`, the company name in serif at `--text-lg`, the ticker, its counts set as the
  redline's own marks (`1 ADDED` double-underlined in the insert blue, `3 REMOVED` struck in
  the delete red, `3 STRENGTHENED` / `1 SOFTENED` with the ochre bar; REWORDED stays in the
  redline's strip), and a one-line **lede** in italic serif.
- **Rows:** the other filings in this view, newest first: ticker · name and lede · marks.
- **The lede** is rule-based, never written: `Added: <heading>; <heading> +n · Removed: … ·
  Strengthened: "may" → "can" +n · Softened: …`, assembled in `api/preview.py` from the block
  headings and the modal changes, in that order, clipped at word boundaries (CLAUDE.md: no
  LLM summaries). A filing not yet READY shows its status and arrival time instead.
- **WATCHING block:** the companies with nothing filed in this view, in a three-column block
  under an ink rule: ticker, `DUE ~FEB` (a year after the last 10-K on file, from
  `companies[].last_10k_at` on the snapshot) or `NO 10-K ON FILE`, and the name.
- **Preview pane = the marked galley.** ≥ 1024 px it sits beside the list on the darker paper
  tone with a 3 px red rule, sticky under the masthead; hovering or focusing a filing fills it
  with that company's changes as the sentences themselves: a NEW RISK / REMOVED heading
  marked (double underline / strike) with its first paragraph, a STRENGTHENED / SOFTENED
  sentence with the words struck and inserted, and the reviewer's note under each. The
  excerpts come from `GET /api/filings/<id>/preview` (`items[].spans`, windowed ~70 chars
  before and ~110 after the first mark). With nothing hovered it shows the newest READY
  filing. Clicking a READY filing opens the redline. Narrower: a tap opens the same galley
  under the row, with `READ THE FULL REDLINE →`.
- **Data:** `GET /api/feed` returns `companies: [{ticker, name, last_10k_at}]`; the watchlist
  fetches one ~3 KB preview per READY company for the ledes (at most the watchlist's size),
  and the pane reads the same cache. The SSE stream and the reducer are unchanged: the roster
  is derived from the same rows (`lib/roster.ts`), so a filing arriving live still flashes
  its lead or row and its status still updates in place.
- **What stays:** the tokens, the replay banner and the rule that replay rows never appear as
  live. The BANNED list stands: no cards, tiles, charts, rounded corners or red/green trading
  styling. The one addition to the design system is serif in the feed, for the filing's own
  words (names, ledes, excerpts); data stays mono. The preview says what changed in the
  filing's words; it gives no advice.

## Consequences
- The empty live view is a one-line note over the WATCHING block, with a link to the latest
  finished replay.
- CLAUDE.md's "Feed" and "Status bar" layout bullets are superseded by this ADR; the
  screenshot loop gains a `preview` shot (hover on wide, tap on narrow).
- REWORDED changes are not previewed (a reworded sentence is not a change in meaning); they
  remain in the counts and in the redline.
