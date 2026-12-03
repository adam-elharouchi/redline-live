# Severity rules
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
**Drafted by Claude at Adam's request (2026-12-02); Adam to spot-check.** Every quote is verbatim from the committed fixture filings (`backend/tests/fixtures/filings/`), FY2024 10-K ("prior") vs FY2025 10-K ("current"). A script searched all 10 pairs for candidates; each example below was then confirmed by reading both years in full. *Expected* is what the rules in this file must produce, not what the code currently does. Quotes show the changed sentence; the U8 tests use the full paragraphs or blocks, found by the "Locate" text.

| # | Tag | Ticker | Before (prior) | After (current) | Expected | Locate (start of risk heading) |
|---|---|---|---|---|---|---|
| 1 | NEW RISK | NVDA | *(no such risk; probes "counterparty risk" and "long-term capacity" don't occur anywhere in the prior Item 1A)* | "Commercial arrangements expose us to counterparty risks. We have entered and may in the future enter into commercial arrangements, including long-term capacity purchase obligations and financial guarantees…" | NEW RISK (whole unmatched block, 1 paragraph) | "Commercial arrangements expose us to counterparty risks" |
| 2 | NEW RISK | CRL | *(no such risk; "strategic alternatives" doesn't occur in the prior Item 1A)* | "Our review of potential strategic alternatives may not result in an executed or consummated transaction or other strategic alternative, and the process of reviewing strategic alternatives or the outcome could adversely affect our business." | NEW RISK (whole unmatched block, 3 paragraphs) | "Our review of potential strategic alternatives" |
| 3 | REMOVED | MELI | "We may require additional capital in the future, and this additional capital may not be available on acceptable terms or at all" | *(gone; "additional capital" and "raise additional" don't occur in the current Item 1A)* | REMOVED (whole unmatched block) | "We may require additional capital in the future" |
| 4 | REMOVED | WTW | "Our ability to successfully manage ongoing organizational changes could impact our business results and may involve significant or evolving costs and/or disruption…" | *(gone; "organizational changes" and "transformation" don't occur in the current Item 1A)* | REMOVED (whole unmatched block) | "Our ability to successfully manage ongoing organizational changes" |
| 5 | SOFTENED | TRMB | "In addition, to increase revenues, we **will** be required to increase the size and productivity of our sales and channel management groups. Competition for qualified employees in our major locations **is** intense." | "In addition, to increase revenues, we **may** be required to increase the size and productivity of our sales and channel management groups. Competition for qualified employees in our major locations **can be** intense." | SOFTENED: "will" → "can" (5 → 3). The paragraph has two edits (will → may, is → can be); the rule compares the *strongest* modal on each side, and "can" (3) outranks "may" (2). Corrected 2026-12-02 from "will" → "may" after U8 ran the rule; the tag was never in doubt. | "If we are unable to attract and retain qualified personnel". In the prior filing a page break ("15 Table of Contents") falls mid-sentence; the paragraph unit re-joins it. |
| 6 | SOFTENED | WTW | "…our business, results of operations and financial condition **would** be materially harmed." | "…our business, results of operations and financial condition **could** be materially harmed." (the same paragraph also adds "without appropriate adaptation of our business") | SOFTENED: "would" → "could" (4 → 3) | "Our business will be negatively affected if we are not able to anticipate and keep pace with rapid changes in government laws or regulations" |
| 7 | STRENGTHENED | ZETA | "…or issue additional shares of our Class A Common Stock, which **could** dilute current stockholders' holdings in our company." | "…or issue additional shares of our Class A Common Stock, which **would** dilute current stockholders' holdings in our company." (also inserts "including in connection with the recent acquisition of Marigold's Enterprise Business") | STRENGTHENED: "could" → "would" (3 → 4) | "Acquisitions or strategic investments could be difficult to identify and integrate" |
| 8 | STRENGTHENED | TRMB | "Such competition **has in the past resulted, and in the future may result**, in price reductions, reduced margins, or loss of market share…" | "Such competition **can result** in price reductions, reduced margins, or loss of market share…" | STRENGTHENED by the rule: deleted "may" (2), inserted "can" (3). **See note A.** | "We face substantial competition in our markets" |
| 9 | REWORDED | UHS | "…which has moderated the rate of increase experienced **during 2024 and 2023**." | "…which has moderated the rate of increase experienced **during the past several years**." | REWORDED (no modal change) | "Continued increase in hospital based physician expenses" |
| 10 | REWORDED | UHS | "Texas: We own 7 inpatient acute care hospitals, **13** free-standing emergency departments, **1** acute outpatient center and 20 inpatient behavioral healthcare facilities as listed in Item 2. Properties. On a combined basis, these facilities contributed **16% and 17%** of our consolidated net revenues during **2024 and 2023, respectively**." | "Texas: We own 7 inpatient acute care hospitals, **16** free-standing emergency departments, **2** acute outpatient centers and 20 inpatient behavioral healthcare facilities and **14 behavioral healthcare outpatient facilities** as listed in Item 2. Properties. On a combined basis, these facilities contributed **16%** of our consolidated net revenues during **each of 2025 and 2024**." | REWORDED (numbers and wording, no modal change) | "A significant portion of our revenue is produced by facilities located in Texas, Nevada and California" |

### What the search found (evidence for ADR-0004)
- **Modal changes are rare.** Across all 10 fixture pairs (3,387 paragraphs), the ladder fires on only 9 matched paragraphs: 7 SOFTENED, 2 STRENGTHENED. Most year-over-year edits are numbers, dates and added sentences, which the rules tag REWORDED. So the SOFTENED and STRENGTHENED counts in the feed will usually be small.
- **Note A: the ladder and a reader can disagree (#8).** TRMB dropped the admission that competition *has already* cut prices and kept only "can result". The ladder sees may → can and says STRENGTHENED; a credit analyst could read it as softer, because a stated fact became a possibility. This is the kind of miss ADR-0004 accepts, and the first real data point for its "How we'd know this was wrong".
- **Tense changes look like softening.** ALKS changed "is … will" to "was … would", describing a past event. The ladder reads will → would as SOFTENED. It wasn't used as an example, but it's a known false SOFTENED, consistent with the accepted risk of negation and tense not being parsed.
