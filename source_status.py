"""
source_status.py: remembers when each chamber's schedule was last checked
successfully, in source_status.json (committed by update.yml).

The web app reads that file and shows a warning once a chamber hasn't been
checked for STALE_HOURS, so a blocked or broken source shows up as
"Senate schedule couldn't be checked since …" instead of as an empty day.
That silent empty day is how weeks of Senate hearings went missing in
December 2026.

The Actions run also fails (`python source_status.py`, exit 1) once a source is
stale, so GitHub emails the repo owner about the failed run.
"""
import json
import re
import sys
from datetime import datetime, timedelta, timezone

STATUS_FILE = "source_status.json"
STALE_HOURS = 6  # three missed 2-hourly runs in a row


def load(path=STATUS_FILE):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def scrub(text):
    """Error text is published (source_status.json is in a public repo), so
    drop anything that could be a credential and keep it short."""
    text = re.sub(r"(?i)(api[_-]?key|token|key|secret|password|apikey)=[^&\s'\"]+", r"\1=[removed]", text or "")
    text = re.sub(r"https?://\S+", lambda m: m.group(0).split("?")[0], text)
    return text[:300]


def update(status, results, now):
    """Pure: results is {"house": "" or error, ...}. Returns the new status."""
    stamp = now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = dict(status)
    for source, err in results.items():
        prev = dict(out.get(source) or {})
        prev["checked"] = stamp
        if err:
            prev["error"] = scrub(err)
        else:
            prev["lastOk"] = stamp
            prev.pop("error", None)
        out[source] = prev
    return out


def stale(status, now, hours=STALE_HOURS):
    """Sources whose last successful check is older than `hours` (or never)."""
    cutoff = now - timedelta(hours=hours)
    bad = []
    for source, s in status.items():
        last = s.get("lastOk")
        when = datetime.fromisoformat(last.replace("Z", "+00:00")) if last else None
        if when is None or when < cutoff:
            bad.append(source)
    return sorted(bad)


def record(results, now, path=STATUS_FILE):
    status = update(load(path), results, now)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(status, f, indent=2)
        f.write("\n")
    for source, err in results.items():
        print(f"source {source}: {'ok' if not err else 'FAILED: ' + scrub(err)[:120]}")
    return status


if __name__ == "__main__":
    # python source_status.py check -> exit 1 if any source is stale
    now = datetime.now(timezone.utc)
    bad = stale(load(), now)
    for source in bad:
        print(f"::error::{source.title()} schedule hasn't been checked successfully in over {STALE_HOURS} hours: "
              f"{load()[source].get('error', 'unknown error')}")
    sys.exit(1 if bad else 0)
