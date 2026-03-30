from __future__ import annotations

import unittest
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from unittest import mock

from iss_tracker import cli
from iss_tracker.passes import PassEvent, PassResult


class CliTests(unittest.TestCase):
    def test_format_pass_report_contains_expected_fields(self) -> None:
        local_tz = ZoneInfo("America/Los_Angeles")
        result = PassResult(
            rise=PassEvent(
                label="rise",
                timestamp_utc=datetime(2026, 3, 30, 12, 0, tzinfo=timezone.utc),
                timestamp_local=datetime(2026, 3, 30, 5, 0, tzinfo=local_tz),
            ),
            peak=PassEvent(
                label="peak",
                timestamp_utc=datetime(2026, 3, 30, 12, 5, tzinfo=timezone.utc),
                timestamp_local=datetime(2026, 3, 30, 5, 5, tzinfo=local_tz),
            ),
            set_=PassEvent(
                label="set",
                timestamp_utc=datetime(2026, 3, 30, 12, 10, tzinfo=timezone.utc),
                timestamp_local=datetime(2026, 3, 30, 5, 10, tzinfo=local_tz),
            ),
            max_elevation_degrees=42.3,
            timezone_name="America/Los_Angeles",
        )

        report = cli.format_pass_report(result)

        self.assertIn("Next ISS pass", report)
        self.assertIn("Timezone: America/Los_Angeles", report)
        self.assertIn("Max elevation: 42.3 degrees", report)

    def test_main_prints_pass_report(self) -> None:
        fake_result = mock.Mock()
        fake_result.timezone_name = "UTC"
        fake_result.rise.timestamp_local.strftime.return_value = "2026-03-30 12:00:00 UTC"
        fake_result.peak.timestamp_local.strftime.return_value = "2026-03-30 12:05:00 UTC"
        fake_result.set_.timestamp_local.strftime.return_value = "2026-03-30 12:10:00 UTC"
        fake_result.max_elevation_degrees = 15.7

        with (
            mock.patch("iss_tracker.cli.resolve_timezone"),
            mock.patch("iss_tracker.cli.fetch_iss_tle_cached", return_value=("ISS", "L1", "L2")),
            mock.patch("iss_tracker.cli.build_satellite", return_value=mock.Mock()),
            mock.patch("iss_tracker.cli.find_next_pass", return_value=fake_result),
            mock.patch("builtins.print") as print_mock,
        ):
            exit_code = cli.main(["--lat", "34.0", "--lon", "-118.0"])

        self.assertEqual(exit_code, 0)
        print_mock.assert_called_once()


if __name__ == "__main__":
    unittest.main()
