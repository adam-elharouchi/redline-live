# ADR-NNNN: <decision in one line>

- **Status:** Proposed | Accepted | Superseded by ADR-NNNN
- **Date:** YYYY-MM-DD
- **Author:** Adam El Harouchi
- **DESIGN.md section:** §N

## Context
What problem forces a decision now? What constraints apply (rate limits, free tier, Friday deadline)? 3–6 sentences.

## Options considered
### Option A: <name>
- How it works:
- Pros:
- Cons:
- Cost (money / hours this week):

### Option B: <name>
- How it works:
- Pros:
- Cons:
- Cost (money / hours this week):

### Option C: <name> (optional)

## Decision
We chose **Option X** because… (tie the reason to the constraints above, not to taste)

## Consequences
- What gets easier:
- What gets harder:
- What we're explicitly accepting as a risk:

## How we'd know this was wrong
The concrete signal (metric, failure, cost) that would make us revisit this decision.

---

### ADRs expected this week
| # | Decision |
|---|---|
| 0001 | Where the job queue lives and the delivery guarantee (§4) |
| 0002 | Hosting layout for poller, worker, API/SSE, frontend, DB (§10) |
| 0003 | Paragraph matching algorithm and similarity threshold (§6) |
| 0004 | Severity rules: which error to minimize (§7) |
| 0005 | SSE vs WebSockets vs polling, and the reconnect strategy (§8) — optional |
