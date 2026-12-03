"""Public extension boundary: session metadata and JSON-safe replay snapshots."""
from PyQt6.QtWidgets import QWidget


class InsightPanel(QWidget):
    def set_session(self, metadata: dict) -> None:
        """Called when a session is loaded; clear data from the previous session."""

    def update_snapshot(self, snapshot: dict) -> None:
        """Called on the Qt GUI thread at up to 10 Hz, including seeks."""
