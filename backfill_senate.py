"""
backfill_senate.py: fill in Senate hearings missing from calendar_history.json.

Run by update.yml after record_calendar_day.py. For each day in the window
(default: the last 45 days through today), any Senate/Joint hearing that the
Congress.gov API has and the history doesn't is added, and those days are
re-synced to Supabase. Hearings already recorded are never changed or removed,
so this only ever adds what an outage (like senate.gov blocking the scraper
from early December 2026) caused us to miss.

Usage: python backfill_senate.py [days_back]
"""
import json
import os
import sys
from datetime import datetime, timedelta, timezone

from fetch_senate import et_offset, fetch_meetings
from scrape import building_from_room, cmte_similarity, lookup_chair, norm_time, watch_link

HISTORY_FILE = "calendar_history.json"
# Upcoming Senate meetings also go to baseline_hearings (the "scheduled"
# table the app's calendar reads for future days), this many days ahead.
UPCOMING_DAYS = 21


def same_hearing(a, b):
    if a.get("chamber") != b.get("chamber"):
        return False
    ta, tb = norm_time(a.get("time", "")), norm_time(b.get("time", ""))
    time_ok = ta == tb or "TBD" in (ta, tb)
    return time_ok and cmte_similarity(a.get("committee", ""), b.get("committee", "")) >= 0.5


def merge(history, found):
    """Pure: add hearings in `found` (dicts with a 'date') that history lacks.
    Returns the set of dates that changed."""
    changed = set()
    for h in found:
        day = h["date"]
        entry = history.setdefault(day, {"hearings": [], "inSession": False})
        existing = entry.setdefault("hearings", [])
        if any(same_hearing(h, e) for e in existing):
            continue
        row = {k: v for k, v in h.items() if k not in ("date", "type", "source")}
        row["building"] = building_from_room(row.get("room") or "")
        if "—" not in row["committee"]:  # full-committee chair only; subcommittees have their own
            row["chair"] = row.get("chair") or lookup_chair(row["committee"])
        link = watch_link(row["chamber"], row["committee"])
        if link:
            row["link"] = link
        existing.append(row)
        existing.sort(key=lambda x: (x.get("time") or ""))
        changed.add(day)
    return changed


def main():
    days_back = int(sys.argv[1]) if len(sys.argv) > 1 else 45
    now = datetime.now(timezone.utc)
    today = (now + et_offset(now)).date()
    start = today - timedelta(days=days_back)

    with open(HISTORY_FILE, encoding="utf-8") as f:
        history = json.load(f)

    found = fetch_meetings(start, today + timedelta(days=UPCOMING_DAYS))
    past = [h for h in found if h["date"] <= today.isoformat()]
    upcoming = [h for h in found if h["date"] > today.isoformat()]
    changed = merge(history, past)

    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(history, f, indent=2, ensure_ascii=False)
        f.write("\n")

    added = len(changed)
    print(f"backfill_senate: {len(past)} Senate meetings {start}..{today}; filled {added} day(s): {sorted(changed)}; "
          f"{len(upcoming)} upcoming in the next {UPCOMING_DAYS} days")

    if os.environ.get("SUPABASE_URL"):
        from backfill_hearings import build_baseline_rows, build_hearing_rows
        from supabase_client import safe_supabase_upsert
        if changed:
            rows, _ = build_hearing_rows({d: history[d] for d in changed})
            safe_supabase_upsert("hearings", rows, on_conflict="date,chamber,committee,time")
        rows = []
        for day in sorted({h["date"] for h in upcoming}):
            hs = [dict({k: v for k, v in h.items() if k not in ("date", "type", "source")},
                       building=building_from_room(h.get("room") or "")) for h in upcoming if h["date"] == day]
            rows.extend(build_baseline_rows(day, hs))
        safe_supabase_upsert("baseline_hearings", rows, on_conflict="date,chamber,committee,time")


if __name__ == "__main__":
    main()
