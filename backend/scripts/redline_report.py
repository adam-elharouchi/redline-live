"""Readable redline of a fixture pair, for the hand check (Definition of done).

    python scripts/redline_report.py UHS WTW TRMB

Writes tests/eval/redlines/<TICKER>.txt and prints it. Unchanged paragraphs are left out;
changed ones show the word marks as [-deleted-] {+inserted+} with the §7 tag and margin
note. Offline: committed fixtures only.
"""

from __future__ import annotations

import json
import sys
import textwrap

from redline.config import BACKEND_DIR
from redline.diff.redline import Redline, RedlineParagraph, build_redline

FIXTURES = BACKEND_DIR / "tests" / "fixtures"
OUT_DIR = BACKEND_DIR / "tests" / "eval" / "redlines"
WIDTH = 100


def marks(p: RedlineParagraph) -> str:
    parts = []
    for s in p.spans:
        if s.op == "equal":
            parts.append(s.text)
        elif s.op == "delete":
            parts.append(f"[-{s.text}-]")
        else:
            parts.append(f"{{+{s.text}+}}")
    return " ".join(parts)


def wrap(text: str, indent: str = "      ") -> str:
    return textwrap.fill(text, WIDTH, initial_indent=indent, subsequent_indent=indent)


def ref(p: RedlineParagraph) -> str:
    old = f"P{p.old_index + 1}" if p.old_index is not None else "—"
    new = ",".join(f"C{j + 1}" for j in p.new_indexes) or "—"
    return f"{old} → {new}"


def report(ticker: str, rl: Redline, prior_date: str, current_date: str) -> str:
    c = rl.counts
    lines = [
        f"{ticker}: Item 1A redline, {prior_date} (prior, P) → {current_date} (current, C)",
        f"CHANGES: {rl.summary}",
        f"counts: {c['added']} NEW RISK · {c['removed']} REMOVED · {c['softened']} SOFTENED · "
        f"{c['strengthened']} STRENGTHENED · {c['reworded']} REWORDED "
        f"(threshold {rl.threshold}; unchanged paragraphs not shown)",
        "",
        "Check: is every NEW RISK / REMOVED block really new / gone? Is every SOFTENED / "
        "STRENGTHENED a real change in modal strength? Are the pairings (P → C) right?",
        "",
    ]
    for b in rl.blocks:
        changed = [p for p in b.paragraphs if p.tag is not None or b.tag is not None]
        if not changed:
            continue
        head = b.heading or "(no heading)"
        tag = f" ** {b.tag} **" if b.tag else ""
        moved = "  [MOVED]" if b.moved else ""
        lines.append("=" * WIDTH)
        lines.append(f"BLOCK{tag}{moved}  (old #{b.old_index}, new #{b.new_index})")
        lines.append(wrap(head, "  "))
        for p in b.paragraphs:
            if b.tag is not None:
                # whole block added / removed: show the paragraphs plainly
                lines.append(f"    {ref(p)} [{p.kind}]")
                lines.append(wrap(p.text))
                continue
            if p.tag is None:
                continue
            note = f"  — {p.note}" if p.note else ""
            lines.append(f"    {ref(p)} [{p.kind}] {p.tag}{note}")
            lines.append(wrap(marks(p)))
        lines.append("")
    return "\n".join(lines)


def main(tickers: list[str]) -> int:
    manifest = {e["ticker"]: e for e in json.loads((FIXTURES / "manifest.json").read_text())}
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for t in tickers:
        e = manifest[t]
        rl = build_redline(
            (FIXTURES / "filings" / e["prior"]["file"]).read_bytes(),
            (FIXTURES / "filings" / e["current"]["file"]).read_bytes(),
        )
        text = report(t, rl, e["prior"]["filing_date"], e["current"]["filing_date"])
        (OUT_DIR / f"{t}.txt").write_text(text + "\n")
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or ["UHS", "WTW", "TRMB"]))
