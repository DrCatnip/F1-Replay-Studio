from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QFont, QFontDatabase

from app.theme import load_stylesheet
from app.constants import *


class F1ReplayApplication(QApplication):

    def __init__(

        self,

        argv

    ):

        super().__init__(argv)
        self.setStyle("Fusion")
        from pathlib import Path
        font_path = Path("C:/Windows/Fonts/segoeui.ttf")
        if font_path.exists():
            QFontDatabase.addApplicationFont(str(font_path))
        self.setFont(QFont("Segoe UI", 10))

        self.setApplicationName(

            APP_NAME

        )

        self.setApplicationVersion(

            APP_VERSION

        )

        self.setStyleSheet(

            load_stylesheet()

        )
