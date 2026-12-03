from PyQt6.QtWidgets import QWidget, QVBoxLayout, QLabel, QTableWidget, QTableWidgetItem, QHeaderView
from PyQt6.QtCore import pyqtSignal, Qt


class RaceControlPanel(QWidget):
    event_selected = pyqtSignal(object)

    def __init__(self):
        super().__init__()
        self.engine = None
        self._key = None
        self._messages = []
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        self.flag = QLabel("Track status unavailable")
        self.flag.setObjectName("AppTitle")
        self.weather = QLabel("Weather unavailable")
        self.weather.setObjectName("Muted")
        self.weather.setWordWrap(True)
        root.addWidget(self.flag)
        root.addWidget(self.weather)
        hint = QLabel("Messages up to the replay time | click a message to jump to it")
        hint.setObjectName("Muted")
        root.addWidget(hint)
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["SESSION TIME", "RACE CONTROL"])
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0, 108)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.cellClicked.connect(self._jump)
        root.addWidget(self.table, 1)

    def set_session(self, loaded):
        self.engine = loaded.race_control
        self._key = None
        self._start = loaded.replay_controller.clock.start_time

    def update_at(self, timestamp):
        if self.engine is None:
            return
        state = self.engine.state_at(timestamp)
        self.flag.setText(state["flag"] + "  /  " + state["session_status"])
        self.flag.setStyleSheet(f"color: {state['color']}; font-size: 20px; font-weight: 600;")
        weather = state["weather"]
        if weather:
            self.weather.setText(f"Air {weather.get('AirTemp', '--')} °C   |   Track {weather.get('TrackTemp', '--')} °C   |   Wind {weather.get('WindSpeed', '--')} m/s   |   {'Rain reported' if weather.get('Rainfall') else 'No rain reported'}")
        else:
            self.weather.setText("Weather unavailable")
        if not self.isVisible():
            return
        messages = list(reversed(state["messages"]))
        key = tuple((row["Time"], row.get("Message")) for row in messages)
        if key == self._key:
            return
        self._key = key
        self._messages = messages
        self.table.setRowCount(len(messages))
        for index, row in enumerate(messages):
            seconds = max(0, (row["Time"] - self._start).total_seconds())
            for col, text in enumerate((f"{int(seconds//60):02d}:{seconds%60:06.3f}", str(row.get("Message", "")))):
                self.table.setItem(index, col, QTableWidgetItem(text))
        self.table.resizeRowsToContents()

    def _jump(self, row, _column):
        if row < len(self._messages):
            self.event_selected.emit(self._messages[row]["Time"])
