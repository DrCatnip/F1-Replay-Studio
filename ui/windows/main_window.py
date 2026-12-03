from PyQt6.QtWidgets import (
    QMainWindow
)

from app.constants import *

from ui.workspace import Workspace


class MainWindow(QMainWindow):

    def __init__(self, initial_session=None, initial_progress=0.0, paused=False, auto_discover=True):

        super().__init__()

        self.setWindowTitle(
            APP_NAME
        )

        self.resize(
            1500,
            920
        )
        self.setMinimumSize(1240, 820)

        self.workspace = Workspace(initial_session, initial_progress, paused, auto_discover)
        self.resize(*self.workspace.preferences.value.window_size)

        self.setCentralWidget(
            self.workspace
        )

    def closeEvent(self, event) -> None:
        if not self.workspace.shutdown():
            event.ignore()
            self.hide()
            return
        super().closeEvent(event)

    def add_insight_panel(self, title, panel):
        self.workspace.add_insight_panel(title, panel)
