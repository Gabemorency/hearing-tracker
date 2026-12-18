from datetime import date

import fetch_senate as fs
from backfill_senate import merge

LUTNICK = {
    "chamber": "Senate",
    "committees": [{"name": "Banking, Housing, and Urban Affairs Committee", "systemCode": "ssbk00"}],
    "date": "2026-12-17T15:00:00Z",
    "eventId": "999001",
    "location": {"building": "Hart Senate Office Building", "room": "216"},
    "meetingStatus": "Scheduled",
    "title": "Hearings to examine export controls, focusing on advanced semiconductor chips.",
    "type": "Hearing",
    "witnesses": [{"name": "The Honorable Howard Lutnick", "position": "Secretary",
                   "organization": "U.S. Department of Commerce"}],
}


def test_lutnick_hearing_maps_to_dec_17_eastern():
    h = fs.meeting_to_hearing(LUTNICK)
    assert h["date"] == "2026-12-17"
    assert h["time"] == "10:00 AM ET"
    assert h["chamber"] == "Senate"
    assert h["committee"] == "Banking, Housing, and Urban Affairs"
    assert h["room"] == "SH-216"
    assert h["witnesses"] == ["The Honorable Howard Lutnick, Secretary, U.S. Department of Commerce"]
    assert h["cancelled"] is False


def test_late_evening_utc_stays_on_the_eastern_day():
    m = dict(LUTNICK, date="2026-12-18T02:30:00Z")  # 9:30 PM ET on Dec 17
    assert fs.meeting_to_hearing(m)["date"] == "2026-12-17"


def test_summer_time_uses_edt():
    m = dict(LUTNICK, date="2026-07-15T14:30:00Z")
    assert fs.meeting_to_hearing(m)["time"] == "10:30 AM ET"


def test_subcommittee_and_cancelled():
    m = dict(LUTNICK, meetingStatus="Canceled", committees=[
        {"name": "Commerce, Science, and Transportation Committee"},
        {"name": "Communications, Media, and Broadband Subcommittee"},
    ])
    h = fs.meeting_to_hearing(m)
    assert h["committee"] == "Commerce, Science, and Transportation — Communications, Media, and Broadband"
    assert h["cancelled"] is True


def test_rooms():
    assert fs.room_code({"building": "Dirksen Senate Office Building", "room": "538"}) == "SD-538"
    assert fs.room_code({"building": "Russell Senate Office Building", "room": "325"}) == "SR-325"
    assert fs.room_code({"room": "SD-106"}) == "SD-106"
    assert fs.room_code({}) == "TBD"


def test_missing_date_or_committee_is_skipped():
    assert fs.meeting_to_hearing(dict(LUTNICK, date=None)) is None
    assert fs.meeting_to_hearing(dict(LUTNICK, committees=[])) is None


def test_congress_number():
    assert fs.current_congress(date(2026, 12, 17)) == 119
    assert fs.current_congress(date(2027, 1, 2)) == 119
    assert fs.current_congress(date(2027, 1, 3)) == 120


def test_merge_adds_missing_and_keeps_existing():
    history = {"2026-12-17": {"hearings": [], "inSession": False}}
    h = fs.meeting_to_hearing(LUTNICK)
    assert merge(history, [h]) == {"2026-12-17"}
    day = history["2026-12-17"]["hearings"]
    assert len(day) == 1 and day[0]["building"] == "Hart (SH)" and "date" not in day[0]
    # running again adds nothing
    assert merge(history, [fs.meeting_to_hearing(LUTNICK)]) == set()
    assert len(history["2026-12-17"]["hearings"]) == 1


def test_fetch_meetings_filters_by_meeting_date_and_caches(tmp_path, monkeypatch):
    other = dict(LUTNICK, eventId="999002", date="2026-12-10T15:00:00Z")
    details = {"999001": LUTNICK, "999002": other}
    calls = []

    def fake_get(url, key, params=None):
        calls.append(url)
        if url.endswith("/senate"):
            return {"committeeMeetings": [
                {"eventId": "999001", "updateDate": "u1", "congress": 119, "url": fs.API + "/committee-meeting/119/senate/999001?format=json"},
                {"eventId": "999002", "updateDate": "u1", "congress": 119, "url": fs.API + "/committee-meeting/119/senate/999002?format=json"},
            ]}
        return {"committeeMeeting": details[url.rsplit("/", 1)[1]]}

    monkeypatch.setattr(fs, "_get", fake_get)
    monkeypatch.setattr(fs, "requests", object())
    cache = tmp_path / "cache.json"
    got = fs.fetch_meetings(date(2026, 12, 17), date(2026, 12, 17), key="k", cache_path=str(cache))
    assert [h["committee"] for h in got] == ["Banking, Housing, and Urban Affairs"]
    first = len(calls)
    fs.fetch_meetings(date(2026, 12, 17), date(2026, 12, 17), key="k", cache_path=str(cache))
    assert len(calls) - first == 1  # only the list call; details came from the cache
