"""Group guests into shared flight events and stay specs."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, time
from typing import Literal

from guest_arrivals.parse import GuestRow

Direction = Literal["arrival", "departure"]
StayMode = Literal["span", "per-day"]


@dataclass
class FlightGroup:
    """One grouped arrival or departure event."""

    direction: Direction
    grouping_key: str
    flight_no: str | None
    flight_date: date
    flight_time: time | None
    city: str | None
    names: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    ungrouped: bool = False

    @property
    def headcount(self) -> int:
        return len(self.names)


@dataclass
class StaySpec:
    """One occupancy stay event (multi-day span or single day)."""

    start_date: date
    end_date: date  # inclusive calendar end
    names: list[str] = field(default_factory=list)
    description_lines: list[str] = field(default_factory=list)
    grouping_key: str = ""
    skip_reason: str | None = None
    # Used only for skipped-stay reporting (inverted dates, etc.)
    skipped_name: str | None = None

    @property
    def party_size(self) -> int:
        return len(self.names)


@dataclass
class GroupResult:
    arrivals: list[FlightGroup] = field(default_factory=list)
    departures: list[FlightGroup] = field(default_factory=list)
    stays: list[StaySpec] = field(default_factory=list)
    skipped_stays: list[StaySpec] = field(default_factory=list)


def _flight_fields(row: GuestRow, direction: Direction) -> tuple[
    str | None, date, time | None, str | None, str | None
]:
    if direction == "arrival":
        return (
            row.arrival_flight_no,
            row.arrival_date,
            row.arrival_time,
            row.arrival_city,
            row.arrival_flight_raw,
        )
    return (
        row.departure_flight_no,
        row.departure_date,
        row.departure_time,
        row.departure_city,
        row.departure_flight_raw,
    )


def _make_grouping_key(
    direction: Direction,
    flight_no: str | None,
    flight_date: date,
    flight_time: time | None,
    city: str | None,
) -> tuple[str, bool]:
    """Return (key, ungrouped_flag)."""
    if flight_no:
        return f"{direction}|{flight_no}|{flight_date.isoformat()}", False

    time_part = flight_time.isoformat() if flight_time else ""
    city_part = (city or "").strip().casefold()
    if flight_date and (time_part or city_part):
        return (
            f"{direction}|nofn|{flight_date.isoformat()}|{time_part}|{city_part}",
            False,
        )

    # Ambiguous / empty — singleton key uses date only + marker
    return f"{direction}|ungrouped|{flight_date.isoformat()}|{time_part}|{city_part}", True


def group_flights(rows: list[GuestRow], direction: Direction) -> list[FlightGroup]:
    buckets: dict[str, FlightGroup] = {}
    singleton_counter = 0

    for row in rows:
        flight_no, flight_date, flight_time, city, _raw = _flight_fields(row, direction)
        key, ungrouped = _make_grouping_key(
            direction, flight_no, flight_date, flight_time, city
        )
        if ungrouped:
            singleton_counter += 1
            key = f"{key}|row{row.source_row}|{singleton_counter}"

        group = buckets.get(key)
        if group is None:
            group = FlightGroup(
                direction=direction,
                grouping_key=key,
                flight_no=flight_no,
                flight_date=flight_date,
                flight_time=flight_time,
                city=city,
                ungrouped=ungrouped,
            )
            buckets[key] = group

        if row.respondent_name not in group.names:
            group.names.append(row.respondent_name)
        if row.notes and row.notes not in group.notes:
            group.notes.append(row.notes)
        # Prefer a city if later rows have one and current is empty
        if not group.city and city:
            group.city = city
        # Prefer earliest known time consistency: keep first non-None
        if group.flight_time is None and flight_time is not None:
            group.flight_time = flight_time

    groups = list(buckets.values())
    for g in groups:
        g.names = sorted(set(g.names), key=lambda n: n.casefold())
        g.notes = sorted(set(g.notes), key=lambda n: n.casefold())

    groups.sort(
        key=lambda g: (
            g.flight_date,
            g.flight_time or time.min,
            g.flight_no or "",
            g.grouping_key,
        )
    )
    return groups


def _guest_notes_line(row: GuestRow) -> str | None:
    if not row.notes:
        return None
    return f"{row.respondent_name}: {row.notes}"


def _occupancy_by_day(rows: list[GuestRow]) -> dict[date, list[GuestRow]]:
    """Map each calendar day → guests present that day (arrival..departure inclusive)."""
    by_day: dict[date, list[GuestRow]] = {}
    for row in rows:
        day = row.arrival_date
        while day <= row.departure_date:
            by_day.setdefault(day, []).append(row)
            day = date.fromordinal(day.toordinal() + 1)
    for day, guests in by_day.items():
        by_day[day] = sorted(guests, key=lambda r: r.respondent_name.casefold())
    return by_day


def _names_key(names: list[str]) -> tuple[str, ...]:
    return tuple(sorted({n for n in names}, key=lambda n: n.casefold()))


def _stay_description(names: list[str], note_lines: list[str]) -> list[str]:
    lines = [
        f"Headcount: {len(names)}",
        "Guests:",
        *[f"- {name}" for name in names],
    ]
    if note_lines:
        lines.append("Notes:")
        lines.extend(f"- {n}" for n in note_lines)
    return lines


def build_stays(rows: list[GuestRow], stay_mode: StayMode = "span") -> tuple[
    list[StaySpec], list[StaySpec]
]:
    """Build occupancy stay events.

    span: merge consecutive days that share the same guest set into one
    multi-day ``In town (N)`` event.
    per-day: one all-day event per calendar day with that day's guests.
    """
    skipped: list[StaySpec] = []
    valid: list[GuestRow] = []

    for row in rows:
        if row.departure_date < row.arrival_date:
            skipped.append(
                StaySpec(
                    start_date=row.arrival_date,
                    end_date=row.departure_date,
                    names=[row.respondent_name],
                    description_lines=[f"Guest: {row.respondent_name}"],
                    grouping_key=(
                        f"stay-skip|{row.respondent_name.casefold()}|"
                        f"{row.arrival_date.isoformat()}|{row.departure_date.isoformat()}"
                    ),
                    skip_reason="departure_date before arrival_date",
                    skipped_name=row.respondent_name,
                )
            )
        else:
            valid.append(row)

    if not valid:
        return [], skipped

    by_day = _occupancy_by_day(valid)
    days = sorted(by_day.keys())
    stays: list[StaySpec] = []

    if stay_mode == "per-day":
        for day in days:
            guests = by_day[day]
            names = _names_key([g.respondent_name for g in guests])
            note_lines = sorted(
                {line for g in guests if (line := _guest_notes_line(g))},
                key=str.casefold,
            )
            name_list = list(names)
            stays.append(
                StaySpec(
                    start_date=day,
                    end_date=day,
                    names=name_list,
                    description_lines=_stay_description(name_list, note_lines),
                    grouping_key=f"stay|day|{day.isoformat()}|{'+'.join(names)}",
                )
            )
        return stays, skipped

    # span: merge contiguous days with identical guest sets
    segment_start = days[0]
    segment_guests = by_day[days[0]]
    segment_names = _names_key([g.respondent_name for g in segment_guests])

    def flush(start: date, end: date, guests: list[GuestRow], names: tuple[str, ...]) -> None:
        name_list = list(names)
        note_lines = sorted(
            {line for g in guests if (line := _guest_notes_line(g))},
            key=str.casefold,
        )
        stays.append(
            StaySpec(
                start_date=start,
                end_date=end,
                names=name_list,
                description_lines=_stay_description(name_list, note_lines),
                grouping_key=(
                    f"stay|span|{start.isoformat()}|{end.isoformat()}|{'+'.join(names)}"
                ),
            )
        )

    for i in range(1, len(days)):
        day = days[i]
        prev = days[i - 1]
        guests = by_day[day]
        names = _names_key([g.respondent_name for g in guests])
        contiguous = day.toordinal() == prev.toordinal() + 1
        if contiguous and names == segment_names:
            continue
        flush(segment_start, prev, segment_guests, segment_names)
        segment_start = day
        segment_guests = guests
        segment_names = names

    flush(segment_start, days[-1], segment_guests, segment_names)
    stays.sort(key=lambda s: (s.start_date, s.end_date, s.grouping_key))
    return stays, skipped


def group_all(rows: list[GuestRow], stay_mode: StayMode = "span") -> GroupResult:
    stays, skipped = build_stays(rows, stay_mode=stay_mode)
    return GroupResult(
        arrivals=group_flights(rows, "arrival"),
        departures=group_flights(rows, "departure"),
        stays=stays,
        skipped_stays=skipped,
    )
