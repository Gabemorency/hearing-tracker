from datetime import datetime, timedelta, timezone

from source_status import stale, update

T0 = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)


def test_success_records_last_ok_and_clears_error():
    s = update({"senate": {"error": "old"}}, {"senate": ""}, T0)
    assert s["senate"]["lastOk"] == "2026-12-18T12:00:00Z"
    assert "error" not in s["senate"]


def test_failure_keeps_last_ok_and_becomes_stale_after_six_hours():
    s = update({}, {"senate": ""}, T0)
    s = update(s, {"senate": "congress.gov: 503"}, T0 + timedelta(hours=2))
    assert s["senate"]["lastOk"] == "2026-12-18T12:00:00Z"
    assert s["senate"]["error"] == "congress.gov: 503"
    assert stale(s, T0 + timedelta(hours=5)) == []
    assert stale(s, T0 + timedelta(hours=7)) == ["senate"]


def test_never_succeeded_is_stale():
    assert stale(update({}, {"house": "timeout"}, T0), T0) == ["house"]


def test_errors_never_keep_credentials_or_query_strings():
    from source_status import scrub
    msg = "503 Server Error for url: https://api.congress.gov/v3/committee-meeting/119/senate?format=json&api_key=SECRET123"
    out = scrub(msg)
    assert "SECRET123" not in out
    assert out.endswith("https://api.congress.gov/v3/committee-meeting/119/senate")
    assert "SECRET" not in scrub("failed: key=SECRET&x=1")
    s = update({}, {"senate": msg}, T0)
    assert "SECRET123" not in s["senate"]["error"]
