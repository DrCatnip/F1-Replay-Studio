import json
import socket
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import numpy as np
import pandas as pd
from core.timing import TimeSeries
from core.race_control import RaceControlEngine
from core.leaderboard_engine import LeaderboardEngine
from core.analysis import AnalysisEngine
from core.telemetry import TelemetryData
from core.replay_controller import ReplayController
from services.replay_service import PositionData
from services.timing_service import load_timing
from services.stream_service import TelemetryStream


def td(seconds):
    return pd.Timedelta(seconds=seconds)


def lap(driver, number, start, end, **kwargs):
    return {"Driver": driver, "DriverNumber": driver, "LapNumber": number,
            "LapStartTime": td(start), "Time": td(end), "LapTime": td(end-start),
            "Position": number, "Compound": "SOFT", "Stint": 1, **kwargs}


class RaceFeatureTests(unittest.TestCase):
    def test_twenty_two_car_qualifying_advances_sixteen_then_ten(self):
        drivers = [f"D{index:02d}" for index in range(22)]
        laps = []
        for index, driver in enumerate(drivers):
            laps.append(lap(driver, 1, 0, 90+index))
            if index < 16:
                laps.append(lap(driver, 2, 200, 290+index))
            if index < 10:
                laps.append(lap(driver, 3, 400, 490+index))
        engine = LeaderboardEngine(drivers, pd.DataFrame(laps), session_type="Q", phase_starts=[td(0), td(200), td(400)])
        self.assertEqual(len(engine.phase_eligible[2]), 16)
        self.assertEqual(len(engine.phase_eligible[3]), 10)
        self.assertEqual(engine.rows_at(td(550))[16]["phase"], 1)
    def test_feed_overtake_between_crossings_and_backward_seek(self):
        laps = pd.DataFrame([lap("A", 1, 0, 90), lap("B", 1, 0, 92)])
        timing = pd.DataFrame([
            {"Time": td(5), "Driver": "A", "Position": 1, "GapToLeader": "LAP 1"},
            {"Time": td(5), "Driver": "B", "Position": 2, "GapToLeader": "+1.2"},
            {"Time": td(30), "Driver": "A", "Position": 2, "GapToLeader": "+0.4"},
            {"Time": td(30), "Driver": "B", "Position": 1, "GapToLeader": "LAP 1"},
        ])
        engine = LeaderboardEngine(["A", "B"], laps, timing_data=timing)
        rows = engine.rows_at(td(40))
        self.assertEqual(rows[0]["driver"], "B")
        self.assertEqual(rows[1]["gap"], "+0.400s")
        self.assertEqual(engine.rows_at(td(10))[0]["driver"], "A")
        self.assertTrue(all(r["timing_source"] == "lap" for r in engine.rows_at(td(0))))

    def test_retirement_is_timestamped_and_does_not_leak_into_the_past(self):
        status = TimeSeries([{"Time": td(0), "Retired": False}, {"Time": td(50), "Retired": True}])
        data = PositionData(np.array([0., 100000.]), np.ones(2), np.ones(2), max_gap_ms=200000)
        controller = ReplayController({"A": data}, td(0), td(100), driver_status={"A": status})
        controller.seek(td(60))
        self.assertEqual(controller.get_current_frame().drivers, ())
        controller.seek(td(40))
        self.assertEqual(len(controller.get_current_frame().drivers), 1)
        engine = LeaderboardEngine(["A"], pd.DataFrame([lap("A", 1, 0, 90)]), status_data={"A": status})
        self.assertEqual(engine.rows_at(td(60))[0]["status"], "OUT")
        self.assertEqual(engine.rows_at(td(40))[0]["status"], "")

    def test_flags_weather_and_messages_follow_time_in_both_directions(self):
        base = pd.Timestamp("2023-01-01 10:00:00")
        control = RaceControlEngine(
            [{"Time": td(0), "Status": "1"}, {"Time": td(20), "Status": "4"}, {"Time": td(40), "Status": "5"}],
            [{"Time": base + td(25), "Message": "SAFETY CAR DEPLOYED"}],
            [{"Time": td(10), "Rainfall": False}, {"Time": td(30), "Rainfall": True}],
            t0_date=base)
        self.assertEqual(control.state_at(td(35))["flag"], "SAFETY CAR")
        self.assertTrue(control.state_at(td(35))["weather"]["Rainfall"])
        self.assertEqual(len(control.state_at(td(35))["messages"]), 1)
        self.assertEqual(control.state_at(td(15))["messages"], [])
        self.assertEqual(control.state_at(td(15))["flag"], "GREEN")
        self.assertEqual(control.state_at(td(0))["weather"], {})

    def test_safety_car_is_only_simulated_during_deployment(self):
        engine = RaceControlEngine([{"Time": td(0), "Status": "1"}, {"Time": td(10), "Status": "4"}])
        track = SimpleNamespace(x=np.array([0., 10000., 10000., 0.]), y=np.array([0., 0., 10000., 10000.]))
        self.assertIsNone(engine.safety_car_at(td(5), track, (0, 0)))
        self.assertEqual(engine.safety_car_at(td(15), track, (0, 0)), (5000., 0.))

    def test_deletion_takes_effect_when_message_is_published(self):
        laps = pd.DataFrame([lap("A", 1, 0, 90, Deleted=True), lap("A", 2, 90, 185)])
        engine = LeaderboardEngine(["A"], laps, session_type="Q", deletions={("A", 1): td(200)})
        self.assertEqual(engine.rows_at(td(190))[0]["best"], 90)
        self.assertEqual(engine.rows_at(td(210))[0]["best"], 95)
        self.assertEqual(engine.rows_at(td(190))[0]["best"], 90)

    def test_q3_ranking_is_not_replaced_by_faster_eliminated_q1_times(self):
        drivers = [f"D{i:02}" for i in range(20)]
        laps = [lap(d, 1, 0, 90+i*.2) for i, d in enumerate(drivers)]
        laps += [lap(d, 2, 200, 300+i*.3) for i, d in enumerate(drivers[:15])]
        laps += [lap(d, 3, 400, 510-i*.3) for i, d in enumerate(drivers[:10])]
        engine = LeaderboardEngine(drivers, pd.DataFrame(laps), session_type="Q", phase_starts=[td(0), td(200), td(400)])
        rows = engine.rows_at(td(550))
        self.assertEqual(rows[0]["driver"], "D09")
        self.assertEqual(rows[10]["driver"], "D10")
        self.assertEqual(rows[15]["driver"], "D15")
        self.assertEqual(rows[0]["phase"], 3)
        self.assertEqual(engine.rows_at(td(150))[0]["driver"], "D00")

    def test_sparse_status_packets_merge_without_future_values(self):
        from fastf1 import _api
        raw = [("00:00:10", {"Lines": {"A": {"InPit": True}}}),
               ("00:00:10", {"Lines": {"A": {"Retired": False}}}),
               ("00:00:20", {"Lines": {"A": {"Retired": True}}})]
        with patch.object(_api, "_extended_timing_data", return_value=(None, pd.DataFrame(), [])), patch.object(_api, "fetch_page", return_value=raw):
            _, statuses, _ = load_timing(SimpleNamespace(api_path="test"))
        self.assertEqual(statuses["A"].at(td(5)), {})
        self.assertFalse(statuses["A"].at(td(15))["Retired"])
        self.assertTrue(statuses["A"].at(td(25))["Retired"])
        self.assertTrue(statuses["A"].at(td(25))["InPit"])

    def test_qualifying_uses_real_phase_start_and_ignores_red_flag_restart(self):
        from fastf1 import _api
        statuses = pd.DataFrame([{"Time": td(0), "Status": "Started"},
                                 {"Time": td(20), "Status": "Aborted"},
                                 {"Time": td(40), "Status": "Started"},
                                 {"Time": td(100), "Status": "Finished"},
                                 {"Time": td(150), "Status": "Started"}])
        session = SimpleNamespace(api_path="test", name="Qualifying", session_status=statuses)
        with patch.object(_api, "_extended_timing_data", return_value=(None, pd.DataFrame(), [td(0), td(95)])), patch.object(_api, "fetch_page", return_value=[]):
            _, _, starts = load_timing(session)
        self.assertEqual(starts, [td(0), td(150)])

    def test_empty_timelines_are_valid(self):
        self.assertEqual(TimeSeries().at(td(0)), {})
        self.assertEqual(RaceControlEngine().state_at(td(0))["flag"], "STATUS UNAVAILABLE")

    def test_same_timestamp_messages_and_lap_reinstatement_are_preserved(self):
        messages = [{"Time": td(100), "Message": "CAR 1 LAP 1 TIME DELETED"},
                    {"Time": td(100), "Message": "YELLOW FLAG"},
                    {"Time": td(120), "Message": "CAR 1 LAP 1 TIME REINSTATED"}]
        control = RaceControlEngine(messages=messages)
        self.assertEqual(len(control.state_at(td(110))["messages"]), 2)
        data = pd.DataFrame([dict(lap("A", 1, 0, 90), DriverNumber="1", Deleted=False)])
        engine = LeaderboardEngine(["A"], data, session_type="Q", deletions=control.deletions)
        self.assertEqual(engine.rows_at(td(95))[0]["best"], 90)
        self.assertIsNone(engine.rows_at(td(110))[0]["best"])
        self.assertEqual(engine.rows_at(td(130))[0]["best"], 90)
        analysis = AnalysisEngine(data, deletions=control.deletions)
        self.assertEqual(len(analysis.eligible(td(110))), 0)
        self.assertEqual(len(analysis.eligible(td(130))), 1)

    def test_deletion_matches_lap_time_when_message_number_differs(self):
        data = pd.DataFrame([dict(lap("A", 11, 0, 95), DriverNumber="1", Deleted=True),
                             dict(lap("A", 12, 95, 185), DriverNumber="1", Deleted=False)])
        control = RaceControlEngine(messages=[{"Time": td(180),
                                   "Message": "CAR 1 (A) TIME 1:35.000 DELETED - TRACK LIMITS LAP 12"}], laps=data)
        self.assertIn(("1", 11), control.deletions)
        self.assertNotIn(("1", 12), control.deletions)
        engine = LeaderboardEngine(["A"], data, session_type="Q", deletions=control.deletions)
        self.assertEqual(engine.rows_at(td(200))[0]["best"], 90)


class AnalysisTests(unittest.TestCase):
    def setUp(self):
        times = np.arange(0., 111., .5)
        self.laps = pd.DataFrame([
            lap("A", 1, 0, 90, Sector1Time=td(30), Sector2Time=td(30), Sector3Time=td(30)),
            lap("B", 1, 0, 100, Sector1Time=td(33), Sector2Time=td(33), Sector3Time=td(34))])
        self.providers = {d: TelemetryData(pd.DataFrame({"SessionTime": pd.to_timedelta(times, unit="s"),
                                                       "Speed": speed, "Throttle": 80., "Brake": False, "nGear": 7}))
                          for d, speed in (("A", 200.), ("B", 180.))}
        self.engine = AnalysisEngine(self.laps, self.providers)

    def test_distance_aligned_delta_and_official_sectors(self):
        result = self.engine.compare("A", 1, "B", 1, td(110))
        self.assertAlmostEqual(result["delta"][-1], 10)
        self.assertAlmostEqual(result["delta"][0], 0)
        self.assertTrue(np.all(np.isfinite(result["a"]["speed"])))
        self.assertEqual(result["laps"][0]["Sector1Time"], td(30))

    def test_comparison_cannot_access_uncompleted_lap(self):
        with self.assertRaises(ValueError):
            self.engine.compare("A", 1, "B", 1, td(95))
        self.assertEqual(self.engine.lap_options("B", td(95)), [])

    def test_missing_samples_are_not_interpolated_across_large_gaps(self):
        frame = self.providers["A"].car_data
        self.providers["A"] = TelemetryData(frame[~frame.SessionTime.between(td(20), td(30))])
        with self.assertRaisesRegex(ValueError, "Incomplete telemetry"):
            self.engine.compare("A", 1, "B", 1, td(110))

    def test_deleted_lap_and_stints_rewind(self):
        self.laps.loc[0, "Deleted"] = True
        engine = AnalysisEngine(self.laps, self.providers, {("A", 1): td(120)})
        self.assertEqual(len(engine.eligible(td(110), "A")), 1)
        self.assertEqual(len(engine.eligible(td(130), "A")), 0)
        self.assertEqual(engine.stints(td(-1)), [])

    def test_observed_drs_segments_do_not_show_before_lap_completion(self):
        frame = self.providers["A"].car_data.copy()
        frame["DRS"] = np.where(frame.SessionTime.between(td(20), td(30)), 12, 0)
        self.providers["A"] = TelemetryData(frame)
        times = np.arange(0., 111000., 500.)
        positions = PositionData(times, times/1000, np.zeros(len(times)))
        segments = self.engine.drs_segments("A", 1, td(110), positions)
        self.assertEqual(len(segments), 1)
        self.assertEqual(segments[0][0], (20., 0.))
        self.assertEqual(self.engine.drs_segments("A", 1, td(50), positions), [])


class StreamTests(unittest.TestCase):
    def test_wire_format_late_connection_and_clean_shutdown(self):
        stream = TelemetryStream(port=0)
        try:
            stream.publish({"schema_version": 1, "time_s": np.float64(10), "missing": float("nan")})
            with socket.create_connection(("127.0.0.1", stream.port), timeout=2) as client:
                client.settimeout(2)
                with client.makefile("r") as reader:
                    result = json.loads(reader.readline())
                    self.assertEqual(result["time_s"], 10)
                    self.assertIsNone(result["missing"])
                    stream.publish({"time_s": 20, "tyre": "SOFT"})
                    self.assertEqual(json.loads(reader.readline())["tyre"], "SOFT")
        finally:
            stream.close()
        self.assertFalse(stream.thread.is_alive())
