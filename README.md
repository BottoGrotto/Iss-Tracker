# ISS Tracker

`ISS Tracker` is a beginner-friendly Python CLI that fetches current ISS orbital data from CelesTrak and tells you when the station will next pass over a location.

## Features

- Fetches the latest ISS TLE data at runtime.
- Computes the next pass locally using orbital propagation.
- Converts pass times into your local timezone or an explicit IANA timezone.
- Prints rise, peak, and set times plus the maximum elevation.
- Serves a local Three.js visualizer showing the ISS above a 3D globe.

## Requirements

- Python 3.12+
- `skyfield`

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

## Usage

```bash
python -m iss_tracker --lat 34.0522 --lon -118.2437
```

Optional arguments:

- `--altitude` observer altitude in meters. Defaults to `0`.
- `--timezone` IANA timezone name. Defaults to your machine's local timezone.
- `--search-hours` how far ahead to search for the next pass. Defaults to `24`.

Example with explicit timezone:

```bash
python -m iss_tracker --lat 34.0522 --lon -118.2437 --timezone America/Los_Angeles
```

## Visualizer

Run the local web server:

```bash
python -m iss_tracker.visualizer --host 127.0.0.1 --port 8000
```

Then open `http://127.0.0.1:8000` in a browser. The page polls the Python backend every 5 seconds for the current ISS latitude, longitude, and altitude, and renders the station above a rotating globe using local Three.js assets served by the Python app.

If the browser environment blocks WebGL, the page automatically falls back to a live 2D canvas view so ISS position data still renders.

## Notes

- Passes are computed for a clear horizon. Buildings, terrain, daylight, and weather are not considered.
- If no pass is found in the search window, the CLI will tell you instead of failing silently.
- ISS TLE data is cached locally for 2 hours in `.cache/iss_tle.json` to avoid excessive requests to CelesTrak. If the network fetch fails, the app will fall back to the most recent cached TLE when available.
