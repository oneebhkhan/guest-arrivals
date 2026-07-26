"""Build RFC 5545 calendars from grouped flights and stays."""

from __future__ import annotations

import hashlib
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Iterable
from zoneinfo import ZoneInfo

from icalendar import Calendar, Event, Timezone, vText

from guest_arrivals.group import FlightGroup, StaySpec
from guest_arrivals.parse import combine_datetime


def _uid(kind: str, grouping_key: str) -> str:
    digest = hashlib.sha1(f"{kind}:{grouping_key}".encode("utf-8")).hexdigest()
    return f"{digest}@guest-arrivals"


def _sequence_from_content(*parts: str) -> int:
    payload = "|".join(parts).encode("utf-8")
    digest = hashlib.sha1(payload).hexdigest()
    # Keep SEQUENCE in a modest range; changes still bump when content changes.
    return int(digest[:6], 16) % 100000


def _flight_description(group: FlightGroup) -> str:
    lines = [
        f"Headcount: {group.headcount}",
        "Guests:",
        *[f"- {name}" for name in group.names],
    ]
    if group.notes:
        lines.append("Notes:")
        lines.extend(f"- {n}" for n in group.notes)
    if group.ungrouped:
        lines.append("(Ungrouped — missing flight number and city/time)")
    return "\n".join(lines)


def _flight_title(group: FlightGroup) -> str:
    prefix = "Arrival" if group.direction == "arrival" else "Departure"
    flight = group.flight_no or "Unknown"
    return f"{prefix} — {flight} ({group.headcount})"


def build_flight_event(
    group: FlightGroup,
    *,
    default_tz: str,
    flight_duration: timedelta,
    departure_travel_time: timedelta | None = None,
) -> Event:
    kind = group.direction
    title = _flight_title(group)
    description = _flight_description(group)
    location = group.city or ""
    travel = (
        departure_travel_time
        if departure_travel_time is not None
        else timedelta(hours=3)
    )

    start = combine_datetime(group.flight_date, group.flight_time, default_tz)
    all_day = isinstance(start, date) and not isinstance(start, datetime)

    event = Event()
    event.add("uid", _uid(kind, group.grouping_key))
    event.add("summary", title)
    event.add("description", description)
    if location:
        event.add("location", location)

    if all_day:
        event.add("dtstart", start)
        event.add("dtend", start + timedelta(days=1))
        content_start = start.isoformat()
        content_end = (start + timedelta(days=1)).isoformat()
    else:
        assert isinstance(start, datetime)
        if group.direction == "departure":
            # Travel buffer ending at scheduled departure.
            end = start
            begin = start - travel
        else:
            begin = start
            end = start + flight_duration
        event.add("dtstart", begin)
        event.add("dtend", end)
        content_start = begin.isoformat()
        content_end = end.isoformat()

    event.add(
        "sequence",
        _sequence_from_content(title, content_start, content_end, description, location),
    )
    event.add("dtstamp", datetime.now(tz=ZoneInfo("UTC")))
    return event


def build_stay_event(stay: StaySpec) -> Event:
    title = f"In town ({stay.party_size})"
    description = "\n".join(stay.description_lines)
    # iCal all-day exclusive end = day after last inclusive day
    dtend = stay.end_date + timedelta(days=1)

    event = Event()
    event.add("uid", _uid("stay", stay.grouping_key))
    event.add("summary", title)
    event.add("description", description)
    event.add("dtstart", stay.start_date)
    event.add("dtend", dtend)
    event.add(
        "sequence",
        _sequence_from_content(
            title,
            stay.start_date.isoformat(),
            dtend.isoformat(),
            description,
        ),
    )
    event.add("dtstamp", datetime.now(tz=ZoneInfo("UTC")))
    return event


def _new_calendar(name: str, tzids: Iterable[str] | None = None) -> Calendar:
    cal = Calendar()
    cal.add("prodid", "-//guest-arrivals//EN")
    cal.add("version", "2.0")
    cal.add("calscale", "GREGORIAN")
    cal.add("method", "PUBLISH")
    cal.add("x-wr-calname", vText(name))
    for tzid in sorted(set(tzids or [])):
        try:
            cal.add_component(Timezone.from_tzid(tzid))
        except Exception:
            # Unknown / unavailable zone — skip; events still carry offsets.
            continue
    return cal


def _add_events(cal: Calendar, events: Iterable[Event]) -> None:
    for event in events:
        cal.add_component(event)


def build_calendars(
    arrivals: list[FlightGroup],
    departures: list[FlightGroup],
    stays: list[StaySpec],
    *,
    default_tz: str,
    flight_duration: timedelta,
    departure_travel_time: timedelta | None = None,
    split: bool = False,
) -> dict[str, Calendar]:
    """Return mapping of logical name → Calendar.

    When split is False, only key 'combined' is present.
    When split is True, keys are arrivals / departures / stays.
    """
    travel = (
        departure_travel_time
        if departure_travel_time is not None
        else timedelta(hours=3)
    )
    arrival_events = [
        build_flight_event(g, default_tz=default_tz, flight_duration=flight_duration)
        for g in arrivals
    ]
    departure_events = [
        build_flight_event(
            g,
            default_tz=default_tz,
            flight_duration=flight_duration,
            departure_travel_time=travel,
        )
        for g in departures
    ]
    stay_events = [build_stay_event(s) for s in stays]
    # Timed flights use default_tz; stays are floating DATE values.
    tzids = [default_tz] if (arrival_events or departure_events) else []

    if split:
        out: dict[str, Calendar] = {}
        for name, events, zones in (
            ("arrivals", arrival_events, tzids),
            ("departures", departure_events, tzids),
            ("stays", stay_events, []),
        ):
            cal = _new_calendar(f"Guest {name.title()}", zones)
            _add_events(cal, events)
            out[name] = cal
        return out

    cal = _new_calendar("Wedding Guest Arrivals", tzids)
    _add_events(cal, arrival_events)
    _add_events(cal, departure_events)
    _add_events(cal, stay_events)
    return {"combined": cal}


def write_calendars(
    calendars: dict[str, Calendar],
    output: Path,
    *,
    split: bool,
) -> list[Path]:
    """Write calendar(s) to disk; return paths written."""
    written: list[Path] = []
    if split:
        out_dir = output if output.suffix == "" else output.parent
        # If user passed wedding.ics with --split, write siblings beside it.
        if output.suffix.lower() == ".ics":
            out_dir = output.parent
            stem_prefix = ""
        else:
            out_dir.mkdir(parents=True, exist_ok=True)
            stem_prefix = ""

        out_dir = out_dir if out_dir != Path("") else Path(".")
        out_dir.mkdir(parents=True, exist_ok=True)

        for name, cal in calendars.items():
            path = out_dir / f"{stem_prefix}{name}.ics"
            path.write_bytes(cal.to_ical())
            written.append(path)
        return written

    output.parent.mkdir(parents=True, exist_ok=True)
    cal = calendars["combined"]
    output.write_bytes(cal.to_ical())
    written.append(output)
    return written
