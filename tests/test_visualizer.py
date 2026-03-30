from __future__ import annotations

import json
import unittest

from iss_tracker import visualizer


class VisualizerTests(unittest.TestCase):
    def test_build_position_payload_returns_expected_shape(self) -> None:
        with (
            unittest.mock.patch(
                "iss_tracker.visualizer.fetch_open_notify_position",
                return_value=unittest.mock.Mock(
                    timestamp_utc=unittest.mock.Mock(isoformat=lambda: "2026-03-30T19:15:00+00:00"),
                    latitude_degrees=10.5,
                    longitude_degrees=-20.25,
                ),
            ),
            unittest.mock.patch("iss_tracker.visualizer.fetch_iss_tle_cached", return_value=("ISS", "L1", "L2")),
            unittest.mock.patch("iss_tracker.visualizer.build_satellite", return_value=unittest.mock.Mock()),
            unittest.mock.patch("iss_tracker.visualizer.current_iss_position", return_value=unittest.mock.Mock(altitude_km=420.2)),
        ):
            payload = visualizer.build_position_payload()

        self.assertEqual(payload["name"], "ISS")
        self.assertEqual(payload["latitude"], 10.5)
        self.assertEqual(payload["longitude"], -20.25)
        self.assertEqual(payload["altitudeKm"], 420.2)

    def test_build_position_payload_falls_back_to_default_altitude(self) -> None:
        with (
            unittest.mock.patch(
                "iss_tracker.visualizer.fetch_open_notify_position",
                return_value=unittest.mock.Mock(
                    timestamp_utc=unittest.mock.Mock(isoformat=lambda: "2026-03-30T19:15:00+00:00"),
                    latitude_degrees=10.5,
                    longitude_degrees=-20.25,
                ),
            ),
            unittest.mock.patch("iss_tracker.visualizer.fetch_iss_tle_cached", side_effect=RuntimeError("blocked")),
        ):
            payload = visualizer.build_position_payload()

        self.assertEqual(payload["name"], "ISS (ZARYA)")
        self.assertEqual(payload["altitudeKm"], visualizer.DEFAULT_ISS_ALTITUDE_KM)

    def test_handler_returns_json_for_position_endpoint(self) -> None:
        handler_type = visualizer.make_handler()
        self.assertTrue(hasattr(handler_type, "do_GET"))

    def test_build_track_payload_returns_samples(self) -> None:
        sample = unittest.mock.Mock(
            timestamp_utc=unittest.mock.Mock(isoformat=lambda: "2026-03-30T19:15:00+00:00"),
            latitude_degrees=10.5,
            longitude_degrees=-20.25,
            altitude_km=420.2,
        )
        with (
            unittest.mock.patch("iss_tracker.visualizer.fetch_iss_tle_cached", return_value=("ISS", "L1", "L2")),
            unittest.mock.patch("iss_tracker.visualizer.build_satellite", return_value=unittest.mock.Mock()),
            unittest.mock.patch("iss_tracker.visualizer.sample_iss_positions", return_value=[sample, sample, sample]),
        ):
            payload = visualizer.build_track_payload(window_minutes=10, step_minutes=10)

        self.assertEqual(payload["windowMinutes"], 10)
        self.assertEqual(payload["stepMinutes"], 10)
        self.assertEqual(payload["samples"][1]["offsetMinutes"], 0)
        self.assertEqual(len(payload["samples"]), 3)


if __name__ == "__main__":
    unittest.main()
