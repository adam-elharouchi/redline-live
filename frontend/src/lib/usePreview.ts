// The hover preview for one filing: GET /api/filings/<id>/preview, cached per id for the
// page's life (a READY redline never changes). A filing that is not READY yet is not fetched:
// the pane shows its status instead.
import { useEffect, useState } from "react";

import { fetchPreview } from "./api";
import type { PreviewResponse } from "./types";

export type PreviewLoad =
  { kind: "loading" } | { kind: "ok"; data: PreviewResponse } | { kind: "error" };

const cache = new Map<number, PreviewLoad>();
const LOADING: PreviewLoad = { kind: "loading" };

export function usePreview(id: number | null): PreviewLoad {
  const [, bump] = useState(0);
  useEffect(() => {
    if (id === null) return;
    const cached = cache.get(id);
    if (cached !== undefined && cached.kind !== "error") return; // an error retries on hover
    cache.set(id, LOADING);
    let cancelled = false;
    fetchPreview(id).then(
      (data) => {
        cache.set(id, { kind: "ok", data });
        if (!cancelled) bump((n) => n + 1);
      },
      () => {
        cache.set(id, { kind: "error" });
        if (!cancelled) bump((n) => n + 1);
      },
    );
    return () => {
      cancelled = true;
    };
  }, [id]);
  if (id === null) return LOADING;
  return cache.get(id) ?? LOADING;
}
