from types import SimpleNamespace
import unittest

import numpy as np
import pandas as pd

from core.leaderboard_engine import LeaderboardEngine
from core.playback_clock import PlaybackClock
from core.session_loader import SessionLoader
from core.telemetry import TelemetryData
from services.fastf1_service import FastF1Service
from services.replay_service import PositionData, ReplayService


def td(seconds):
    return pd.Timedelta(seconds=seconds)


def lap(driver, number, start, end, position, compound="SOFT", **extra):
    return dict(Driver=driver, DriverNumber="1" if driver == "AAA" else "2",
                LapNumber=number, LapStartTime=td(start), Time=td(end),
                LapTime=td(end - start), Position=position, Compound=compound, **extra)


class SessionReplayTests(unittest.TestCase):
    def setUp(self):
        self.laps = pd.DataFrame([
            lap("AAA", 1, 0, 90, 1), lap("BBB", 1, 0, 92, 2),
            lap("AAA", 2, 90, 185, 2, PitInTime=td(150)),
            lap("BBB", 2, 92, 182, 1),
            lap("AAA", 3, 185, 275, 2, "MEDIUM", PitOutTime=td(190)),
            lap("BBB", 3, 182, 270, 1),
        ])
        self.results = pd.DataFrame([
            dict(Abbreviation="AAA", GridPosition=1, Position=2, TeamName="A"),
            dict(Abbreviation="BBB", GridPosition=2, Position=1, TeamName="B"),
        ])

    def test_order_gaps_and_rewind_follow_lap_crossings(self):
        engine = LeaderboardEngine(["AAA", "BBB"], self.laps, self.results)
        self.assertEqual(engine.rows_at(td(10))[0]["driver"], "AAA")
        rows = engine.rows_at(td(100))
        self.assertEqual(rows[1]["gap"], "+2.000s")
        rows = engine.rows_at(td(200))
        self.assertEqual(rows[0]["driver"], "BBB")
        self.assertEqual(rows[1]["gap"], "+3.000s")
        self.assertEqual(rows[1]["tyre"], "MEDIUM")
        self.assertEqual(engine.rows_at(td(100))[0]["driver"], "AAA")
        self.assertEqual(engine.rows_at(td(10))[0]["lap_time"], None)

    def test_pit_state_survives_lap_boundary(self):
        engine = LeaderboardEngine(["AAA", "BBB"], self.laps, self.results)
        self.assertEqual(engine.rows_at(td(187))[1]["status"], "PIT")
        self.assertEqual(engine.rows_at(td(195))[1]["status"], "")

    def test_qualifying_does_not_use_future_best_lap(self):
        engine = LeaderboardEngine(["AAA", "BBB"], self.laps, self.results, "Q")
        self.assertTrue(all(r["position"] is None for r in engine.rows_at(td(50))))
        self.assertEqual(engine.rows_at(td(100))[0]["driver"], "AAA")
        self.assertEqual(engine.rows_at(td(280))[0]["driver"], "BBB")

    def test_no_positions_outside_stream_or_across_large_gap(self):
        data = PositionData(np.array([1000., 1100., 9000.]), np.array([1., 2., 9.]), np.array([1., 2., 9.]))
        for time in (0, 2, 10):
            self.assertIsNone(data.position_at(td(time)))
        self.assertEqual(data.position_at(td(1.05)), (1.5, 1.5))

    def test_telemetry_does_not_show_future_or_stale_values(self):
        data = TelemetryData(pd.DataFrame({"SessionTime": [td(1), td(10)], "Speed": [100, 200]}))
        for time in (0, 5, 11):
            self.assertIsNone(data.get_sample_at_time(td(time)))
        self.assertEqual(data.get_sample_at_time(td(1))["speed"], 100)

    def test_clock_uses_elapsed_time_and_stops_at_end(self):
        clock = PlaybackClock()
        clock.initialize(td(0), td(5))
        clock.set_speed(2)
        clock.advance(elapsed_milliseconds=1500)
        self.assertEqual(clock.current_time, td(3))
        clock.advance(elapsed_milliseconds=2000)
        self.assertEqual(clock.current_time, td(5))
        self.assertFalse(clock.playing)
        with self.assertRaises(ValueError):
            clock.set_speed(float("nan"))

    def test_loader_uses_all_session_samples_and_one_lap_for_track(self):
        positions = pd.DataFrame({"SessionTime": [td(0), td(90), td(185), td(275)],
                                  "X": [0, 1, 2, 3], "Y": [0, 1, 0, 1]})
        session = SimpleNamespace(laps=self.laps, results=self.results,
                                  pos_data={"1": positions, "2": positions},
                                  car_data={"1": positions.assign(Speed=100), "2": positions.assign(Speed=200)},
                                  session_start_time=td(1))
        class Provider:
            def load_session(self, *args): return session
            extract_drivers = FastF1Service.extract_drivers
            driver_streams = FastF1Service.driver_streams
            def fastest_lap(self, *args):
                return SimpleNamespace(get_pos_data=lambda: positions.iloc[:2])
        loaded = SessionLoader(fastf1_service=Provider()).load()
        self.assertEqual(len(loaded.driver_data["AAA"].times_ms), 4)
        self.assertEqual(len(loaded.reference_track.times_ms), 2)
        self.assertEqual(loaded.replay_controller.clock.start_time, td(1))
        self.assertEqual(loaded.replay_controller.clock.end_time, td(275))

    def test_streams_are_sorted_deduplicated_and_range_includes_earliest(self):
        service = ReplayService()
        data = service.position_data(pd.DataFrame({"SessionTime": [td(2), td(0), td(2), pd.NaT],
                                                   "X": [1., 2., 3., 4.], "Y": [1., 2., 3., 4.]}))
        np.testing.assert_equal(data.times_ms, [0, 2000])
        self.assertEqual(data.x[-1], 3)
        late = PositionData(np.array([1000., 3000.]), np.ones(2), np.ones(2))
        self.assertEqual(service.time_range({"A": data, "B": late}), (td(0), td(3)))

    def test_metadata_only_session_remains_usable_without_telemetry(self):
        from fastf1.exceptions import DataNotLoadedError
        class MetadataSession:
            results = pd.DataFrame([{"Abbreviation": "AAA", "GridPosition": 1, "TeamName": "Example"}])
            @property
            def laps(self):
                raise DataNotLoadedError("Timing unavailable")
            @property
            def t0_date(self):
                raise DataNotLoadedError("Telemetry unavailable")
        class Provider:
            def load_session(self, *args): return MetadataSession()
            extract_drivers = FastF1Service.extract_drivers
            driver_streams = FastF1Service.driver_streams
        loaded = SessionLoader(fastf1_service=Provider(), session_type="R").load()
        self.assertEqual(loaded.drivers, [])
        self.assertEqual(loaded.leaderboard_engine.current_order(), ["AAA"])
        self.assertEqual(loaded.leaderboard_engine.rows_at(td(0))[0]["position"], 1)
