from __future__ import annotations
import pandas as pd
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QTableWidget, QTableWidgetItem, QHeaderView
from ui.widgets.chart_canvas import chart_canvas, style_axis, legend


class AnalysisPanel(QWidget):
    comparison_changed = pyqtSignal(str, str)

    def __init__(self):
        super().__init__()
        self.engine = None
        self.timestamp = pd.Timedelta(0)
        self._key = None
        self.result = None
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        selectors = QHBoxLayout()
        self.driver_a, self.driver_b = QComboBox(), QComboBox()
        self.lap_a, self.lap_b = QComboBox(), QComboBox()
        for name, widget in (("Driver A", self.driver_a), ("Lap", self.lap_a), ("Driver B", self.driver_b), ("Lap", self.lap_b)):
            selectors.addWidget(QLabel(name))
            selectors.addWidget(widget, 1)
        root.addLayout(selectors)
        self.note = QLabel("Seek past a completed lap to compare two drivers")
        self.note.setObjectName("Muted")
        self.note.setWordWrap(True)
        root.addWidget(self.note)
        self.figure, self.canvas = chart_canvas()
        root.addWidget(self.canvas, 1)
        self.sectors = QTableWidget(3, 4)
        self.sectors.setHorizontalHeaderLabels(["SECTOR", "DRIVER A", "DRIVER B", "B - A"])
        self.sectors.verticalHeader().hide()
        self.sectors.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.sectors.setMaximumHeight(114)
        self.sectors.setFixedHeight(114)
        self.sectors.verticalHeader().setDefaultSectionSize(26)
        self.sectors.horizontalHeader().setFixedHeight(30)
        self.sectors.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        root.addWidget(self.sectors)
        for box in (self.driver_a, self.driver_b):
            box.currentTextChanged.connect(self._drivers_changed)
        for box in (self.lap_a, self.lap_b):
            box.currentIndexChanged.connect(self.refresh)

    def set_session(self, loaded):
        self.engine = loaded.analysis
        ordered = [driver for driver in loaded.leaderboard_engine.metadata if driver in loaded.drivers]
        ordered += [driver for driver in loaded.drivers if driver not in ordered]
        self._key = None
        for box, index in ((self.driver_a, 0), (self.driver_b, 1)):
            box.blockSignals(True)
            box.clear()
            box.addItems(ordered)
            box.setCurrentIndex(min(index, max(0, len(loaded.drivers)-1)))
            box.blockSignals(False)
        self._update_laps()

    def focus_driver(self, driver):
        if self.driver_a.currentText() != driver:
            self.driver_a.setCurrentText(driver)

    def set_secondary(self, driver):
        self.driver_b.setCurrentText(driver)

    def _drivers_changed(self):
        self._key = None
        self._update_laps()
        self.comparison_changed.emit(self.driver_a.currentText(), self.driver_b.currentText())
        self.refresh()

    def update_at(self, timestamp):
        self.timestamp = timestamp
        if self.isVisible():
            self._update_laps()
            self.refresh()

    def _update_laps(self):
        for driver, box in ((self.driver_a.currentText(), self.lap_a), (self.driver_b.currentText(), self.lap_b)):
            options = self.engine.lap_options(driver, self.timestamp) if self.engine else []
            signature = tuple(options)
            if box.property("options") == signature:
                continue
            current = box.currentData()
            box.blockSignals(True)
            box.clear()
            for number, seconds in options:
                box.addItem(f"L{number} | {int(seconds//60)}:{seconds%60:06.3f}", number)
            index = box.findData(current)
            if index < 0 and options:
                index = min(range(len(options)), key=lambda i: options[i][1])
            box.setCurrentIndex(index)
            box.setProperty("options", signature)
            box.blockSignals(False)

    def refresh(self, *_args):
        if not self.isVisible():
            return
        self._update_laps()
        key = (self.driver_a.currentText(), self.lap_a.currentData(), self.driver_b.currentText(), self.lap_b.currentData())
        if key == self._key:
            return
        self._key = key
        self.comparison_changed.emit(key[0], key[2])
        self.figure.clear()
        self.result = None
        self.sectors.clearContents()
        try:
            if self.engine is None or key[1] is None or key[3] is None:
                raise ValueError("Seek past a completed timed lap to compare drivers")
            result = self.engine.compare(*key, self.timestamp)
            self.result = result
            axes = self.figure.subplots(5, 1, sharex=True)
            for axis, channel, title in zip(axes[:4], ("speed", "throttle", "brake", "gear"), ("km/h", "Throttle %", "Brake", "Gear")):
                for side, color, driver in (("a", "#64d9b0", key[0]), ("b", "#ff8a67", key[2])):
                    axis.plot(result["distance"], result[side][channel], color=color, linewidth=1.2, label=driver,
                              drawstyle="steps-post" if channel in {"brake", "gear"} else "default")
                axis.set_ylabel(title, fontsize=8)
                style_axis(axis)
            axes[-1].plot(result["distance"], result["delta"], color="#b7a1ff", linewidth=1.3)
            axes[-1].axhline(0, color="#526783", linewidth=.7)
            axes[-1].set_ylabel("B - A (s)", fontsize=8)
            axes[-1].set_xlabel("Lap distance (%) | aligned from integrated speed", fontsize=8)
            style_axis(axes[-1])
            legend(axes[0])
            self.figure.subplots_adjust(left=.13, right=.97, top=.97, bottom=.15, hspace=.13)
            first, second = result["laps"]
            difference = second["LapTime"].total_seconds() - first["LapTime"].total_seconds()
            self.note.setText(f"{key[0]} L{key[1]} vs {key[2]} L{key[3]} | official lap difference B - A: {difference:+.3f}s | trace delta is distance-aligned")
            self.sectors.setHorizontalHeaderLabels(["SECTOR", key[0], key[2], "B - A"])
            for row in range(3):
                a, b = first.get(f"Sector{row+1}Time"), second.get(f"Sector{row+1}Time")
                known = pd.notna(a) and pd.notna(b)
                values = [f"S{row+1}", f"{a.total_seconds():.3f}s" if pd.notna(a) else "--",
                          f"{b.total_seconds():.3f}s" if pd.notna(b) else "--",
                          f"{(b-a).total_seconds():+.3f}s" if known else "--"]
                for col, value in enumerate(values):
                    self.sectors.setItem(row, col, QTableWidgetItem(value))
        except ValueError as error:
            self.note.setText(str(error))
            axis = self.figure.add_subplot()
            axis.set_axis_off()
            axis.text(.5, .5, str(error), ha="center", va="center", color="#91a4be", wrap=True, transform=axis.transAxes)
        self.canvas.draw_idle()
