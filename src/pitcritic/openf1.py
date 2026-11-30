"""OpenF1 client with a committed on-disk cache; the cache is the demo fixture."""

import json
import time
from datetime import datetime, timedelta
from pathlib import Path

import requests

BASE = "https://api.openf1.org/v1"
DATA = Path(__file__).resolve().parents[2] / "data" / "openf1"
ENDPOINTS = ("laps", "stints", "pit", "race_control", "session_result", "drivers")


def _get(endpoint: str, params: dict) -> list[dict]:
    for attempt in range(8):
        r = requests.get(f"{BASE}/{endpoint}", params=params, timeout=60)
        if r.status_code == 429:
            time.sleep(2 * (attempt + 1))
            continue
        r.raise_for_status()
        return r.json()
    raise RuntimeError(f"OpenF1 rate limit not clearing for {endpoint} {params}")


def race_sessions(year: int) -> list[dict]:
    path = DATA / f"sessions_{year}.json"
    if not path.exists():
        rows = _get("sessions", {"year": year, "session_name": "Race"})
        rows = [r for r in rows if not r["is_cancelled"]]
        rows.sort(key=lambda r: r["date_start"])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(rows, indent=1))
    return json.loads(path.read_text())


def load(session_key: int, endpoint: str) -> list[dict]:
    path = DATA / str(session_key) / f"{endpoint}.json"
    if not path.exists():
        rows = _get(endpoint, {"session_key": session_key})
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(rows))
        time.sleep(0.5)
    return json.loads(path.read_text())


def starting_grid(session_key: int, year: int = 2025) -> list[dict]:
    """Qualifying order for a race: the meeting's "Qualifying" session, not Sprint Qualifying.

    Excludes grid penalties and pit-lane starts.
    """
    path = DATA / str(session_key) / "starting_grid.json"
    if not path.exists():
        meeting = next(s["meeting_key"] for s in race_sessions(year) if s["session_key"] == session_key)
        quali = _get("sessions", {"meeting_key": meeting, "session_name": "Qualifying"})
        rows = [r for r in _get("starting_grid", {"meeting_key": meeting}) if r["session_key"] == quali[0]["session_key"]]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(rows))
        time.sleep(0.5)
    return json.loads(path.read_text())


def track_outline(session_key: int, driver: int, lap_start: str, lap_seconds: float) -> list[list[int]]:
    """[[x, y], ...] car positions over one lap, cached. The first point is at the start/finish line."""
    path = DATA / str(session_key) / "track.json"
    if not path.exists():
        t0 = datetime.fromisoformat(lap_start)
        fmt = lambda t: t.strftime("%Y-%m-%dT%H:%M:%S.%f") + "+00:00"
        rows = _get("location", {
            "session_key": session_key, "driver_number": driver,
            "date>": fmt(t0), "date<": fmt(t0 + timedelta(seconds=lap_seconds)),
        })
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps([[r["x"], r["y"]] for r in rows]))
        time.sleep(0.5)
    return json.loads(path.read_text())
