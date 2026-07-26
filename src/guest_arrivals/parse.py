"""CSV ingest, flight-number normalization, validation, and de-dup."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, time
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd
from dateutil import parser as date_parser

from guest_arrivals.config import AppConfig

# Words stripped before collapsing a flight number into an alphanumeric key.
_FLIGHT_FILLER = frozenset(
    {
        "AIRWAYS",
        "AIRLINE",
        "AIRLINES",
        "AIR",
        "FLIGHT",
        "FLT",
    }
)

_GENERIC_NOTES = frozenset({"flight", "flights"})


@dataclass(frozen=True)
class GuestRow:
    """One person / one form submission after normalization."""

    respondent_name: str
    arrival_date: date
    departure_date: date
    source_row: int
    arrival_time: time | None = None
    departure_time: time | None = None
    arrival_flight_no: str | None = None
    departure_flight_no: str | None = None
    arrival_flight_raw: str | None = None
    departure_flight_raw: str | None = None
    arrival_city: str | None = None
    departure_city: str | None = None
    notes: str | None = None


@dataclass
class ParseIssue:
    """A skipped or warned row."""

    source_row: int
    name: str
    reason: str
    severity: str = "error"  # error | warn


@dataclass
class ParseResult:
    rows: list[GuestRow] = field(default_factory=list)
    skipped: list[ParseIssue] = field(default_factory=list)
    warnings: list[ParseIssue] = field(default_factory=list)
    rows_read: int = 0
    rows_deduped: int = 0


def normalize_flight_no(raw: str | None) -> str | None:
    """Collapse noisy flight strings into a stable grouping key.

    Examples:
        QR 620 → QR620
        Ek625 → EK625
        Etihad Airways 288 → ETIHAD288
        Etihad 288 → ETIHAD288
    """
    if raw is None:
        return None
    text = str(raw).strip()
    if not text or text.lower() in {"nan", "none", "n/a", "na"}:
        return None

    tokens = re.split(r"[\s\-/]+", text.upper())
    kept = [t for t in tokens if t and t not in _FLIGHT_FILLER]
    if not kept:
        return None

    collapsed = "".join(kept)
    collapsed = re.sub(r"[^A-Z0-9]", "", collapsed)
    return collapsed or None


def _cell_str(value: Any) -> str | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    if isinstance(value, str):
        text = value.strip()
        return text or None
    if pd.isna(value):
        return None
    text = str(value).strip()
    return text or None


def _parse_date(value: Any) -> date | None:
    text = _cell_str(value)
    if text is None:
        return None
    try:
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date) and not isinstance(value, datetime):
            return value
        parsed = date_parser.parse(text, dayfirst=False, yearfirst=False)
        return parsed.date()
    except (ValueError, OverflowError, TypeError):
        return None


def _parse_time(value: Any) -> time | None:
    text = _cell_str(value)
    if text is None:
        return None
    try:
        if isinstance(value, datetime):
            return value.time().replace(microsecond=0)
        if isinstance(value, time):
            return value.replace(microsecond=0)
        # Time-only strings like "1:30:00 AM"
        parsed = date_parser.parse(text)
        return parsed.time().replace(microsecond=0)
    except (ValueError, OverflowError, TypeError):
        return None


def _normalize_notes(raw: str | None) -> str | None:
    if raw is None:
        return None
    text = raw.strip()
    if not text:
        return None
    if text.casefold() in _GENERIC_NOTES:
        return None
    return text


def _series_for(df: pd.DataFrame, header: str | None) -> pd.Series | None:
    if header is None:
        return None
    if header not in df.columns:
        return None
    return df[header]


def parse_csv(path: Path | str, config: AppConfig) -> ParseResult:
    """Read CSV, map columns, validate, and de-dup."""
    csv_path = Path(path)
    result = ParseResult()

    if not csv_path.is_file():
        raise FileNotFoundError(f"CSV not found: {csv_path}")

    df = pd.read_csv(csv_path, dtype=str, keep_default_na=False, na_values=[""])
    result.rows_read = len(df)

    if result.rows_read == 0:
        return result

    cols = config.columns
    missing_headers = [
        f"{logical}→{header}"
        for logical, header in cols.items()
        if header not in df.columns
        and logical in ("respondent_name", "arrival_date", "departure_date")
    ]
    if missing_headers:
        raise ValueError(
            "CSV missing required headers mapped in config: "
            + ", ".join(missing_headers)
        )

    name_s = _series_for(df, cols.get("respondent_name"))
    arr_date_s = _series_for(df, cols.get("arrival_date"))
    dep_date_s = _series_for(df, cols.get("departure_date"))
    arr_time_s = _series_for(df, cols.get("arrival_time"))
    dep_time_s = _series_for(df, cols.get("departure_time"))
    arr_flight_s = _series_for(df, cols.get("arrival_flight_no"))
    dep_flight_s = _series_for(df, cols.get("departure_flight_no"))
    arr_city_s = _series_for(df, cols.get("arrival_city"))
    dep_city_s = _series_for(df, cols.get("departure_city"))
    notes_s = _series_for(df, cols.get("notes"))

    parsed_rows: list[GuestRow] = []

    for idx in range(len(df)):
        # pandas index may not be 0..n contiguous; use positional + header offset
        source_row = idx + 2  # 1-based spreadsheet row including header
        name = _cell_str(name_s.iloc[idx] if name_s is not None else None) or ""

        arrival_date = _parse_date(arr_date_s.iloc[idx] if arr_date_s is not None else None)
        departure_date = _parse_date(dep_date_s.iloc[idx] if dep_date_s is not None else None)

        if not name:
            result.skipped.append(
                ParseIssue(source_row, name or "(blank)", "missing respondent_name")
            )
            continue
        if arrival_date is None:
            result.skipped.append(
                ParseIssue(source_row, name, "unparseable or missing arrival_date")
            )
            continue
        if departure_date is None:
            result.skipped.append(
                ParseIssue(source_row, name, "unparseable or missing departure_date")
            )
            continue

        arr_time_raw = arr_time_s.iloc[idx] if arr_time_s is not None else None
        dep_time_raw = dep_time_s.iloc[idx] if dep_time_s is not None else None
        arrival_time = _parse_time(arr_time_raw)
        departure_time = _parse_time(dep_time_raw)

        if _cell_str(arr_time_raw) and arrival_time is None:
            result.warnings.append(
                ParseIssue(
                    source_row, name, "unparseable arrival_time; treating as all-day", "warn"
                )
            )
        if _cell_str(dep_time_raw) and departure_time is None:
            result.warnings.append(
                ParseIssue(
                    source_row,
                    name,
                    "unparseable departure_time; treating as all-day",
                    "warn",
                )
            )

        arr_flight_raw = _cell_str(
            arr_flight_s.iloc[idx] if arr_flight_s is not None else None
        )
        dep_flight_raw = _cell_str(
            dep_flight_s.iloc[idx] if dep_flight_s is not None else None
        )

        notes_raw = _cell_str(notes_s.iloc[idx] if notes_s is not None else None)
        notes = _normalize_notes(notes_raw)

        if departure_date < arrival_date:
            result.warnings.append(
                ParseIssue(
                    source_row,
                    name,
                    "departure_date before arrival_date; stay will be skipped",
                    "warn",
                )
            )

        parsed_rows.append(
            GuestRow(
                respondent_name=name,
                arrival_date=arrival_date,
                departure_date=departure_date,
                source_row=source_row,
                arrival_time=arrival_time,
                departure_time=departure_time,
                arrival_flight_no=normalize_flight_no(arr_flight_raw),
                departure_flight_no=normalize_flight_no(dep_flight_raw),
                arrival_flight_raw=arr_flight_raw,
                departure_flight_raw=dep_flight_raw,
                arrival_city=_cell_str(
                    arr_city_s.iloc[idx] if arr_city_s is not None else None
                ),
                departure_city=_cell_str(
                    dep_city_s.iloc[idx] if dep_city_s is not None else None
                ),
                notes=notes,
            )
        )

    # De-dup on (normalized name, arrival_date, departure_date); last write wins.
    deduped: dict[tuple[str, date, date], GuestRow] = {}
    for row in parsed_rows:
        key = (row.respondent_name.casefold(), row.arrival_date, row.departure_date)
        if key in deduped:
            result.rows_deduped += 1
            result.warnings.append(
                ParseIssue(
                    row.source_row,
                    row.respondent_name,
                    "duplicate (name, arrival_date, departure_date); last write wins",
                    "warn",
                )
            )
        deduped[key] = row

    result.rows = list(deduped.values())
    # Stable order by arrival then name for reproducibility
    result.rows.sort(
        key=lambda r: (r.arrival_date, r.respondent_name.casefold(), r.source_row)
    )
    return result


def combine_datetime(
    d: date,
    t: time | None,
    tz_name: str,
) -> datetime | date:
    """Return timezone-aware datetime, or date for all-day."""
    if t is None:
        return d
    tz = ZoneInfo(tz_name)
    return datetime(d.year, d.month, d.day, t.hour, t.minute, t.second, tzinfo=tz)
