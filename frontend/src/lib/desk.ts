// The desk (ADR-0009): the reader's profile (position, risk tolerance, kept in this browser),
// the two endpoints, and the shaping of a streamed answer into paragraphs.
import { ApiError } from "./api";

export type Position = "none" | "long" | "short";
export type Risk = "low" | "medium" | "high";

export interface Profile {
  position: Position;
  risk: Risk;
}

export const POSITIONS: Position[] = ["none", "long", "short"];
export const RISKS: Risk[] = ["low", "medium", "high"];
export const DEFAULT_PROFILE: Profile = { position: "none", risk: "medium" };
const STORAGE_KEY = "redline.desk";

export interface Turn {
  role: "user" | "assistant";
  content: string;
}

export interface DeskStatus {
  available: boolean;
  model: string;
}

/** The questions offered before the reader types one. */
export const PROMPTS: Record<Position, string[]> = {
  none: [
    "What changed that matters most?",
    "Which new risk would you watch?",
    "Is the tone more or less cautious than last year?",
  ],
  long: [
    "What here should a holder weigh?",
    "What would weaken the case for holding?",
    "Which softened language is reassuring, and which is not?",
  ],
  short: [
    "What here supports a short?",
    "What was removed, and does its removal cut against me?",
    "Which strengthened language should I watch?",
  ],
};

export function parseProfile(raw: unknown): Profile {
  if (typeof raw !== "object" || raw === null) return DEFAULT_PROFILE;
  const r = raw as Record<string, unknown>;
  const position = POSITIONS.find((p) => p === r["position"]) ?? DEFAULT_PROFILE.position;
  const risk = RISKS.find((p) => p === r["risk"]) ?? DEFAULT_PROFILE.risk;
  return { position, risk };
}

export function loadProfile(): Profile {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    return raw === null ? DEFAULT_PROFILE : parseProfile(JSON.parse(raw));
  } catch {
    return DEFAULT_PROFILE;
  }
}

export function saveProfile(p: Profile): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(p));
  } catch {
    // a private window: the profile lives for this page only
  }
}

/** The answer as paragraphs: blank-line separated, single newlines kept inside one. */
export function paragraphsOf(answer: string): string[] {
  return answer
    .split(/\n\s*\n/)
    .map((p) => p.trim())
    .filter((p) => p.length > 0);
}

export async function fetchDeskStatus(): Promise<DeskStatus> {
  const res = await fetch("/api/desk", { headers: { Accept: "application/json" } });
  if (!res.ok) throw new ApiError(res.status, `${String(res.status)} /api/desk`);
  return (await res.json()) as DeskStatus;
}

/** POST the question; `onChunk` receives the answer as it streams. Resolves when done. */
export async function askDesk(
  filingId: number,
  profile: Profile,
  history: Turn[],
  question: string,
  onChunk: (text: string) => void,
  signal?: AbortSignal,
): Promise<void> {
  const res = await fetch(`/api/filings/${String(filingId)}/desk`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "text/plain" },
    body: JSON.stringify({ ...profile, history, question }),
    ...(signal ? { signal } : {}),
  });
  if (!res.ok) {
    const text = (await res.text()).replace(/<[^>]+>/g, " ").trim();
    throw new ApiError(res.status, text || `${String(res.status)} desk`);
  }
  if (res.body === null) {
    onChunk(await res.text());
    return;
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    onChunk(decoder.decode(value, { stream: true }));
  }
  const tail = decoder.decode();
  if (tail) onChunk(tail);
}
