# guest-arrivals

CLI tool that turns a Google Forms wedding-guest CSV into an iCal (`.ics`) calendar with:

- **Grouped flight arrivals** — one event per unique flight (all guests listed)
- **Grouped flight departures** — same for outbound flights
- **Stay blocks** — multi-day occupancy events (`In town (N)`) covering periods where the same set of guests is present, with all names in the description

Designed for Lahore (default timezone `Asia/Karachi`). Re-running with the same grouping keys produces stable UIDs so calendar re-imports update instead of duplicating.

## Install

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## Usage

```bash
build-ics wedding-guest-entries.csv -o wedding.ics \
  --config config/columns.yaml
```

Options:

| Flag | Default | Meaning |
|---|---|---|
| `-o` / `--output` | `wedding.ics` | Output path |
| `--config` | `config/columns.yaml` | CSV header → field map |
| `--split` | off | Write `arrivals.ics`, `departures.ics`, `stays.ics` |
| `--stay-mode` | `span` | `span` = merge consecutive days with the same guest set; `per-day` = one occupancy event per day |
| `--default-tz` | from config (`Asia/Karachi`) | IANA zone for timed flight events |
| `--flight-duration` | config / `1h` | Length of timed **arrival** blocks after landing |
| `--departure-travel-time` | config / `3h` | Departure events start this long **before** the flight (travel buffer) |

Import `wedding.ics` into Google Calendar or Apple Calendar (File → Import).

## Column config

[`config/columns.yaml`](config/columns.yaml) maps the live form headers in [`wedding-guest-entries.csv`](wedding-guest-entries.csv). If the form is retitled, edit the YAML — no code changes needed.

Flight numbers are normalized for grouping (`QR 620` / `QR620`, `Etihad 288` / `Etihad Airways 288` → same event).

## Develop

```bash
pytest
```
