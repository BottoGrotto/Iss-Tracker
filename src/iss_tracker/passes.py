from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from zoneinfo import ZoneInfoNotFoundError

from skyfield.api import EarthSatellite, wgs84, load

ISS_TLE_URL = "https://celestrak.org/NORAD/elements/gp.php?CATNR=25544&FORMAT=TLE"
DEFAULT_TLE_CACHE_TTL = timedelta(hours=2)
EVENT_LABELS = {0: "rise", 1: "peak", 2: "set"}


class PassPredictionError(RuntimeError):
    """Raised when ISS data cannot be fetched or converted into a pass."""


@dataclass(frozen=True)
class PassEvent:
    label: str
    timestamp_utc: datetime
    timestamp_local: datetime


@dataclass(frozen=True)
class PassResult:
    rise: PassEvent
    peak: PassEvent
    set_: PassEvent
    max_elevation_degrees: float
    timezone_name: str


@dataclass(frozen=True)
class CurrentISSPosition:
    timestamp_utc: datetime
    latitude_degrees: float
    longitude_degrees: float
    altitude_km: float


@dataclass(frozen=True)
class CurrentISSGroundTrack:
    timestamp_utc: datetime
    latitude_degrees: float
    longitude_degrees: float


def default_tle_cache_path() -> Path:
    return Path(__file__).resolve().parents[2] / ".cache" / "iss_tle.json"


def load_cached_tle(cache_path: Path | None = None) -> tuple[str, str, str, datetime] | None:
    cache_path = cache_path or default_tle_cache_path()
    if not cache_path.exists():
        return None
    try:
        payload = json.loads(cache_path.read_text(encoding="utf-8"))
        fetched_at = datetime.fromisoformat(payload["fetched_at"]).astimezone(timezone.utc)
        return payload["name"], payload["line1"], payload["line2"], fetched_at
    except (OSError, ValueError, KeyError, json.JSONDecodeError):
        return None


def save_cached_tle(
    name: str,
    line1: str,
    line2: str,
    fetched_at: datetime,
    cache_path: Path | None = None,
) -> None:
    cache_path = cache_path or default_tle_cache_path()
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "name": name,
        "line1": line1,
        "line2": line2,
        "fetched_at": fetched_at.astimezone(timezone.utc).isoformat(),
    }
    cache_path.write_text(json.dumps(payload), encoding="utf-8")


def validate_coordinates(latitude: float, longitude: float) -> None:
    if not -90.0 <= latitude <= 90.0:
        raise ValueError("Latitude must be between -90 and 90 degrees.")
    if not -180.0 <= longitude <= 180.0:
        raise ValueError("Longitude must be between -180 and 180 degrees.")


def resolve_timezone(timezone_name: str | None) -> ZoneInfo:
    if timezone_name:
        try:
            return ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"Unknown timezone: {timezone_name}") from exc

    local_tz = datetime.now().astimezone().tzinfo
    if isinstance(local_tz, ZoneInfo):
        return local_tz

    tz_name = getattr(local_tz, "key", None) or str(local_tz)
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


def fetch_iss_tle(session) -> tuple[str, str, str]:
    response = session.get(ISS_TLE_URL, timeout=10)
    response.raise_for_status()
    lines = [line.strip() for line in response.text.splitlines() if line.strip()]
    if len(lines) < 3:
        raise PassPredictionError("Unexpected TLE response from CelesTrak.")
    return lines[0], lines[1], lines[2]


def fetch_iss_tle_cached(
    session,
    cache_path: Path | None = None,
    ttl: timedelta = DEFAULT_TLE_CACHE_TTL,
    now: datetime | None = None,
) -> tuple[str, str, str]:
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    cached = load_cached_tle(cache_path)
    if cached is not None:
        cached_name, cached_line1, cached_line2, fetched_at = cached
        if now - fetched_at < ttl:
            return cached_name, cached_line1, cached_line2

    try:
        name, line1, line2 = fetch_iss_tle(session)
    except Exception:
        if cached is not None:
            return cached[0], cached[1], cached[2]
        raise

    save_cached_tle(name, line1, line2, now, cache_path)
    return name, line1, line2


def build_satellite(name: str, line1: str, line2: str) -> EarthSatellite:
    ts = load.timescale(builtin=True)
    return EarthSatellite(line1, line2, name, ts)


def _event_to_datetime(event_time, local_tz: ZoneInfo, label: str) -> PassEvent:
    timestamp_utc = event_time.utc_datetime().replace(tzinfo=timezone.utc)
    return PassEvent(
        label=label,
        timestamp_utc=timestamp_utc,
        timestamp_local=timestamp_utc.astimezone(local_tz),
    )


def _calculate_peak_elevation(satellite: EarthSatellite, latitude: float, longitude: float, altitude_m: float, peak_time) -> float:
    observer = wgs84.latlon(latitude, longitude, elevation_m=altitude_m)
    topocentric = (satellite - observer).at(peak_time)
    altitude, _, _ = topocentric.altaz()
    return altitude.degrees


def find_next_pass(
    satellite: EarthSatellite,
    latitude: float,
    longitude: float,
    altitude_m: float,
    local_tz: ZoneInfo,
    search_hours: int = 24,
) -> PassResult:
    validate_coordinates(latitude, longitude)
    if search_hours <= 0:
        raise ValueError("Search hours must be greater than zero.")

    observer = wgs84.latlon(latitude, longitude, elevation_m=altitude_m)
    ts = load.timescale(builtin=True)
    start = datetime.now(timezone.utc)
    end = start + timedelta(hours=search_hours)
    t0 = ts.from_datetime(start)
    t1 = ts.from_datetime(end)

    times, events = satellite.find_events(observer, t0, t1, altitude_degrees=0.0)
    if len(events) < 3:
        raise PassPredictionError(f"No ISS pass found in the next {search_hours} hours.")

    event_map = {}
    peak_time = None
    for event_time, event_code in zip(times, events):
        label = EVENT_LABELS.get(int(event_code))
        if label and label not in event_map:
            event_map[label] = _event_to_datetime(event_time, local_tz, label)
            if label == "peak":
                peak_time = event_time
        if {"rise", "peak", "set"} <= event_map.keys():
            peak_elevation = _calculate_peak_elevation(
                satellite,
                latitude,
                longitude,
                altitude_m,
                peak_time,
            )
            return PassResult(
                rise=event_map["rise"],
                peak=event_map["peak"],
                set_=event_map["set"],
                max_elevation_degrees=peak_elevation,
                timezone_name=getattr(local_tz, "key", str(local_tz)),
            )

    raise PassPredictionError(f"No complete ISS pass found in the next {search_hours} hours.")


def current_iss_position(satellite: EarthSatellite) -> CurrentISSPosition:
    return iss_position_at(satellite, datetime.now(timezone.utc))


def iss_position_at(satellite: EarthSatellite, timestamp_utc: datetime) -> CurrentISSPosition:
    if timestamp_utc.tzinfo is None:
        timestamp_utc = timestamp_utc.replace(tzinfo=timezone.utc)
    else:
        timestamp_utc = timestamp_utc.astimezone(timezone.utc)

    geocentric = satellite.at(load.timescale(builtin=True).from_datetime(timestamp_utc))
    location = wgs84.geographic_position_of(geocentric)
    timestamp_utc = geocentric.t.utc_datetime().replace(tzinfo=timezone.utc)
    return CurrentISSPosition(
        timestamp_utc=timestamp_utc,
        latitude_degrees=location.latitude.degrees,
        longitude_degrees=location.longitude.degrees,
        altitude_km=location.elevation.km,
    )


def sample_iss_positions(
    satellite: EarthSatellite,
    offsets_minutes: list[int],
    base_time_utc: datetime | None = None,
) -> list[CurrentISSPosition]:
    base_time_utc = base_time_utc or datetime.now(timezone.utc)
    return [
        iss_position_at(satellite, base_time_utc + timedelta(minutes=offset))
        for offset in offsets_minutes
    ]


def fetch_open_notify_position(session) -> CurrentISSGroundTrack:
    response = session.get("http://api.open-notify.org/iss-now.json", timeout=10)
    response.raise_for_status()
    payload = response.json()
    if payload.get("message") != "success":
        raise PassPredictionError("Open Notify did not return a successful ISS position response.")

    try:
        timestamp_utc = datetime.fromtimestamp(payload["timestamp"], tz=timezone.utc)
        iss_position = payload["iss_position"]
        latitude = float(iss_position["latitude"])
        longitude = float(iss_position["longitude"])
    except (KeyError, TypeError, ValueError) as exc:
        raise PassPredictionError("Unexpected ISS position response from Open Notify.") from exc

    return CurrentISSGroundTrack(
        timestamp_utc=timestamp_utc,
        latitude_degrees=latitude,
        longitude_degrees=longitude,
    )
