import os
from pathlib import Path
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("MPLCONFIGDIR", str(Path(".venv/mpl").resolve()))

import numpy as np
import pandas as pd
from PyQt6.QtWidgets import QApplication

from core.leaderboard_engine import LeaderboardEngine
from core.replay_controller import ReplayController
from core.session_loader import LoadedSession
from core.telemetry import TelemetryData
from core.telemetry_engine import TelemetryEngine
from services.replay_service import PositionData
from ui.workspace import Workspace


class ReplayUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        with patch.object(Workspace, "discover_events"):
            self.workspace = Workspace(auto_discover=False)
        positions = PositionData(np.arange(0., 201000., 1000.), np.arange(201.), np.arange(201.))
        cars = TelemetryData(pd.DataFrame({"SessionTime": pd.to_timedelta([0, 100, 200], unit="s"),
                                          "Speed": [100., 200., 300.]}))
        laps = pd.DataFrame({"Driver": ["AAA", "AAA"], "LapNumber": [1, 2],
                             "LapStartTime": pd.to_timedelta([0, 90], unit="s"),
                             "Time": pd.to_timedelta([90, 180], unit="s"),
                             "LapTime": pd.to_timedelta([90, 90], unit="s"),
                             "Compound": ["SOFT", "MEDIUM"], "Position": [1, 1]})
        loaded = LoadedSession(2023, "Example", "R", ["AAA"], {"AAA": positions}, {"AAA": cars},
                               positions, ReplayController({"AAA": positions}, pd.Timedelta(0), pd.Timedelta(seconds=200)),
                               TelemetryEngine({"AAA": cars}), LeaderboardEngine(["AAA"], laps), [])
        self.workspace._session_loaded(loaded)
        self.workspace.replay.pause()

    def tearDown(self):
        self.workspace.replay.animation.stop()
        self.workspace.close()
        self.workspace.deleteLater()
        self.app.processEvents()

    def test_backward_seek_updates_telemetry_and_tyre_immediately(self):
        self.workspace.replay.seek_progress(0.5)
        self.assertEqual(self.workspace.telemetry.speed.value.text(), "200")
        self.assertEqual(self.workspace.telemetry.tyre.value.text(), "MEDIUM")
        self.workspace.replay.seek_progress(0)
        self.assertEqual(self.workspace.telemetry.speed.value.text(), "100")
        self.assertEqual(self.workspace.telemetry.tyre.value.text(), "SOFT")
        self.assertEqual(self.workspace.telemetry.lap_time.value.text(), "--")

    def test_missing_telemetry_clears_cards_instead_of_showing_old_driver(self):
        self.workspace.replay.seek_progress(0.5)
        self.workspace.set_selected_driver("UNKNOWN")
        self.assertEqual(self.workspace.telemetry.speed.value.text(), "--")
        self.assertEqual(self.workspace.telemetry.brake.value.text(), "--")
        self.assertEqual(self.workspace.telemetry.position.value.text(), "--")

    def test_missing_positions_hide_previous_marker(self):
        self.workspace.replay.seek_progress(0.5)
        self.assertTrue(self.workspace.replay.renderer.car_renderer.cars["AAA"].isVisible())
        self.workspace.loaded_session.replay_controller.driver_data.clear()
        self.workspace.replay.seek_progress(0.6)
        self.assertFalse(self.workspace.replay.renderer.car_renderer.cars["AAA"].isVisible())

    def test_clicking_timing_row_selects_driver_and_updates_focus(self):
        from PyQt6.QtCore import Qt
        from PyQt6.QtTest import QTest
        self.workspace.resize(1500, 920)
        self.workspace.show()
        self.app.processEvents()
        self.workspace.set_selected_driver("UNKNOWN")
        table = self.workspace.leaderboard.table
        rect = table.visualItemRect(table.item(0, 1))
        QTest.mouseClick(table.viewport(), Qt.MouseButton.LeftButton, pos=rect.center())
        self.assertEqual(self.workspace.selected_driver, "AAA")
        self.assertEqual(self.workspace.driver_panel.current_driver(), "AAA")
        self.assertEqual(self.workspace.telemetry.speed.value.text(), "100")

    def test_preload_applies_pause_and_progress_only_to_first_session(self):
        loaded = self.workspace.loaded_session
        self.workspace._initial_progress = 0.5
        self.workspace._initial_paused = True
        self.workspace._session_loaded(loaded)
        self.assertFalse(loaded.replay_controller.clock.playing)
        self.assertEqual(loaded.replay_controller.clock.current_time, pd.Timedelta(seconds=100))
        self.assertEqual(self.workspace._initial_progress, 0)
        self.assertFalse(self.workspace._initial_paused)

    def test_map_click_and_shift_click_emit_driver_selection(self):
        from PyQt6.QtCore import Qt
        from PyQt6.QtTest import QTest
        self.workspace.resize(1500, 920)
        self.workspace.show()
        self.app.processEvents()
        self.workspace.replay.seek_progress(.5)
        renderer = self.workspace.replay.renderer
        point = renderer.view.mapFromScene(renderer.car_renderer.cars["AAA"].pos())
        selected = []
        renderer.driver_clicked.connect(lambda driver, compare: selected.append((driver, compare)))
        QTest.mouseClick(renderer.view.viewport(), Qt.MouseButton.LeftButton, pos=point)
        QTest.mouseClick(renderer.view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier, pos=point)
        self.assertEqual(selected, [("AAA", False), ("AAA", True)])

    def test_keyboard_playback_and_camera_controls(self):
        from PyQt6.QtCore import Qt
        from PyQt6.QtTest import QTest
        self.workspace.show()
        self.workspace.activateWindow()
        self.workspace.replay.renderer.view.setFocus()
        self.app.processEvents()
        QTest.keyClick(self.workspace, Qt.Key.Key_Space)
        self.assertTrue(self.workspace.replay.controller.clock.playing)
        QTest.keyClick(self.workspace, Qt.Key.Key_Space)
        self.assertFalse(self.workspace.replay.controller.clock.playing)
        self.workspace.replay.seek_progress(.5)
        QTest.keyClick(self.workspace, Qt.Key.Key_Right)
        self.assertEqual(self.workspace.replay.controller.clock.current_time, pd.Timedelta(seconds=110))
        self.workspace.replay.viewport.follow_button.click()
        self.assertTrue(self.workspace.replay.renderer.camera.follow_driver)
        self.workspace.replay.viewport.reset_button.click()
        self.assertFalse(self.workspace.replay.renderer.camera.follow_driver)
        self.assertEqual(self.workspace.replay.renderer.camera.zoom_level, 1)

    def test_local_stream_contains_driver_telemetry_and_pause_state(self):
        import json, socket
        from services.stream_service import TelemetryStream
        stream = TelemetryStream(port=0)
        self.workspace.stream = stream
        try:
            self.workspace._last_telemetry_update = None
            self.workspace.replay.seek_progress(.5)
            with socket.create_connection(("127.0.0.1", stream.port), timeout=2) as client:
                client.settimeout(2)
                with client.makefile("r") as reader:
                    snapshot = json.loads(reader.readline())
                    self.assertTrue(snapshot["paused"])
                    self.assertEqual(snapshot["selected_driver"], "AAA")
                    self.assertEqual(snapshot["drivers"][0]["telemetry"]["speed"], 200)
        finally:
            stream.close()
            self.workspace.stream = None

    def test_event_jump_seeks_to_the_actual_timestamp(self):
        timeline = self.workspace.replay.timeline
        timeline.set_events([{"Time": pd.Timedelta(seconds=150), "label": "Safety car"}],
                            pd.Timedelta(0), pd.Timedelta(seconds=200))
        timeline.events_box.setCurrentIndex(1)
        self.assertEqual(self.workspace.replay.controller.clock.current_time, pd.Timedelta(seconds=150))

    def test_extensions_receive_metadata_first_and_cannot_mutate_other_panels(self):
        import json
        from ui.insight_panel import InsightPanel
        class Probe(InsightPanel):
            def __init__(self, mutate=False):
                super().__init__()
                self.calls, self.snapshots, self.mutate = [], [], mutate
            def set_session(self, metadata):
                self.calls.append("session")
            def update_snapshot(self, snapshot):
                self.calls.append("snapshot")
                self.snapshots.append(json.loads(json.dumps(snapshot)))
                if self.mutate:
                    snapshot["telemetry"]["speed"] = -1
        first, second = Probe(True), Probe()
        self.workspace.add_insight_panel("First", first)
        self.workspace.add_insight_panel("Second", second)
        self.workspace.replay.seek_progress(.5)
        self.workspace.replay.seek_progress(0)
        self.assertEqual(second.calls[0], "session")
        self.assertEqual(second.snapshots[-1]["telemetry"]["speed"], 100)
        self.assertEqual(second.snapshots[-1]["time_s"], 0)

    def test_extension_exception_isolated_and_recovers_on_session_reload(self):
        from ui.insight_panel import InsightPanel
        class Broken(InsightPanel):
            def __init__(self):
                super().__init__()
                self.calls = 0
            def update_snapshot(self, snapshot):
                self.calls += 1
                raise ValueError("Example failure")
        panel = Broken()
        self.workspace.add_insight_panel("Broken", panel)
        self.workspace.replay.seek_progress(.5)
        self.assertEqual(panel.calls, 1)
        self.assertEqual(self.workspace.telemetry.speed.value.text(), "200")
        self.workspace._session_loaded(self.workspace.loaded_session)
        self.assertEqual(panel.calls, 2)

    def test_workspace_preferences_restore_without_auto_loading_a_session(self):
        from tempfile import TemporaryDirectory
        from app.settings import PreferencesStore
        with TemporaryDirectory(dir=Path(__file__).parent) as directory:
            path = Path(directory) / "settings.json"
            self.workspace.preferences = PreferencesStore(path)
            self.workspace.preferences.value.last_session = {"year": 2023, "event": "Example", "type": "R"}
            self.workspace._set_speed(4)
            self.workspace.replay.toggle_names()
            self.workspace.tabs.setCurrentIndex(3)
            self.workspace.save_preferences()
            with patch.dict(os.environ, {"F1_REPLAY_SETTINGS": str(path)}), patch.object(Workspace, "discover_events"):
                restored = Workspace()
            try:
                self.assertIsNone(restored.loaded_session)
                self.assertEqual(restored.tabs.currentIndex(), 3)
                restored._session_loaded(self.workspace.loaded_session)
                self.assertEqual(restored.replay.controller.clock.speed, 4)
                self.assertFalse(restored.replay.renderer.show_labels)
            finally:
                restored.close()
                restored.deleteLater()
                self.workspace.preferences.enabled = False

    def test_crowded_labels_avoid_overlap_and_keep_selected_driver_visible(self):
        from PyQt6.QtCore import QRectF
        renderer = self.workspace.replay.renderer
        renderer.view.resize(600, 400)
        renderer.view.show()
        self.app.processEvents()
        cars = renderer.car_renderer
        for index in range(20):
            driver = f"D{index:02d}"
            cars.add_driver(driver)
            cars.draw_driver(driver, 100, 100, index == 19)
        cars.layout_labels(renderer.view)
        self.assertTrue(cars.labels["D19"].isVisible())
        transform = renderer.view.viewportTransform()
        rectangles = [QRectF(transform.map(label.pos()), label.boundingRect().size())
                      for label in cars.labels.values() if label.isVisible()]
        self.assertGreater(len(rectangles), 1)
        for index, rectangle in enumerate(rectangles):
            self.assertFalse(any(rectangle.intersects(other) for other in rectangles[index+1:]))

    def test_chart_exports_require_data_and_save_all_supported_formats(self):
        from tempfile import TemporaryDirectory
        from core.analysis import AnalysisEngine
        self.workspace.show()
        self.workspace.tabs.setCurrentIndex(1)
        self.app.processEvents()
        with TemporaryDirectory(dir=Path(__file__).parent) as directory:
            with self.assertRaises(ValueError):
                self.workspace.export_to("chart", Path(directory) / "empty.svg")
            loaded = self.workspace.loaded_session
            frame = pd.DataFrame({"SessionTime": pd.to_timedelta(np.arange(201), unit="s"),
                                  "Speed": 100., "Throttle": 100., "Brake": False, "nGear": 5})
            engine = AnalysisEngine(pd.DataFrame([{"Driver": "AAA", "LapNumber": 1, "LapStartTime": pd.Timedelta(0),
                         "Time": pd.Timedelta(seconds=90), "LapTime": pd.Timedelta(seconds=90)}]), {"AAA": TelemetryData(frame)})
            self.workspace.analysis_panel.engine = engine
            self.workspace.replay.seek_progress(.5)
            self.workspace.analysis_panel.refresh()
            self.assertIsNotNone(self.workspace.analysis_panel.result)
            for suffix, signature in (("svg", b"<?xml"), ("pdf", b"%PDF"), ("png", b"\x89PNG")):
                path = Path(directory) / ("comparison." + suffix)
                self.workspace.export_to("chart", path)
                self.assertTrue(path.read_bytes().startswith(signature))

    def test_live_tab_updates_sidebars_and_restores_replay_without_mixing_data(self):
        self.workspace.show()
        panel = self.workspace.live_panel
        self.workspace.tabs.setCurrentWidget(panel)
        snapshot = {"session": {"session_key": 1, "session_name": "Race"}, "phase": "In session",
                    "timing": [{"driver": "LIVE", "position": 2, "tyre": "SOFT"}], "cars": [],
                    "telemetry": {"LIVE": {"speed": 280}}, "messages": [], "weather": {}, "colors": {}, "age_s": 1}
        panel.apply_snapshot(snapshot)
        self.assertEqual(self.workspace.telemetry.speed.value.text(), "280")
        self.assertEqual(self.workspace.driver_panel.current_driver(), "LIVE")
        self.assertFalse(self.workspace.controls.isEnabled())
        self.workspace.replay.seek_progress(.5)
        self.assertEqual(self.workspace.telemetry.speed.value.text(), "280")
        self.workspace.tabs.setCurrentIndex(0)
        self.assertEqual(self.workspace.telemetry.speed.value.text(), "200")
        self.assertEqual(self.workspace.driver_panel.current_driver(), "AAA")
        self.assertTrue(self.workspace.controls.isEnabled())

    def test_live_disconnect_clears_telemetry_and_never_leaves_a_live_badge(self):
        panel = self.workspace.live_panel
        self.workspace.tabs.setCurrentWidget(panel)
        panel.apply_snapshot({"session": {"session_key": 1}, "phase": "In session", "timing": [{"driver": "AAA"}],
                              "cars": [], "telemetry": {"AAA": {"speed": 280}}, "messages": [], "weather": {}, "colors": {}, "age_s": 1})
        panel._status_changed("Connected / In session")
        self.assertTrue(panel.status.text().startswith("LIVE"))
        panel._status_changed("Disconnecting")
        panel._finished()
        self.assertFalse(panel.status.text().startswith("LIVE"))
        self.assertEqual(self.workspace.telemetry.speed.value.text(), "--")
