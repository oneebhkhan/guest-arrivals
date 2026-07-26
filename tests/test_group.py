"""Tests for flight grouping and stay builders."""

from __future__ import annotations

from datetime import date, time
from pathlib import Path

from guest_arrivals.config import load_config
from guest_arrivals.group import group_all, group_flights
from guest_arrivals.parse import GuestRow, parse_csv

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "columns.yaml"
LIVE = ROOT / "wedding-guest-entries.csv"


def _guest(**kwargs) -> GuestRow:
    defaults = dict(
        respondent_name="Test",
        arrival_date=date(2026, 10, 1),
        departure_date=date(2026, 10, 5),
        source_row=2,
    )
    defaults.update(kwargs)
    return GuestRow(**defaults)


def test_group_normalizes_etihad_variants():
    rows = [
        _guest(
            respondent_name="John Smith",
            arrival_date=date(2026, 10, 10),
            arrival_time=time(18, 25),
            arrival_flight_no="ETIHAD288",
            arrival_city="Abu Dhabi",
            source_row=2,
        ),
        _guest(
            respondent_name="Jane Smith",
            arrival_date=date(2026, 10, 10),
            arrival_time=time(18, 25),
            arrival_flight_no="ETIHAD288",
            arrival_city="Abu Dhabi",
            source_row=3,
        ),
    ]
    groups = group_flights(rows, "arrival")
    assert len(groups) == 1
    assert groups[0].headcount == 2
    assert set(groups[0].names) == {"John Smith", "Jane Smith"}


def test_live_csv_qr620_sept27_group():
    config = load_config(CONFIG)
    result = parse_csv(LIVE, config)
    grouped = group_all(result.rows)
    target = [
        g
        for g in grouped.arrivals
        if g.flight_no == "QR620" and g.flight_date == date(2026, 9, 27)
    ]
    assert len(target) == 1
    assert target[0].headcount == 4  # Aman, Faiza, Hafsa, Najma
    assert "John Smith" in target[0].names


def test_stay_span_groups_overlapping_occupancy():
    rows = [
        _guest(
            respondent_name="A",
            arrival_date=date(2026, 10, 1),
            departure_date=date(2026, 10, 5),
            source_row=2,
        ),
        _guest(
            respondent_name="B",
            arrival_date=date(2026, 10, 1),
            departure_date=date(2026, 10, 5),
            source_row=3,
        ),
        _guest(
            respondent_name="C",
            arrival_date=date(2026, 10, 3),
            departure_date=date(2026, 10, 5),
            source_row=4,
        ),
        _guest(
            respondent_name="Bad",
            arrival_date=date(2026, 10, 10),
            departure_date=date(2026, 10, 5),
            source_row=5,
        ),
    ]
    result = group_all(rows, stay_mode="span")
    # Oct 1-2: A,B | Oct 3-5: A,B,C
    assert len(result.stays) == 2
    first, second = result.stays
    assert first.start_date == date(2026, 10, 1)
    assert first.end_date == date(2026, 10, 2)
    assert first.party_size == 2
    assert first.names == ["A", "B"]
    assert second.start_date == date(2026, 10, 3)
    assert second.end_date == date(2026, 10, 5)
    assert second.party_size == 3
    assert second.names == ["A", "B", "C"]
    assert len(result.skipped_stays) == 1


def test_stay_per_day_aggregates_guests():
    rows = [
        _guest(
            respondent_name="A",
            arrival_date=date(2026, 10, 1),
            departure_date=date(2026, 10, 2),
            source_row=2,
        ),
        _guest(
            respondent_name="B",
            arrival_date=date(2026, 10, 1),
            departure_date=date(2026, 10, 1),
            source_row=3,
        ),
    ]
    result = group_all(rows, stay_mode="per-day")
    assert len(result.stays) == 2
    day1, day2 = result.stays
    assert day1.start_date == date(2026, 10, 1)
    assert day1.party_size == 2
    assert day1.names == ["A", "B"]
    assert day2.start_date == date(2026, 10, 2)
    assert day2.party_size == 1
    assert day2.names == ["A"]


def test_ungrouped_without_flight():
    rows = [
        _guest(
            respondent_name="Solo",
            arrival_flight_no=None,
            arrival_time=None,
            arrival_city=None,
        )
    ]
    groups = group_flights(rows, "arrival")
    assert len(groups) == 1
    assert groups[0].ungrouped is True
