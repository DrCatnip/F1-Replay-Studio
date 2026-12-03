from __future__ import annotations

from PyQt6.QtCore import QThread, QTimer, pyqtSignal
from PyQt6.QtWidgets import QGridLayout, QVBoxLayout, QWidget, QLabel, QHBoxLayout, QTabWidget, QPushButton, QMenu, QFileDialog, QDialog
from PyQt6.QtGui import QShortcut, QKeySequence
from time import monotonic

from app.settings import ApplicationSettings, PreferencesStore
from pathlib import Path
import copy
from ui.panels.settings_dialog import SettingsDialog
from ui.insight_panel import InsightPanel
from services.export_service import export_laps, export_timing, export_comparison, export_figure
from core.replay_controller import ReplayFrame
from core.session_loader import LoadedSession
from ui.panels.control_panel import ControlPanel
from ui.panels.driver_panel import DriverPanel
from ui.panels.leaderboard_panel import LeaderboardPanel
from ui.panels.session_browser import SessionBrowser
from ui.panels.telemetry_panel import TelemetryPanel
from ui.widgets.replay_view import ReplayView
from ui.session_worker import SessionWorker
from ui.panels.analysis_panel import AnalysisPanel
from ui.panels.strategy_panel import StrategyPanel
from ui.panels.race_control_panel import RaceControlPanel
from services.stream_service import TelemetryStream, json_safe
from ui.panels.sector_panel import SectorPanel
from ui.panels.live_panel import LivePanel


class Workspace(QWidget):
    """Main application workspace and orchestration boundary."""

    discover_events_requested = pyqtSignal(int)
    discover_sessions_requested = pyqtSignal(int, str)
    load_requested = pyqtSignal(int, str, str)
    cache_path_changed = pyqtSignal(str)

    def __init__(self, initial_session=None, initial_progress=0.0, paused=False, auto_discover=True) -> None:
        super().__init__()
        self.setObjectName("Workspace")

        self.loaded_session: LoadedSession | None = None
        self.selected_driver = ""
        self._last_telemetry_update = None
        self._initial_progress = initial_progress
        self._initial_paused = paused
        self._pending_browser_event = ""
        self._last_panel_walltime = 0.0
        self.stream = None
        self.stream_port = 9876
        self._closing = False
        self._auto_discover = auto_discover
        self._drs_enabled = False
        self._drs_key = None
        self.preferences = PreferencesStore(enabled=auto_discover)
        self._insights = []
        self._failed_insights = set()

        self.settings = ApplicationSettings()
        self.worker_thread = QThread(self)
        self.worker = SessionWorker(self.preferences.value.cache_folder)
        self.worker.moveToThread(self.worker_thread)
        self.discover_events_requested.connect(self.worker.discover_events)
        self.discover_sessions_requested.connect(self.worker.discover_sessions)
        self.load_requested.connect(self.worker.load_session)
        self.cache_path_changed.connect(self.worker.set_cache_path)
        self.worker.events_ready.connect(self._events_ready)
        self.worker.sessions_ready.connect(self._sessions_ready)
        self.worker.session_loaded.connect(self._session_loaded)
        self.worker.failed.connect(self._load_failed)
        self.worker.progress.connect(self.controls_loading_status)
        self.worker_thread.start()

        layout = QGridLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)
        brand = QWidget()
        brand_layout = QHBoxLayout(brand)
        brand_layout.setContentsMargins(0, 0, 0, 6)
        mark = QLabel("F1")
        mark.setObjectName("BrandMark")
        brand_layout.addWidget(mark)
        titles = QVBoxLayout()
        eyebrow = QLabel("YOUR PERSONAL PIT WALL")
        eyebrow.setObjectName("Eyebrow")
        title = QLabel("Replay Studio")
        title.setObjectName("AppTitle")
        titles.addWidget(eyebrow)
        titles.addWidget(title)
        brand_layout.addLayout(titles)
        brand_layout.addStretch()
        self.session_heading = QLabel("Explore every lap. Follow every driver.")
        self.session_heading.setObjectName("Muted")
        brand_layout.addWidget(self.session_heading)
        self.export_button = QPushButton("Export")
        self.export_button.setEnabled(False)
        menu = QMenu(self.export_button)
        for title, kind in (("Workspace image (PNG)", "workspace"), ("Current chart (PNG / PDF / SVG)", "chart"),
                            ("Completed laps (CSV)", "laps"), ("Timing snapshot (CSV)", "timing"),
                            ("Comparison traces (CSV)", "comparison")):
            menu.addAction(title, lambda checked=False, key=kind: self._choose_export(key))
        self.export_button.setMenu(menu)
        brand_layout.addWidget(self.export_button)
        self.settings_button = QPushButton("Settings")
        self.settings_button.clicked.connect(self.open_settings)
        brand_layout.addWidget(self.settings_button)

        self.browser = SessionBrowser()
        self.driver_panel = DriverPanel()
        self.replay = ReplayView()
        self.replay.set_debug_performance(self.settings.debug_performance)
        self.telemetry = TelemetryPanel()
        self.controls = ControlPanel()
        self.leaderboard = LeaderboardPanel()
        self.tabs = QTabWidget()
        self.analysis_panel = AnalysisPanel()
        self.strategy_panel = StrategyPanel()
        self.race_control_panel = RaceControlPanel()
        self.sector_panel = SectorPanel()
        self.live_panel = LivePanel()
        self.live_panel.focused_snapshot.connect(self._live_snapshot)
        for widget, title in ((self.replay, "Replay"), (self.analysis_panel, "Compare"),
                               (self.strategy_panel, "Strategy"), (self.sector_panel, "Sectors"),
                               (self.race_control_panel, "Control")):
            self.tabs.addTab(widget, title)
        self.tabs.addTab(self.live_panel, "Live")
        self.tabs.currentChanged.connect(self._tab_changed)
        self.analysis_panel.comparison_changed.connect(self._analysis_selection)
        self.race_control_panel.event_selected.connect(self.replay.seek_timestamp)
        self.sector_panel.driver_selected.connect(self.set_selected_driver)

        right_column = QWidget()
        right_layout = QVBoxLayout(right_column)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(12)
        right_layout.addWidget(self.driver_panel)
        right_layout.addWidget(self.telemetry, 1)
        right_column.setFixedWidth(282)
        self.leaderboard.setFixedWidth(304)
        layout.addWidget(brand, 0, 0, 1, 3)
        layout.addWidget(self.browser, 1, 0, 1, 3)
        layout.addWidget(self.leaderboard, 2, 0, 2, 1)
        layout.addWidget(self.tabs, 2, 1)
        layout.addWidget(right_column, 2, 2, 2, 1)
        layout.addWidget(self.controls, 3, 1)
        layout.setColumnStretch(1, 1)
        layout.setRowStretch(2, 1)

        self.browser.session_requested.connect(self.load_session)
        self.browser.year_changed.connect(self.discover_events)
        self.browser.event_changed.connect(self.discover_sessions)
        self.driver_panel.driver_changed.connect(self.set_selected_driver)
        self.leaderboard.driver_selected.connect(self.set_selected_driver)
        self.leaderboard.comparison_selected.connect(self.analysis_panel.set_secondary)
        self.replay.driver_clicked.connect(self._map_driver_selected)
        self.replay.drs_toggled.connect(self._toggle_drs)
        self.driver_panel.compare_button.clicked.connect(lambda: self.tabs.setCurrentIndex(1))
        self.controls.play_button.clicked.connect(self.replay.play)
        self.controls.pause_button.clicked.connect(self.replay.pause)
        self.controls.speed_1.clicked.connect(lambda: self.replay.set_speed(1.0))
        self.controls.speed_2.clicked.connect(lambda: self.replay.set_speed(2.0))
        self.controls.speed_4.clicked.connect(lambda: self.replay.set_speed(4.0))
        self.controls.speed_half.clicked.connect(lambda: self.replay.set_speed(.5))
        self.controls.restart_button.clicked.connect(self.replay.restart)
        self.controls.back_button.clicked.connect(lambda: self.replay.skip_seconds(-10))
        self.controls.forward_button.clicked.connect(lambda: self.replay.skip_seconds(10))
        self.controls.stream_toggle.toggled.connect(self._toggle_stream)
        self._shortcuts = []
        for key, action in (("Space", self.replay.toggle_play), ("Left", lambda: self.replay.skip_seconds(-10)),
                            ("Right", lambda: self.replay.skip_seconds(10)), ("R", self.replay.restart),
                            ("L", self.replay.toggle_names), ("B", self.replay.toggle_timeline),
                            ("D", self.replay.toggle_drs),
                            ("1", lambda: self._set_speed(.5)), ("2", lambda: self._set_speed(1)),
                            ("3", lambda: self._set_speed(2)), ("4", lambda: self._set_speed(4)),
                            ("Up", lambda: self._cycle_speed(1)), ("Down", lambda: self._cycle_speed(-1)),
                            ("F11", self._fullscreen)):
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.activated.connect(action)
            self._shortcuts.append(shortcut)
        self.replay.frame_rendered.connect(self.update_frame_dependent_panels)
        self.replay.state_changed.connect(lambda: setattr(self, "_last_telemetry_update", None))
        self.stream_port = self.preferences.value.stream_port
        if initial_session is None and auto_discover and self.preferences.value.last_session:
            saved = self.preferences.value.last_session
            self._pending_browser_event = saved["event"]
            self.browser.year_box.blockSignals(True)
            if self.browser.year_box.findText(str(saved["year"])) < 0:
                self.browser.year_box.addItem(str(saved["year"]))
            self.browser.year_box.setCurrentText(str(saved["year"]))
            self.browser.year_box.blockSignals(False)
        self.tabs.setCurrentIndex(self.preferences.value.tab)
        if initial_session is None and auto_discover:
            self.discover_events(int(self.browser.year_box.currentText()))
        elif initial_session is not None:
            year, event, session_type = initial_session
            self._pending_browser_event = event
            session_name = {"R": "Race", "Q": "Qualifying", "S": "Sprint",
                            "SQ": "Sprint Qualifying", "FP1": "Practice 1",
                            "FP2": "Practice 2", "FP3": "Practice 3"}.get(session_type, session_type)
            for box, text, data in ((self.browser.year_box, str(year), year),
                                    (self.browser.event_box, event, event),
                                    (self.browser.session_box, session_name, session_type)):
                box.blockSignals(True)
                if box.findText(text) < 0:
                    box.addItem(text, data)
                box.setCurrentText(text)
                box.blockSignals(False)
            QTimer.singleShot(0, lambda: self.load_session(year, event, session_type))

    def load_session(
        self,
        year: int,
        event: str,
        session_type: str
    ) -> None:
        if self.tabs.currentWidget() is self.live_panel:
            self.tabs.setCurrentIndex(0)
        self.controls.set_status("Loading session…")
        self.browser.set_loading("Loading session…")
        self.load_requested.emit(year, event, session_type)

    def discover_events(self, year: int) -> None:
        self.controls.set_status("Discovering events…")
        self.discover_events_requested.emit(year)

    def discover_sessions(self, year: int, event: str) -> None:
        self.discover_sessions_requested.emit(year, event)

    def _events_ready(self, _year: int, events: object) -> None:
        self.browser.set_events(events, self._pending_browser_event)
        self._pending_browser_event = ""
        self.controls.set_status("Select a session")

    def _sessions_ready(self, _year: int, _event: str, sessions: object) -> None:
        self.browser.set_sessions(sessions)
        saved = self.preferences.value.last_session
        if (saved.get("year") == _year and saved.get("event", "").lower() in _event.lower()):
            index = self.browser.session_box.findData(saved.get("type"))
            if index >= 0:
                self.browser.session_box.setCurrentIndex(index)
        if (self.loaded_session is not None and self.loaded_session.year == _year
                and self.loaded_session.event.lower() in _event.lower()):
            index = self.browser.session_box.findData(self.loaded_session.session_type)
            if index >= 0:
                self.browser.session_box.setCurrentIndex(index)
        self.browser.set_ready()
        self.controls.set_status("Ready")

    def _load_failed(self, message: str) -> None:
        self.browser.set_ready()
        self.controls.set_status(message)

    def _session_loaded(self, loaded_session: LoadedSession) -> None:
        if self._closing:
            return
        self.loaded_session = loaded_session
        self._failed_insights.clear()
        self.export_button.setEnabled(True)
        metadata = {"year": loaded_session.year, "event": loaded_session.event, "type": loaded_session.session_type}
        for panel in self._insights:
            self._call_insight(panel, "set_session", metadata)
        self._drs_key = None
        if not self._auto_discover:
            for box, text, data in ((self.browser.year_box, str(loaded_session.year), loaded_session.year),
                                   (self.browser.event_box, loaded_session.event, loaded_session.event),
                                   (self.browser.session_box, loaded_session.session_type, loaded_session.session_type)):
                box.blockSignals(True)
                if box.findText(text) < 0:
                    box.addItem(text, data)
                box.setCurrentText(text)
                box.blockSignals(False)
        self.analysis_panel.set_session(loaded_session)
        self.strategy_panel.set_session(loaded_session)
        self.race_control_panel.set_session(loaded_session)
        self.sector_panel.set_session(loaded_session)
        self.replay.set_context(loaded_session.race_control)
        self.replay.renderer.driver_colors = {
            driver: "#" + str(metadata.get("TeamColor", "98A2B3")).lstrip("#")
            for driver, metadata in loaded_session.leaderboard_engine.metadata.items()
            if isinstance(metadata.get("TeamColor", "98A2B3"), str)
        }
        self.session_heading.setText(f"{loaded_session.event}  /  {loaded_session.year}  /  {loaded_session.session_type}")
        self.controls.set_enabled(bool(loaded_session.drivers))
        self.controls.speed_1.setChecked(True)
        self._last_telemetry_update = None
        self.selected_driver = (
            loaded_session.drivers[0]
            if loaded_session.drivers
            else ""
        )

        self.driver_panel.set_drivers(loaded_session.drivers)
        self.leaderboard.update_drivers(
            loaded_session.leaderboard_engine.current_order()
        )
        self.leaderboard.set_timing_mode(loaded_session.leaderboard_engine.race)
        self.leaderboard.qualifying = loaded_session.leaderboard_engine.qualifying
        self.replay.load_session(
            reference_track=loaded_session.reference_track,
            drivers=loaded_session.drivers,
            controller=loaded_session.replay_controller,
            year=loaded_session.year,
            event=loaded_session.event,
            session_type=loaded_session.session_type
        )
        self.replay.set_selected_driver(self.selected_driver)
        self.replay.set_events(loaded_session)
        if self._initial_paused:
            self.replay.pause()
        if self._initial_progress:
            self.replay.seek_progress(self._initial_progress)
        self._initial_progress = 0.0
        self._initial_paused = False
        prefs = self.preferences.value
        pair = prefs.drivers.get(self._session_key(), [self.selected_driver, self.analysis_panel.driver_b.currentText()])
        if pair[0] in loaded_session.drivers:
            self.set_selected_driver(pair[0])
        if pair[1] in loaded_session.drivers:
            self.analysis_panel.set_secondary(pair[1])
        self.driver_panel.driver_box.setCurrentText(self.selected_driver)
        self.replay.renderer.show_labels = prefs.show_names
        self.replay.viewport.names_button.setChecked(prefs.show_names)
        self.replay.timeline.setVisible(prefs.show_timeline)
        self.replay.viewport.drs_button.setChecked(prefs.show_drs)
        self._toggle_drs(prefs.show_drs)
        self.replay._follow_enabled = prefs.follow_driver
        self.replay.viewport.follow_button.setChecked(prefs.follow_driver)
        self.replay.renderer.set_follow_driver(prefs.follow_driver)
        self._set_speed(prefs.speed)
        prefs.last_session = metadata
        if self.tabs.currentWidget() is self.live_panel:
            self._tab_changed(self.tabs.currentIndex())
        self.controls.set_status(
            "Session loaded" if loaded_session.drivers
            else "Session metadata loaded — telemetry unavailable"
        )
        self.browser.set_ready()
        if self._pending_browser_event:
            self.discover_events_requested.emit(loaded_session.year)

    def set_selected_driver(
        self,
        driver: str
    ) -> None:
        if self.tabs.currentWidget() is self.live_panel:
            self.live_panel.select_driver(driver)
            return
        self.selected_driver = driver
        self.analysis_panel.focus_driver(driver)
        self.driver_panel.driver_box.blockSignals(True)
        self.driver_panel.driver_box.setCurrentText(driver)
        self.driver_panel.driver_box.blockSignals(False)
        self.replay.set_selected_driver(driver)
        if self.loaded_session is not None:
            self._last_telemetry_update = None
            frame = self.replay.current_frame()
            if frame is not None:
                self.update_frame_dependent_panels(frame)

    def update_frame_dependent_panels(
        self,
        frame: ReplayFrame
    ) -> None:
        if self.tabs.currentWidget() is self.live_panel:
            return
        if self.loaded_session is None:
            return

        # Telemetry and leaderboard do not need a 30 FPS refresh; render stays
        # smooth while analytical panels update at controlled rates.
        timestamp_ms = int(frame.timestamp.total_seconds() * 1000)
        now = monotonic()
        if (self._last_telemetry_update is not None and timestamp_ms >= self._last_telemetry_update
                and now - self._last_panel_walltime < .1):
            return
        self._last_panel_walltime = now
        self._last_telemetry_update = timestamp_ms
        telemetry = self.loaded_session.telemetry_engine.sample_for_driver_at_time(
            self.selected_driver,
            frame.timestamp
        )
        rows = self.loaded_session.leaderboard_engine.rows_at(frame.timestamp)
        self.leaderboard.update_rows(rows, self.selected_driver)
        if rows:
            self.replay.renderer.leader_driver = rows[0]["driver"]
            self.leaderboard.set_source(rows[0]["timing_source"], rows[0].get("phase", 1))
        self.analysis_panel.update_at(frame.timestamp)
        self.strategy_panel.update_at(frame.timestamp, self.selected_driver, self.analysis_panel.driver_b.currentText())
        self.race_control_panel.update_at(frame.timestamp)
        self.sector_panel.update_at(frame.timestamp)
        if self._drs_enabled:
            self._update_drs(frame.timestamp)
        selected = next((row for row in rows if row["driver"] == self.selected_driver), {})
        position = selected.get("position")
        telemetry = dict(telemetry or {})
        telemetry.update({"tyre": selected.get("tyre", "--"),
                          "sector": selected.get("sector") or "--",
                          "lap_time": selected.get("lap_time")})

        self.telemetry.update_data(
            self.selected_driver,
            telemetry,
            position
        )
        if self.stream is not None or self._insights:
            context = self.loaded_session.race_control.state_at(frame.timestamp) if self.loaded_session.race_control else {}
            snapshot = json_safe({"schema_version": 1, "session": {"year": self.loaded_session.year,
                                "event": self.loaded_session.event, "type": self.loaded_session.session_type},
                                "time_s": frame.timestamp.total_seconds(), "progress": frame.progress,
                                "selected_driver": frame.selected_driver,
                                "comparison_driver": self.replay.controller.comparison_driver,
                                "speed": frame.speed, "paused": not self.replay.controller.clock.playing,
                                "drivers": [{**vars(state), "telemetry": self.loaded_session.telemetry_engine.sample_for_driver_at_time(state.driver, frame.timestamp)}
                                            for state in frame.drivers], "timing": rows,
                                "telemetry": telemetry, "context": context})
            if self.stream is not None:
                self.stream.publish(snapshot)
            for panel in self._insights:
                self._call_insight(panel, "update_snapshot", snapshot)

    def _session_key(self):
        loaded = self.loaded_session
        return f"{loaded.year}/{loaded.event}/{loaded.session_type}" if loaded else ""

    def save_preferences(self):
        prefs = self.preferences.value
        prefs.tab = min(4, self.tabs.currentIndex())
        prefs.show_names = self.replay.renderer.show_labels
        prefs.show_timeline = not self.replay.timeline.isHidden()
        prefs.show_drs = self._drs_enabled
        prefs.follow_driver = self.replay.renderer.camera.follow_driver
        if not self.window().isFullScreen() and not self.window().isMaximized():
            prefs.window_size = [self.window().width(), self.window().height()]
        if self.loaded_session:
            prefs.speed = self.replay.controller.clock.speed
            prefs.drivers[self._session_key()] = [self.selected_driver, self.analysis_panel.driver_b.currentText()]
            prefs.drivers = dict(list(prefs.drivers.items())[-100:])
        try:
            self.preferences.save()
            return True
        except OSError as error:
            self.controls.set_status(f"Could not save settings: {error}")
            return False

    def open_settings(self):
        self.save_preferences()
        dialog = SettingsDialog(self.preferences.value, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        prefs = self.preferences.value
        prefs.cache_folder = str(Path(dialog.cache.text().strip()).expanduser().resolve())
        prefs.export_folder = str(Path(dialog.exports.text().strip()).expanduser().resolve())
        prefs.speed = dialog.speed.currentData()
        prefs.show_names, prefs.show_timeline = dialog.names.isChecked(), dialog.timeline.isChecked()
        prefs.stream_port = dialog.port.value()
        self.stream_port = prefs.stream_port
        import os
        self.cache_path_changed.emit(os.environ.get("F1_REPLAY_CACHE", prefs.cache_folder))
        self.replay.renderer.show_labels = prefs.show_names
        self.replay.viewport.names_button.setChecked(prefs.show_names)
        self.replay.timeline.setVisible(prefs.show_timeline)
        self._set_speed(prefs.speed)
        if self.save_preferences():
            self.controls.set_status("Settings saved")

    def _choose_export(self, kind):
        folder = Path(self.preferences.value.export_folder).expanduser()
        extension = ".png" if kind in {"workspace", "chart"} else ".csv"
        filters = "Chart (*.png *.pdf *.svg)" if kind == "chart" else "PNG image (*.png)" if kind == "workspace" else "CSV data (*.csv)"
        try:
            folder.mkdir(parents=True, exist_ok=True)
            path, _ = QFileDialog.getSaveFileName(self, "Export " + kind, str(folder / (kind + extension)), filters)
            if path:
                if not Path(path).suffix:
                    path += extension
                self.export_to(kind, path)
                self.controls.set_status(f"Saved {Path(path).name}")
        except (OSError, ValueError) as error:
            self.controls.set_status(f"Export unavailable: {error}")

    def export_to(self, kind, path):
        loaded = self.loaded_session
        if loaded is None:
            raise ValueError("Load a session before exporting")
        timestamp = self.replay.controller.clock.current_time
        if kind == "workspace":
            if not self.window().grab().save(str(path), "PNG"):
                raise OSError("Could not save workspace image")
        elif kind == "chart":
            panel = self.tabs.currentWidget()
            if panel not in (self.analysis_panel, self.strategy_panel) or not panel.figure.axes:
                raise ValueError("Open a populated Compare or Strategy chart first")
            if panel is self.analysis_panel and panel.result is None:
                raise ValueError("Choose two completed laps with available telemetry before exporting a chart")
            export_figure(panel.figure, path)
        elif kind == "laps":
            return export_laps(loaded, timestamp, path)
        elif kind == "timing":
            return export_timing(loaded, timestamp, path)
        elif kind == "comparison":
            panel = self.analysis_panel
            selection = (panel.driver_a.currentText(), panel.lap_a.currentData(), panel.driver_b.currentText(), panel.lap_b.currentData())
            if loaded.analysis is None or selection[1] is None or selection[3] is None:
                raise ValueError("Choose two completed laps in Compare first")
            return export_comparison(loaded.analysis, selection, timestamp, path)
        else:
            raise ValueError(f"Unknown export: {kind}")

    def add_insight_panel(self, title, panel):
        if not isinstance(panel, InsightPanel):
            raise TypeError("Custom panels must inherit InsightPanel")
        if panel in self._insights:
            raise ValueError("This panel is already registered")
        self._insights.append(panel)
        self.tabs.addTab(panel, title)
        if self.loaded_session:
            loaded = self.loaded_session
            self._call_insight(panel, "set_session", {"year": loaded.year, "event": loaded.event, "type": loaded.session_type})
            self._last_telemetry_update = None
            self.replay._render_current_frame()

    def _call_insight(self, panel, method, value):
        if panel in self._failed_insights:
            return
        try:
            getattr(panel, method)(copy.deepcopy(value))
        except Exception as error:
            self._failed_insights.add(panel)
            self.controls.set_status(f"Custom panel paused after an error: {error}")

    def controls_loading_status(self, message):
        self.controls.set_status(message)

    def _analysis_selection(self, first, second):
        if first and first != self.selected_driver:
            self.set_selected_driver(first)
        self.replay.set_comparison_driver(second if second != first else "")

    def _map_driver_selected(self, driver, compare):
        if compare:
            self.analysis_panel.set_secondary(driver)
        else:
            self.set_selected_driver(driver)

    def _toggle_drs(self, enabled):
        self._drs_enabled = enabled
        self._drs_key = None
        if not enabled:
            self.replay.renderer.set_drs_segments([])
        elif self.loaded_session is not None:
            self._update_drs(self.replay.controller.clock.current_time)

    def _update_drs(self, timestamp):
        analysis = self.loaded_session.analysis
        options = analysis.lap_options(self.selected_driver, timestamp) if analysis else []
        number = min(options, key=lambda item: item[1])[0] if options else None
        key = (self.selected_driver, number)
        if key == self._drs_key:
            return
        self._drs_key = key
        segments = analysis.drs_segments(self.selected_driver, number, timestamp,
                   self.loaded_session.driver_data.get(self.selected_driver)) if number is not None else []
        caption = f"Observed DRS usage: {self.selected_driver} L{number}" if segments else "No observed DRS usage on the best completed lap"
        self.replay.viewport.drs_button.setToolTip(caption + " · derived from recorded DRS activations")
        self.replay.renderer.set_drs_segments(segments, caption)

    def _tab_changed(self, _index):
        self._last_telemetry_update = None
        live = self.tabs.currentWidget() is self.live_panel
        self.controls.setEnabled(not live)
        for shortcut in self._shortcuts:
            shortcut.setEnabled(not live or shortcut.key().toString() == "F11")
        self.driver_panel.compare_button.setEnabled(not live)
        self.export_button.setEnabled(not live and self.loaded_session is not None)
        if live:
            self.session_heading.setText("Live coverage")
            self.replay.pause()
            if self.live_panel.snapshot:
                self._live_snapshot(self.live_panel.snapshot, self.live_panel.selected_driver)
            else:
                self.leaderboard.update_rows([])
                self.leaderboard.timing_label.setText("Live / waiting for timing data")
                self.telemetry.update_data("", {})
            return
        if self.loaded_session:
            loaded = self.loaded_session
            self.session_heading.setText(f"{loaded.event} / {loaded.year} / {loaded.session_type}")
            self.driver_panel.driver_box.blockSignals(True)
            self.driver_panel.set_drivers(self.loaded_session.drivers)
            self.driver_panel.driver_box.setCurrentText(self.selected_driver)
            self.driver_panel.driver_box.blockSignals(False)
        if _index == 0:
            self.replay._render_current_frame()
            return
        frame = self.replay.current_frame()
        if frame is not None:
            self.update_frame_dependent_panels(frame)

    def _live_snapshot(self, snapshot, driver):
        if self.tabs.currentWidget() is not self.live_panel:
            return
        rows = snapshot["timing"]
        session = snapshot.get("session", {})
        if session:
            self.session_heading.setText(f"Live / {session.get('country_name', '')} / {session.get('session_name', '')}")
        names = [row["driver"] for row in rows]
        box = self.driver_panel.driver_box
        if set(box.itemText(index) for index in range(box.count())) != set(names):
            box.blockSignals(True)
            box.clear()
            box.addItems(names)
            box.blockSignals(False)
        box.blockSignals(True)
        box.setCurrentText(driver)
        box.blockSignals(False)
        self.leaderboard.update_rows(rows, driver)
        self.leaderboard.timing_label.setText(("F1 direct" if "coverage" in snapshot else "OpenF1") + " / updates as published")
        selected = next((row for row in rows if row["driver"] == driver), {})
        self.telemetry.update_data(driver, snapshot["telemetry"].get(driver, {}), selected.get("position"))

    def _set_speed(self, speed):
        self.replay.set_speed(speed)
        for value, button in ((.5, self.controls.speed_half), (1, self.controls.speed_1),
                               (2, self.controls.speed_2), (4, self.controls.speed_4)):
            if value == speed:
                button.setChecked(True)

    def _cycle_speed(self, direction):
        if self.replay.controller is not None:
            choices = [.5, 1, 2, 4]
            index = min(range(4), key=lambda i: abs(choices[i] - self.replay.controller.clock.speed))
            self._set_speed(choices[max(0, min(3, index + direction))])

    def _fullscreen(self):
        self.window().showNormal() if self.window().isFullScreen() else self.window().showFullScreen()

    def _toggle_stream(self, enabled):
        if enabled:
            try:
                self.stream = TelemetryStream(self.stream_port)
                self.controls.stream_toggle.setToolTip(f"Replay stream: 127.0.0.1:{self.stream.port}")
                self._last_telemetry_update = None
                self._tab_changed(0)
            except OSError as error:
                self.controls.stream_toggle.blockSignals(True)
                self.controls.stream_toggle.setChecked(False)
                self.controls.stream_toggle.blockSignals(False)
                self.controls.set_status(f"Stream unavailable: {error}")
        elif self.stream is not None:
            self.stream.close()
            self.stream = None

    def shutdown(self) -> bool:
        self.save_preferences()
        self._closing = True
        self.replay.animation.stop()
        if self.stream is not None:
            self.stream.close()
            self.stream = None
        self.worker_thread.quit()
        live_done = self.live_panel.shutdown()
        replay_done = self.worker_thread.wait(250)
        if replay_done and live_done:
            return True
        # FastF1 downloads are blocking. Keep the Qt objects alive, hide the
        # window, and finish closing once the active provider call returns.
        try:
            self.worker_thread.finished.disconnect(self.window().close)
        except TypeError:
            pass
        self.worker_thread.finished.connect(self.window().close)
        if not live_done:
            self.live_panel.worker.finished.connect(self.window().close)
        return False

    def closeEvent(self, event) -> None:
        if not self.shutdown():
            event.ignore()
            self.hide()
            return
        super().closeEvent(event)
