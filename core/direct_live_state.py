"""Sparse direct-feed deltas adapted to the existing live panel contract."""
import base64
import copy
import json
import zlib
import math
from datetime import datetime, timezone, timedelta
from core.live_state import date
from core.race_control import TRACK_FLAGS


def merge(previous, update):
    if isinstance(update, list):
        update = {str(index): value for index, value in enumerate(update)}
    if not isinstance(update, dict):
        return update
    result = copy.deepcopy(previous) if isinstance(previous, dict) else {}
    for key, value in update.items():
        result[str(key)] = merge(result.get(str(key)), value)
    return result


def session_date(value, offset):
    parsed = date(value)
    if parsed is None:
        return None
    # SessionInfo's dates are circuit local time, while feed timestamps are UTC.
    if isinstance(value, str) and not value.endswith("Z") and "+" not in value[10:] and "-" not in value[10:]:
        try:
            sign = -1 if str(offset).startswith("-") else 1
            parts = str(offset).lstrip("+-").split(":")
            parsed -= timedelta(seconds=sign * (int(parts[0])*3600 + int(parts[1])*60))
        except (ValueError, IndexError):
            pass
    return parsed


def number(value):
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (ValueError, TypeError):
        return None


def lap_time(value):
    try:
        parts = str(value).split(":")
        return timedelta(seconds=float(parts[-1]) + (int(parts[-2])*60 if len(parts) > 1 else 0))
    except (ValueError, TypeError):
        return None


class DirectLiveState:
    def __init__(self):
        self.raw, self.stamps, self.car_data, self.locations = {}, {}, {}, {}
        self.received_topics = set()
        self.session_key = None

    def ingest(self, topic, payload, timestamp=None, initial=False):
        if topic not in {"SessionInfo", "SessionStatus", "DriverList", "TimingData", "TimingAppData", "TrackStatus", "WeatherData", "RaceControlMessages", "CarData.z", "Position.z"}:
            return
        if topic.endswith(".z") and isinstance(payload, str):
            compressed = base64.b64decode(payload)
            decoder = zlib.decompressobj(-15)
            expanded = decoder.decompress(compressed, 2**21+1)
            if len(expanded) > 2**21:
                raise ValueError("Oversized telemetry payload")
            payload = json.loads(expanded)
        if not isinstance(payload, dict):
            return
        if topic == "SessionInfo" and payload.get("Key") is not None:
            key = payload["Key"]
            if self.session_key is not None and key != self.session_key:
                self.raw, self.stamps, self.car_data, self.locations = {}, {}, {}, {}
                self.received_topics.clear()
            self.session_key = key
        self.received_topics.add(topic)
        stamp = date(timestamp)
        if topic == "TimingData" and stamp and not initial:
            payload = dict(payload)
            payload["Lines"] = {str(driver): value for driver, value in payload.get("Lines", {}).items()
                                if self.stamps.get(str(driver)) is None or stamp >= self.stamps[str(driver)]}
        if topic in {"CarData.z", "Position.z"}:
            entries = payload.get("Entries", []) if topic == "CarData.z" else payload.get("Position", [])
            entries = entries.values() if isinstance(entries, dict) else entries
            for entry in entries:
                at = date(entry.get("Utc", entry.get("Timestamp"))) or stamp
                values = entry.get("Cars", {}) if topic == "CarData.z" else entry.get("Entries", {})
                target = self.car_data if topic == "CarData.z" else self.locations
                for driver, value in values.items():
                    old = target.get(str(driver))
                    if at and (old is None or at >= old[0]):
                        target[str(driver)] = (at, merge(old[1] if old else {}, value))
            return
        self.raw[topic] = merge(self.raw.get(topic), payload)
        if topic == "RaceControlMessages":
            messages = self.raw[topic].get("Messages", {})
            if len(messages) > 500:
                keys = sorted(messages, key=lambda key: date(messages[key].get("Utc")) or datetime.min.replace(tzinfo=timezone.utc))[-500:]
                self.raw[topic]["Messages"] = {key: messages[key] for key in keys}
        if topic == "TimingData" and stamp and not initial:
            for driver in payload.get("Lines", {}):
                previous = self.stamps.get(str(driver))
                if previous is None or stamp >= previous:
                    self.stamps[str(driver)] = stamp

    def snapshot(self, now=None):
        now = now or datetime.now(timezone.utc)
        info = self.raw.get("SessionInfo", {})
        start, end = (session_date(info.get(key), info.get("GmtOffset", "00:00:00")) for key in ("StartDate", "EndDate"))
        status = self.raw.get("SessionStatus", {}).get("Status", info.get("SessionStatus", ""))
        phase = "No current session"
        if status in {"Finished", "Finalised", "Ends"}:
            phase = "Session ended"
        elif start and end:
            phase = "Upcoming session" if now < start else "In session" if now <= end or status in {"Started", "Aborted"} and now <= end+timedelta(hours=4) else "Session ended"
        rows, telemetry, cars, colors = [], {}, [], {}
        metadata = self.raw.get("DriverList", {})
        timing = self.raw.get("TimingData", {}).get("Lines", {})
        apps = self.raw.get("TimingAppData", {}).get("Lines", {})
        for racing_number, meta in metadata.items():
            if not isinstance(meta, dict) or not meta.get("Tla"):
                continue
            driver = meta["Tla"]
            line = timing.get(racing_number, {})
            pos = number(line.get("Position", line.get("Line")))
            pos = int(pos) if pos is not None else None
            stints = apps.get(racing_number, {}).get("Stints", {})
            stint = max(stints.items(), key=lambda item: int(item[0]))[1] if stints else {}
            tyre = stint.get("Compound") or "--"
            at = self.stamps.get(racing_number)
            age = max(0, (now-at).total_seconds()) if at else None
            rows.append({"driver": driver, "team": meta.get("TeamName", ""), "position": pos,
                         "gap": "LEADER" if pos == 1 else line.get("GapToLeader"),
                         "interval": "LEADER" if pos == 1 else line.get("IntervalToPositionAhead", {}).get("Value"),
                         "lap": line.get("NumberOfLaps"), "tyre": tyre, "timing_age": age,
                         "timing_source": "F1 direct", "status_source": "feed",
                         "status": "OUT" if line.get("Retired") else "PIT" if line.get("InPit") else "STALE" if age is None or age > 30 else ""})
            data = self.car_data.get(racing_number)
            fresh = data is not None and phase == "In session" and 0 <= (now-data[0]).total_seconds() <= 15
            channels = data[1].get("Channels", {}) if fresh else {}
            telemetry[driver] = {name: number(channels.get(code)) for code, name in (("0", "rpm"), ("2", "speed"), ("3", "gear"), ("4", "throttle"), ("45", "drs"))} if fresh else {}
            telemetry[driver].update({"tyre": tyre, "sector": "--", "lap_time": lap_time(line.get("LastLapTime", {}).get("Value"))})
            telemetry[driver]["brake"] = bool(number(channels["5"])) if "5" in channels else None
            point = self.locations.get(racing_number)
            if point and phase == "In session" and 0 <= (now-point[0]).total_seconds() <= 15 and all(number(point[1].get(key)) is not None for key in ("X", "Y")):
                cars.append({"driver": driver, "x": float(point[1]["X"]), "y": float(point[1]["Y"])})
            colors[driver] = "#" + str(meta.get("TeamColour") or "98a2b3").lstrip("#")
        rows.sort(key=lambda row: (row["position"] is None, row["position"] or 999, row["driver"]))
        messages = self.raw.get("RaceControlMessages", {}).get("Messages", {})
        records = [{"date": row.get("Utc"), "message": row.get("Message", ""), "driver_number": row.get("RacingNumber")}
                   for row in messages.values() if isinstance(row, dict) and date(row.get("Utc")) and date(row["Utc"]) <= now]
        records.sort(key=lambda row: date(row["date"]))
        weather = self.raw.get("WeatherData", {})
        track = self.raw.get("TrackStatus", {}).get("Status")
        latest = max(list(self.stamps.values()) + [value[0] for value in self.car_data.values()] + [value[0] for value in self.locations.values()], default=None)
        return {"session": {"session_key": info.get("Key"), "session_name": info.get("Name", ""), "country_name": info.get("Meeting", {}).get("Country", {}).get("Name", "")},
                "phase": phase, "timing": rows, "telemetry": telemetry, "cars": cars, "colors": colors,
                "messages": records[-100:], "weather": {"air_temperature": weather.get("AirTemp"), "track_temperature": weather.get("TrackTemp"),
                "wind_speed": weather.get("WindSpeed"), "rainfall": (number(weather.get("Rainfall")) or 0) > 0 or str(weather.get("Rainfall")).lower() == "true"} if weather else {},
                "age_s": max(0, (now-latest).total_seconds()) if latest else None,
                "flag": "CHEQUERED" if phase == "Session ended" else "RED FLAG" if status == "Aborted" else TRACK_FLAGS.get(str(track), ("STATUS UNAVAILABLE", ""))[0],
                "coverage": {"telemetry": bool(self.car_data), "locations": bool(self.locations)}}
