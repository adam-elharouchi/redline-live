// Snapshot → stream (DESIGN.md §8.3, ADR-0005):
//   1. GET /api/feed (rows + last_event_id from one transaction);
//   2. open EventSource(/api/stream?after=<last_event_id>);
//   3. every `filing` frame goes through the reducer;
//   4. a drop: the browser's EventSource reconnects by itself and sends Last-Event-ID, so the
//      server replays what was missed; meanwhile the bar reads RECONNECTING… (§8.4);
//   5. `event: reset` (unusable cursor): close, refetch the snapshot, reopen from its id.
import { useEffect, useReducer } from "react";

import { ApiError, fetchFeed, streamUrl } from "./api";
import { type FeedState, initialState, reduce } from "./reducer";
import type { StreamEvent } from "./types";

const RETRY_MS = 5000; // only for a fatal stream (e.g. 4xx): EventSource won't retry those

export function useFeed(replayRunId: number | null): {
  state: FeedState;
  flashDone: (id: number) => void;
} {
  const [state, dispatch] = useReducer(reduce, replayRunId, initialState);

  useEffect(() => {
    let es: EventSource | null = null;
    let timer: ReturnType<typeof setTimeout> | null = null;
    let cancelled = false;

    const open = (after: number) => {
      es = new EventSource(streamUrl(after, replayRunId));
      es.onopen = () => {
        dispatch({ type: "connected" });
      };
      es.onerror = () => {
        dispatch({ type: "disconnected" });
        if (es?.readyState === EventSource.CLOSED) {
          timer = setTimeout(() => void start(), RETRY_MS);
        }
      };
      es.addEventListener("filing", (ev: MessageEvent<string>) => {
        dispatch({ type: "event", event: JSON.parse(ev.data) as StreamEvent });
      });
      es.addEventListener("reset", () => {
        es?.close();
        void start();
      });
    };

    const start = async () => {
      es?.close();
      try {
        const snapshot = await fetchFeed(replayRunId);
        if (cancelled) return;
        dispatch({ type: "snapshot", snapshot });
        open(snapshot.last_event_id);
      } catch (err) {
        if (cancelled) return;
        const message =
          err instanceof ApiError && err.status === 404 && replayRunId !== null
            ? `REPLAY RUN ${String(replayRunId)} NOT FOUND`
            : "FEED UNAVAILABLE";
        dispatch({ type: "error", message });
        dispatch({ type: "disconnected" });
        timer = setTimeout(() => void start(), RETRY_MS);
      }
    };

    void start();
    return () => {
      cancelled = true;
      es?.close();
      if (timer !== null) clearTimeout(timer);
    };
  }, [replayRunId]);

  return {
    state,
    flashDone: (id) => {
      dispatch({ type: "flash_done", id });
    },
  };
}
