"""Lap analysis using completed laps and distance-aligned car telemetry."""
from __future__ import annotations
import numpy as np
import pandas as pd


class AnalysisEngine:
    def __init__(self, laps=None, telemetry=None, deletions=None):
        self.laps = pd.DataFrame(laps).copy()
        self.telemetry = telemetry or {}
        self.deletions = deletions or {}
        self._traces = {}
        self._drs_traces = {}

    def completed(self, timestamp, driver=None):
        if self.laps.empty or "Time" not in self.laps:
            return self.laps.iloc[:0]
        data = self.laps[self.laps["Time"].notna() & (self.laps["Time"] <= timestamp)].copy()
        if driver is not None:
            data = data[data["Driver"] == driver]
        return data

    def eligible(self, timestamp, driver=None):
        data = self.completed(timestamp, driver)
        if data.empty:
            return data
        valid = data["LapTime"].notna()
        for idx, row in data.iterrows():
            deleted_at = self.deletions.get((str(row.get("DriverNumber")), int(row["LapNumber"])))
            deleted = bool(row.get("Deleted", False)) if pd.notna(row.get("Deleted", False)) else False
            if deleted_at is not None:
                deleted = deleted_at.at(timestamp).get("Deleted", False) if hasattr(deleted_at, "at") else timestamp >= deleted_at
            if deleted:
                valid.loc[idx] = False
        return data[valid]

    def lap_options(self, driver, timestamp):
        data = self.eligible(timestamp, driver)
        return [(int(row["LapNumber"]), row["LapTime"].total_seconds()) for _, row in data.iterrows()]

    def trace(self, driver, lap_number, timestamp):
        data = self.eligible(timestamp, driver)
        if data.empty:
            raise ValueError("No completed timed lap available at this replay time")
        matches = data[data["LapNumber"] == lap_number]
        if matches.empty:
            raise ValueError("Lap unavailable or deleted at this replay time")
        lap = matches.iloc[0]
        key = (driver, lap_number)
        if key not in self._traces:
            provider = self.telemetry.get(driver)
            if provider is None or provider.car_data.empty:
                raise ValueError("Car telemetry is unavailable for this driver")
            frame = provider.car_data
            start, end = lap["LapStartTime"].total_seconds(), lap["Time"].total_seconds()
            seconds = frame["SessionTime"].dt.total_seconds().to_numpy()
            left, right = np.searchsorted(seconds, start), np.searchsorted(seconds, end, side="right")
            left, right = max(0, left - 1), min(len(seconds), right + 1)
            times = seconds[left:right]
            if len(times) < 3 or times[0] > start or times[-1] < end or np.any(np.diff(times) > 2):
                raise ValueError("Incomplete telemetry: this lap cannot be compared reliably")
            sample_times = np.concatenate(([start], times[(times > start) & (times < end)], [end]))
            speed = pd.to_numeric(frame["Speed"].iloc[left:right], errors="coerce").to_numpy()
            if not np.all(np.isfinite(speed)):
                raise ValueError("Speed data is incomplete for this lap")
            channels = {"speed": np.interp(sample_times, times, speed)}
            for name, column in (("throttle", "Throttle"), ("brake", "Brake"), ("gear", "nGear")):
                values = pd.to_numeric(frame.get(column, pd.Series(index=frame.index, dtype=float)).iloc[left:right], errors="coerce").to_numpy()
                if name in {"brake", "gear"}:
                    indices = np.clip(np.searchsorted(times, sample_times, side="right") - 1, 0, len(times)-1)
                    channels[name] = values[indices]
                else:
                    channels[name] = np.interp(sample_times, times, values)
            elapsed = sample_times - start
            distance = np.concatenate(([0.], np.cumsum(np.diff(sample_times) * (channels["speed"][:-1] + channels["speed"][1:]) / 7.2)))
            if distance[-1] <= 0:
                raise ValueError("No running telemetry on this lap")
            unique = np.concatenate(([True], np.diff(distance) > 0))
            self._traces[key] = {"distance": distance[unique] / distance[-1] * 100,
                                 "elapsed": elapsed[unique],
                                 **{name: values[unique] for name, values in channels.items()}}
        return self._traces[key], lap

    def compare(self, driver_a, lap_a, driver_b, lap_b, timestamp):
        a, lap_a_data = self.trace(driver_a, lap_a, timestamp)
        b, lap_b_data = self.trace(driver_b, lap_b, timestamp)
        grid = np.linspace(0, 100, 600)
        result = {"distance": grid, "drivers": (driver_a, driver_b), "laps": (lap_a_data, lap_b_data)}
        for name, trace in (("a", a), ("b", b)):
            previous = np.clip(np.searchsorted(trace["distance"], grid, side="right") - 1, 0, len(trace["distance"])-1)
            result[name] = {channel: trace[channel][previous] if channel in {"brake", "gear"}
                            else np.interp(grid, trace["distance"], trace[channel])
                            for channel in ("speed", "throttle", "brake", "gear", "elapsed")}
        result["delta"] = result["b"]["elapsed"] - result["a"]["elapsed"]
        return result

    def stints(self, timestamp):
        if self.laps.empty:
            return []
        data = self.laps[self.laps["LapStartTime"].notna() & (self.laps["LapStartTime"] <= timestamp)]
        result = []
        for driver, laps in data.groupby("Driver", sort=False):
            for stint, group in laps.groupby("Stint", dropna=False, sort=False) if "Stint" in laps else [(1, laps)]:
                result.append({"driver": driver, "stint": stint, "start": int(group["LapNumber"].min()),
                               "end": int(group["LapNumber"].max()), "tyre": str(group.iloc[0].get("Compound", "UNKNOWN"))})
        return result

    def drs_segments(self, driver, number, timestamp, positions):
        key = (driver, number)
        laps = self.eligible(timestamp, driver)
        matches = laps[laps.LapNumber == number] if not laps.empty else laps
        provider = self.telemetry.get(driver)
        if matches.empty or provider is None or "DRS" not in provider.car_data or positions is None:
            return []
        if key in self._drs_traces:
            return self._drs_traces[key]
        lap = matches.iloc[0]
        frame = provider.car_data
        frame = frame[frame.SessionTime.between(lap.LapStartTime, lap.Time)]
        segments, current, previous = [], [], None
        for row in frame.itertuples():
            point = positions.position_at(row.SessionTime) if row.DRS in (10, 12, 14) else None
            if point is None or (previous is not None and (row.SessionTime - previous).total_seconds() > .6):
                if len(current) > 1:
                    segments.append(current)
                current = []
            if point is not None:
                current.append(point)
            previous = row.SessionTime
        if len(current) > 1:
            segments.append(current)
        self._drs_traces[key] = segments
        return segments
