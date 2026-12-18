import type { Hearing } from "./types";

// Times are stored as text like "10:00 AM ET" or "TBD". Sorting that text
// directly puts "9:30 AM" after "2:30 PM", so every list sorts by this.
export function timeMinutes(time: string | null | undefined): number {
  const m = /(\d{1,2}):(\d{2})\s*([AP])\.?M/i.exec(time ?? "");
  if (!m) return 24 * 60; // TBD / unknown times go last
  let h = Number(m[1]) % 12;
  if (m[3].toUpperCase() === "P") h += 12;
  return h * 60 + Number(m[2]);
}

export function byTime(a: Hearing, b: Hearing) {
  return timeMinutes(a.time) - timeMinutes(b.time) || a.committee.localeCompare(b.committee);
}

export function sortByTime<T extends Hearing>(hearings: T[]): T[] {
  return [...hearings].sort(byTime);
}

// Minutes since midnight, US Eastern.
export function nowMinutesET(now: Date) {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York",
    hour: "numeric",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(now);
  const get = (t: string) => Number(parts.find((p) => p.type === t)?.value ?? 0);
  return get("hour") * 60 + get("minute");
}

// Hearings usually run 2-3 hours, so one that started in the last two
// hours is shown as still going rather than skipped as "past".
const LIKELY_RUNNING_MIN = 120;

export type NextUp = { hearing: Hearing; live: boolean } | { hearing: null; allDone: boolean };

export function nextUp(todaySorted: Hearing[], nowMin: number): NextUp {
  const active = todaySorted.filter((h) => !h.cancelled);
  if (active.length === 0) return { hearing: null, allDone: false };
  const timed = active.filter((h) => timeMinutes(h.time) < 24 * 60);
  const live = timed.find((h) => {
    const t = timeMinutes(h.time);
    return t <= nowMin && nowMin - t < LIKELY_RUNNING_MIN;
  });
  if (live) return { hearing: live, live: true };
  const upcoming = active.find((h) => timeMinutes(h.time) > nowMin);
  if (upcoming) return { hearing: upcoming, live: false };
  return { hearing: null, allDone: true };
}

// Recorded hearings (the `hearings` table) cover today and the past.
// Future days only exist in `baseline_hearings` (the published schedule),
// so those fill in any day after today that has nothing recorded yet.
export function withScheduled(recorded: Hearing[], scheduled: Hearing[], todayIso: string): Hearing[] {
  const recordedDays = new Set(recorded.map((h) => h.date));
  const extra = scheduled
    .filter((h) => h.date && h.date > todayIso && !recordedDays.has(h.date))
    .map((h) => ({ ...h, scheduled: true, changes: h.changes ?? [], link: h.link ?? null }));
  return [...recorded, ...extra];
}

export function groupByDate(hearings: Hearing[]) {
  const m = new Map<string, Hearing[]>();
  for (const h of hearings) {
    const key = h.date ?? "unknown";
    if (!m.has(key)) m.set(key, []);
    m.get(key)!.push(h);
  }
  for (const [k, v] of m) m.set(k, sortByTime(v));
  return m;
}
