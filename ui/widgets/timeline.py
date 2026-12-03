from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QSlider, QVBoxLayout, QFrame, QComboBox

from ui.widgets.common.status_badge import StatusBadge


class Timeline(QFrame):
    """Replay timeline with scrubbing and compact playback metadata."""

    scrubbed = pyqtSignal(float)

    def __init__(self) -> None:
        super().__init__()

        self.setObjectName("Timeline")

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)

        self.current_label = QLabel("00:00.000")
        self.duration_label = QLabel("00:00.000")
        self.zoom_badge = StatusBadge("1.0x")

        header.addWidget(self.current_label)
        self.events_box = QComboBox()
        self.events_box.addItem("Jump to event")
        self.events_box.setMaximumWidth(245)
        self.events_box.setEnabled(False)
        self.events_box.currentIndexChanged.connect(self._jump_event)
        header.addWidget(self.events_box)
        header.addStretch()
        header.addWidget(QLabel("Zoom"))
        header.addWidget(self.zoom_badge)
        header.addWidget(self.duration_label)

        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 1000)
        self.slider.setSingleStep(1)
        self.slider.setPageStep(25)
        self.slider.setTracking(True)
        self.slider.valueChanged.connect(self._emit_scrubbed)

        root.addLayout(header)
        root.addWidget(self.slider)
        hint = QLabel("Space play/pause · ← → 10s · R restart · Shift-click compare")
        hint.setObjectName("Muted")
        root.addWidget(hint)

    def set_events(self, events, start, end):
        self._event_start, self._event_end = start, end
        self.events_box.blockSignals(True)
        self.events_box.clear()
        self.events_box.addItem("Jump to event")
        seen = set()
        for event in sorted(events, key=lambda e: e["Time"]):
            stamp, label = event["Time"], event["label"]
            if stamp < start or stamp > end or (stamp, label) in seen:
                continue
            seen.add((stamp, label))
            seconds = (stamp - start).total_seconds()
            self.events_box.addItem(f"{int(seconds//60):02d}:{int(seconds%60):02d}  {label}", stamp)
        self.events_box.setEnabled(self.events_box.count() > 1)
        self.events_box.blockSignals(False)

    def _jump_event(self, index):
        stamp = self.events_box.itemData(index)
        if stamp is not None and self._event_end > self._event_start:
            self.scrubbed.emit(float((stamp - self._event_start) / (self._event_end - self._event_start)))
            self.events_box.blockSignals(True)
            self.events_box.setCurrentIndex(0)
            self.events_box.blockSignals(False)

    def set_progress(
        self,
        progress: float
    ) -> None:
        value = int(max(0.0, min(1.0, progress)) * 1000)

        self.slider.blockSignals(True)
        self.slider.setValue(value)
        self.slider.blockSignals(False)

    def set_time(
        self,
        current_text: str,
        duration_text: str
    ) -> None:
        self.current_label.setText(current_text)
        self.duration_label.setText(duration_text)

    def set_zoom(
        self,
        zoom: float
    ) -> None:
        self.zoom_badge.set_status(f"{zoom:.1f}x")

    def _emit_scrubbed(
        self,
        value: int
    ) -> None:
        self.scrubbed.emit(value / 1000)
