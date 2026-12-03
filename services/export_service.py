"""Replay-bounded exports, shared by the UI and validation tools."""
from pathlib import Path
import pandas as pd


def _context(loaded, timestamp):
    return {"year": loaded.year, "event": loaded.event, "session": loaded.session_type,
            "replay_time_s": timestamp.total_seconds()}


def export_laps(loaded, timestamp, path):
    if loaded.analysis is None:
        raise ValueError("Lap analysis is unavailable")
    data = loaded.analysis.completed(timestamp)
    columns = [name for name in ("Driver", "LapNumber", "LapTime", "Sector1Time", "Sector2Time", "Sector3Time",
               "Compound", "Stint", "TyreLife", "LapStartTime", "Time", "PitInTime", "PitOutTime") if name in data]
    data = data[columns].copy()
    if data.empty:
        raise ValueError("Seek past a completed lap before exporting")
    # A completed lap's pit-exit timestamp can refer to a later feed update.
    for name in ("PitInTime", "PitOutTime"):
        if name in data:
            data.loc[data[name] > timestamp, name] = pd.NaT
    for name in data.select_dtypes(include=["timedelta64[ns]"]).columns:
        data.rename(columns={name: name + "_s"}, inplace=True)
        data[name + "_s"] = data[name + "_s"].dt.total_seconds()
    for key, value in _context(loaded, timestamp).items():
        data[key] = value
    data.to_csv(path, index=False)
    return len(data)


def export_timing(loaded, timestamp, path):
    data = pd.DataFrame(loaded.leaderboard_engine.rows_at(timestamp))
    if data.empty:
        raise ValueError("Timing is unavailable")
    for name in data.select_dtypes(include=["timedelta64[ns]"]).columns:
        data[name] = data[name].dt.total_seconds()
        data.rename(columns={name: name + "_s"}, inplace=True)
    for key, value in _context(loaded, timestamp).items():
        data[key] = value
    data.to_csv(path, index=False)
    return len(data)


def export_comparison(engine, selection, timestamp, path):
    result = engine.compare(*selection, timestamp)
    data = pd.DataFrame({"distance_pct": result["distance"], "estimated_delta_b_minus_a_s": result["delta"]})
    for side, driver, number in (("a", selection[0], selection[1]), ("b", selection[2], selection[3])):
        data[f"driver_{side}"] = driver
        data[f"lap_{side}"] = number
        for channel, values in result[side].items():
            units = {"speed": "_kmh", "throttle": "_pct", "elapsed": "_s"}
            data[f"{side}_{channel}{units.get(channel, '')}"] = values
    data["replay_time_s"] = timestamp.total_seconds()
    data.to_csv(path, index=False)
    return len(data)


def export_figure(figure, path):
    suffix = Path(path).suffix.lower()
    if suffix not in {".png", ".pdf", ".svg"}:
        raise ValueError("Choose PNG, PDF or SVG for a chart")
    figure.savefig(path, dpi=180, facecolor=figure.get_facecolor(), bbox_inches="tight")
