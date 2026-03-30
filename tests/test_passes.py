from __future__ import annotations

import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

from iss_tracker.passes import (
    DEFAULT_TLE_CACHE_TTL,
    PassPredictionError,
    current_iss_position,
    fetch_open_notify_position,
    fetch_iss_tle,
    fetch_iss_tle_cached,
    load_cached_tle,
    save_cached_tle,
    sample_iss_positions,
    resolve_timezone,
    validate_coordinates,
)


class PassesTests(unittest.TestCase):
    def test_validate_coordinates_rejects_invalid_values(self) -> None:
        with self.assertRaisesRegex(ValueError, "Latitude"):
            validate_coordinates(100.0, 0.0)
        with self.assertRaisesRegex(ValueError, "Longitude"):
            validate_coordinates(0.0, 200.0)

    def test_resolve_timezone_rejects_unknown_value(self) -> None:
        with self.assertRaisesRegex(ValueError, "Unknown timezone"):
            resolve_timezone("Mars/Olympus_Mons")

    def test_resolve_timezone_returns_named_zone(self) -> None:
        tz = resolve_timezone("UTC")
        self.assertIsInstance(tz, ZoneInfo)
        self.assertEqual(tz.key, "UTC")

    def test_fetch_iss_tle_requires_three_lines(self) -> None:
        session = mock.Mock()
        session.get.return_value.text = "ISS\nLINE1"
        session.get.return_value.raise_for_status.return_value = None

        with self.assertRaises(PassPredictionError):
            fetch_iss_tle(session)

    def test_current_iss_position_uses_geographic_coordinates(self) -> None:
        satellite = mock.Mock()
        fake_time = mock.Mock()
        fake_time.utc_datetime.return_value = datetime(2026, 3, 30, 19, 15, tzinfo=timezone.utc)
        geocentric = mock.Mock()
        geocentric.t = fake_time
        satellite.at.return_value = geocentric

        geographic = mock.Mock()
        geographic.latitude.degrees = 12.34
        geographic.longitude.degrees = -56.78
        geographic.elevation.km = 420.1

        with (
            mock.patch("iss_tracker.passes.load.timescale") as timescale_mock,
            mock.patch("iss_tracker.passes.wgs84.geographic_position_of", return_value=geographic),
        ):
            timescale_mock.return_value.from_datetime.return_value = mock.sentinel.sample_time
            result = current_iss_position(satellite)

        satellite.at.assert_called_once_with(mock.sentinel.sample_time)
        self.assertEqual(result.latitude_degrees, 12.34)
        self.assertEqual(result.longitude_degrees, -56.78)
        self.assertEqual(result.altitude_km, 420.1)

    def test_sample_iss_positions_returns_one_result_per_offset(self) -> None:
        satellite = mock.Mock()
        with mock.patch("iss_tracker.passes.iss_position_at", side_effect=["a", "b", "c"]) as position_mock:
            results = sample_iss_positions(satellite, [-10, 0, 10])

        self.assertEqual(results, ["a", "b", "c"])
        self.assertEqual(position_mock.call_count, 3)

    def test_fetch_iss_tle_cached_prefers_fresh_cache(self) -> None:
        cache_path = Path("/tmp/test_iss_tle_cache.json")
        save_cached_tle(
            "ISS",
            "L1",
            "L2",
            datetime(2026, 3, 30, 20, 0, tzinfo=timezone.utc),
            cache_path,
        )
        session = mock.Mock()

        tle = fetch_iss_tle_cached(
            session,
            cache_path=cache_path,
            now=datetime(2026, 3, 30, 20, 30, tzinfo=timezone.utc),
        )

        self.assertEqual(tle, ("ISS", "L1", "L2"))
        session.get.assert_not_called()
        cache_path.unlink(missing_ok=True)

    def test_fetch_iss_tle_cached_falls_back_to_stale_cache_on_error(self) -> None:
        cache_path = Path("/tmp/test_iss_tle_stale_cache.json")
        save_cached_tle(
            "ISS",
            "L1",
            "L2",
            datetime(2026, 3, 30, 10, 0, tzinfo=timezone.utc),
            cache_path,
        )
        session = mock.Mock()
        session.get.side_effect = RuntimeError("blocked")

        tle = fetch_iss_tle_cached(
            session,
            cache_path=cache_path,
            now=datetime(2026, 3, 30, 20, 30, tzinfo=timezone.utc),
        )

        self.assertEqual(tle, ("ISS", "L1", "L2"))
        cache_path.unlink(missing_ok=True)

    def test_fetch_open_notify_position_parses_response(self) -> None:
        session = mock.Mock()
        session.get.return_value.json.return_value = {
            "message": "success",
            "timestamp": 1711828800,
            "iss_position": {"latitude": "10.5", "longitude": "-20.25"},
        }
        session.get.return_value.raise_for_status.return_value = None

        position = fetch_open_notify_position(session)

        self.assertEqual(position.latitude_degrees, 10.5)
        self.assertEqual(position.longitude_degrees, -20.25)


if __name__ == "__main__":
    unittest.main()
