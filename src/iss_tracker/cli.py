from __future__ import annotations

import argparse
from typing import Sequence

import requests

from iss_tracker.passes import (
    PassPredictionError,
    build_satellite,
    fetch_iss_tle_cached,
    find_next_pass,
    resolve_timezone,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Report the next ISS pass for a given location."
    )
    parser.add_argument("--lat", type=float, required=True, help="Latitude in degrees.")
    parser.add_argument("--lon", type=float, required=True, help="Longitude in degrees.")
    parser.add_argument(
        "--altitude",
        type=float,
        default=0.0,
        help="Observer altitude in meters above sea level.",
    )
    parser.add_argument(
        "--timezone",
        help="IANA timezone such as America/Los_Angeles. Defaults to local timezone.",
    )
    parser.add_argument(
        "--search-hours",
        type=int,
        default=24,
        help="Hours ahead to search for the next ISS pass.",
    )
    return parser


def format_pass_report(result) -> str:
    return "\n".join(
        [
            "Next ISS pass",
            f"Timezone: {result.timezone_name}",
            f"Rise: {result.rise.timestamp_local.strftime('%Y-%m-%d %H:%M:%S %Z')}",
            f"Peak: {result.peak.timestamp_local.strftime('%Y-%m-%d %H:%M:%S %Z')}",
            f"Set: {result.set_.timestamp_local.strftime('%Y-%m-%d %H:%M:%S %Z')}",
            f"Max elevation: {result.max_elevation_degrees:.1f} degrees",
        ]
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        local_tz = resolve_timezone(args.timezone)
        with requests.Session() as session:
            name, line1, line2 = fetch_iss_tle_cached(session)
        satellite = build_satellite(name, line1, line2)
        next_pass = find_next_pass(
            satellite=satellite,
            latitude=args.lat,
            longitude=args.lon,
            altitude_m=args.altitude,
            local_tz=local_tz,
            search_hours=args.search_hours,
        )
    except ValueError as exc:
        parser.exit(2, f"Error: {exc}\n")
    except requests.RequestException as exc:
        parser.exit(1, f"Error: failed to fetch ISS data: {exc}\n")
    except PassPredictionError as exc:
        parser.exit(1, f"Error: {exc}\n")

    print(format_pass_report(next_pass))
    return 0
