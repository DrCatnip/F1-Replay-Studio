"""Opt-in live coverage; provider polling runs away from the GUI thread."""
import os
from datetime import datetime, timezone
import pandas as pd
from PyQt6.QtCore import pyqtSignal, QTimer
from PyQt6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QTableWidget, QTableWidgetItem, QHeaderView, QComboBox
from core.replay_controller import ReplayFrame, DriverState
from graphics.track_renderer import TrackRenderer
from services.live_service import OpenF1Client
from ui.live_worker import LiveWorker, DirectLiveWorker


class LivePanel(QWidget):
    focused_snapshot = pyqtSignal(object, str)

    def __init__(self):
        super().__init__()
        self.worker = None
        self.snapshot = None
        self.selected_driver = ""
        self.connection_status = "Disconnected"
        self._message_key = None
        self._drivers_key = None
        self._received_at = None
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        row = QHBoxLayout()
        self.provider = QComboBox()
        self.provider.addItem("F1 direct (free / partial)", "direct")
        self.provider.addItem("OpenF1 (sponsor access)", "openf1")
        self.provider.currentIndexChanged.connect(self._provider_changed)
        root.addWidget(self.provider)
        self.username = QLineEdit()
        self.username.setPlaceholderText("OpenF1 username")
        self.password = QLineEdit()
        self.password.setPlaceholderText("Password (kept in memory only)")
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.connect_button = QPushButton("Connect live")
        self.disconnect_button = QPushButton("Disconnect")
        self.disconnect_button.setEnabled(False)
        for widget in (self.username, self.password, self.connect_button, self.disconnect_button):
            row.addWidget(widget)
        root.addLayout(row)
        self.status = QLabel("Disconnected / direct timing needs no credentials; available topics can vary")
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        self.heading = QLabel("Waiting for the current session")
        self.heading.setObjectName("PanelHeader")
        root.addWidget(self.heading)
        self.renderer = TrackRenderer()
        self.renderer.empty_label.setText("<b>Connect to the current session</b><br/><br/>Choose a provider and click Connect live")
        self.renderer.driver_clicked.connect(lambda driver, compare: self.select_driver(driver))
        root.addWidget(self.renderer.widget(), 1)
        self.note = QLabel("Incoming data is delayed by the provider and polling. Track outline is unavailable in live mode. Stale car data clears automatically.")
        self.note.setObjectName("Muted")
        self.note.setWordWrap(True)
        root.addWidget(self.note)
        self.weather = QLabel("Weather unavailable")
        self.weather.setObjectName("Muted")
        self.weather.setWordWrap(True)
        root.addWidget(self.weather)
        self.messages = QTableWidget(0, 2)
        self.messages.setHorizontalHeaderLabels(["UTC", "LIVE RACE CONTROL"])
        self.messages.verticalHeader().hide()
        self.messages.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.messages.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.messages.setMaximumHeight(170)
        root.addWidget(self.messages)
        self.connect_button.clicked.connect(self.connect_live)
        self.disconnect_button.clicked.connect(self.disconnect_live)
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self._age_data)
        self.timer.start()
        self._provider_changed()

    def _provider_changed(self, *_args):
        paid = self.provider.currentData() == "openf1"
        self.username.setVisible(paid)
        self.password.setVisible(paid)

    def connect_live(self):
        if self.worker and self.worker.isRunning():
            return
        direct = self.provider.currentData() == "direct"
        client = None if direct else OpenF1Client(username=self.username.text().strip() or os.environ.get("OPENF1_USERNAME", ""),
                              password=self.password.text() or os.environ.get("OPENF1_PASSWORD", ""), token=os.environ.get("OPENF1_TOKEN", ""))
        self.password.clear()
        self.snapshot = None
        self._drivers_key = self._message_key = None
        self._received_at = None
        self.renderer.load_scene(None, [])
        self.messages.setRowCount(0)
        self.weather.setText("Weather unavailable")
        self.focused_snapshot.emit({"session": {}, "timing": [], "telemetry": {}}, "")
        self.worker = DirectLiveWorker(self) if direct else LiveWorker(client, self)
        self.worker.snapshot_ready.connect(self.apply_snapshot)
        self.worker.status_changed.connect(self._status_changed)
        self.worker.finished.connect(self._finished)
        self.connect_button.setEnabled(False)
        self.provider.setEnabled(False)
        self.disconnect_button.setEnabled(True)
        self._status_changed("Connecting to F1 direct" if direct else "Connecting to OpenF1")
        self.worker.start()

    def disconnect_live(self):
        if self.worker:
            self.worker.requestInterruption()
        self._status_changed("Disconnecting")

    def _finished(self):
        self.connect_button.setEnabled(True)
        self.provider.setEnabled(True)
        self.disconnect_button.setEnabled(False)
        if self.connection_status == "Disconnecting" or self.connection_status.startswith("Connected"):
            self._status_changed("Disconnected")
        self._clear_live_cars()

    def _status_changed(self, text):
        if self.worker and self.worker.isInterruptionRequested() and text.startswith("Connected"):
            return
        self.connection_status = text
        self._refresh_status()

    def _refresh_status(self):
        snapshot = self.snapshot or {}
        age = snapshot.get("age_s")
        label = f" / latest sample {age:.0f}s old" if age is not None else " / waiting for timing samples"
        live = (snapshot.get("phase") == "In session" and age is not None and age <= 15
                and self.connection_status.startswith("Connected"))
        self.status.setText(("LIVE / " if live else "") + self.connection_status + label)
        self.status.setStyleSheet("color: #65d89a;" if live else "color: #f3cd62;")

    def apply_snapshot(self, snapshot):
        self.snapshot = snapshot
        self._received_at = datetime.now(timezone.utc)
        session = snapshot["session"]
        self.heading.setText(f"{session.get('country_name', '')} / {session.get('session_name', 'Current session')} / {snapshot['phase']}")
        if "coverage" in snapshot:
            coverage = snapshot["coverage"]
            missing = [name for name, key in (("Car telemetry", "telemetry"), ("GPS positions", "locations")) if not coverage[key]]
            self.note.setText((" / ".join(missing) + " not supplied by the direct feed. " if missing else "") + "Track outline unavailable. Old sessions are labeled ended; stale car data clears automatically.")
        else:
            self.note.setText("Incoming data is delayed by the provider and polling. Track outline is unavailable in live mode. Stale car data clears automatically.")
        names = [row["driver"] for row in snapshot["timing"]]
        key = (session.get("session_key"), tuple(sorted(names)))
        if key != self._drivers_key:
            self.renderer.driver_colors = snapshot["colors"]
            self.renderer.load_scene(None, names)
            self._drivers_key = key
        if self.selected_driver not in names:
            self.selected_driver = names[0] if names else ""
        self.renderer.empty_label.setText("Waiting for fresh live position data")
        if snapshot["phase"] == "Session ended":
            self.renderer.empty_label.setText("<b>Session ended</b><br/><br/>Waiting for the next active session")
        elif "coverage" in snapshot and not snapshot["coverage"]["locations"]:
            self.renderer.empty_label.setText("<b>Timing feed connected</b><br/><br/>GPS positions were not supplied by this feed")
        self.renderer.empty_label.setVisible(not snapshot["cars"])
        self.renderer.flag_label.hide()
        if snapshot.get("flag"):
            self.heading.setText(self.heading.text() + " / " + snapshot["flag"])
        self._render_map()
        messages = list(reversed(snapshot["messages"]))
        message_key = tuple((row.get("date"), row.get("message"), row.get("driver_number")) for row in messages)
        if self._message_key != message_key:
            self._message_key = message_key
            self.messages.setRowCount(len(messages))
            for index, record in enumerate(messages):
                self.messages.setItem(index, 0, QTableWidgetItem(str(record.get("date", ""))[11:19]))
                self.messages.setItem(index, 1, QTableWidgetItem(str(record.get("message", ""))))
        weather = snapshot["weather"]
        self.weather.setText(f"Air {weather.get('air_temperature', '--')} C / Track {weather.get('track_temperature', '--')} C / Wind {weather.get('wind_speed', '--')} m/s / {'Rain reported' if weather.get('rainfall') else 'No rain reported'}" if weather else "Weather unavailable")
        self._refresh_status()
        self.focused_snapshot.emit(snapshot, self.selected_driver)

    def select_driver(self, driver):
        self.selected_driver = driver
        if self.snapshot:
            self._render_map()
            self.focused_snapshot.emit(self.snapshot, driver)

    def _render_map(self):
        elapsed = pd.Timedelta(seconds=0)
        cars = tuple(DriverState(**car, selected=car["driver"] == self.selected_driver) for car in self.snapshot["cars"])
        frame = ReplayFrame(elapsed, elapsed, elapsed, 1, self.selected_driver, cars)
        self.renderer.render_frame(frame)
        self.renderer.flag_label.hide()

    def _clear_live_cars(self):
        if self.snapshot:
            self.snapshot["cars"] = []
            for row in self.snapshot["timing"]:
                row["status"] = "STALE"
            for driver in self.snapshot["telemetry"]:
                self.snapshot["telemetry"][driver] = {}
            self._render_map()
            self.renderer.empty_label.show()
            self.focused_snapshot.emit(self.snapshot, self.selected_driver)

    def _age_data(self):
        if self.snapshot and self._received_at is not None:
            age = (datetime.now(timezone.utc) - self._received_at).total_seconds()
            if age > 15:
                self._clear_live_cars()
                if self.connection_status.startswith("Connected"):
                    self._status_changed("Feed stale / reconnecting")

    def shutdown(self):
        self.timer.stop()
        if self.worker and self.worker.isRunning():
            self.worker.requestInterruption()
            return self.worker.wait(250)
        return True
