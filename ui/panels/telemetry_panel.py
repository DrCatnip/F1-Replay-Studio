from __future__ import annotations

from PyQt6.QtWidgets import QGridLayout, QVBoxLayout, QWidget, QProgressBar, QScrollArea, QFrame, QLayout

from ui.widgets.common.metric_card import MetricCard
from ui.widgets.common.panel import Panel
from ui.widgets.common.panel_header import PanelHeader


class TelemetryPanel(QWidget):
    """Telemetry dashboard rendered from reusable metric cards."""

    def __init__(self) -> None:
        super().__init__()

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        self.panel = Panel()
        self.panel.addWidget(PanelHeader("Telemetry"))

        grid_host = QWidget()
        grid = QGridLayout(grid_host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(10)

        self.driver = MetricCard("Driver", "--")
        self.driver.hide()
        self.speed = MetricCard("Speed", "--", "km/h")
        self.speed.setObjectName("SpeedCard")
        self.speed.value.setObjectName("SpeedValue")
        self.speed.value.setMinimumHeight(62)
        self.rpm = MetricCard("RPM", "--")
        self.gear = MetricCard("Gear", "--")
        self.throttle = MetricCard("Throttle", "--", "%")
        self.brake = MetricCard("Brake", "--")
        self.drs = MetricCard("DRS", "--")
        self.drs.value.setStyleSheet("font-size: 16px;")
        self.position = MetricCard("Position", "--")
        self.tyre = MetricCard("Tyre", "--")
        self.sector = MetricCard("Sector", "--")
        self.lap_time = MetricCard("Lap Time", "--")
        self.tyre.value.setStyleSheet("font-size: 13px;")
        self.lap_time.value.setStyleSheet("font-size: 21px;")
        self.throttle_bar = QProgressBar()
        self.throttle_bar.setRange(0, 100)
        self.throttle_bar.setTextVisible(False)
        self.throttle_bar.setFixedHeight(5)
        self.throttle.layout().addWidget(self.throttle_bar)
        self.brake_bar = QProgressBar()
        self.brake_bar.setObjectName("BrakeBar")
        self.brake_bar.setRange(0, 100)
        self.brake_bar.setTextVisible(False)
        self.brake_bar.setFixedHeight(5)
        self.brake.layout().addWidget(self.brake_bar)

        cards = (
            self.gear,
            self.rpm,
            self.throttle,
            self.brake,
            self.position,
            self.drs,
            self.tyre,
            self.sector,
        )
        grid.addWidget(self.speed, 0, 0, 1, 2)
        for index, card in enumerate(cards):
            grid.addWidget(card, index // 2 + 1, index % 2)
        grid.addWidget(self.lap_time, 5, 0, 1, 2)

        self.panel.addWidget(grid_host)
        self.panel.addStretch()
        self.panel.layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(self.panel)
        root.addWidget(scroll)

    def update_data(
        self,
        driver: str,
        telemetry: dict[str, object] | None,
        position: int | None = None
    ) -> None:
        self.driver.setValue(driver or "--")

        telemetry = telemetry or {}

        self.speed.setValue(_int_or_dash(telemetry.get("speed")))
        self.rpm.setValue(_int_or_dash(telemetry.get("rpm")))
        self.gear.setValue(_int_or_dash(telemetry.get("gear")))
        self.throttle.setValue(_int_or_dash(telemetry.get("throttle")))
        self.throttle_bar.setValue(int(max(0, min(100, telemetry.get("throttle") or 0))))
        brake = telemetry.get("brake")
        self.brake.setValue("--" if brake is None else "ON" if brake else "OFF")
        self.brake_bar.setValue(100 if brake else 0)
        drs = telemetry.get("drs")
        self.drs.setValue({0: "OFF", 1: "OFF", 8: "ELIGIBLE", 10: "OPEN", 12: "OPEN", 14: "OPEN"}.get(drs, _int_or_dash(drs)))
        self.drs.value.setToolTip(f"Feed code: {drs}" if drs is not None else "DRS telemetry unavailable")
        self.position.setValue(position if position is not None else "--")
        self.tyre.setValue(telemetry.get("tyre", "--"))
        self.sector.setValue(telemetry.get("sector", "--"))
        lap_time = telemetry.get("lap_time")
        if lap_time is None:
            self.lap_time.setValue("--")
        else:
            seconds = lap_time.total_seconds()
            self.lap_time.setValue(f"{int(seconds // 60)}:{seconds % 60:06.3f}")


def _int_or_dash(value: object) -> str:
    if value is None:
        return "--"

    return str(int(value))
