"""Check live-state normalization with public historical OpenF1 packets.

This does not verify authenticated reception during an ongoing session.
"""
from datetime import timedelta
import json
from pathlib import Path
import sys
import time
import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core.live_state import LiveState, date


def main():
    transport = requests.Session()
    def get(endpoint, filters):
        time.sleep(2.1)  # respect the public tier's 30 requests/minute
        response = transport.get("https://api.openf1.org/v1/" + endpoint, params=filters, timeout=(5, 20))
        if response.status_code == 404:
            return []
        response.raise_for_status()
        rows = response.json()
        assert isinstance(rows, list)
        return rows
    sessions = get("sessions", {"session_key": 9158})
    assert sessions, "Historical test session unavailable"
    session = sessions[-1]
    key = session["session_key"]
    start = date(session["date_start"]) + timedelta(minutes=20)
    stop = start + timedelta(seconds=10)
    state = LiveState()
    state.ingest("sessions", [session])
    drivers = get("drivers", {"session_key": key})
    state.ingest("drivers", drivers)
    number = drivers[0]["driver_number"]
    captured = {"sessions": [session], "drivers": drivers}
    for endpoint in ("car_data", "location", "position", "intervals", "race_control", "weather"):
        filters = {"session_key": key, "date>": start.isoformat(), "date<": stop.isoformat()}
        if endpoint in {"car_data", "location", "position", "intervals"}:
            filters["driver_number"] = number
        rows = get(endpoint, filters)
        captured[endpoint] = rows
        state.ingest(endpoint, rows)
    snapshot = state.snapshot(stop)
    driver = drivers[0].get("name_acronym") or str(number)
    assert snapshot["telemetry"][driver].get("speed") is not None, "No historical telemetry sampled"
    assert snapshot["cars"], "No historical locations sampled"
    output = ROOT / "cache/live-validation"
    output.mkdir(parents=True, exist_ok=True)
    (output / "historical-packets.json").write_text(json.dumps(captured, indent=2), encoding="utf-8")
    report = {"source": "OpenF1 public historical API", "session_key": key, "drivers": len(drivers),
              "sampled_driver": driver, "counts": {name: len(rows) for name, rows in captured.items()},
              "authenticated_live_verified": False}
    (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    transport.close()


if __name__ == "__main__":
    main()
