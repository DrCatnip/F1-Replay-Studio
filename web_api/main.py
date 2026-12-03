from __future__ import annotations

import logging
import math
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

import fastf1
import pandas as pd
import requests
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware


MIN_YEAR = 2023
SESSION_CODES = {"FP1", "FP2", "FP3", "Q", "R", "S", "SQ", "SS"}
OPENF1_SESSION_NAMES = {
    "FP1": "Practice 1",
    "FP2": "Practice 2",
    "FP3": "Practice 3",
    "Q": "Qualifying",
    "R": "Race",
    "S": "Sprint",
    "SQ": "Sprint Qualifying",
    "SS": "Sprint Shootout",
}
OPENF1_BASE_URL = "https://api.openf1.org/v1"
DRIVER_COLORS = ("#f7768e", "#7aa2f7", "#9ece6a", "#e0af68", "#bb9af7", "#2ac3de")

logger = logging.getLogger(__name__)
cache_dir = Path(os.environ.get("F1_REPLAY_CACHE", "/tmp/f1-replay-cache"))
cache_dir.mkdir(parents=True, exist_ok=True)
fastf1.Cache.enable_cache(str(cache_dir))

app = FastAPI(title="F1 Replay Studio API", version="1.0.0")
app.add_middleware(GZipMiddleware, minimum_size=1000)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip()
        for origin in os.environ.get(
            "FRONTEND_ORIGINS", "http://localhost:5173"
        ).split(",")
        if origin.strip()
    ],
    allow_origin_regex=r"https://[a-zA-Z0-9-]+\.onrender\.com",
    allow_methods=["GET"],
    allow_headers=["*"],
)


def _session_code(name: str) -> str | None:
    normalized = name.strip().casefold()
    return {
        "practice 1": "FP1",
        "practice 2": "FP2",
        "practice 3": "FP3",
        "qualifying": "Q",
        "race": "R",
        "sprint": "S",
        "sprint qualifying": "SQ",
        "sprint shootout": "SS",
    }.get(normalized)


def _schedule_events(schedule: pd.DataFrame) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for _, row in schedule.iterrows():
        event_name = row.get("EventName")
        if not isinstance(event_name, str) or not event_name.strip():
            continue

        sessions = []
        for index in range(1, 6):
            name = row.get(f"Session{index}")
            if not isinstance(name, str) or not name.strip():
                continue
            code = _session_code(name)
            if code in SESSION_CODES:
                sessions.append({"name": name, "code": code})

        event_date = row.get("EventDate")
        if pd.isna(event_date):
            event_date = None
        elif hasattr(event_date, "isoformat"):
            event_date = event_date.isoformat()
        else:
            event_date = str(event_date)

        round_number = row.get("RoundNumber")
        events.append(
            {
                "round": int(round_number) if pd.notna(round_number) else None,
                "name": event_name,
                "location": str(row.get("Location", "")),
                "country": str(row.get("Country", "")),
                "date": event_date,
                "sessions": sessions,
            }
        )
    return events


def _openf1_get(endpoint: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    try:
        response = requests.get(
            f"{OPENF1_BASE_URL}/{endpoint}",
            params=params,
            timeout=(5, 45),
        )
    except requests.RequestException as error:
        logger.exception("OpenF1 request failed for %s", endpoint)
        raise HTTPException(
            status_code=503,
            detail="OpenF1 historical data is temporarily unavailable. Try again later.",
        ) from error

    if response.status_code == 404:
        return []
    if not response.ok:
        logger.warning("OpenF1 %s returned HTTP %s", endpoint, response.status_code)
        raise HTTPException(
            status_code=503,
            detail="OpenF1 historical data is temporarily unavailable. Try again later.",
        )

    try:
        data = response.json()
    except ValueError as error:
        logger.exception("OpenF1 returned invalid JSON for %s", endpoint)
        raise HTTPException(
            status_code=502,
            detail="OpenF1 returned an invalid historical-data response.",
        ) from error
    if not isinstance(data, list):
        logger.warning("OpenF1 %s returned an unexpected response shape", endpoint)
        raise HTTPException(
            status_code=502,
            detail="OpenF1 returned an invalid historical-data response.",
        )
    return data


def _sample_openf1_position_data(
    records: list[dict[str, Any]], max_points: int = 1800
) -> list[tuple[float, float, float]]:
    points: list[tuple[float, float, float]] = []
    for record in records:
        try:
            timestamp = datetime.fromisoformat(
                str(record["date"]).replace("Z", "+00:00")
            )
            if timestamp.tzinfo is None:
                timestamp = timestamp.replace(tzinfo=timezone.utc)
            point = (timestamp.timestamp(), float(record["x"]), float(record["y"]))
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if all(math.isfinite(value) for value in point):
            points.append(point)

    points.sort(key=lambda point: point[0])
    deduplicated: list[tuple[float, float, float]] = []
    for point in points:
        if deduplicated and point[0] == deduplicated[-1][0]:
            deduplicated[-1] = point
        else:
            deduplicated.append(point)
    if not deduplicated:
        return []

    step = max(1, math.ceil(len(deduplicated) / max_points))
    sampled = deduplicated[::step]
    if sampled[-1] != deduplicated[-1]:
        sampled.append(deduplicated[-1])
    return sampled


def _fetch_driver_positions(
    request: tuple[int, str],
) -> list[tuple[float, float, float]]:
    session_key, driver_number = request
    records = _openf1_get(
        "location",
        {"session_key": session_key, "driver_number": driver_number},
    )
    return _sample_openf1_position_data(records)


def _normalize_event_name(value: str) -> str:
    return "".join(character for character in value.casefold() if character.isalnum())


def _scalar(value: Any, fallback: str = "—") -> str:
    if value is None or pd.isna(value):
        return fallback
    return str(value)


@lru_cache(maxsize=4)
def _load_openf1_replay(
    year: int, round_number: int, session_code: str
) -> dict[str, Any]:
    try:
        schedule = fastf1.get_event_schedule(year, include_testing=False)
    except (ValueError, KeyError) as error:
        raise HTTPException(status_code=404, detail=f"Schedule unavailable: {error}") from error

    event_rows = schedule[schedule["RoundNumber"] == round_number]
    if event_rows.empty:
        raise HTTPException(status_code=404, detail="Event not found in this season.")
    event = event_rows.iloc[0]
    event_name = event.get("EventName")
    if not isinstance(event_name, str) or not event_name.strip():
        raise HTTPException(status_code=404, detail="Event metadata is unavailable.")

    meetings = _openf1_get("meetings", {"year": year})
    normalized_event_name = _normalize_event_name(event_name)
    meeting = next(
        (
            candidate
            for candidate in meetings
            if isinstance(candidate.get("meeting_name"), str)
            and _normalize_event_name(candidate["meeting_name"]) == normalized_event_name
        ),
        None,
    )
    if meeting is None:
        raise HTTPException(
            status_code=404,
            detail="This event is not available in the OpenF1 historical archive.",
        )

    meeting_key = meeting.get("meeting_key")
    if meeting_key is None:
        raise HTTPException(status_code=502, detail="OpenF1 returned invalid event metadata.")
    session_name = OPENF1_SESSION_NAMES[session_code]
    sessions = _openf1_get(
        "sessions",
        {"meeting_key": meeting_key, "session_name": session_name},
    )
    if not sessions:
        raise HTTPException(
            status_code=404,
            detail="This session is not available in the OpenF1 historical archive.",
        )

    session_key = sessions[0].get("session_key")
    if session_key is None:
        raise HTTPException(status_code=502, detail="OpenF1 returned invalid session metadata.")
    driver_records = _openf1_get("drivers", {"session_key": session_key})
    valid_driver_records: list[dict[str, Any]] = []
    for driver in driver_records:
        try:
            driver_number = int(driver["driver_number"])
        except (KeyError, TypeError, ValueError):
            logger.warning("OpenF1 returned driver metadata without a numeric driver number")
            continue
        valid_driver_records.append({**driver, "driver_number": driver_number})
    driver_records = sorted(
        valid_driver_records,
        key=lambda driver: driver["driver_number"],
    )
    if not driver_records:
        raise HTTPException(
            status_code=503,
            detail="OpenF1 did not provide driver data for this session.",
        )

    requests_to_fetch = [
        (int(session_key), str(driver["driver_number"]))
        for driver in driver_records
    ]
    with ThreadPoolExecutor(max_workers=3) as executor:
        position_sets = list(executor.map(_fetch_driver_positions, requests_to_fetch))

    valid_drivers = [
        (driver, positions)
        for driver, positions in zip(driver_records, position_sets)
        if positions
    ]
    if not valid_drivers:
        raise HTTPException(
            status_code=503,
            detail="OpenF1 did not provide position data for this session. Try another session.",
        )

    start_timestamp = min(
        positions[0][0]
        for _, positions in valid_drivers
    )
    drivers: list[dict[str, Any]] = []
    all_times: list[float] = []
    track: list[list[float]] = []
    for metadata, positions in valid_drivers:
        number = str(metadata["driver_number"])
        abbreviation = metadata.get("name_acronym")
        if not isinstance(abbreviation, str) or not abbreviation:
            abbreviation = number
        team_color = metadata.get("team_colour")
        if isinstance(team_color, str) and len(team_color) == 6:
            team_color = f"#{team_color}"
        else:
            team_color = DRIVER_COLORS[len(drivers) % len(DRIVER_COLORS)]

        sampled_positions = [
            [timestamp - start_timestamp, x, y]
            for timestamp, x, y in positions
        ]
        if not track:
            track = [[point[1], point[2]] for point in sampled_positions]
        all_times.extend(point[0] for point in sampled_positions)
        drivers.append(
            {
                "abbreviation": abbreviation,
                "number": number,
                "team": _scalar(metadata.get("team_name")),
                "color": team_color,
                "classification": "—",
                "positions": sampled_positions,
            }
        )

    return {
        "year": year,
        "event": event_name,
        "session": session_code,
        "session_name": session_name,
        "start_time_s": min(all_times),
        "end_time_s": max(all_times),
        "track": track,
        "drivers": drivers,
    }


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/schedule/{year}")
def schedule(year: int) -> dict[str, Any]:
    if year < MIN_YEAR or year > pd.Timestamp.now().year:
        raise HTTPException(
            status_code=400,
            detail=f"Choose a season between {MIN_YEAR} and {pd.Timestamp.now().year}.",
        )
    try:
        frame = fastf1.get_event_schedule(year, include_testing=False)
    except (ValueError, KeyError) as error:
        raise HTTPException(status_code=404, detail=f"Schedule unavailable: {error}") from error
    return {"year": year, "events": _schedule_events(frame)}


@app.get("/api/replay/{year}/{round_number}/{session_code}")
def replay(year: int, round_number: int, session_code: str) -> dict[str, Any]:
    session_code = session_code.upper()
    if year < MIN_YEAR or year > pd.Timestamp.now().year:
        raise HTTPException(
            status_code=400,
            detail=f"Choose a season between {MIN_YEAR} and {pd.Timestamp.now().year}.",
        )
    if not 1 <= round_number <= 30:
        raise HTTPException(status_code=400, detail="Invalid event round.")
    if session_code not in SESSION_CODES:
        raise HTTPException(status_code=400, detail="Unsupported session type.")
    return _load_openf1_replay(year, round_number, session_code)
