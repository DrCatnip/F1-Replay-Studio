"""Shared visual language for the replay workspace."""
from pathlib import Path


def load_stylesheet():
    return """
    QMainWindow, QWidget#Workspace { background: #0b0e14; }
    QMenu { background: #19212e; border: 1px solid #303c50; padding: 5px; }
    QMenu::item { padding: 8px 14px; }
    QMenu::item:selected { background: #304560; }
    QLineEdit, QSpinBox { background: #19212e; color: #e8edf5; border: 1px solid #303c50; border-radius: 7px; padding: 8px; }
    QLineEdit:focus { border-color: #7fa7d8; }
    QTabWidget::pane { border: 1px solid #242d3b; border-radius: 8px; background: #101620; }
    QTabBar::tab { background: #131923; color: #8598b4; padding: 10px 16px; border-bottom: 2px solid transparent; }
    QTabBar::tab:selected { color: #f1f5fc; border-bottom: 2px solid #ed4138; background: #1b2534; }
    QTabBar::tab:hover { color: #e8edf5; }
    QWidget { color: #e8edf5; font-family: "Segoe UI"; font-size: 12px; }
    QFrame, QLabel { background: transparent; }
    QToolTip { background: #222b3b; color: #f1f5fc; border: 1px solid #384357; padding: 8px; }
    #BrandMark { background: #ff453a; color: white; border-radius: 9px; font-size: 18px; font-weight: 900; padding: 10px; }
    #AppTitle { font-size: 21px; font-weight: 700; }
    #Eyebrow { color: #8290a6; font-size: 10px; font-weight: 600; letter-spacing: 2px; }
    #Muted, #ViewportSubtitle { color: #8492a8; font-size: 11px; }
    #Panel, #Timeline { background: #131923; border: 1px solid #242d3b; border-radius: 12px; }
    #PanelHeader { font-size: 13px; font-weight: 700; color: #f1f5fc; }
    #MetricCard { background: #19212e; border: 1px solid #273244; border-radius: 9px; }
    #MetricTitle { color: #8c9ab0; font-size: 10px; font-weight: 600; }
    #MetricValue { font-size: 23px; font-weight: 600; }
    #MetricUnit { color: #7e8ca3; font-size: 10px; }
    #SpeedCard { background: #1c2636; border: 1px solid #34455f; border-radius: 12px; }
    #SpeedValue { font-size: 50px; font-weight: 700; color: #f4f7fd; }
    QPushButton { background: #1c2533; border: 1px solid #303c50; border-radius: 7px; padding: 8px 12px; font-weight: 600; }
    QPushButton:hover { background: #2a3649; border-color: #5d708e; }
    QPushButton:pressed { background: #101722; }
    QPushButton:checked { background: #263a52; border-color: #7fa7d8; color: #bcd9ff; }
    QPushButton:disabled { color: #536177; background: #141b26; border-color: #253042; }
    #PrimaryButton { background: #ed4138; color: white; border-color: #ed4138; }
    #PrimaryButton:hover { background: #ff554b; border-color: #ff554b; }
    #PrimaryButton:disabled { background: #482725; border-color: #482725; color: #99736e; }
    #IconButton { min-width: 26px; max-width: 26px; padding: 8px 0; }
    QComboBox { background: #19212e; border: 1px solid #303c50; border-radius: 7px; padding: 9px 12px; min-height: 16px; }
    QComboBox:hover { border-color: #667e9c; }
    QComboBox::drop-down { border: none; width: 24px; }
    QComboBox::down-arrow { image: url(__CHEVRON__); width: 12px; height: 12px; }
    QComboBox QAbstractItemView { background: #19212e; selection-background-color: #304560; color: #e8edf5; padding: 4px; }
    #ViewportHeader { background: #131923; border: 1px solid #242d3b; border-top-left-radius: 12px; border-top-right-radius: 12px; }
    #ViewportFooter { background: #131923; border: 1px solid #242d3b; border-bottom-left-radius: 12px; border-bottom-right-radius: 12px; }
    #ViewportTitle { font-size: 14px; font-weight: 700; }
    #ViewportTime { font-family: "Consolas"; color: #c4d1e4; font-size: 12px; }
    #StatusBadge { background: #1d2838; border: 1px solid #344257; border-radius: 6px; padding: 4px 8px; color: #a8bdd7; font-size: 10px; }
    #Timeline QSlider::groove:horizontal { height: 5px; background: #303e51; border-radius: 2px; }
    #Timeline QSlider::sub-page:horizontal { background: #ed4138; border-radius: 2px; }
    #Timeline QSlider::handle:horizontal { background: #f5f7fb; width: 12px; margin: -5px 0; border-radius: 6px; }
    QTableWidget { background: #131923; alternate-background-color: #17202d; border: none; gridline-color: #253044; selection-background-color: #293b53; outline: none; }
    QTableWidget::item { padding-left: 4px; border: none; }
    QHeaderView::section { background: #131923; color: #8394ac; border: none; border-bottom: 1px solid #293447; padding: 8px 2px; font-size: 10px; font-weight: 600; }
    QScrollBar:vertical { background: #131923; width: 6px; margin: 0; }
    QScrollBar::handle:vertical { background: #3a495f; border-radius: 3px; min-height: 24px; }
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
    QProgressBar { background: #2a3548; border: none; border-radius: 3px; height: 5px; }
    QProgressBar::chunk { background: #5cd6ad; border-radius: 3px; }
    QProgressBar#BrakeBar::chunk { background: #ed615e; }
    QCheckBox { spacing: 6px; }
    QCheckBox::indicator { width: 12px; height: 12px; border: 1px solid #526783; border-radius: 3px; background: #19212e; }
    QCheckBox::indicator:checked { background: #ed4138; border-color: #ff736b; }
    """.replace("__CHEVRON__", (Path(__file__).resolve().parent / "assets/icons/chevron-down.svg").as_posix())
