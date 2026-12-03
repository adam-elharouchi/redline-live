// The desk (ADR-0009): beside the redline, the reader states a position and a risk tolerance,
// asks about this filing, and the answer is written in from the filing's changes alone.
// Set like the rest of the page: mono for the controls, serif for the words. No chat bubbles.
import { useEffect, useRef, useState } from "react";

import { ApiError } from "../lib/api";
import {
  askDesk,
  fetchDeskStatus,
  loadProfile,
  paragraphsOf,
  POSITIONS,
  PROMPTS,
  RISKS,
  saveProfile,
  type DeskStatus,
  type Position,
  type Profile,
  type Risk,
} from "../lib/desk";

export interface DeskProps {
  filingId: number;
  ticker: string;
  company: string;
}

interface Exchange {
  question: string;
  answer: string;
  done: boolean;
  error: string | null;
}

export function Desk({ filingId, ticker, company }: DeskProps) {
  const [status, setStatus] = useState<DeskStatus | null>(null);
  const [profile, setProfile] = useState<Profile>(loadProfile);
  const [question, setQuestion] = useState("");
  const [exchanges, setExchanges] = useState<Exchange[]>([]);
  const abortRef = useRef<AbortController | null>(null);
  const endRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    let alive = true;
    fetchDeskStatus()
      .then((s) => {
        if (alive) setStatus(s);
      })
      .catch(() => {
        if (alive) setStatus({ available: false, model: "" });
      });
    return () => {
      alive = false;
      abortRef.current?.abort();
    };
  }, []);

  const writing = exchanges.some((e) => !e.done);
  const offline = status !== null && !status.available;

  const setPosition = (position: Position) => {
    const next = { ...profile, position };
    setProfile(next);
    saveProfile(next);
  };
  const setRisk = (risk: Risk) => {
    const next = { ...profile, risk };
    setProfile(next);
    saveProfile(next);
  };

  const ask = (q: string) => {
    const text = q.trim();
    if (text === "" || writing || offline) return;
    const history = exchanges
      .filter((e) => e.done && e.error === null)
      .flatMap((e) => [
        { role: "user" as const, content: e.question },
        { role: "assistant" as const, content: e.answer },
      ]);
    const index = exchanges.length;
    setExchanges((xs) => [...xs, { question: text, answer: "", done: false, error: null }]);
    setQuestion("");
    const controller = new AbortController();
    abortRef.current = controller;
    const patch = (f: (e: Exchange) => Exchange) => {
      setExchanges((xs) => xs.map((e, i) => (i === index ? f(e) : e)));
    };
    askDesk(
      filingId,
      profile,
      history,
      text,
      (chunk) => {
        patch((e) => ({ ...e, answer: e.answer + chunk }));
      },
      controller.signal,
    )
      .then(() => {
        patch((e) => ({ ...e, done: true }));
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        const message =
          err instanceof ApiError
            ? err.message
            : "The desk did not answer. Check the connection and ask again.";
        patch((e) => ({ ...e, done: true, error: message }));
      });
  };

  useEffect(() => {
    if (exchanges.length > 0) endRef.current?.scrollIntoView({ block: "nearest" });
  }, [exchanges]);

  return (
    <aside className="desk" aria-label="The desk" data-shot="desk">
      <header className="desk__head">
        <h2 className="desk__title">THE DESK</h2>
        <p className="desk__sub">
          ASK ABOUT {ticker}
          {"'"}S REDLINE · ANSWERS FROM THE FILING{"'"}S CHANGES ONLY
        </p>
      </header>

      <div className="desk__profile" role="group" aria-label="Your position and risk tolerance">
        <div className="desk__field">
          <span className="desk__label">MY POSITION</span>
          <div className="desk__choices" role="radiogroup" aria-label="Position">
            {POSITIONS.map((p) => (
              <button
                key={p}
                type="button"
                role="radio"
                aria-checked={profile.position === p}
                className={`desk__choice${profile.position === p ? " desk__choice--on" : ""}`}
                onClick={() => {
                  setPosition(p);
                }}
              >
                {p.toUpperCase()}
              </button>
            ))}
          </div>
        </div>
        <div className="desk__field">
          <span className="desk__label">RISK TOLERANCE</span>
          <div className="desk__choices" role="radiogroup" aria-label="Risk tolerance">
            {RISKS.map((r) => (
              <button
                key={r}
                type="button"
                role="radio"
                aria-checked={profile.risk === r}
                className={`desk__choice${profile.risk === r ? " desk__choice--on" : ""}`}
                onClick={() => {
                  setRisk(r);
                }}
              >
                {r.toUpperCase()}
              </button>
            ))}
          </div>
        </div>
      </div>

      {offline && (
        <p className="desk__offline">THE DESK IS OFFLINE · NO API KEY CONFIGURED ON THIS SERVER</p>
      )}

      {exchanges.length === 0 && !offline && (
        <ul className="desk__prompts" aria-label="Questions to start with">
          {PROMPTS[profile.position].map((p) => (
            <li key={p}>
              <button
                type="button"
                className="desk__prompt"
                onClick={() => {
                  ask(p);
                }}
              >
                {p}
              </button>
            </li>
          ))}
        </ul>
      )}

      <ol className="desk__thread" aria-live="polite">
        {exchanges.map((e, i) => (
          <li key={i} className="desk__exchange">
            <p className="desk__q">{e.question}</p>
            {e.error !== null ? (
              <p className="desk__error">{e.error}</p>
            ) : (
              <div className="desk__a">
                {paragraphsOf(e.answer).map((p, j) => (
                  <p key={j}>{p}</p>
                ))}
                {!e.done && (
                  <p className="desk__writing">
                    {e.answer === "" ? "THE DESK IS READING THE REDLINE…" : "WRITING…"}
                  </p>
                )}
              </div>
            )}
          </li>
        ))}
        <div ref={endRef} />
      </ol>

      <form
        className="desk__ask"
        onSubmit={(ev) => {
          ev.preventDefault();
          ask(question);
        }}
      >
        <label className="desk__label" htmlFor="desk-question">
          ASK THE DESK
        </label>
        <textarea
          id="desk-question"
          className="desk__input"
          rows={3}
          maxLength={1500}
          value={question}
          disabled={offline}
          placeholder={`What in ${company}'s redline should I weigh?`}
          onChange={(ev) => {
            setQuestion(ev.target.value);
          }}
          onKeyDown={(ev) => {
            if (ev.key === "Enter" && !ev.shiftKey) {
              ev.preventDefault();
              ask(question);
            }
          }}
        />
        <div className="desk__row">
          <button
            type="submit"
            className="desk__send"
            disabled={offline || writing || question.trim() === ""}
          >
            {writing ? "WRITING…" : "ASK →"}
          </button>
          {exchanges.length > 0 && !writing && (
            <button
              type="button"
              className="desk__clear"
              onClick={() => {
                setExchanges([]);
              }}
            >
              CLEAR
            </button>
          )}
        </div>
      </form>
      <p className="desk__foot">
        NOT INVESTMENT ADVICE · THE DESK READS THE MARKS, IT DOES NOT MAKE THEM · SEVERITY STAYS
        RULE-BASED
      </p>
    </aside>
  );
}
