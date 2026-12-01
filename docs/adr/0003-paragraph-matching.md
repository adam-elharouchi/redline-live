# ADR-0003: Two-level matching (risk blocks, then paragraphs) with word-set overlap and one-to-many assignment

- **Status:** Accepted (threshold pending the sweep below)
- **Date:** 2026-11-30
- **Author:** Adam El Harouchi (drafted by Claude from the design review; Adam to rewrite)
- **DESIGN.md section:** §6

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

**Threshold:** **0.5, provisional** *(Claude-chosen, approved 2026-11-30)*. TODO(data): confirm with the sweep below. If the sweep favors another value, the sweep wins and this ADR is updated.
1. In 1–2 fixture pairs, hand-label which paragraphs are truly the same one.
2. Run the matcher at 0.3, 0.4, …, 0.9 and record false matches and missed matches at each.
3. Pick the value whose errors fall on the "miss" side (ADR-0004).
4. Paste the table here.

| Threshold | False matches | Missed matches |
|---|---|---|
| 0.3 | | |
| … | | |
| 0.9 | | |

## Consequences
- What gets easier: splits and merges inside a risk don't produce false NEW RISK tags; cost is ~3,300 comparisons per filing (~40,000 in the fallback), well under 1 s with word sets built once.
- What gets harder: the biggest piece of code in §6; heading detection quality now matters for matching too.
- What we're explicitly accepting as a risk: a new paragraph made mostly of boilerplate can be absorbed as "modified"; renamed blocks with low heading similarity become REMOVED + NEW RISK.

## How we'd know this was wrong
On the 3 hand-checked filing pairs (Definition of done), more than 1 in 10 tagged changes is false or wrongly paired. Or the threshold sweep shows no value with acceptable false-match counts. If the two-level matcher isn't working by Thursday, §13 allows falling back to single-level paragraph matching.
