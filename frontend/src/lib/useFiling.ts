// One filing's redline: GET /api/filings/<id>. Refetched when the id changes; a result for
// another id (stale) reads as loading.
import { useEffect, useState } from "react";

import { ApiError, fetchFiling } from "./api";
import type { FilingDetail } from "./types";

export type FilingLoad =
  { kind: "loading" } | { kind: "ok"; detail: FilingDetail } | { kind: "error"; message: string };

const LOADING: FilingLoad = { kind: "loading" };

export function useFiling(id: number): FilingLoad {
  const [result, setResult] = useState<{ id: number; load: FilingLoad } | null>(null);
  useEffect(() => {
    let cancelled = false;
    fetchFiling(id).then(
      (detail) => {
        if (!cancelled) setResult({ id, load: { kind: "ok", detail } });
      },
      (err: unknown) => {
        if (cancelled) return;
        const message =
          err instanceof ApiError && err.status === 404 ? "NO SUCH FILING" : "FILING UNAVAILABLE";
        setResult({ id, load: { kind: "error", message } });
      },
    );
    return () => {
      cancelled = true;
    };
  }, [id]);
  return result !== null && result.id === id ? result.load : LOADING;
}
