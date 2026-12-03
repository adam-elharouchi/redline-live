// Two routes: the feed at "/" (with ?replay=<run_id> and ?empty=1) and the redline at
// "/filings/<id>". Hand-rolled on the History API: no router library (CLAUDE.md stack).
import { useEffect, useState } from "react";

const CHANGE = "redline:navigate";

export interface Route {
  path: string;
  query: URLSearchParams;
  /** Filing id when the path is /filings/<id>. */
  filingId: number | null;
  /** Replay run id when the query carries ?replay=<id>. */
  replayRunId: number | null;
}

function parse(): Route {
  const { pathname, search } = window.location;
  const query = new URLSearchParams(search);
  const m = /^\/filings\/(\d+)$/.exec(pathname);
  const replay = query.get("replay");
  return {
    path: pathname,
    query,
    filingId: m?.[1] === undefined ? null : Number(m[1]),
    replayRunId: replay !== null && /^\d+$/.test(replay) ? Number(replay) : null,
  };
}

export function navigate(href: string): void {
  window.history.pushState(null, "", href);
  window.dispatchEvent(new Event(CHANGE));
}

export function useRoute(): Route {
  const [route, setRoute] = useState<Route>(parse);
  useEffect(() => {
    const update = () => {
      setRoute(parse());
    };
    window.addEventListener("popstate", update);
    window.addEventListener(CHANGE, update);
    return () => {
      window.removeEventListener("popstate", update);
      window.removeEventListener(CHANGE, update);
    };
  }, []);
  return route;
}

/** Keeps ?replay=<id> on internal links so a replay viewer never falls into the live view. */
export function withView(path: string, replayRunId: number | null): string {
  return replayRunId === null ? path : `${path}?replay=${String(replayRunId)}`;
}
