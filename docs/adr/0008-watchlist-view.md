# ADR-0008: The default view is the watchlist, not a bare event feed

- **Status:** Accepted
- **Date:** 2026-12-03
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
The default view at `/` (and `/?replay=<id>`) is a **watchlist**: one row per watched company,
`TICKER · COMPANY · LATEST 10-K · STATUS · CHANGES VS PRIOR 10-K`, companies that have filed in
this view first (newest first), the rest after in ticker order with `NO 10-K YET`.

- **Wide screens (≥ 1024 px):** a preview pane sits beside the list, sticky under the bar.
  Hovering or focusing a row fills it with that company's latest filing: `10-K · FILED …`,
  `vs 10-K …` and the counts, then the strongest changes, one per `NEW RISK` / `REMOVED` block
  and per `SOFTENED` / `STRENGTHENED` paragraph (at most 6, `+N MORE IN THE REDLINE`), in the
  marks' own colours. With nothing hovered it shows the newest READY filing. Clicking a READY
  row opens the redline.
- **Narrow screens:** no pane; tapping a row opens the same preview under it, with
  `OPEN THE FULL REDLINE →`. The ticker link still opens the redline in one tap.
- **Data:** `GET /api/feed` now also returns `companies: [{ticker, name}]`;
  `GET /api/filings/<id>/preview` returns the preview lines (`api/preview.py`, pure, unit
  tested) so a hover fetches ~2 KB instead of the 110–200 KB redline. The SSE stream and the
  reducer are unchanged: the roster is derived from the same rows (`lib/roster.ts`), so a
  filing arriving live still flashes its company's row and its status still updates in place.
- **What stays:** the design tokens, the status bar, the replay banner and the rule that replay
  rows never appear as live. The BANNED list stands: no cards, tiles, charts or red/green
  trading styling. The preview says what changed in the filing's own words; it gives no advice.

## Consequences
- The empty live view is no longer empty: twelve rows of `NO 10-K YET` under a one-line note.
- CLAUDE.md's "Feed" layout bullet is superseded by this ADR; the screenshot loop gains a
  `preview` shot (hover on wide, tap on narrow).
- REWORDED changes are not previewed (a reworded sentence is not a change in meaning); they
  remain in the counts and in the redline.
