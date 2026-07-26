"""Load YAML column mapping and timezone config."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any

import yaml

REQUIRED_LOGICAL_FIELDS = (
    "respondent_name",
    "arrival_date",
    "departure_date",
)

OPTIONAL_LOGICAL_FIELDS = (
    "notes",
    "arrival_time",
    "arrival_city",
    "arrival_flight_no",
    "departure_time",
    "departure_city",
    "departure_flight_no",
)

ALL_LOGICAL_FIELDS = REQUIRED_LOGICAL_FIELDS + OPTIONAL_LOGICAL_FIELDS

_DURATION_RE = re.compile(r"^(\d+)\s*(h|m|min|mins|hours?|minutes?)?$", re.IGNORECASE)


def parse_duration(
    value: str | int | float | timedelta | None, *, default: timedelta
) -> timedelta:
    """Parse a duration like ``3h`` / ``90m``; return default when empty."""
    if value is None:
        return default
    if isinstance(value, timedelta):
        return value
    if isinstance(value, (int, float)):
        return timedelta(hours=float(value))
    text = str(value).strip().lower()
    if not text:
        return default
    match = _DURATION_RE.fullmatch(text)
    if not match:
        raise ValueError(f"invalid duration '{value}'; expected e.g. 3h, 90m")
    amount = int(match.group(1))
    unit = (match.group(2) or "h").lower()
    if unit.startswith("h"):
        return timedelta(hours=amount)
    return timedelta(minutes=amount)


@dataclass(frozen=True)
class AppConfig:
    """Column header map and timezone / duration settings."""

    columns: dict[str, str]
    airports: dict[str, str] = field(default_factory=dict)
    default_tz: str = "Asia/Karachi"
    flight_duration: timedelta = timedelta(hours=1)
    departure_travel_time: timedelta = timedelta(hours=3)
    path: Path | None = None

    def header_for(self, logical: str) -> str | None:
        return self.columns.get(logical)

    def tz_for_airport(self, airport: str | None) -> str:
        if not airport:
            return self.default_tz
        key = airport.strip().upper()
        return self.airports.get(key, self.default_tz)


def load_config(path: Path | str) -> AppConfig:
    """Load and validate a columns.yaml config file."""
    config_path = Path(path)
    if not config_path.is_file():
        raise FileNotFoundError(f"Config not found: {config_path}")

    with config_path.open(encoding="utf-8") as fh:
        raw: dict[str, Any] = yaml.safe_load(fh) or {}

    columns = raw.get("columns") or {}
    if not isinstance(columns, dict):
        raise ValueError("config 'columns' must be a mapping of logical field → CSV header")

    missing = [f for f in REQUIRED_LOGICAL_FIELDS if f not in columns or not columns[f]]
    if missing:
        raise ValueError(
            "config missing required column mappings: " + ", ".join(missing)
        )

    normalized_columns = {str(k): str(v) for k, v in columns.items() if v}

    airports_raw = raw.get("airports") or {}
    airports = {
        str(k).strip().upper(): str(v)
        for k, v in airports_raw.items()
        if k and v
    }

    default_tz = str(raw.get("default_tz") or "Asia/Karachi")
    flight_duration = parse_duration(
        raw.get("flight_duration"), default=timedelta(hours=1)
    )
    departure_travel_time = parse_duration(
        raw.get("departure_travel_time"), default=timedelta(hours=3)
    )

    return AppConfig(
        columns=normalized_columns,
        airports=airports,
        default_tz=default_tz,
        flight_duration=flight_duration,
        departure_travel_time=departure_travel_time,
        path=config_path,
    )
