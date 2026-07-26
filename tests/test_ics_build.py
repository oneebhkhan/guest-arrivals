"""Tests for iCal event builders and UID stability."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from guest_arrivals.group import FlightGroup, StaySpec
from guest_arrivals.ics_build import (
    build_calendars,
    build_flight_event,
    build_stay_event,
)


def test_stay_dtend_exclusive():
    stay = StaySpec(
        start_date=date(2026, 9, 27),
        end_date=date(2026, 10, 18),
        names=["John Smith", "Jane Smith"],
        description_lines=["Headcount: 2", "Guests:", "- John Smith", "- Jane Smith"],
        grouping_key="stay|span|2026-09-27|2026-10-18|John Smith+Jane Smith",
    )
    event = build_stay_event(stay)
    assert event["summary"] == "In town (2)"
    assert event["dtstart"].dt == date(2026, 9, 27)
    assert event["dtend"].dt == date(2026, 10, 19)


def test_flight_timed_duration_and_uid_stable():
    group = FlightGroup(
        direction="arrival",
        grouping_key="arrival|QR620|2026-09-27",
        flight_no="QR620",
        flight_date=date(2026, 9, 27),
        flight_time=time(1, 30),
        city="Doha, Qatar",
        names=["John Smith", "Jane Smith"],
    )
    duration = timedelta(hours=1)
    e1 = build_flight_event(group, default_tz="Asia/Karachi", flight_duration=duration)
    e2 = build_flight_event(group, default_tz="Asia/Karachi", flight_duration=duration)
    assert str(e1["uid"]) == str(e2["uid"])
    assert e1["sequence"] == e2["sequence"]
    assert e1["summary"] == "Arrival — QR620 (2)"

    start = e1["dtstart"].dt
    end = e1["dtend"].dt
    assert isinstance(start, datetime)
    assert start.tzinfo is not None
    assert end - start == duration
    assert start == datetime(2026, 9, 27, 1, 30, tzinfo=ZoneInfo("Asia/Karachi"))


def test_departure_travel_time_ends_at_flight():
    group = FlightGroup(
        direction="departure",
        grouping_key="departure|QR621|2026-10-18",
        flight_no="QR621",
        flight_date=date(2026, 10, 18),
        flight_time=time(3, 30),
        city="Doha, Qatar",
        names=["John Smith"],
    )
    event = build_flight_event(
        group,
        default_tz="Asia/Karachi",
        flight_duration=timedelta(hours=1),
        departure_travel_time=timedelta(hours=3),
    )
    start = event["dtstart"].dt
    end = event["dtend"].dt
    assert end == datetime(2026, 10, 18, 3, 30, tzinfo=ZoneInfo("Asia/Karachi"))
    assert start == datetime(2026, 10, 18, 0, 30, tzinfo=ZoneInfo("Asia/Karachi"))
    assert end - start == timedelta(hours=3)


def test_flight_all_day_when_no_time():
    group = FlightGroup(
        direction="departure",
        grouping_key="departure|BA2|2026-10-06",
        flight_no="BA2",
        flight_date=date(2026, 10, 6),
        flight_time=None,
        city="London",
        names=["Bob NoTime"],
    )
    event = build_flight_event(
        group, default_tz="Asia/Karachi", flight_duration=timedelta(hours=1)
    )
    assert event["dtstart"].dt == date(2026, 10, 6)
    assert event["dtend"].dt == date(2026, 10, 7)


def test_sequence_changes_when_content_changes():
    group = FlightGroup(
        direction="arrival",
        grouping_key="arrival|QR620|2026-09-27",
        flight_no="QR620",
        flight_date=date(2026, 9, 27),
        flight_time=time(1, 30),
        city="Doha",
        names=["John Smith"],
    )
    e1 = build_flight_event(
        group, default_tz="Asia/Karachi", flight_duration=timedelta(hours=1)
    )
    group.names.append("Jane Smith")
    e2 = build_flight_event(
        group, default_tz="Asia/Karachi", flight_duration=timedelta(hours=1)
    )
    assert str(e1["uid"]) == str(e2["uid"])
    assert e1["sequence"] != e2["sequence"]


def test_combined_calendar_has_all_event_types():
    arrivals = [
        FlightGroup(
            direction="arrival",
            grouping_key="arrival|X|2026-10-01",
            flight_no="X1",
            flight_date=date(2026, 10, 1),
            flight_time=time(12, 0),
            city="Dubai",
            names=["A"],
        )
    ]
    departures = [
        FlightGroup(
            direction="departure",
            grouping_key="departure|Y|2026-10-05",
            flight_no="Y1",
            flight_date=date(2026, 10, 5),
            flight_time=time(9, 0),
            city="Dubai",
            names=["A"],
        )
    ]
    stays = [
        StaySpec(
            start_date=date(2026, 10, 1),
            end_date=date(2026, 10, 5),
            names=["A"],
            description_lines=["Headcount: 1", "Guests:", "- A"],
            grouping_key="stay|span|2026-10-01|2026-10-05|A",
        )
    ]
    cals = build_calendars(
        arrivals,
        departures,
        stays,
        default_tz="Asia/Karachi",
        flight_duration=timedelta(hours=1),
        split=False,
    )
    assert "combined" in cals
    components = [c for c in cals["combined"].walk() if c.name == "VEVENT"]
    assert len(components) == 3
    vtimezones = [c for c in cals["combined"].walk() if c.name == "VTIMEZONE"]
    assert len(vtimezones) == 1
    assert str(vtimezones[0]["tzid"]) == "Asia/Karachi"
