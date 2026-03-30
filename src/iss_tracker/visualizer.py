from __future__ import annotations

import argparse
import json
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from typing import Sequence

import requests

from iss_tracker.passes import (
    PassPredictionError,
    build_satellite,
    current_iss_position,
    fetch_open_notify_position,
    fetch_iss_tle_cached,
    sample_iss_positions,
)

DEFAULT_ISS_ALTITUDE_KM = 420.0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Serve a Three.js ISS globe visualizer."
    )
    parser.add_argument("--host", default="127.0.0.1", help="Host to bind the server to.")
    parser.add_argument("--port", type=int, default=8000, help="Port to bind the server to.")
    return parser


def load_static_asset(name: str) -> bytes:
    return files("iss_tracker.web").joinpath(name).read_bytes()


def build_position_payload() -> dict[str, object]:
    altitude_km = DEFAULT_ISS_ALTITUDE_KM
    with requests.Session() as session:
        position = fetch_open_notify_position(session)
        try:
            name, line1, line2 = fetch_iss_tle_cached(session)
            satellite = build_satellite(name, line1, line2)
            altitude_km = current_iss_position(satellite).altitude_km
        except Exception:
            name = "ISS (ZARYA)"
    return {
        "name": name,
        "timestampUtc": position.timestamp_utc.isoformat(),
        "latitude": position.latitude_degrees,
        "longitude": position.longitude_degrees,
        "altitudeKm": altitude_km,
    }


def build_track_payload(window_minutes: int = 180, step_minutes: int = 5) -> dict[str, object]:
    if window_minutes <= 0:
        raise ValueError("window_minutes must be greater than zero")
    if step_minutes <= 0:
        raise ValueError("step_minutes must be greater than zero")

    with requests.Session() as session:
        name, line1, line2 = fetch_iss_tle_cached(session)
    satellite = build_satellite(name, line1, line2)
    offsets = list(range(-window_minutes, window_minutes + 1, step_minutes))
    samples = sample_iss_positions(satellite, offsets)
    return {
        "name": name,
        "windowMinutes": window_minutes,
        "stepMinutes": step_minutes,
        "samples": [
            {
                "offsetMinutes": offset,
                "timestampUtc": sample.timestamp_utc.isoformat(),
                "latitude": sample.latitude_degrees,
                "longitude": sample.longitude_degrees,
                "altitudeKm": sample.altitude_km,
            }
            for offset, sample in zip(offsets, samples)
        ],
    }


def make_handler():
    class VisualizerHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            if self._serve_static(send_body=True):
                return
            if self.path == "/api/iss-position":
                self._handle_position()
                return
            if self.path.startswith("/api/orbit-track"):
                self._handle_track()
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

        def do_HEAD(self) -> None:  # noqa: N802
            if self._serve_static(send_body=False):
                return
            if self.path == "/api/iss-position" or self.path.startswith("/api/orbit-track"):
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.end_headers()
                return
            self.send_error(HTTPStatus.NOT_FOUND, "Not found")

        def log_message(self, format: str, *args) -> None:  # noqa: A003
            return

        def _handle_position(self) -> None:
            try:
                payload = build_position_payload()
            except requests.RequestException as exc:
                self._send_json(HTTPStatus.BAD_GATEWAY, {"error": f"Failed to fetch ISS data: {exc}"})
                return
            except PassPredictionError as exc:
                self._send_json(HTTPStatus.BAD_GATEWAY, {"error": str(exc)})
                return
            self._send_json(HTTPStatus.OK, payload)

        def _handle_track(self) -> None:
            try:
                payload = build_track_payload()
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            except requests.RequestException as exc:
                self._send_json(HTTPStatus.BAD_GATEWAY, {"error": f"Failed to fetch ISS data: {exc}"})
                return
            except PassPredictionError as exc:
                self._send_json(HTTPStatus.BAD_GATEWAY, {"error": str(exc)})
                return
            self._send_json(HTTPStatus.OK, payload)

        def _serve_static(self, send_body: bool) -> bool:
            assets = {
                "/": ("index.html", "text/html; charset=utf-8"),
                "/index.html": ("index.html", "text/html; charset=utf-8"),
                "/app.js": ("app.js", "application/javascript; charset=utf-8"),
                "/styles.css": ("styles.css", "text/css; charset=utf-8"),
                "/vendor/three.module.js": ("vendor/three.module.js", "application/javascript; charset=utf-8"),
                "/vendor/controls/OrbitControls.js": (
                    "vendor/controls/OrbitControls.js",
                    "application/javascript; charset=utf-8",
                ),
                "/assets/earth-blue-marble-2048.jpg": (
                    "assets/earth-blue-marble-2048.jpg",
                    "image/jpeg",
                ),
            }
            asset = assets.get(self.path)
            if asset is None:
                return False

            name, content_type = asset
            payload = load_static_asset(name)
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            if send_body:
                self.wfile.write(payload)
            return True

        def _send_json(self, status: HTTPStatus, payload: dict[str, object]) -> None:
            encoded = json.dumps(payload).encode("utf-8")
            self._send_bytes(status, "application/json; charset=utf-8", encoded)

        def _send_bytes(self, status: HTTPStatus, content_type: str, payload: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    return VisualizerHandler


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    server = ThreadingHTTPServer((args.host, args.port), make_handler())
    print(f"Serving ISS visualizer at http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    print("Server stopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
