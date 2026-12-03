from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
import logging

import pandas as pd

from app.constants import CACHE_FOLDER, DEFAULT_EVENT, DEFAULT_SESSION, DEFAULT_YEAR
from core.leaderboard_engine import LeaderboardEngine
from core.replay_controller import ReplayController
from core.telemetry_engine import TelemetryEngine
from core.telemetry import TelemetryData
from services.fastf1_service import FastF1Service
from services.replay_service import ReplayService
from services.telemetry_service import TelemetryService
from services.timing_service import load_timing
from core.timing import optional_frame, optional_value, TimeSeries
from core.race_control import RaceControlEngine
from core.analysis import AnalysisEngine


@dataclass(frozen=True)
class LoadedSession:
    """Application-ready session data for replay, telemetry, and panels."""

    year: int
    event: str
    session_type: str
    drivers: list[str]
    driver_data: dict[str, Any]
    telemetry_data: dict[str, TelemetryData]
    reference_track: Any
    replay_controller: ReplayController
    telemetry_engine: TelemetryEngine
    leaderboard_engine: LeaderboardEngine
    leaderboard_rows: list[dict[str, object]]
    race_control: RaceControlEngine | None = None
    analysis: AnalysisEngine | None = None
    laps: pd.DataFrame = field(default_factory=pd.DataFrame)


class SessionLoader:
    """Loads and adapts FastF1 data into application engines."""

    def __init__(
        self,
        fastf1_service: FastF1Service | None = None,
        replay_service: ReplayService | None = None,
        telemetry_service: TelemetryService | None = None,
        cache_path: str = CACHE_FOLDER,
        year: int = DEFAULT_YEAR,
        event: str = DEFAULT_EVENT,
        session_type: str = DEFAULT_SESSION
    ) -> None:

        self.cache_path = cache_path
        self.year = year
        self.event = event
        self.session_type = session_type
        self.fastf1_service = fastf1_service or FastF1Service(
            cache_path=cache_path
        )
        self.replay_service = replay_service or ReplayService()
        self.telemetry_service = telemetry_service or TelemetryService()

    def load(self, progress=None) -> LoadedSession:
        report = progress or (lambda message: None)
        report("Downloading and processing session data")
        session = self.fastf1_service.load_session(
            self.year,
            self.event,
            self.session_type
        )

        drivers = self.fastf1_service.extract_drivers(
            session
        )
        report("Preparing timing and race-control timelines")
        timing, statuses, phase_starts = load_timing(session)
        laps = optional_frame(session, "laps")
        results = optional_frame(session, "results")
        context = RaceControlEngine(optional_frame(session, "track_status"),
                                    optional_frame(session, "race_control_messages"),
                                    optional_frame(session, "weather_data"),
                                    optional_frame(session, "session_status"),
                                    optional_value(session, "t0_date"), laps)
        if self.session_type in {"R", "S"} and not laps.empty:
            # A retirement flag is exact when supplied. If absent, a terminal
            # lap for a non-finisher provides only an explicitly labelled estimate.
            for driver in drivers:
                driver_laps = laps[laps["Driver"] == driver].dropna(subset=["Time"])
                if driver_laps.empty:
                    continue
                number = str(driver_laps.iloc[0]["DriverNumber"])
                meta = results[results["Abbreviation"] == driver] if "Abbreviation" in results else pd.DataFrame()
                final_status = str(meta.iloc[0].get("Status", "")) if not meta.empty else ""
                series = statuses.get(number, TimeSeries())
                confirmed = any(record.get("Retired") is True or record.get("Retired") == True for record in series.records if pd.notna(record.get("Retired")))
                if final_status and final_status != "Finished" and "Lap" not in final_status and final_status not in {"Disqualified", "Not classified"} and not confirmed:
                    records = series.frame.copy()
                    inferred = pd.DataFrame([{"Time": driver_laps["Time"].max(), "Retired": True, "source": "inferred"}])
                    records = pd.concat([records, inferred], ignore_index=True).sort_values("Time", kind="stable")
                    records = records.groupby("Time", as_index=False).last()
                    with pd.option_context("future.no_silent_downcasting", True):
                        records = records.ffill()
                    # Inferred retirement remains terminal despite later pit packets.
                    cutoff = inferred.iloc[0]["Time"]
                    records.loc[records.Time >= cutoff, "Retired"] = True
                    records.loc[records.Time >= cutoff, "source"] = "inferred"
                    statuses[number] = TimeSeries(records)
        driver_data: dict[str, Any] = {}
        telemetry_data: dict[str, TelemetryData] = {}
        reference_track = None

        for driver in drivers:
            report(f"Preparing telemetry: {driver}")
            position_stream, car_stream = self.fastf1_service.driver_streams(session, driver)
            pos_data = self.replay_service.position_data(position_stream)

            if not len(pos_data.times_ms):
                continue

            driver_data[
                driver
            ] = pos_data

            try:
                telemetry_data[driver] = self.telemetry_service.telemetry_for_stream(car_stream)
            except Exception as error:
                # Position replay remains useful when a provider exposes no
                # car telemetry for an otherwise valid session.
                logging.getLogger(__name__).warning("Telemetry unavailable for %s: %s", driver, error)

            if reference_track is None:
                lap = self.fastf1_service.fastest_lap(session, driver)
                if lap is not None:
                    candidate = self.replay_service.position_data_for_lap(lap)
                    if len(candidate.times_ms):
                        reference_track = candidate

        start_time, end_time = self.replay_service.time_range(
            driver_data
        )
        session_start = optional_value(session, "session_start_time")
        if session_start is not None and not pd.isna(session_start):
            start_time = max(start_time, session_start)
        if end_time < start_time:
            start_time = end_time
        if self.session_type in {"R", "S"} and not laps.empty and laps["Time"].notna().any():
            end_time = max(start_time, min(end_time, laps["Time"].max()))

        # Drivers without valid positional samples cannot be rendered; retain
        # metadata separately but keep the replay engine internally coherent.
        drivers = list(driver_data)
        replay_controller = ReplayController(
            driver_data=driver_data,
            start_time=start_time,
            end_time=end_time,
            selected_driver=drivers[0] if drivers else "",
            driver_status={driver: statuses[str(laps[laps.Driver == driver].iloc[0].DriverNumber)]
                              for driver in drivers if str(laps[laps.Driver == driver].iloc[0].DriverNumber) in statuses}
        )

        return LoadedSession(
            year=self.year,
            event=self.event,
            session_type=self.session_type,
            drivers=drivers,
            driver_data=driver_data,
            telemetry_data=telemetry_data,
            reference_track=reference_track,
            replay_controller=replay_controller,
            telemetry_engine=TelemetryEngine(
                telemetry_data
            ),
            leaderboard_engine=LeaderboardEngine(
                self.fastf1_service.extract_drivers(session),
                laps,
                results,
                self.session_type,
                timing, statuses, phase_starts, context.deletions,
            ),
            leaderboard_rows=[],
            race_control=context,
            analysis=AnalysisEngine(laps, telemetry_data, context.deletions),
            laps=laps,
        )
