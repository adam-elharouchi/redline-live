// The three endpoints (DESIGN.md §8.3). Same origin in dev (Vite proxy) and prod (Flask).
import type { FilingDetail, PreviewResponse, Snapshot } from "./types";

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

async function getJson<T>(url: string): Promise<T> {
  const res = await fetch(url, { headers: { Accept: "application/json" } });
  if (!res.ok) throw new ApiError(res.status, `${String(res.status)} ${url}`);
  return (await res.json()) as T;
}

export function feedUrl(replayRunId: number | null): string {
  return replayRunId === null ? "/api/feed" : `/api/feed?replay=${String(replayRunId)}`;
}

export function streamUrl(after: number, replayRunId: number | null): string {
  const q = new URLSearchParams({ after: String(after) });
  if (replayRunId !== null) q.set("replay", String(replayRunId));
  return `/api/stream?${q.toString()}`;
}

export function fetchFeed(replayRunId: number | null): Promise<Snapshot> {
  return getJson<Snapshot>(feedUrl(replayRunId));
}

export function fetchFiling(id: number): Promise<FilingDetail> {
  return getJson<FilingDetail>(`/api/filings/${String(id)}`);
}

export function fetchPreview(id: number): Promise<PreviewResponse> {
  return getJson<PreviewResponse>(`/api/filings/${String(id)}/preview`);
}
