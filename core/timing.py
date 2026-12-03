"""Indexed, backwards-seek-safe session timelines."""
from __future__ import annotations
import numpy as np
import pandas as pd


class TimeSeries:
    def __init__(self, data=None, time_column="Time", deduplicate=True):
        frame = pd.DataFrame(data).copy()
        if time_column not in frame:
            frame = pd.DataFrame(columns=[time_column])
        frame[time_column] = pd.to_timedelta(frame[time_column], errors="coerce")
        frame = frame.dropna(subset=[time_column]).sort_values(time_column, kind="stable")
        if deduplicate:
            frame = frame.drop_duplicates(time_column, keep="last")
        self.frame = frame
        self.times = frame[time_column].dt.total_seconds().to_numpy(dtype=float)
        self.records = frame.to_dict("records")

    def index_at(self, timestamp):
        seconds = timestamp.total_seconds() if hasattr(timestamp, "total_seconds") else float(timestamp)
        return int(np.searchsorted(self.times, seconds, side="right") - 1)

    def at(self, timestamp):
        index = self.index_at(timestamp)
        return self.records[index] if index >= 0 else {}

    def until(self, timestamp, limit=None):
        end = self.index_at(timestamp) + 1
        return self.records[max(0, end - limit) if limit else 0:end]


def optional_frame(session, name):
    # Provider properties can raise when a channel was not supplied.
    try:
        return pd.DataFrame(getattr(session, name, None)).copy()
    except Exception:
        return pd.DataFrame()


def optional_value(session, name):
    try:
        return getattr(session, name, None)
    except Exception:
        return None
