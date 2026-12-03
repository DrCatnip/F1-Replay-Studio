"""Small, timestamp-ordered live state; old sessions never masquerade as live."""
from datetime import datetime, timezone, timedelta
import math


def date(value):
    try:
        result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return result.replace(tzinfo=timezone.utc) if result.tzinfo is None else result
    except (ValueError, TypeError):
        return None


def numeric(value):
    return value if isinstance(value, (int, float)) and math.isfinite(value) else None


class LiveState:
    def __init__(self):
        self.session = {}
        self.drivers = {}
        self.values = {}
        self.messages = {}

    def ingest(self, endpoint, records):
        if endpoint == "sessions":
            if records:
                session = records[-1]
                current_start, incoming_start = date(self.session.get("date_start")), date(session.get("date_start"))
                if current_start and incoming_start and incoming_start < current_start:
                    return
                if session.get("session_key") != self.session.get("session_key"):
                    self.drivers, self.values, self.messages = {}, {}, {}
                self.session = session.copy()
            return
        for row in records:
            if row.get("session_key") != self.session.get("session_key"):
                continue
            number = str(row.get("driver_number", ""))
            if endpoint == "drivers":
                self.drivers[number] = row.copy()
            elif endpoint == "race_control":
                stamp = date(row.get("date"))
                if stamp:
                    key = (row["date"], row.get("message"), row.get("driver_number"))
                    self.messages[key] = row.copy()
                    if len(self.messages) > 500:
                        del self.messages[min(self.messages, key=lambda key: date(key[0]))]
            else:
                stamp = date(row.get("date", row.get("date_start")))
                key = (endpoint, number)
                previous = self.values.get(key)
                if previous and numeric(previous.get("_id")) is not None and numeric(row.get("_id")) is not None and row["_id"] < previous["_id"]:
                    continue
                if endpoint == "stints":
                    order = int(row.get("stint_number") or 0)
                    previous_order = int(previous.get("stint_number") or 0) if previous else -1
                elif endpoint == "laps":
                    order = int(row.get("lap_number") or 0)
                    previous_order = int(previous.get("lap_number") or 0) if previous else -1
                else:
                    order, previous_order = stamp, date(previous.get("date")) if previous else None
                if order is not None and (previous_order is None or order >= previous_order):
                    self.values[key] = row.copy()

    def snapshot(self, now=None):
        now = now or datetime.now(timezone.utc)
        start, end = date(self.session.get("date_start")), date(self.session.get("date_end"))
        phase = "No current session"
        if start and end:
            phase = "Upcoming session" if now < start else "Session ended" if now > end else "In session"
        rows, cars, telemetry = [], [], {}
        for number, metadata in self.drivers.items():
            driver = metadata.get("name_acronym") or number
            def value(endpoint):
                return self.values.get((endpoint, number), {})
            position, interval, lap, stint = value("position"), value("intervals"), value("laps"), value("stints")
            sample = value("car_data")
            stamp = date(sample.get("date"))
            fresh = stamp is not None and 0 <= (now-stamp).total_seconds() <= 15 and phase == "In session"
            telemetry[driver] = {"speed": numeric(sample.get("speed")), "rpm": numeric(sample.get("rpm")),
                                  "gear": numeric(sample.get("n_gear")), "throttle": numeric(sample.get("throttle")),
                                  "brake": bool(sample["brake"]) if sample.get("brake") is not None else None,
                                  "drs": numeric(sample.get("drs"))} if fresh else {}
            telemetry[driver].update({"tyre": stint.get("compound") or "--", "sector": "--",
                                     "lap_time": timedelta(seconds=lap["lap_duration"]) if numeric(lap.get("lap_duration")) is not None else None})
            stamp = date(position.get("date"))
            age = max(0, (now-stamp).total_seconds()) if stamp else None
            pos = numeric(position.get("position"))
            gap = lambda v: f"+{v:.3f}s" if numeric(v) is not None else v
            rows.append({"driver": driver, "team": metadata.get("team_name", ""), "position": pos,
                         "gap": "LEADER" if pos == 1 else gap(interval.get("gap_to_leader")),
                         "interval": "LEADER" if pos == 1 else gap(interval.get("interval")),
                         "tyre": stint.get("compound") or "--", "lap": lap.get("lap_number"),
                         "timing_source": "OpenF1 live", "timing_age": age,
                         "status": "STALE" if age is not None and age > 30 else "", "status_source": "feed"})
            point = value("location")
            stamp = date(point.get("date"))
            if stamp and phase == "In session" and 0 <= (now-stamp).total_seconds() <= 15 and all(numeric(point.get(k)) is not None for k in ("x", "y")):
                cars.append({"driver": driver, "x": point["x"], "y": point["y"]})
        rows.sort(key=lambda row: (row["position"] is None, row["position"] or 999, row["driver"]))
        messages = sorted((row for row in self.messages.values() if date(row["date"]) <= now), key=lambda row: date(row["date"]))[-100:]
        latest = max((date(row.get("date")) for (endpoint, _), row in self.values.items()
                      if endpoint in {"car_data", "location", "position"} and date(row.get("date"))), default=None)
        return {"session": self.session.copy(), "phase": phase, "timing": rows, "cars": cars,
                "telemetry": telemetry, "messages": messages, "weather": self.values.get(("weather", ""), {}),
                "age_s": max(0, (now-latest).total_seconds()) if latest else None,
                "colors": {meta.get("name_acronym") or number: "#" + str(meta.get("team_colour") or "98a2b3").lstrip("#")
                           for number, meta in self.drivers.items()}}
