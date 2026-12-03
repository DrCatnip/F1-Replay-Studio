from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor, QBrush
from PyQt6.QtWidgets import (QLabel, QVBoxLayout, QWidget, QTableWidget,
                             QTableWidgetItem, QHeaderView, QAbstractItemView, QApplication)
from PyQt6.QtWidgets import QHBoxLayout, QPushButton
from ui.widgets.common.panel import Panel
from ui.widgets.common.panel_header import PanelHeader

TYRE_COLORS = {"SOFT": "#ff6966", "MEDIUM": "#f3cd62", "HARD": "#edf2fa",
               "INTERMEDIATE": "#65d89a", "WET": "#70abff"}


class LeaderboardPanel(QWidget):
    driver_selected = pyqtSignal(str)
    comparison_selected = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self.panel = Panel()
        self.panel.layout.setSpacing(8)
        header = QWidget()
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.addWidget(PanelHeader("Timing tower"))
        header_layout.addStretch()
        self.gap_toggle = QPushButton("Gap")
        self.gap_toggle.setCheckable(True)
        self.gap_toggle.setToolTip("Switch between gap to leader and interval to car ahead")
        self.gap_toggle.clicked.connect(self._toggle_gap)
        header_layout.addWidget(self.gap_toggle)
        self.panel.addWidget(header)
        self._last_rows = []
        self._selected_driver = ""
        self.timing_label = QLabel("Positions and gaps at lap crossings")
        self.timing_label.setObjectName("Muted")
        self.timing_label.setWordWrap(True)
        self.panel.addWidget(self.timing_label)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["POS", "DRIVER", "GAP", "TYRE", "LAP"])
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(26)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        for column, width in enumerate([34, 63, 85, 42, 36]):
            self.table.setColumnWidth(column, width)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.cellClicked.connect(self._select_driver)
        self.panel.layout.addWidget(self.table, 1)
        hint = QLabel("Click to focus · Shift-click to compare")
        hint.setObjectName("Muted")
        self.panel.addWidget(hint)
        root.addWidget(self.panel)

    def update_drivers(self, drivers):
        self.update_rows([{"driver": driver} for driver in drivers])

    def update_rows(self, rows, selected_driver=""):
        self._last_rows, self._selected_driver = rows, selected_driver
        self.table.setRowCount(len(rows))
        selected_row = None
        for index, row in enumerate(rows):
            driver = str(row.get("driver", "--"))
            compound = str(row.get("tyre", "--"))
            gap = row.get("status") or row.get("gap") or "--"
            if self.gap_toggle.isChecked() and not row.get("status"):
                gap = row.get("interval") or "--"
            values = [row.get("position") or "--", driver, gap,
                      compound[0] if compound != "--" else "--", row.get("lap") or "--"]
            for column, value in enumerate(values):
                item = self.table.item(index, column)
                if item is None:
                    item = QTableWidgetItem()
                    self.table.setItem(index, column, item)
                item.setText(str(value))
                item.setToolTip(compound if column == 3 else str(row.get("team", "")))
                if column == 2:
                    item.setToolTip(f"Source: {row.get('timing_source', 'lap')} · last update: {row.get('timing_age', '--')} s · status: {row.get('status_source', 'feed')}")
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter if column in (0, 3, 4)
                                      else Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
                color = TYRE_COLORS.get(compound, "#8291a8") if column == 3 else "#e5edf9"
                item.setForeground(QBrush(QColor(color)))
            if driver == selected_driver:
                selected_row = index
        self.table.blockSignals(True)
        if selected_row is None:
            self.table.clearSelection()
        else:
            self.table.selectRow(selected_row)
        self.table.blockSignals(False)

    def _select_driver(self, row, _column):
        item = self.table.item(row, 1)
        if item is not None:
            if QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier:
                self.comparison_selected.emit(item.text())
            else:
                self.driver_selected.emit(item.text())

    def set_source(self, source, phase=1):
        if getattr(self, "race", True):
            self.timing_label.setText("Timing feed · updates as published" if source == "feed" else "Lap checkpoints · timing feed unavailable")
        else:
            self.timing_label.setText(f"Q{phase} · best completed laps" if getattr(self, "qualifying", False) else "Best completed laps · gap to fastest")

    def _toggle_gap(self):
        self.gap_toggle.setText("Interval" if self.gap_toggle.isChecked() else "Gap")
        self.table.horizontalHeaderItem(2).setText("INT" if self.gap_toggle.isChecked() else "GAP")
        self.update_rows(self._last_rows, self._selected_driver)

    def set_timing_mode(self, race):
        self.race = race
        self.timing_label.setText("Positions and gaps at lap crossings" if race
                                  else "Best completed laps | gap to fastest")
