"""Tests for flight-number normalization, parse, and de-dup."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from guest_arrivals.config import load_config
from guest_arrivals.parse import normalize_flight_no, parse_csv

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "columns.yaml"
EDGE = ROOT / "samples" / "edge-cases.csv"
LIVE = ROOT / "wedding-guest-entries.csv"


@pytest.fixture
def config():
    return load_config(CONFIG)


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("QR 620", "QR620"),
        ("QR620", "QR620"),
        ("Ek625", "EK625"),
        ("Etihad 288", "ETIHAD288"),
        ("Etihad Airways 288", "ETIHAD288"),
        ("  ba-2161 ", "BA2161"),
        ("", None),
        (None, None),
        ("n/a", None),
    ],
)
def test_normalize_flight_no(raw, expected):
    assert normalize_flight_no(raw) == expected


def test_parse_live_csv(config):
    result = parse_csv(LIVE, config)
    assert result.rows_read == 29
    assert len(result.skipped) == 0
    assert len(result.rows) == 29
    names = {r.respondent_name for r in result.rows}
    assert "John Smith" in names
    john = next(r for r in result.rows if r.respondent_name == "John Smith")
    assert john.arrival_flight_no == "QR620"
    assert john.arrival_date == date(2026, 9, 27)


def test_edge_cases(config):
    result = parse_csv(EDGE, config)
    assert any(i.reason.startswith("unparseable") for i in result.skipped)
    names = {r.respondent_name for r in result.rows}
    assert "Carol BadDate" not in names
    assert "Alice Flight" in names
    assert "Bob NoTime" in names
    bob = next(r for r in result.rows if r.respondent_name == "Bob NoTime")
    assert bob.arrival_time is None
    # Eve Dup de-duped; last write wins (AC99)
    assert result.rows_deduped == 1
    eve = next(r for r in result.rows if r.respondent_name == "Eve Dup")
    assert eve.arrival_flight_no == "AC99"
    dave = next(r for r in result.rows if r.respondent_name == "Dave Inverted")
    assert dave.departure_date < dave.arrival_date
