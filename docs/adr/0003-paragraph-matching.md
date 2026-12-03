# ADR-0003: Two-level matching (risk blocks, then paragraphs) with word-set overlap and one-to-many assignment

- **Status:** Accepted 
- **Date:** 2026-11-30
- **Author:** Adam El Harouchi
-  **DESIGN.md section:** §6

## Context
The redline must say which Item 1A paragraphs were added, removed or modified versus last year. Companies split, merge, reorder and lightly reword paragraphs every year. The user (a credit/risk analyst) loses trust after a **false** tag (§1.2), and severity is rule-based, with no LLM or embeddings (CLAUDE.md). Matching has to be lexical and deterministic, and fast enough to stay well inside the 20-minute target.

## Options considered
### Unit
- **A. Paragraph only.** Simple and fine-grained, but every split creates a false NEW RISK and every merge a false REMOVED.
- **B. Sentence.** Robust to restructuring, but ~2,000 units per filing, generic sentences cause false matches, and the redline has to rebuild paragraphs for display.
- **C. Two levels.** Match risk blocks (heading to heading) by similarity, then paragraphs only inside matched blocks. Most accurate tags; two passes, needs a fallback when there are no headings.

### Similarity (after exact-hash matching)
- **Word-set overlap (Jaccard).** A few lines of code; boilerplate risk language can create false matches; short bullets swing.
- **`difflib` sequence ratio.** Order-aware; slow on long text; reordered sentences score low.
- **Hand-written TF-IDF cosine.** Boilerplate counts less; most code; you have to choose what corpus the weights come from.

### Assignment when several pairs are above the threshold
- **Greedy one-to-one.** Every split yields a false NEW RISK.
- **Greedy + containment check.** Fewer false tags; another threshold; can hide a boilerplate-heavy new risk.
- **One-to-many.** Splits handled naturally; can absorb a genuinely new paragraph.

## Decision
We chose **two levels + word-set overlap + one-to-many**:
- Two levels and one-to-many both minimize false NEW RISK/REMOVED tags, the error the user tolerates least (ADR-0004).
- Word-set overlap is the cheapest lexical measure to build and test in the time we have.
- Fallback: a filing with no bold risk headings is treated as one block.
- MOVED (position change > N) is a margin note only.
- Word-level marks: `difflib` on normalized word tokens; in a one-to-many match, the old paragraph is diffed against the new ones joined in order.

**Threshold: 0.5** *(confirmed by the sweep, Adam's pick 2026-12-02; both levels use the same value)*.

### Sweep (2026-12-02, `backend/scripts/threshold_sweep.py`)
Labels: UHS FY2024 vs FY2025 Item 1A (`tests/eval/matches.json`): 63 identical pairs + 24 hand pairs = 87 truth pairs, 1 removed and 4 new paragraphs. One pair was labeled (AVY lists exist but are unlabeled).

| Threshold | False matches | Missed matches | False / missed with the block level held at 0.3 |
|---|---|---|---|
| 0.3 | 6 | 1 | 6 / 1 |
| 0.4 | 6 | 2 | 6 / 2 |
| **0.5** | **6** | **2** | 6 / 2 |
| 0.6 | 6 | 4 | 6 / 4 |
| 0.7 | 2 | 8 | 2 / 4 |
| 0.8 | 0 | 19 | 0 / 8 |
| 0.9 | 0 | 33 | 0 / 16 |

What the errors are:
- The 6 false matches at 0.3–0.6 are one cluster: UHS's "Texas: We own 7 hospitals…", "Nevada: We own 10…", "California: We own 5…" paragraphs share a sentence template and differ in numbers. True pairs score 0.81–0.87, cross pairs 0.61–0.72, so one-to-many keeps them all. This is the §6.3 accepted risk (template text absorbed as "modified"), and it would take a threshold above 0.72 to remove it, at the cost of missing real reworded paragraphs (P6, P9 score 0.51).
- The 2 misses at 0.5 are unreachable by any threshold: a split whose second half shares 36% of the words (P21→C23), and a merge of a 6-word lead-in into a long paragraph (P54→C56, Jaccard 0.03). Merges in that direction are a limitation of one-to-many from old to new.
- From 0.7 up, half of the misses are *blocks* failing to match (the paragraphs inside score 0.91–1.0), which is why the "blocks held at 0.3" column halves them. At 0.5 the block threshold makes no difference, so both levels use one value.
- Data point, not a decision: 4 of the 6 false matches would disappear under a "keep only the best match once an old paragraph has a strong one" assignment rule. That is an assignment change, not a threshold change, and is left for the hand check (Definition of done) to justify or not.

## Consequences
- What gets easier: splits and merges inside a risk don't produce false NEW RISK tags; cost is ~3,300 comparisons per filing (~40,000 in the fallback), well under 1 s with word sets built once.
- What gets harder: the biggest piece of code in §6; heading detection quality now matters for matching too.
- What we're explicitly accepting as a risk: a new paragraph made mostly of boilerplate can be absorbed as "modified"; renamed blocks with low heading similarity become REMOVED + NEW RISK.

## How we'd know this was wrong
On the 3 hand-checked filing pairs (Definition of done), more than 1 in 10 tagged changes is false or wrongly paired. Or the threshold sweep shows no value with acceptable false-match counts. If the two-level matcher isn't working by Thursday, §13 allows falling back to single-level paragraph matching.
