from __future__ import annotations

import numpy as np
import pandas as pd
from core.timing import TimeSeries


def _value(value, default=None):
    return default if value is None or pd.isna(value) else value


class LeaderboardEngine:
    """Published timing feed with a lap-checkpoint fallback and phase-aware qualifying."""

    def __init__(self, drivers, laps=None, results=None, session_type="R",
                 timing_data=None, status_data=None, phase_starts=None, deletions=None):
        self.drivers = list(drivers)
        self.race = session_type in {"R", "S"}
        self.qualifying = session_type in {"Q", "SQ", "SS"}
        self.phase_starts = sorted(phase_starts or []) if self.qualifying else []
        self.status_data = status_data or {}
        self.deletions = deletions or {}
        self.timing = {}
        timing = pd.DataFrame(timing_data)
        if not timing.empty and {"Driver", "Time"}.issubset(timing.columns):
            self.timing = {str(driver): TimeSeries(data) for driver, data in timing.groupby("Driver")}
        self.histories = {}
        self.metadata = {}
        self._rows = []
        self._empty_series = TimeSeries()
        self.numbers = {}
        if results is not None:
            for _, row in results.iterrows():
                self.metadata[row.get("Abbreviation")] = row.to_dict()
        for driver in self.drivers:
            history = pd.DataFrame() if laps is None or "Driver" not in laps else pd.DataFrame(laps[laps["Driver"] == driver]).copy()
            if not history.empty:
                history = history.dropna(subset=["LapStartTime"]).sort_values("LapStartTime")
            records = history.to_dict("records")
            self.numbers[driver] = str(records[0].get("DriverNumber", driver)) if records else driver
            starts = np.array([row["LapStartTime"].total_seconds() for row in records])
            self.histories[driver] = (records, starts)
        self.phase_eligible = {1: set(self.drivers)}
        field_size = max(len(self.drivers), len(self.metadata))
        # FIA qualifying removes six per phase for a 22-car field, five for 20.
        # Keep capacity independent of withdrawals/no-time drivers in Q2.
        eliminated = max(5, (field_size - 10) // 2)
        for stage in range(1, min(3, len(self.phase_starts))):
            start, cutoff = self.phase_starts[stage-1], self.phase_starts[stage]
            ranked = []
            for driver in self.phase_eligible[stage]:
                values = [r["LapTime"].total_seconds() for r in self.histories[driver][0]
                          if start <= r["LapStartTime"] < cutoff and _value(r.get("Time")) is not None
                          and r["Time"] <= cutoff and _value(r.get("LapTime")) is not None
                          and not self._is_deleted(r, cutoff)]
                ranked.append((min(values) if values else float("inf"), self.drivers.index(driver), driver))
            ranked.sort()
            self.phase_eligible[stage+1] = {driver for value, _, driver in ranked[:max(0, field_size-stage*eliminated)]
                                            if value != float("inf")}

    def rows_at(self, timestamp: pd.Timedelta) -> list[dict[str, object]]:
        seconds = timestamp.total_seconds()
        rows = []
        phase = min(3, max(1, int(np.searchsorted(
            [start.total_seconds() for start in self.phase_starts], seconds, side="right")))) if self.phase_starts else 1
        for driver in self.drivers:
            records, starts = self.histories[driver]
            active_index = int(np.searchsorted(starts, seconds, side="right") - 1)
            active = records[active_index] if active_index >= 0 else {}
            known = records[:active_index + 1]
            completed = [r for r in known if _value(r.get("Time")) is not None and r["Time"] <= timestamp]
            last = completed[-1] if completed else {}
            timed = [r for r in completed if _value(r.get("LapTime")) is not None
                     and not self._is_deleted(r, timestamp)]
            best_by_phase = {}
            for record in timed:
                lap_phase = min(3, max(1, int(np.searchsorted(
                    [start.total_seconds() for start in self.phase_starts],
                    record["LapStartTime"].total_seconds(), side="right")))) if self.phase_starts else 1
                best_by_phase[lap_phase] = min(best_by_phase.get(lap_phase, float("inf")), record["LapTime"].total_seconds())
            meta = self.metadata.get(driver, {})
            position = _value(last.get("Position"))
            if position is None and self.race and not completed:
                grid = _value(meta.get("GridPosition"))
                position = grid if grid and grid > 0 else None
            pit_events = [(r[key], key == "PitInTime") for r in known
                          for key in ("PitInTime", "PitOutTime")
                          if _value(r.get(key)) is not None and r[key] <= timestamp]
            in_pit = max(pit_events, key=lambda e: e[0])[1] if pit_events else False
            number = self.numbers[driver]
            driver_status = self.status_data.get(number, self._empty_series).at(timestamp)
            in_pit = _value(driver_status.get("InPit"), in_pit)
            retired = _value(driver_status.get("Retired"), False)
            status_source = _value(driver_status.get("source"), "feed")
            feed = self.timing.get(number, self._empty_series).at(timestamp) if self.race else {}
            sector = None
            if active and last is not active:
                sector = 1
                for number in (1, 2):
                    sector_end = _value(active.get(f"Sector{number}SessionTime"))
                    if sector_end is not None and sector_end <= timestamp:
                        sector = number + 1
            rows.append({
                "driver": driver, "team": _value(meta.get("TeamName"), "--"),
                "position": int(position) if position is not None else None,
                "lap": int(_value(active.get("LapNumber"), 0)),
                "completed_laps": int(_value(last.get("LapNumber"), 0)),
                "tyre": _value(active.get("Compound"), "--"),
                "lap_time": _value(last.get("LapTime")),
                "sector": sector,
                "best": min(best_by_phase.values()) if best_by_phase else None,
                "best_by_phase": best_by_phase, "phase": phase,
                "status": ("OUT~" if status_source == "inferred" else "OUT") if retired else "PIT" if in_pit else "",
                "status_source": status_source, "retired": bool(retired),
                "feed_position": _value(feed.get("Position")),
                "feed_gap": _value(feed.get("GapToLeader")),
                "interval": _value(feed.get("IntervalToPositionAhead")),
                "timing_age": seconds - feed["Time"].total_seconds() if feed else None,
                "timing_source": "feed" if _value(feed.get("Position")) is not None else "lap",
                "gap": None,
                "checkpoint": _value(last.get("Time")),
                "crossings": {int(r["LapNumber"]): r["Time"] for r in completed},
            })
        if self.race:
            rows.sort(key=lambda r: (r["feed_position"] is None,
                                     r["feed_position"] if r["feed_position"] is not None else 999,
                                     -r["completed_laps"],
                                     r["checkpoint"].total_seconds() if r["checkpoint"] is not None else float("inf"),
                                     r["position"] or 999, self.drivers.index(r["driver"])))
            for index, row in enumerate(rows):
                row["position"] = int(row["feed_position"]) if row["feed_position"] is not None else index + 1 if row["completed_laps"] or row["position"] is not None else None
        else:
            if self.phase_starts:
                groups = {driver: 1 for driver in self.drivers}
                for stage in range(1, phase):
                    for driver in self.phase_eligible.get(stage+1, set()):
                        groups[driver] = stage + 1
                for row in rows:
                    row["phase"] = groups[row["driver"]]
                    row["best"] = row["best_by_phase"].get(row["phase"])
            rows.sort(key=lambda r: (-r["phase"], r["best"] is None, r["best"] if r["best"] is not None else float("inf")))
            for index, row in enumerate(rows):
                row["position"] = index + 1 if row["best"] is not None else None
        if rows:
            leader = rows[0]
            for row in rows:
                if self.race:
                    if row["timing_source"] == "feed":
                        row["gap"] = "LEADER" if row["position"] == 1 else self._format_feed_gap(row["feed_gap"])
                        row["interval"] = "LEADER" if row["position"] == 1 else self._format_feed_gap(row["interval"])
                        continue
                    lap = row["completed_laps"]
                    if lap in leader["crossings"] and lap in row["crossings"]:
                        delta = (row["crossings"][lap] - leader["crossings"][lap]).total_seconds()
                        row["gap"] = f"+{delta:.3f}s" if delta >= 0 else None
                elif row["phase"] == leader["phase"] and row["best"] is not None and leader["best"] is not None:
                    row["gap"] = f"+{row['best'] - leader['best']:.3f}s"
        self._rows = rows
        return rows

    def _is_deleted(self, record, timestamp):
        deleted_at = self.deletions.get((str(record.get("DriverNumber")), int(record["LapNumber"])))
        if deleted_at is not None:
            return deleted_at.at(timestamp).get("Deleted", False) if hasattr(deleted_at, "at") else timestamp >= deleted_at
        return _value(record.get("Deleted"), False)

    @staticmethod
    def _format_feed_gap(value):
        if value is None:
            return None
        text = str(value).strip()
        if "LAP" in text.upper():
            return text if text.startswith("+") else None
        if hasattr(value, "total_seconds"):
            return f"+{value.total_seconds():.3f}s"
        try:
            return f"+{float(text):.3f}s"
        except ValueError:
            return text

    def current_order(self) -> list[str]:
        return [r["driver"] for r in self._rows] if self._rows else list(self.drivers)
