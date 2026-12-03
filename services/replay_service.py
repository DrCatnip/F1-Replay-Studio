from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class PositionData:
    """Array-backed position samples for the hot replay-render path."""

    times_ms: np.ndarray
    x: np.ndarray
    y: np.ndarray
    max_gap_ms: float = 2000.0

    def position_at(self, timestamp: pd.Timedelta) -> tuple[float, float] | None:
        if not len(self.times_ms):
            return None
        time_ms = timestamp.total_seconds() * 1000
        index = int(np.searchsorted(self.times_ms, time_ms, side="right") - 1)
        if index < 0 or time_ms > self.times_ms[-1]:
            return None
        if time_ms == self.times_ms[index] or index == len(self.times_ms) - 1:
            return float(self.x[index]), float(self.y[index])
        gap = self.times_ms[index + 1] - self.times_ms[index]
        if gap > self.max_gap_ms:
            return None
        fraction = (time_ms - self.times_ms[index]) / gap
        return (
            float(self.x[index] + fraction * (self.x[index + 1] - self.x[index])),
            float(self.y[index] + fraction * (self.y[index + 1] - self.y[index])),
        )


class ReplayService:
    """Creates replay data structures from loaded FastF1 laps."""

    def position_data_for_lap(
        self,
        lap: Any
    ) -> Any:

        return self.position_data(lap.get_pos_data())

    def position_data(self, data: Any) -> PositionData:
        if data is None or data.empty or not {"SessionTime", "X", "Y"}.issubset(data.columns):
            return PositionData(np.array([]), np.array([]), np.array([]))
        data = data.dropna(subset=["SessionTime", "X", "Y"])
        data = data[np.isfinite(data["X"]) & np.isfinite(data["Y"])]
        data = data.sort_values("SessionTime").drop_duplicates("SessionTime", keep="last")
        return PositionData(
            times_ms=data["SessionTime"].dt.total_seconds().to_numpy(dtype=float) * 1000,
            x=data["X"].to_numpy(dtype=float),
            y=data["Y"].to_numpy(dtype=float),
        )

    def time_range(
        self,
        driver_data: Mapping[str, Any]
    ) -> tuple[pd.Timedelta, pd.Timedelta]:

        start_time: pd.Timedelta | None = None
        end_time = pd.Timedelta(seconds=0)

        for pos_data in driver_data.values():
            if not len(pos_data.times_ms):
                continue
            driver_min = pd.Timedelta(milliseconds=float(pos_data.times_ms[0]))
            driver_max = pd.Timedelta(milliseconds=float(pos_data.times_ms[-1]))

            if (
                start_time is None
                or driver_min < start_time
            ):
                start_time = driver_min

            if driver_max > end_time:
                end_time = driver_max

        if start_time is None:
            start_time = pd.Timedelta(seconds=0)

        return (
            start_time,
            end_time
        )
