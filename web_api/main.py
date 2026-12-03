from __future__ import annotations

import math
import os
from pathlib import Path
from typing import Any

import fastf1
import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastf1.exceptions import DataNotLoadedError


MIN_YEAR = 2018
SESSION_CODES = {"FP1", "FP2", "FP3", "Q", "R", "S", "SQ", "SS"}
DRIVER_COLORS = ("#f7768e", "#7aa2f7", "#9ece6a", "#e0af68", "#bb9af7", "#2ac3de")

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


def _sample_position_data(data: Any, max_points: int = 1800) -> list[list[float]]:
    if data is None or data.empty or not {"SessionTime", "X", "Y"}.issubset(data.columns):
        return []

    frame = data[["SessionTime", "X", "Y"]].copy()
    frame["time_s"] = pd.to_timedelta(frame["SessionTime"], errors="coerce").dt.total_seconds()
    frame = frame.dropna(subset=["time_s", "X", "Y"])
    frame = frame[
        np.isfinite(frame["time_s"])
        & np.isfinite(frame["X"])
        & np.isfinite(frame["Y"])
    ]
    frame = frame.sort_values("time_s").drop_duplicates("time_s", keep="last")
    if frame.empty:
        return []

    step = max(1, math.ceil(len(frame) / max_points))
    sampled = frame.iloc[::step]
    if sampled.index[-1] != frame.index[-1]:
        sampled = pd.concat([sampled, frame.iloc[[-1]]])
    return [
        [float(time_s), float(x), float(y)]
        for time_s, x, y in sampled[["time_s", "X", "Y"]].itertuples(index=False, name=None)
    ]


def _scalar(value: Any, fallback: str = "—") -> str:
    if value is None or pd.isna(value):
        return fallback
    return str(value)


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
        raise HTTPException(status_code=400, detail="Season is outside the supported range.")
    if not 1 <= round_number <= 30:
        raise HTTPException(status_code=400, detail="Invalid event round.")
    if session_code not in SESSION_CODES:
        raise HTTPException(status_code=400, detail="Unsupported session type.")

    try:
        session = fastf1.get_session(year, round_number, session_code)
        session.load(telemetry=True, weather=False, messages=False)
    except (ValueError, KeyError) as error:
        raise HTTPException(status_code=404, detail=f"Session unavailable: {error}") from error

    try:
        laps = session.laps
    except DataNotLoadedError as error:
        raise HTTPException(
            status_code=503,
            detail="FastF1 could not load this session's timing data. Try again later.",
        ) from error
    if laps is None or laps.empty or not {"Driver", "DriverNumber"}.issubset(laps.columns):
        raise HTTPException(status_code=404, detail="This session has no replayable driver data.")

    try:
        results = session.results
    except DataNotLoadedError:
        results = pd.DataFrame()
    if results is None:
        results = pd.DataFrame()
    result_by_driver: dict[str, Any] = {}
    if isinstance(results, pd.DataFrame) and "Abbreviation" in results:
        result_by_driver = {
            str(row["Abbreviation"]): row
            for _, row in results.iterrows()
            if isinstance(row.get("Abbreviation"), str)
        }

    drivers: list[dict[str, Any]] = []
    all_times: list[float] = []
    for abbreviation in laps["Driver"].dropna().unique():
        driver_laps = laps[laps["Driver"] == abbreviation]
        if driver_laps.empty:
            continue
        car_number = str(driver_laps.iloc[0]["DriverNumber"])
        try:
            position_data = session.pos_data.get(car_number)
        except (AttributeError, DataNotLoadedError, KeyError):
            position_data = None
        points = _sample_position_data(position_data)
        if not points:
            continue

        metadata = result_by_driver.get(str(abbreviation))
        team_color = _scalar(metadata.get("TeamColor")) if metadata is not None else "—"
        if team_color != "—" and not team_color.startswith("#"):
            team_color = f"#{team_color}"
        if team_color == "—":
            team_color = DRIVER_COLORS[len(drivers) % len(DRIVER_COLORS)]

        drivers.append(
            {
                "abbreviation": str(abbreviation),
                "number": car_number,
                "team": _scalar(metadata.get("TeamName")) if metadata is not None else "—",
                "color": team_color,
                "classification": _scalar(metadata.get("Position")) if metadata is not None else "—",
                "positions": points,
            }
        )
        all_times.extend(point[0] for point in points)

    if not drivers or not all_times:
        raise HTTPException(
            status_code=503,
            detail="FastF1 did not provide position data for this session. Try another session.",
        )

    track: list[list[float]] = []
    try:
        fastest_lap = laps.pick_fastest()
        if fastest_lap is not None:
            track = _sample_position_data(fastest_lap.get_pos_data(), max_points=5000)
    except (AttributeError, KeyError, ValueError):
        track = []
    if not track:
        track = drivers[0]["positions"]

    return {
        "year": year,
        "event": str(getattr(session, "event", {}).get("EventName", round_number)),
        "session": session_code,
        "session_name": str(getattr(session, "name", session_code)),
        "start_time_s": min(all_times),
        "end_time_s": max(all_times),
        "track": [[point[1], point[2]] for point in track],
        "drivers": drivers,
    }
