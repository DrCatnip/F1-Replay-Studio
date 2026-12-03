import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
import numpy as np
import pandas as pd
from app.settings import PreferencesStore
from core.analysis import AnalysisEngine
from core.race_control import RaceControlEngine
from core.leaderboard_engine import LeaderboardEngine
from services.export_service import export_laps, export_comparison, export_timing
from core.telemetry import TelemetryData


def td(value):
    return pd.Timedelta(seconds=value)


class PreferencesExportTests(unittest.TestCase):
    def test_saved_preferences_roundtrip_and_corrupt_file_recovery(self):
        with TemporaryDirectory(dir=Path(__file__).parent) as directory:
            path = Path(directory) / "settings.json"
            store = PreferencesStore(path)
            store.value.speed = 4
            store.value.show_names = False
            store.value.last_session = {"year": 2024, "event": "Monaco", "type": "Q"}
            store.value.drivers = {"2024/Monaco/Q": ["LEC", "PIA"]}
            store.save()
            restored = PreferencesStore(path).value
            self.assertEqual(restored.speed, 4)
            self.assertFalse(restored.show_names)
            self.assertEqual(restored.drivers["2024/Monaco/Q"], ["LEC", "PIA"])
            path.write_text("{broken", encoding="utf-8")
            self.assertEqual(PreferencesStore(path).value.speed, 1)

    def test_invalid_settings_types_are_ignored(self):
        with TemporaryDirectory(dir=Path(__file__).parent) as directory:
            path = Path(directory) / "settings.json"
            path.write_text(json.dumps({"version": 1, "preferences": {"speed": True, "stream_port": -1,
                            "show_names": "false", "window_size": [0, 99999], "last_session": {"year": "bad"}}}))
            value = PreferencesStore(path).value
            self.assertEqual(value.speed, 1)
            self.assertEqual(value.stream_port, 9876)
            self.assertTrue(value.show_names)
            self.assertEqual(value.window_size, [1240, 2160])
            self.assertEqual(value.last_session, {})

    def test_exports_never_include_uncompleted_laps_and_have_explicit_time_units(self):
        laps = pd.DataFrame([{"Driver": "A", "LapNumber": n, "LapStartTime": td((n-1)*10),
                              "Time": td(n*10), "LapTime": td(10), "Compound": "SOFT", "PitOutTime": td(50)}
                             for n in (1, 2)])
        engine = AnalysisEngine(laps)
        loaded = SimpleNamespace(year=2024, event="Example", session_type="R", analysis=engine,
                                 leaderboard_engine=LeaderboardEngine(["A"], laps))
        with TemporaryDirectory(dir=Path(__file__).parent) as directory:
            path = Path(directory) / "laps.csv"
            self.assertEqual(export_laps(loaded, td(15), path), 1)
            data = pd.read_csv(path)
            self.assertEqual(data.LapNumber.tolist(), [1])
            self.assertEqual(data.LapTime_s.tolist(), [10])
            self.assertTrue(data.PitOutTime_s.isna().all())
            self.assertEqual(data.replay_time_s.tolist(), [15])
            export_timing(loaded, td(15), Path(directory) / "timing.csv")
            with self.assertRaises(ValueError):
                export_laps(loaded, td(5), path)

    def test_comparison_csv_matches_estimated_delta_and_rejects_future_laps(self):
        laps = pd.DataFrame([{"Driver": driver, "LapNumber": 1, "LapStartTime": td(0), "Time": td(end),
                              "LapTime": td(end)} for driver, end in (("A", 10), ("B", 12))])
        frame = pd.DataFrame({"SessionTime": pd.to_timedelta(np.arange(14), unit="s"),
                              "Speed": 100., "Throttle": 100., "Brake": False, "nGear": 5})
        engine = AnalysisEngine(laps, {driver: TelemetryData(frame) for driver in ("A", "B")})
        with TemporaryDirectory(dir=Path(__file__).parent) as directory:
            path = Path(directory) / "compare.csv"
            self.assertEqual(export_comparison(engine, ("A", 1, "B", 1), td(13), path), 600)
            data = pd.read_csv(path)
            self.assertAlmostEqual(data.estimated_delta_b_minus_a_s.iloc[-1], 2)
            self.assertTrue((data.a_gear == 5).all())
            with self.assertRaises(ValueError):
                export_comparison(engine, ("A", 1, "B", 1), td(11), path)

    def test_safety_car_transitions_are_seek_safe_and_abort_cancels_animation(self):
        track = [{"Time": td(0), "Status": "1"}, {"Time": td(10), "Status": "4"},
                 {"Time": td(11), "Status": "4"}, {"Time": td(20), "Status": "1"}]
        reference = SimpleNamespace(x=np.array([0., 10000., 10000., 0.]), y=np.array([0., 0., 10000., 10000.]))
        control = RaceControlEngine(track)
        visual = lambda time: control.safety_car_visual_at(td(time), reference, (0, 0))
        self.assertEqual(visual(11)["phase"], "deploying")
        self.assertEqual(visual(14)["phase"], "on_track")
        self.assertEqual(visual(21)["phase"], "returning")
        self.assertIsNone(visual(24))
        self.assertEqual(visual(11)["phase"], "deploying")
        control = RaceControlEngine(track, session_status=[{"Time": td(20), "Status": "Aborted"}])
        self.assertIsNone(control.safety_car_visual_at(td(21), reference, (0, 0)))
