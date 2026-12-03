from PyQt6.QtWidgets import QWidget, QVBoxLayout, QLabel
from ui.widgets.chart_canvas import chart_canvas, style_axis, legend
from ui.panels.leaderboard_panel import TYRE_COLORS


class StrategyPanel(QWidget):
    def __init__(self):
        super().__init__()
        self.engine = None
        self._key = None
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        self.note = QLabel("Tyre stints and lap times follow the replay clock")
        self.note.setObjectName("Muted")
        self.note.setWordWrap(True)
        root.addWidget(self.note)
        self.figure, self.canvas = chart_canvas()
        root.addWidget(self.canvas, 1)

    def set_session(self, loaded):
        self.engine = loaded.analysis
        self._key = None

    def update_at(self, timestamp, first, second):
        if self.engine is None or not self.isVisible():
            return
        data = self.engine.completed(timestamp)
        stints = self.engine.stints(timestamp)
        key = (len(data), first, second, tuple((s["driver"], s["start"], s["end"], s["tyre"]) for s in stints))
        if key == self._key:
            return
        self._key = key
        self.figure.clear()
        top, bottom = self.figure.subplots(2, 1, gridspec_kw={"height_ratios": [1.6, 1]})
        drivers = list(dict.fromkeys(s["driver"] for s in stints))
        for stint in stints:
            row = drivers.index(stint["driver"])
            top.barh(row, stint["end"]-stint["start"]+1, left=stint["start"]-.5, height=.7,
                     color=TYRE_COLORS.get(stint["tyre"], "#526783"), edgecolor="#101620")
        top.set_yticks(range(len(drivers)), drivers)
        top.invert_yaxis()
        top.set_xlabel("Lap | current lap included", fontsize=8)
        top.set_title("Tyre strategy", fontsize=11, loc="left")
        style_axis(top)
        for driver, color in ((first, "#64d9b0"), (second, "#ff8a67")):
            laps = data[data.Driver == driver] if not data.empty else data
            if not laps.empty:
                bottom.plot(laps.LapNumber, laps.LapTime.dt.total_seconds(), marker=".", markersize=4,
                            linewidth=1, color=color, label=driver)
        bottom.set_ylabel("Lap time (s)", fontsize=8)
        bottom.set_xlabel("Lap", fontsize=8)
        bottom.set_title("Race pace | pit and interrupted laps included", fontsize=10, loc="left")
        style_axis(bottom)
        if bottom.lines:
            legend(bottom)
        self.figure.subplots_adjust(left=.13, right=.97, top=.94, bottom=.09, hspace=.45)
        self.note.setText("S soft | M medium | H hard | I intermediate | W wet. Stints and pace include only laps reached in this replay.")
        self.canvas.draw_idle()
