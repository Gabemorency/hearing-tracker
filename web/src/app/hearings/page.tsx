import { createPublicClient } from "@/lib/supabase/public";
import type { Hearing } from "@/lib/types";
import Header from "@/components/Header";
import SourceHealthBanner from "@/components/SourceHealthBanner";
import StatsBar from "@/components/StatsBar";
import HearingList from "@/components/HearingList";
import ErrorPanel from "@/components/ErrorPanel";
import { sortByTime } from "@/lib/hearings";

// Cached for 60s (ISR) — hearings only update every 2 hours, so this is
// well within freshness tolerance and makes repeat visits instant.
export const revalidate = 60;

function formatTimestamp(now: Date, updated: Date | null) {
  const datePart = new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York",
    weekday: "long",
    year: "numeric",
    month: "long",
    day: "numeric",
  }).format(now);
  const timePart = new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York",
    hour: "numeric",
    minute: "2-digit",
    hour12: true,
  }).format(updated ?? now);
  const lead = updated ? `Last updated ${timePart} ET` : "Checked every 2 hours";
  return `${datePart} · ${lead} · Schedules can change.`;
}

export default async function HearingsPage() {
  const supabase = createPublicClient();
  const now = new Date();
  const today = new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York" }).format(now); // en-CA -> YYYY-MM-DD

  const [{ data, error }, { data: todayLabelRow }] = await Promise.all([
    supabase
      .from("hearings")
      .select("id, chamber, committee, chair, time, building, room, topic, details, witnesses, cancelled, changes, link, updated_at")
      .eq("date", today),
    supabase.from("domewatch_calendar").select("labels").eq("date", today).maybeSingle(),
  ]);

  const hearings = sortByTime((data ?? []) as Hearing[]);
  const stamps = hearings.map((h) => h.updated_at).filter(Boolean) as string[];
  const updated = stamps.length ? new Date(stamps.sort().at(-1)!) : null;
  const todayLabels = (todayLabelRow?.labels ?? []) as string[];

  const active = hearings.filter((h) => !h.cancelled).length;
  const senate = hearings.filter((h) => h.chamber === "Senate").length;
  const house = hearings.filter((h) => h.chamber === "House").length;
  const joint = hearings.filter((h) => h.chamber === "Joint").length;

  return (
    <div className="page">
      <Header title="Today's Hearings" timestamp={formatTimestamp(now, updated)} />
      <SourceHealthBanner />
      {error ? (
        <ErrorPanel message={error.message} />
      ) : (
        <>
          <StatsBar active={active} total={hearings.length} senate={senate} house={house} joint={joint} />
          <HearingList hearings={hearings} sessionLabels={todayLabels} />
        </>
      )}
    </div>
  );
}
