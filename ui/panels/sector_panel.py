import pandas as pd
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QWidget, QVBoxLayout, QLabel, QTableWidget, QTableWidgetItem, QHeaderView


class SectorPanel(QWidget):
    driver_selected = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.engine = None
        self._key = None
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        label = QLabel("Best sectors and theoretical best lap")
        label.setObjectName("PanelHeader")
        root.addWidget(label)
        self.note = QLabel("Completed, non-deleted laps only | purple = session best | sector sums may come from different laps")
        self.note.setObjectName("Muted")
        self.note.setWordWrap(True)
        root.addWidget(self.note)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["DRIVER", "S1", "S2", "S3", "IDEAL LAP", "BEST LAP"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.cellClicked.connect(lambda row, col: self.driver_selected.emit(self.table.item(row, 0).text()))
        root.addWidget(self.table, 1)

    def set_session(self, loaded):
        self.engine = loaded.analysis
        self._key = None

    def update_at(self, timestamp):
        if self.engine is None or not self.isVisible():
            return
        data = self.engine.eligible(timestamp)
        key = tuple((r.Driver, r.LapNumber) for r in data.itertuples())
        if key == self._key:
            return
        self._key = key
        summaries = []
        for driver, laps in data.groupby("Driver", sort=False) if not data.empty else []:
            sectors = [laps.get(f"Sector{i}Time", pd.Series(dtype="timedelta64[ns]")).min() for i in (1, 2, 3)]
            summaries.append((driver, sectors, laps.LapTime.min()))
        self.table.setRowCount(len(summaries))
        best = [min((s[1][i] for s in summaries if pd.notna(s[1][i])), default=None) for i in range(3)]
        for row, (driver, sectors, lap) in enumerate(summaries):
            ideal = sum((s.total_seconds() for s in sectors)) if all(pd.notna(s) for s in sectors) else None
            values = [driver] + [f"{s.total_seconds():.3f}s" if pd.notna(s) else "--" for s in sectors]
            values += [f"{int(ideal//60)}:{ideal%60:06.3f}" if ideal is not None else "--",
                       f"{int(lap.total_seconds()//60)}:{lap.total_seconds()%60:06.3f}"]
            for col, text in enumerate(values):
                item = QTableWidgetItem(text)
                if 1 <= col <= 3 and best[col-1] is not None and sectors[col-1] == best[col-1]:
                    item.setForeground(QColor("#bc9aff"))
                self.table.setItem(row, col, item)
