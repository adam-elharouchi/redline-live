# LinkedIn post (draft for Adam to edit)

Drafted 2026-12-03 by Claude for the Definition of done; Adam posts it after recording docs/demo.gif.

---

I built Redline Live this week: it watches SEC EDGAR for a watchlist of 12 companies and, within 20 minutes of a 10-K being accepted, shows which risk disclosures changed since last year, as a lawyer's redline with margin notes.

Live: https://redline-live.onrender.com (the demo replays 2026-02-25 at 60×: five 10-Ks land in about 80 seconds)
Code and design docs: https://github.com/adam-elharouchi/redline-live

What it does:
• Polls EDGAR every 15 minutes under the SEC's fair-access rules (real User-Agent, under 5 requests per second, every document fetched once).
• Extracts Item 1A, matches risk blocks and paragraphs across years, and marks word-level insertions and deletions.
• Tags each change with fixed rules, no model: NEW RISK, REMOVED, SOFTENED ("will" → "can"), STRENGTHENED, REWORDED. The rules are tuned to minimize false alarms, because a wrong tag that moves a portfolio is worse than a quiet one.
• Streams updates to the browser over Server-Sent Events; a dropped connection resumes without missing an event.

How it was built: a design doc approved section by section before any code, 7 architecture decision records, 131 backend tests including real crash-recovery and double-poll checks, a parser eval that fails CI under 9/10, and one deliberate scope cut on Tuesday to make Friday. Postgres is the job queue; one free Render instance runs the API, the poller and the worker.

Written with Claude Code acting as design reviewer and pair: it asked the questions, I made the calls, and every decision is in the repo.

Known limits are in the README. Feedback from anyone who reads 10-Ks for a living is very welcome.

#fintech #sec #edgar #python #react #postgres #claudecode
