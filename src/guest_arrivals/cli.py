"""CLI entrypoint: build-ics."""

from __future__ import annotations

import argparse
import sys
from datetime import timedelta
from pathlib import Path

from guest_arrivals.config import load_config, parse_duration
from guest_arrivals.group import group_all
from guest_arrivals.ics_build import build_calendars, write_calendars
from guest_arrivals.parse import parse_csv
from guest_arrivals.report import print_report


def _cli_duration(value: str) -> timedelta:
    try:
        return parse_duration(value, default=timedelta(0))
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="build-ics",
        description=(
            "Turn a Google Forms guest CSV into an iCal (.ics) file with "
            "grouped flight arrivals/departures and stay events."
        ),
    )
    parser.add_argument("input", type=Path, help="Path to guest CSV export")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("wedding.ics"),
        help="Output .ics path (default: wedding.ics)",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="YAML column map (default: config/columns.yaml next to CWD)",
    )
    parser.add_argument(
        "--split",
        action="store_true",
        help="Write arrivals.ics, departures.ics, and stays.ics separately",
    )
    parser.add_argument(
        "--stay-mode",
        choices=("span", "per-day"),
        default="span",
        help="Stay events as multi-day blocks (span) or one event per day",
    )
    parser.add_argument(
        "--default-tz",
        default=None,
        help="IANA timezone for flight times (overrides config default_tz)",
    )
    parser.add_argument(
        "--flight-duration",
        type=_cli_duration,
        default=None,
        help="Duration of timed arrival events (default: config / 1h)",
    )
    parser.add_argument(
        "--departure-travel-time",
        type=_cli_duration,
        default=None,
        help=(
            "How long before departure the event starts "
            "(travel-to-airport buffer; default: config / 3h)"
        ),
    )
    return parser


def _resolve_config(path: Path | None) -> Path:
    if path is not None:
        return path
    candidates = [
        Path("config/columns.yaml"),
        Path(__file__).resolve().parents[2] / "config" / "columns.yaml",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(
        "No config found. Pass --config or place config/columns.yaml in the working directory."
    )


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        config_path = _resolve_config(args.config)
        config = load_config(config_path)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    default_tz = args.default_tz or config.default_tz
    flight_duration = args.flight_duration or config.flight_duration
    departure_travel_time = (
        args.departure_travel_time or config.departure_travel_time
    )

    try:
        parse_result = parse_csv(args.input, config)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if parse_result.rows_read == 0:
        print("error: CSV is empty (no data rows).", file=sys.stderr)
        return 1

    if not parse_result.rows:
        print(
            "error: no valid guest rows after validation; see skipped rows below.",
            file=sys.stderr,
        )
        print_report(parse_result, group_all([]), [])
        return 1

    group_result = group_all(parse_result.rows, stay_mode=args.stay_mode)
    calendars = build_calendars(
        group_result.arrivals,
        group_result.departures,
        group_result.stays,
        default_tz=default_tz,
        flight_duration=flight_duration,
        departure_travel_time=departure_travel_time,
        split=args.split,
    )
    written = write_calendars(calendars, args.output, split=args.split)
    print_report(parse_result, group_result, written)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
