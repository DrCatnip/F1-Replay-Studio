from PyQt6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget, QLabel, QButtonGroup, QCheckBox
from ui.widgets.common.panel import Panel
from ui.widgets.common.primary_button import PrimaryButton
from ui.widgets.common.secondary_button import SecondaryButton
from ui.widgets.common.status_badge import StatusBadge


class ControlPanel(QWidget):
    def __init__(self):
        super().__init__()
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self.panel = Panel()
        self.panel.layout.setContentsMargins(12, 10, 12, 10)
        first, second = QHBoxLayout(), QHBoxLayout()
        self.play_button = PrimaryButton("Play")
        self.pause_button = SecondaryButton("Pause")
        self.restart_button = SecondaryButton("Restart")
        self.back_button = SecondaryButton("-10s")
        self.forward_button = SecondaryButton("+10s")
        self.stream_toggle = QCheckBox("Stream")
        self.stream_toggle.setToolTip("Serve replay snapshots on localhost:9876")
        for button in (self.play_button, self.pause_button, self.restart_button, self.back_button, self.forward_button):
            first.addWidget(button)
        first.addStretch()
        first.addWidget(self.stream_toggle)
        self.speed_half = SecondaryButton("0.5x")
        self.speed_1 = SecondaryButton("1x")
        self.speed_2 = SecondaryButton("2x")
        self.speed_4 = SecondaryButton("4x")
        self.speeds = QButtonGroup(self)
        label = QLabel("SPEED")
        label.setObjectName("Eyebrow")
        second.addWidget(label)
        for button in (self.speed_half, self.speed_1, self.speed_2, self.speed_4):
            button.setCheckable(True)
            self.speeds.addButton(button)
            second.addWidget(button)
        self.speed_1.setChecked(True)
        second.addStretch()
        self.status = StatusBadge("No session")
        self.status.setMaximumWidth(220)
        second.addWidget(self.status)
        self.panel.layout.addLayout(first)
        self.panel.layout.addLayout(second)
        root.addWidget(self.panel)
        self.set_enabled(False)

    def set_enabled(self, enabled):
        for button in (self.play_button, self.pause_button, self.speed_half, self.speed_1, self.speed_2,
                       self.speed_4, self.restart_button, self.back_button, self.forward_button):
            button.setEnabled(enabled)

    def set_status(self, status):
        self.status.set_status(status)
        self.status.setToolTip(status)
