# Severity rules

> **Drafting note:** drafted by Claude from the 2026-11-30 design review (DESIGN.md §7, ADR-0004). Adam owns these rules (CLAUDE.md) and must rewrite, confirm the ladder, and add the 10 real examples before this file is done. No LLM is used anywhere in severity.

## Inputs
For each filing, the §6 matcher produces:
- matched **risk blocks** and unmatched blocks (this year or last year);
- inside each matched block, matched paragraphs (one-to-many) and unmatched paragraphs;
- for each matched paragraph, word-level **inserted** and **deleted** tokens (normalized quotes, dashes, whitespace).

Rules only look at those inserted/deleted tokens, never the whole paragraph.

## Tags

| Tag | Exact rule |
|---|---|
| **NEW RISK** | A whole risk block in this year's filing with no matching block in last year's |
| **REMOVED** | A whole risk block in last year's filing with no matching block in this year's |
| **SOFTENED** | A matched paragraph whose strongest modal in the inserted words ranks **lower** on the ladder than the strongest modal in the deleted words |
| **STRENGTHENED** | Same comparison, inserted modal ranks **higher** |
| **REWORDED** | A matched paragraph with text changes but no modal change; **or** an unmatched paragraph or bullet inside a matched block |
| *(unchanged)* | Identical after normalization; no tag, no mark |

**MOVED** is a margin note (block position changed by more than N, DESIGN.md §6.4), not a tag, and isn't counted in the CHANGES summary.

## Modal ladder
Strongest to weakest *(Claude-chosen, approved 2026-11-30)*. The order of "could" over "may" is fixed by CLAUDE.md's example `SOFTENED: "could" → "may"`.

| Rank | Words |
|---|---|
| 5 | will, shall |
| 4 | would |
| 3 | could, can |
| 2 | may |
| 1 | might |

- Compare the highest-ranked modal among **deleted** tokens with the highest-ranked among **inserted** tokens.
- If only one side has a modal, there's no ladder comparison, so the paragraph is REWORDED.
- Margin note format: `SOFTENED: "<old modal>" → "<new modal>"`, and the same for STRENGTHENED.

## Known limitations (accepted in ADR-0004)
- Intensifier changes ("materially", "significantly" added or dropped) are tagged REWORDED.
- Negation isn't parsed: "may not" is ranked as "may", so direction can flip.
- Hedges ("we believe", "in some cases") and quantities ("10%" → "15%") are ignored.
- A new risk added as a paragraph inside an existing block is REWORDED, not NEW RISK.

## Feed summary
CHANGES column *(Claude-chosen, approved)*:
- Shows **ADDED** (= NEW RISK), **REMOVED**, **SOFTENED** and **STRENGTHENED**, in that order, omitting zero counts, e.g. `6 ADDED · 2 REMOVED · 11 SOFTENED`.
- **REWORDED** is left out of the feed (it means "no meaningful change," and showing it would add noise, against ADR-0004). It appears only in the redline's summary strip.
- If none of the four feed tags occur → `NO MATERIAL CHANGES`.

## Real examples (required; these become unit tests U8)
TODO(data): 2 real before/after examples per tag, quoted from the fixture filing pairs (ticker, filing year, the two texts, expected tag). Don't invent examples. If you can't find a real SOFTENED that the ladder catches, write that down; it's evidence for ADR-0004's "How we'd know this was wrong."

| Tag | Ticker / years | Before | After | Expected |
|---|---|---|---|---|
| NEW RISK | | | | |
| NEW RISK | | | | |
| REMOVED | | | | |
| REMOVED | | | | |
| SOFTENED | | | | |
| SOFTENED | | | | |
| STRENGTHENED | | | | |
| STRENGTHENED | | | | |
| REWORDED | | | | |
| REWORDED | | | | |
