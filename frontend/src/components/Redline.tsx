// The redline view: a lawyer's markup of the printed filing (CLAUDE.md anchors). Header line
// `TRMB · 10-K · FILED 2026-02-25 · vs 10-K 2025-04-25`, a summary strip whose counts filter
// to those paragraphs, then the Item 1A text filling the page with margin notes in a 200 px
// gutter, and the desk (ADR-0009) beside it from 1280 px.
import { useState } from "react";

import { navigate, withView } from "../lib/router";
import type { FeedRow, Redline as RedlineJson, Severity } from "../lib/types";
import { Desk } from "./Desk";
import { Paragraph, severityOf } from "./Paragraph";

export interface RedlineProps {
  filing: FeedRow;
  redline: RedlineJson;
  /** ISO filing date of the prior 10-K the diff compares against. */
  priorFiledOn: string | null;
  replayRunId: number | null;
  formatDate: (iso: string) => string;
}

const STRIP: { key: keyof RedlineJson["counts"]; severity: Severity }[] = [
  { key: "added", severity: "NEW RISK" },
  { key: "removed", severity: "REMOVED" },
  { key: "softened", severity: "SOFTENED" },
  { key: "strengthened", severity: "STRENGTHENED" },
  { key: "reworded", severity: "REWORDED" },
];

export function Redline({ filing, redline, priorFiledOn, replayRunId, formatDate }: RedlineProps) {
  const [filter, setFilter] = useState<Severity | null>(null);
  const back = withView("/", replayRunId);

  const blocks = redline.blocks
    .map((b) => ({
      block: b,
      paragraphs:
        filter === null
          ? b.paragraphs
          : b.paragraphs.filter((p) => severityOf(p, b.tag) === filter),
    }))
    .filter((b) => b.paragraphs.length > 0);

  return (
    <article className="redline" data-shot="redline">
      <nav className="redline__nav">
        <a
          href={back}
          onClick={(e) => {
            e.preventDefault();
            navigate(back);
          }}
        >
          ← FEED
        </a>
      </nav>
      <header className="redline__head">
        <h1 className="redline__title">
          {filing.ticker} · {filing.form} · FILED {formatDate(filing.accepted_at)}
          {priorFiledOn !== null && ` · vs ${filing.form} ${formatDate(priorFiledOn)}`}
        </h1>
        <p className="redline__company">{filing.company} · ITEM 1A RISK FACTORS</p>
        <div className="strip" role="toolbar" aria-label="Filter by severity">
          {STRIP.map(({ key, severity }) => {
            const n = redline.counts[key];
            const active = filter === severity;
            return (
              <button
                key={key}
                type="button"
                className={`strip__count${active ? " strip__count--active" : ""}`}
                disabled={n === 0}
                aria-pressed={active}
                onClick={() => {
                  setFilter(active ? null : severity);
                }}
              >
                {String(n)} {severity}
              </button>
            );
          })}
          {filter !== null && (
            <button
              type="button"
              className="strip__clear"
              onClick={() => {
                setFilter(null);
              }}
            >
              SHOW ALL
            </button>
          )}
        </div>
        <p className="legend" aria-label="How to read the marks">
          <span className="legend__item">
            <del>DELETED</del>
          </span>
          <span className="legend__item">
            <ins>INSERTED</ins>
          </span>
          <span className="legend__item legend__item--bar">CHANGED PARAGRAPH</span>
          <span className="legend__item">
            <span className="legend__desk">NOTES IN THE MARGIN</span>
            <span className="legend__mobile">NOTES ABOVE EACH PARAGRAPH</span>
          </span>
          <span className="legend__item">CLICK A COUNT ABOVE TO FILTER</span>
        </p>
      </header>
      <div className="redline__page">
        <div className="redline__body">
          {blocks.map(({ block, paragraphs }, bi) => (
            <section key={bi} className={`block${block.tag !== null ? " block--tagged" : ""}`}>
              {paragraphs.map((p, pi) => (
                <Paragraph key={pi} paragraph={p} blockTag={block.tag} first={pi === 0} />
              ))}
            </section>
          ))}
          {blocks.length === 0 && <p className="redline__none">NO PARAGRAPHS MATCH</p>}
        </div>
        {/* keyed by filing: a new filing is a new conversation */}
        <Desk
          key={filing.id}
          filingId={filing.id}
          ticker={filing.ticker}
          company={filing.company}
        />
      </div>
    </article>
  );
}
