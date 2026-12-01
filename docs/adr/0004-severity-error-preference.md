# ADR-0004: Minimize false alarms; accept missed changes

- **Status:** Accepted
- **Date:** 2026-11-30
- **Author:** Adam El Harouchi (drafted by Claude from the design review; Adam to rewrite)
- **DESIGN.md section:** §7 (also §1.2, §6.3)

## Context
Every rule-based tagger makes two kinds of error: a **false alarm** (a NEW RISK or SOFTENED tag on something that didn't meaningfully change) and a **miss** (a real new risk or softening tagged REWORDED or absorbed as "modified"). The user is a credit/risk analyst. In §1.2 Adam defined the trust-breaking failure as wrong information that leads to an unnecessary, costly portfolio move. Severity must be rule-based (no LLM), and the rules must be built and tested this week.

## Options considered
### Option A: Minimize false alarms
- How it works: conservative rules; only whole unmatched blocks are NEW RISK/REMOVED; a modal ladder only; one-to-many matching.
- Pros: every strong tag the analyst sees is very likely real.
- Cons: some real changes are under-reported.
- Cost: lowest; simplest rules.

### Option B: Minimize misses
- How it works: aggressive rules; any unmatched paragraph is NEW RISK; intensifiers, hedges and quantifiers all count; greedy matching.
- Pros: almost nothing slips through.
- Cons: frequent false tags; the analyst learns to ignore them.
- Cost: a bigger lexicon and more tests.

## Decision
We chose **Option A** because Adam's own definition of the worst failure (§1.2) is a false tag, not a missed one. Decisions that follow from it:
- **§6.3** one-to-many matching (splits don't create NEW RISK);
- **§7.1** NEW RISK/REMOVED only for whole unmatched blocks; an unmatched paragraph inside a matched block is REWORDED;
- **§7.2** modal ladder only.

## Consequences
- What gets easier: tags are explainable with one signal each (`SOFTENED: "could" → "may"`); fewer rules to test.
- What gets harder: the CHANGES counts understate change for some filings, and that has to be explained in the README.
- What we're explicitly accepting as a risk (known misses):
  - a genuinely new risk added as a paragraph or bullet inside an existing block shows as REWORDED;
  - a new paragraph made mostly of boilerplate can be absorbed as "modified";
  - dropping "materially" (or other intensifiers) is tagged REWORDED;
  - a negated modal ("may not") can flip the direction.

## How we'd know this was wrong
On the 3 hand-checked filing pairs, count the real softenings and new risks a careful reader would flag. If the rules miss more than a third of them, or miss one that a credit analyst would clearly act on, revisit Option B for that specific signal (for example, add an intensifier rule).
