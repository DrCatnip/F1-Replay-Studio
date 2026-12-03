"""Isolate the version-sensitive FastF1 timing adapter from application code."""
from __future__ import annotations
import logging
import pandas as pd
from core.timing import TimeSeries, optional_frame


def load_timing(session):
    if not getattr(session, "api_path", None):
        return pd.DataFrame(), {}, []
    from fastf1 import _api
    try:
        _, timing, splits = _api._extended_timing_data(session.api_path)
    except Exception as error:
        logging.getLogger(__name__).warning("Timing feed unavailable: %s", error)
        return pd.DataFrame(), {}, []
    flags = {}
    try:
        raw = _api.fetch_page(session.api_path, "timing_data") or []
        for stamp, packet in raw:
            if not isinstance(packet, dict):
                continue
            for number, line in packet.get("Lines", {}).items():
                if not isinstance(line, dict):
                    continue
                values = {key: line[key] for key in ("Retired", "Stopped", "InPit") if key in line}
                if values:
                    flags.setdefault(str(number), []).append({"Time": pd.to_timedelta(stamp), **values})
    except Exception as error:
        logging.getLogger(__name__).warning("Driver status feed unavailable: %s", error)
    status = {}
    for number, records in flags.items():
        frame = pd.DataFrame(records).sort_values("Time", kind="stable")
        # Merge packets with the same timestamp before forward filling.
        frame = frame.groupby("Time", as_index=False).last()
        with pd.option_context("future.no_silent_downcasting", True):
            frame = frame.ffill()
        frame["source"] = "feed"
        status[number] = TimeSeries(frame)
    starts = [t for t in splits if t is not None and pd.notna(t) and t.total_seconds() < 86400]
    # Timing-stat resets can precede the actual start of the next phase, while
    # a legal lap from the previous phase is still finishing. Session status
    # provides the real boundaries; a restart after a red flag is not a new Q.
    try:
        actual = []
        suspended = False
        for _, row in optional_frame(session, "session_status").iterrows():
            if row["Status"] == "Started":
                if suspended:
                    suspended = False
                else:
                    actual.append(row["Time"])
            elif row["Status"] == "Aborted":
                suspended = True
            elif row["Status"] == "Finished":
                suspended = False
        if getattr(session, "name", "") in {"Qualifying", "Sprint Qualifying", "Sprint Shootout"} and actual:
            starts = actual[:3]
    except (AttributeError, RuntimeError):
        pass
    return timing, status, starts
