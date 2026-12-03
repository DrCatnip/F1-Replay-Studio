from PyQt6.QtWidgets import QFrame, QLabel, QVBoxLayout, QSizePolicy


class MetricCard(QFrame):
    def __init__(self, title, value="--", unit=""):
        super().__init__()
        self.setObjectName("MetricCard")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 9, 12, 9)
        layout.setSpacing(2)
        self.title = QLabel(title.upper())
        self.title.setObjectName("MetricTitle")
        self.value = QLabel(str(value))
        self.value.setObjectName("MetricValue")
        self.unit = QLabel(unit)
        self.unit.setObjectName("MetricUnit")
        layout.addWidget(self.title)
        layout.addWidget(self.value)
        if unit:
            layout.addWidget(self.unit)

    def setValue(self, value):
        self.value.setText(str(value))

    def setUnit(self, unit):
        self.unit.setText(unit)
