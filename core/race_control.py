from __future__ import annotations
import re
import math
import numpy as np
import pandas as pd
from core.timing import TimeSeries

TRACK_FLAGS = {"1": ("GREEN", "#65d89a"), "2": ("YELLOW", "#f3cd62"),
               "4": ("SAFETY CAR", "#f3cd62"), "5": ("RED FLAG", "#ff6966"),
               "6": ("VSC", "#f3cd62"), "7": ("VSC ENDING", "#f3cd62")}


def control_messages(data, t0_date=None):
    frame = pd.DataFrame(data).copy()
    if frame.empty or "Time" not in frame:
        return pd.DataFrame(columns=["Time", "Message"])
    if pd.api.types.is_datetime64_any_dtype(frame["Time"]):
        if t0_date is None:
            return pd.DataFrame(columns=["Time", "Message"])
        frame["Time"] = frame["Time"] - t0_date
    return frame


class RaceControlEngine:
    def __init__(self, track=None, messages=None, weather=None, session_status=None, t0_date=None, laps=None):
        self.track = TimeSeries(track)
        self.messages = TimeSeries(control_messages(messages, t0_date), deduplicate=False)
        self.weather = TimeSeries(weather)
        self.session_status = TimeSeries(session_status)
        deletion_records = {}
        lap_data = pd.DataFrame(laps)
        for row in self.messages.records:
            text = str(row.get("Message", ""))
            if "DELETED" not in text.upper() and "REINSTATED" not in text.upper():
                continue
            car = re.search(r"CAR\s+(\d+)", text, re.I)
            lap = re.search(r"\bLAP\s+(\d+)", text, re.I)
            duration = re.search(r"\bTIME\s+(\d+:\d{2}\.\d{3})", text, re.I)
            number = int(lap.group(1)) if lap else None
            if car and duration and not lap_data.empty:
                value = pd.to_timedelta("0:" + duration.group(1))
                matches = lap_data[(lap_data["DriverNumber"].astype(str) == car.group(1))
                                   & (lap_data["LapTime"] == value)
                                   & (lap_data["Time"] <= row["Time"] + pd.Timedelta(seconds=2))]
                # Message lap numbers can differ after generated laps/red flags.
                # Match the reported lap time, as FastF1 itself does.
                if matches.empty:
                    continue
                if number is not None and (matches["LapNumber"] == number).any():
                    matches = matches[matches["LapNumber"] == number]
                number = int(matches.sort_values("Time").iloc[-1]["LapNumber"])
            if car and number is not None:
                key = (car.group(1), number)
                deletion_records.setdefault(key, []).append({"Time": row["Time"], "Deleted": "DELETED" in text.upper()})
        self.deletions = {key: TimeSeries(records) for key, records in deletion_records.items()}

    def state_at(self, timestamp):
        track = self.track.at(timestamp)
        code = str(track.get("Status", ""))
        name, color = TRACK_FLAGS.get(code, ("STATUS UNAVAILABLE", "#8291a8"))
        status = self.session_status.at(timestamp).get("Status", "")
        if status == "Aborted":
            name, color = TRACK_FLAGS["5"]
        elif status in {"Finished", "Finalised", "Ends"}:
            name, color = "CHEQUERED", "#e8edf5"
        return {"code": code, "flag": name, "color": color, "session_status": status,
                "weather": self.weather.at(timestamp),
                "messages": self.messages.until(timestamp, limit=100)}

    def events(self):
        return [{"Time": row["Time"], "label": TRACK_FLAGS.get(str(row.get("Status")), ("Track status", ""))[0],
                 "kind": "flag"} for row in self.track.records]

    def safety_car_at(self, timestamp, reference, leader_position):
        if (reference is None or leader_position is None or str(self.track.at(timestamp).get("Status")) != "4"
                or self.session_status.at(timestamp).get("Status") == "Aborted"):
            return None
        return self._safety_position(reference, leader_position)

    @staticmethod
    def _safety_position(reference, leader_position):
        if reference is None or leader_position is None:
            return None
        x, y = np.asarray(reference.x), np.asarray(reference.y)
        if len(x) < 2:
            return None
        x, y = np.append(x, x[0]), np.append(y, y[0])
        distance = np.concatenate(([0.], np.cumsum(np.hypot(np.diff(x), np.diff(y)))))
        if distance[-1] <= 0:
            return None
        index = int(np.argmin((x - leader_position[0]) ** 2 + (y - leader_position[1]) ** 2))
        # Provider coordinates are decimetres. This is an illustrative position,
        # not telemetry for the actual safety car.
        target = (distance[index] + 5000.) % distance[-1]
        return float(np.interp(target, distance, x)), float(np.interp(target, distance, y))

    def safety_car_visual_at(self, timestamp, reference, leader_position):
        """Seek-safe cosmetic transitions, without inventing safety-car GPS/pit data."""
        index = self.track.index_at(timestamp)
        if index < 0 or self.session_status.at(timestamp).get("Status") in {"Aborted", "Finished", "Finalised", "Ends"}:
            return None
        code = str(self.track.records[index].get("Status"))
        beginning = index
        while beginning > 0 and str(self.track.records[beginning-1].get("Status")) == code:
            beginning -= 1
        age = (timestamp - self.track.records[beginning]["Time"]).total_seconds()
        if code == "4":
            phase = "deploying" if age < 3 else "on_track"
            opacity = min(1., .25 + age / 4.)
        elif code in {"1", "2"} and beginning > 0 and str(self.track.records[beginning-1].get("Status")) == "4" and age < 3:
            phase, opacity = "returning", 1. - age / 3.
        else:
            return None
        position = self._safety_position(reference, leader_position)
        if position is None:
            return None
        return {"position": position, "phase": phase, "opacity": opacity,
                "pulse": 1. + .18 * math.sin(age * math.pi * 2)}
