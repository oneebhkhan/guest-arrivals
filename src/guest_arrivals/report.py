"""Stdout run report."""

from __future__ import annotations

from pathlib import Path

from guest_arrivals.group import GroupResult
from guest_arrivals.parse import ParseResult


def print_report(
    parse_result: ParseResult,
    group_result: GroupResult,
    written: list[Path],
) -> None:
    print("=== Guest Arrivals iCal Report ===")
    print(f"Rows read:          {parse_result.rows_read}")
    print(f"Rows kept:          {len(parse_result.rows)}")
    print(f"Rows skipped:       {len(parse_result.skipped)}")
    print(f"Rows de-duped:      {parse_result.rows_deduped}")
    print(f"Warnings:           {len(parse_result.warnings)}")
    print()

    ungrouped_arr = sum(1 for g in group_result.arrivals if g.ungrouped)
    ungrouped_dep = sum(1 for g in group_result.departures if g.ungrouped)
    print(f"Arrival events:     {len(group_result.arrivals)} ({ungrouped_arr} ungrouped)")
    print(
        f"Departure events:   {len(group_result.departures)} ({ungrouped_dep} ungrouped)"
    )
    print(f"Stay events:        {len(group_result.stays)}")
    print(f"Stays skipped:      {len(group_result.skipped_stays)}")
    print()

    if parse_result.skipped:
        print("--- Skipped rows ---")
        for issue in parse_result.skipped:
            print(f"  row {issue.source_row} ({issue.name}): {issue.reason}")
        print()

    if parse_result.warnings:
        print("--- Warnings ---")
        for issue in parse_result.warnings:
            print(f"  row {issue.source_row} ({issue.name}): {issue.reason}")
        print()

    if group_result.skipped_stays:
        print("--- Skipped stays ---")
        for stay in group_result.skipped_stays:
            label = stay.skipped_name or (
                stay.names[0] if stay.names else "(unknown)"
            )
            print(f"  {label}: {stay.skip_reason}")
        print()

    print("--- Output ---")
    for path in written:
        print(f"  {path}")
