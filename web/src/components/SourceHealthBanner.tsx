import { loadSourceStatus, staleSources } from "@/lib/sourceStatus";

const NAMES: Record<string, string> = { senate: "Senate", house: "House" };

function sinceLabel(iso: string) {
  return new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York",
    weekday: "short",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  }).format(new Date(iso));
}

export default async function SourceHealthBanner() {
  const stale = staleSources(await loadSourceStatus(), new Date());
  if (stale.length === 0) return null;
  return (
    <div className="source-banner" role="status">
      {stale.map(({ source, since }) => {
        const name = NAMES[source] ?? source;
        return (
          <div key={source}>
            <strong>{name} schedule couldn&apos;t be checked</strong>
            {since ? ` since ${sinceLabel(since)} ET` : ""}. {name} hearings after that may be missing here until it&apos;s
            fixed.
          </div>
        );
      })}
    </div>
  );
}
