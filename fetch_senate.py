"""
fetch_senate.py: Senate committee hearings from the Congress.gov API.

The Senate's own websites (senate.gov and every committee site) block the
headless browser the scraper runs from GitHub Actions. Since early December
2026, every Senate page either timed out or returned a challenge page with no
hearings on it, so the tracker silently recorded zero Senate hearings (the
Dec 17 Senate Banking hearing with the Commerce Secretary among them).

Congress.gov's API is the Library of Congress's official structured feed of
the same committee schedules. It's a plain JSON API with a key
(CONGRESS_API_KEY, already a repo secret), so it doesn't depend on getting
past a bot wall.

How the API works, briefly:
  - GET /v3/committee-meeting/{congress}/senate lists meetings. Its
    fromDateTime/toDateTime filter on when a meeting was last UPDATED, not on
    the meeting's own date, so we ask for everything updated in a recent
    window and filter by date after fetching details.
  - GET the meeting's own url for its details: date (UTC), title, type,
    meetingStatus, committees, location, witnesses.

Details are cached in senate_meetings_cache.json keyed by eventId and
updateDate, so a run only re-fetches meetings that actually changed.
"""

import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone

try:
    import requests
except ImportError:  # pragma: no cover - the workflows install it
    requests = None

API = "https://api.congress.gov/v3"
CACHE_FILE = "senate_meetings_cache.json"

# Senate office buildings -> the room-code prefix the rest of the pipeline
# (scrape.building_from_room) already understands.
BUILDING_PREFIX = [
    ("dirksen", "SD"),
    ("hart", "SH"),
    ("russell", "SR"),
    ("visitor center", "SVC"),
    ("capitol", "S"),
]


def current_congress(today):
    """The Congress in session on a date. A new Congress starts January 3
    of odd years; the days before that still belong to the previous one."""
    y = today.year
    if y % 2 == 1 and (today.month, today.day) < (1, 3):
        y -= 1
    return (y - 1789) // 2 + 1


def et_offset(dt_utc):
    """US Eastern offset for a UTC datetime (DST: 2nd Sun Mar .. 1st Sun Nov, 2am local)."""
    y = dt_utc.year

    def nth_sunday(month, n):
        d = datetime(y, month, 1, tzinfo=timezone.utc)
        return d + timedelta(days=(6 - d.weekday()) % 7 + 7 * (n - 1))

    start = nth_sunday(3, 2).replace(hour=7)
    end = nth_sunday(11, 1).replace(hour=6)
    return timedelta(hours=-4) if start <= dt_utc < end else timedelta(hours=-5)


def parse_utc(s):
    if not s:
        return None
    s = s.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def clean_committee(name):
    name = (name or "").strip()
    name = re.sub(r"^(Senate\s+)?Committee on\s+", "", name, flags=re.I)
    name = re.sub(r"\s+Committee$", "", name, flags=re.I)
    return name.strip()


def committee_label(committees):
    """'Banking, Housing, and Urban Affairs' or 'Parent — Subcommittee on X'."""
    names = [c.get("name", "") for c in committees or [] if c.get("name")]
    if not names:
        return ""
    full = [n for n in names if not re.search(r"subcommittee", n, re.I)]
    subs = [n for n in names if re.search(r"subcommittee", n, re.I)]
    parent = clean_committee(full[0]) if full else ""
    if subs:
        sub = re.sub(r"\s+Subcommittee$", "", subs[0].strip(), flags=re.I)
        return f"{parent} — {sub}" if parent else sub
    return parent


def room_code(location):
    """{'building': 'Hart Senate Office Building', 'room': '216'} -> 'SH-216'."""
    location = location or {}
    room = str(location.get("room") or "").strip()
    building = str(location.get("building") or "").strip()
    if re.match(r"^S[A-Z]{0,2}-", room):
        return room
    b = building.lower()
    for key, prefix in BUILDING_PREFIX:
        if key in b:
            return f"{prefix}-{room}" if room else prefix
    if building or room:
        return ", ".join(x for x in (building, room) if x)
    return "TBD"


def witness_name(w):
    name = (w.get("name") or "").strip()
    pos = ", ".join(x for x in ((w.get("position") or "").strip(), (w.get("organization") or "").strip()) if x)
    return f"{name}, {pos}" if name and pos else name


def meeting_to_hearing(meeting):
    """Pure transform: a Congress.gov committeeMeeting object -> the hearing
    dict shape scrape.py/calendar_history.json use, plus 'date' (ET, ISO)."""
    m = meeting or {}
    when = parse_utc(m.get("date"))
    if when is None:
        return None
    et = when + et_offset(when)
    committee = committee_label(m.get("committees"))
    if not committee:
        return None
    room = room_code(m.get("location"))
    title = re.sub(r"\s+", " ", (m.get("title") or "").strip())
    status = (m.get("meetingStatus") or "").strip().lower()
    chamber = "Joint" if re.search(r"\bjoint\b", committee, re.I) else "Senate"
    has_time = not (et.hour == 0 and et.minute == 0)
    return {
        "date": et.strftime("%Y-%m-%d"),
        "chamber": chamber,
        "committee": committee,
        "chair": "",
        "time": f"{et.strftime('%-I:%M %p')} ET" if has_time else "TBD",
        "building": None,  # filled by the caller with scrape.building_from_room
        "room": room,
        "topic": title,
        "witnesses": [witness_name(w) for w in m.get("witnesses") or [] if w.get("name")],
        "details": title,
        "cancelled": status in ("canceled", "cancelled", "postponed"),
        "changes": [],
        "type": m.get("type") or "",
        "source": "congress.gov",
    }


def _get(url, key, params=None, attempts=4):
    """GET with retries: a dropped connection, a timeout, rate limiting (429)
    or a server error (5xx) is retried with growing waits (5s, 15s, 45s)
    before giving up, so one bad moment doesn't cost a whole run."""
    # The key goes in a header, never the URL: request errors quote the URL,
    # and those errors end up in logs and in source_status.json.
    p = {"format": "json"}
    p.update(params or {})
    headers = {"User-Agent": "hearing-tracker", "X-Api-Key": key}
    for i in range(attempts):
        try:
            r = requests.get(url, params=p, timeout=30, headers=headers)
            if r.status_code == 429 or r.status_code >= 500:
                raise requests.HTTPError(f"{r.status_code} from congress.gov", response=r)
            r.raise_for_status()
            return r.json()
        except (requests.ConnectionError, requests.Timeout, requests.HTTPError) as e:
            status = getattr(getattr(e, "response", None), "status_code", None)
            retryable = status is None or status == 429 or status >= 500
            if not retryable or i == attempts - 1:
                raise
            time.sleep(5 * 3 ** i)


def fetch_meetings(start, end, key=None, lookback_days=120, cache_path=CACHE_FILE):
    """All Senate committee meetings dated start..end (ET dates, inclusive),
    as hearing dicts. Raises on API/network failure so callers can report it."""
    key = key or os.environ.get("CONGRESS_API_KEY")
    if not key:
        raise RuntimeError("CONGRESS_API_KEY is not set")
    if requests is None:
        raise RuntimeError("requests is not installed")

    cache = {}
    if os.path.exists(cache_path):
        try:
            with open(cache_path, encoding="utf-8") as f:
                cache = json.load(f)
        except (OSError, ValueError):
            cache = {}

    now = datetime.now(timezone.utc)
    congresses = sorted({current_congress(start), current_congress(end), current_congress(now.date())})
    since = (min(now.date(), start) - timedelta(days=lookback_days)).strftime("%Y-%m-%dT00:00:00Z")

    listed = []
    for congress in congresses:
        url = f"{API}/committee-meeting/{congress}/senate"
        offset = 0
        while True:
            data = _get(url, key, {"fromDateTime": since, "toDateTime": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                   "limit": 250, "offset": offset})
            batch = data.get("committeeMeetings") or []
            listed.extend(batch)
            if len(batch) < 250:
                break
            offset += 250

    out = []
    for item in listed:
        eid = str(item.get("eventId") or "")
        if not eid:
            continue
        cached = cache.get(eid)
        if cached and cached.get("updateDate") == item.get("updateDate"):
            meeting = cached["meeting"]
        else:
            detail_url = item.get("url") or f"{API}/committee-meeting/{item.get('congress')}/senate/{eid}"
            meeting = (_get(detail_url.split("?")[0], key) or {}).get("committeeMeeting") or {}
            cache[eid] = {"updateDate": item.get("updateDate"), "meeting": meeting}
        h = meeting_to_hearing(meeting)
        if h and start.isoformat() <= h["date"] <= end.isoformat():
            out.append(h)

    # Keep the cache from growing forever: drop meetings more than a year old.
    cutoff = (now - timedelta(days=400)).isoformat()
    cache = {k: v for k, v in cache.items() if (v.get("meeting") or {}).get("date", "9999") >= cutoff}
    with open(cache_path, "w", encoding="utf-8") as f:
        json.dump(cache, f, indent=1, ensure_ascii=False)
        f.write("\n")

    out.sort(key=lambda h: (h["date"], h["time"]))
    return out


if __name__ == "__main__":
    # python fetch_senate.py 2026-12-17 [2026-12-18]
    from datetime import date
    s = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else datetime.now(timezone.utc).date()
    e = date.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 else s
    for h in fetch_meetings(s, e):
        print(h["date"], h["time"], "|", h["committee"], "|", h["topic"][:90], "| cancelled" if h["cancelled"] else "")
