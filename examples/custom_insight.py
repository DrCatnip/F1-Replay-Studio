"""Run: python examples/custom_insight.py"""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PyQt6.QtWidgets import QVBoxLayout, QLabel
from app.application import F1ReplayApplication
from ui.insight_panel import InsightPanel
from ui.windows.main_window import MainWindow


class SpeedInsight(InsightPanel):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        self.label = QLabel("Load a session and select a driver")
        layout.addWidget(self.label)
        layout.addStretch()

    def set_session(self, metadata):
        self.label.setText(f"{metadata['event']} / {metadata['year']}")

    def update_snapshot(self, snapshot):
        speed = snapshot["telemetry"].get("speed")
        value = "Unavailable" if speed is None else f"{speed:.0f} km/h"
        self.label.setText(f"{snapshot['selected_driver']}: {value}")


if __name__ == "__main__":
    app = F1ReplayApplication(sys.argv)
    window = MainWindow()
    window.add_insight_panel("My insight", SpeedInsight())
    window.show()
    sys.exit(app.exec())
