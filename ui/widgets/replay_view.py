from __future__ import annotations

from typing import Any

import pandas as pd
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QVBoxLayout, QWidget

from core.performance_monitor import PerformanceMonitor
from core.replay_controller import ReplayController, ReplayFrame
from graphics.animation import AnimationController
from graphics.track_renderer import TrackRenderer
from ui.widgets.timeline import Timeline
from ui.widgets.viewport import Viewport


class ReplayView(QWidget):
    """Qt-facing replay view that delegates replay state and rendering."""

    frame_rendered = pyqtSignal(object)
    driver_clicked = pyqtSignal(str, bool)
    state_changed = pyqtSignal()
    drs_toggled = pyqtSignal(bool)

    def __init__(self) -> None:
        super().__init__()

        self.controller: ReplayController | None = None

        self.renderer = TrackRenderer()
        self.renderer.driver_clicked.connect(self.driver_clicked.emit)

        self.animation = AnimationController(
            interval_milliseconds=16
        )

        self.animation.tick.connect(
            self._on_tick
        )

        self.profiler = PerformanceMonitor()

        self._debug_performance = False
        self._telemetry_counter = 0

        self._follow_enabled = False

        root = QVBoxLayout(self)

        root.setContentsMargins(
            0,
            0,
            0,
            0
        )

        root.setSpacing(12)

        self.viewport = Viewport(
            "Session Replay"
        )

        self.viewport.setWidget(
            self.renderer.widget()
        )

        self.timeline = Timeline()
        self.renderer.zoom_changed.connect(self.timeline.set_zoom)

        self.timeline.scrubbed.connect(
            self.seek_progress
        )

        root.addWidget(
            self.viewport,
            1
        )

        root.addWidget(
            self.timeline
        )

        self.viewport.follow_button.clicked.connect(
            self._toggle_follow
        )

        self.viewport.reset_button.clicked.connect(
            self.reset_camera
        )

        self.viewport.zoom_in_button.clicked.connect(
            self.zoom_in
        )

        self.viewport.zoom_out_button.clicked.connect(
            self.zoom_out
        )
        self.viewport.names_button.clicked.connect(self.toggle_names)
        self.viewport.drs_button.clicked.connect(lambda checked: self.drs_toggled.emit(checked))

        self.animation.start()

    def load_session(
        self,
        reference_track: Any,
        drivers: list[str],
        controller: ReplayController,
        year: int,
        event: str,
        session_type: str
    ) -> None:

        self.controller = controller

        self.renderer.load_scene(
            reference_track,
            drivers,
            title=f"{event} {session_type} {year}"
        )

        self.viewport.setSession(
            event,
            session_type,
            year
        )

        self.viewport.setStatus(
            "Playing"
        )

        self._render_current_frame()

    def play(self) -> None:

        if self.controller is None:
            return

        self.controller.play()
        self.state_changed.emit()

        self.viewport.setStatus(
            "Playing"
        )

    def pause(self) -> None:

        if self.controller is None:
            return

        self.controller.pause()
        self.state_changed.emit()

        self.viewport.setStatus(
            "Paused"
        )
        self._render_current_frame()

    def set_speed(
        self,
        speed: float
    ) -> None:

        if self.controller is None:
            return

        self.controller.set_speed(
            speed
        )
        self.state_changed.emit()

        self.viewport.setSpeed(
            speed
        )
        self._render_current_frame()

    def set_debug_performance(self, enabled: bool) -> None:
        self._debug_performance = enabled

    def set_context(self, engine):
        self.renderer.race_control = engine

    def set_comparison_driver(self, driver):
        if self.controller is not None and self.controller.comparison_driver != driver:
            self.controller.comparison_driver = driver
            self._render_current_frame()

    def seek_timestamp(self, timestamp):
        if self.controller is not None:
            self.state_changed.emit()
            self.controller.seek(timestamp)
            self._render_current_frame()

    def skip_seconds(self, seconds):
        if self.controller is not None:
            self.seek_timestamp(self.controller.clock.current_time + pd.Timedelta(seconds=seconds))

    def restart(self):
        self.seek_progress(0)

    def toggle_play(self):
        if self.controller is not None:
            self.pause() if self.controller.clock.playing else self.play()

    def toggle_names(self):
        self.renderer.show_labels = not self.renderer.show_labels
        self.viewport.names_button.setChecked(self.renderer.show_labels)
        self._render_current_frame()

    def toggle_timeline(self):
        self.timeline.setVisible(self.timeline.isHidden())

    def toggle_drs(self):
        self.viewport.drs_button.click()

    def set_events(self, loaded):
        events = loaded.race_control.events() if loaded.race_control else []
        for index, start in enumerate(loaded.leaderboard_engine.phase_starts):
            events.append({"Time": start, "label": f"Q{index+1} start", "kind": "phase"})
        for driver, series in loaded.replay_controller.driver_status.items():
            for row in series.records:
                if row.get("Retired") == True:
                    events.append({"Time": row["Time"], "label": f"{driver} OUT" + (" (inferred)" if row.get("source") == "inferred" else ""), "kind": "retirement"})
                    break
        if not loaded.laps.empty:
            best = float("inf")
            for _, lap in loaded.laps.sort_values("Time").iterrows():
                for key, label in (("PitInTime", "pit entry"), ("PitOutTime", "pit exit")):
                    value = lap.get(key)
                    if value is not None and pd.notna(value):
                        events.append({"Time": value, "label": f"{lap['Driver']} {label}", "kind": "pit"})
                if pd.notna(lap.get("LapTime")) and lap["LapTime"].total_seconds() < best:
                    best = lap["LapTime"].total_seconds()
                    if pd.notna(lap.get("Time")):
                        events.append({"Time": lap["Time"], "label": f"{lap['Driver']} fastest lap L{int(lap['LapNumber'])}", "kind": "fastest"})
        self.timeline.set_events(events, loaded.replay_controller.clock.start_time, loaded.replay_controller.clock.end_time)

    def set_selected_driver(
        self,
        driver: str
    ) -> None:

        if self.controller is None:
            return

        self.controller.set_selected_driver(
            driver
        )
        self.state_changed.emit()
        self._render_current_frame()

        self.viewport.setDriver(
            driver
        )

    def seek_progress(
        self,
        progress: float
    ) -> None:

        if self.controller is None:
            return

        self.controller.seek_progress(
            progress
        )
        self.state_changed.emit()

        self._render_current_frame()

    def zoom_in(self) -> None:

        self.renderer.zoom_in()

        self.timeline.set_zoom(
            self.renderer.camera.zoom_level
        )

    def zoom_out(self) -> None:

        self.renderer.zoom_out()

        self.timeline.set_zoom(
            self.renderer.camera.zoom_level
        )

    def reset_camera(self) -> None:

        self.renderer.reset_camera()
        self._follow_enabled = False
        self.viewport.follow_button.setChecked(False)

        self.timeline.set_zoom(
            self.renderer.camera.zoom_level
        )

    def current_frame(
        self
    ) -> ReplayFrame | None:

        if self.controller is None:
            return None

        return self.controller.get_current_frame()

    def _toggle_follow(self) -> None:

        self._follow_enabled = (
            not self._follow_enabled
        )

        self.renderer.set_follow_driver(
            self._follow_enabled
        )

    def _on_tick(self) -> None:

        if self.controller is None:
            return
        if not self.controller.clock.playing:
            return

        self.profiler.begin_frame()

        with self.profiler.measure(
            "controller"
        ):
            self.controller.advance()
        if not self.controller.clock.playing:
            self.viewport.setStatus("Paused")

        with self.profiler.measure(
            "render"
        ):
            self._render_current_frame()

        self.profiler.end_frame()

        self._telemetry_counter += 1
        if self._debug_performance and self._telemetry_counter >= 100:
            self.profiler.print_stats()
            self._telemetry_counter = 0

    def _render_current_frame(self) -> None:

        frame = self.current_frame()

        if frame is None:
            return

        with self.profiler.measure(
            "track_renderer"
        ):
            if self.isVisible() or not self.window().isVisible():
                self.renderer.render_frame(frame)

        with self.profiler.measure(
            "viewport"
        ):
            self.viewport.setTime(
                _format_timedelta(
                    frame.timestamp - frame.start_time
                )
            )

            self.viewport.setSpeed(
                frame.speed
            )
            self.viewport.setFps(self.profiler.fps)

            self.viewport.setDriver(
                frame.selected_driver
            )

        with self.profiler.measure(
            "timeline"
        ):
            self.timeline.set_progress(
                frame.progress
            )

            self.timeline.set_time(
                _format_timedelta(
                    frame.timestamp - frame.start_time
                ),
                _format_timedelta(
                    frame.end_time - frame.start_time
                )
            )

        self.frame_rendered.emit(
            frame
        )


def _format_timedelta(
    value: pd.Timedelta
) -> str:

    total_milliseconds = max(
        0,
        int(
            value.total_seconds() * 1000
        )
    )

    minutes, remainder = divmod(
        total_milliseconds,
        60000
    )

    seconds, milliseconds = divmod(
        remainder,
        1000
    )

    return (
        f"{minutes:02d}:"
        f"{seconds:02d}."
        f"{milliseconds:03d}"
    )
