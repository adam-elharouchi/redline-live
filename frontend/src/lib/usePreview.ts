// Previews per filing: GET /api/filings/<id>/preview, cached per id for the page's life
// (a READY redline never changes). The watchlist fetches one per READY company for the
// ledes; the pane reads the same cache. A filing that is not READY yet is never fetched.
import { useEffect, useState } from "react";

import { fetchPreview } from "./api";
import type { PreviewResponse } from "./types";

export type PreviewLoad =
  { kind: "loading" } | { kind: "ok"; data: PreviewResponse } | { kind: "error" };

const cache = new Map<number, PreviewLoad>();
const LOADING: PreviewLoad = { kind: "loading" };

function load(id: number, bump: () => void): void {
  const cached = cache.get(id);
  if (cached !== undefined && cached.kind !== "error") return; // an error retries next time
  cache.set(id, LOADING);
  fetchPreview(id).then(
    (data) => {
      cache.set(id, { kind: "ok", data });
      bump();
    },
    () => {
      cache.set(id, { kind: "error" });
      bump();
    },
  );
}

/** The previews for every id given, fetching the ones not cached yet. */
export function usePreviews(ids: number[]): ReadonlyMap<number, PreviewLoad> {
  const [, setTick] = useState(0);
  const key = ids.join(",");
  useEffect(() => {
    let cancelled = false;
    const bump = () => {
      if (!cancelled) setTick((n) => n + 1);
    };
    for (const id of ids) load(id, bump);
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- ids is keyed by its contents
  }, [key]);
  const out = new Map<number, PreviewLoad>();
  for (const id of ids) out.set(id, cache.get(id) ?? LOADING);
  return out;
}
