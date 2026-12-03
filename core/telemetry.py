from __future__ import annotations

import numpy as np
import pandas as pd


class TelemetryData:

    def __init__(self, source):

        data = source.get_car_data() if hasattr(source, "get_car_data") else source
        self.car_data = pd.DataFrame(data).copy()
        if "SessionTime" in self.car_data:
            self.car_data = (self.car_data.dropna(subset=["SessionTime"])
                             .sort_values("SessionTime")
                             .drop_duplicates("SessionTime", keep="last"))
        self.times_ms = (
            self.car_data["SessionTime"].dt.total_seconds().to_numpy(dtype=float) * 1000
            if "SessionTime" in self.car_data and not self.car_data.empty else np.array([])
        )
        self.channels = {key: self.car_data[column].to_numpy(copy=False)
                         for key, column in {"speed": "Speed", "gear": "nGear", "throttle": "Throttle",
                                             "brake": "Brake", "rpm": "RPM", "drs": "DRS"}.items()
                         if column in self.car_data}

    def get_sample(self, frame):
        if self.car_data.empty:
            return None
        frame = max(0, min(frame, len(self.car_data) - 1))

        return {key: None if key not in self.channels or pd.isna(self.channels[key][frame]) else self.channels[key][frame]
                for key in ("speed", "gear", "throttle", "brake", "rpm", "drs")}

    def get_sample_at_time(
        self,
        timestamp: pd.Timedelta
    ) -> dict[str, object] | None:
        if len(self.car_data) == 0:
            return None

        if not len(self.times_ms):
            return None
        time_ms = timestamp.total_seconds() * 1000
        index = int(np.searchsorted(self.times_ms, time_ms, side="right") - 1)
        if index < 0 or time_ms > self.times_ms[-1] or time_ms - self.times_ms[index] > 2000:
            return None
        return self.get_sample(index)

    @staticmethod
    def _sample_row(row):
        channels = {"speed": "Speed", "gear": "nGear", "throttle": "Throttle",
                    "brake": "Brake", "rpm": "RPM", "drs": "DRS"}
        return {key: None if pd.isna(row.get(column)) else row.get(column)
                for key, column in channels.items()}
