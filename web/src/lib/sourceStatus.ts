// The scraper records, per chamber, when its schedule was last checked
// successfully (source_status.json in the repo, committed every run). If a
// source goes quiet for STALE_HOURS, the app says so instead of letting a
// blocked source look like a day with no hearings.
export const STATUS_URL = "https://raw.githubusercontent.com/Gabemorency/hearing-tracker/main/source_status.json";
export const STALE_HOURS = 6;

export type SourceStatus = Record<string, { checked?: string; lastOk?: string; error?: string }>;

export type StaleSource = { source: string; since: string | null };

export function staleSources(status: SourceStatus | null, now: Date): StaleSource[] {
  if (!status) return [];
  const cutoff = now.getTime() - STALE_HOURS * 3600_000;
  return Object.entries(status)
    .filter(([, s]) => !s.lastOk || Date.parse(s.lastOk) < cutoff)
    .map(([source, s]) => ({ source, since: s.lastOk ?? null }))
    .sort((a, b) => a.source.localeCompare(b.source));
}

export async function loadSourceStatus(): Promise<SourceStatus | null> {
  try {
    const r = await fetch(STATUS_URL, { next: { revalidate: 300 } });
    if (!r.ok) return null;
    return (await r.json()) as SourceStatus;
  } catch {
    // The status file is a safety net; never break a page over it.
    return null;
  }
}
