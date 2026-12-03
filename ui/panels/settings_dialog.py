from pathlib import Path
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QFormLayout, QHBoxLayout, QLineEdit,
                            QPushButton, QFileDialog, QComboBox, QCheckBox, QSpinBox,
                            QDialogButtonBox, QLabel, QMessageBox)


class SettingsDialog(QDialog):
    def __init__(self, preferences, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Replay Studio settings")
        self.setMinimumWidth(520)
        self.setStyleSheet("QDialog { background: #131923; } QLineEdit, QSpinBox { padding: 8px; background: #19212e; }")
        root = QVBoxLayout(self)
        form = QFormLayout()
        root.addLayout(form)
        self.cache = self._folder(form, "Session cache", preferences.cache_folder)
        self.exports = self._folder(form, "Export folder", preferences.export_folder)
        self.speed = QComboBox()
        for value in (.5, 1, 2, 4):
            self.speed.addItem(f"{value:g}x", value)
        self.speed.setCurrentIndex(self.speed.findData(preferences.speed))
        form.addRow("Playback speed", self.speed)
        self.names, self.timeline = QCheckBox("Show driver names"), QCheckBox("Show replay timeline")
        self.names.setChecked(preferences.show_names)
        self.timeline.setChecked(preferences.show_timeline)
        form.addRow(self.names)
        form.addRow(self.timeline)
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(preferences.stream_port)
        form.addRow("Local stream port", self.port)
        note = QLabel("Cache changes apply to the next session load. Existing data stays in its current folder.\nThe stream port applies next time you enable Stream.\nF1_REPLAY_CACHE overrides the saved cache location when set.")
        note.setWordWrap(True)
        note.setObjectName("Muted")
        root.addWidget(note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._validate)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def _folder(self, form, title, value):
        row = QHBoxLayout()
        field = QLineEdit(value)
        button = QPushButton("Browse")
        def choose():
            folder = QFileDialog.getExistingDirectory(self, title, field.text())
            if folder:
                field.setText(folder)
        button.clicked.connect(choose)
        row.addWidget(field, 1)
        row.addWidget(button)
        form.addRow(title, row)
        return field

    def _validate(self):
        try:
            for field in (self.cache, self.exports):
                if not field.text().strip():
                    raise ValueError("Choose a folder for both cache and exports.")
                folder = Path(field.text().strip()).expanduser()
                if folder.exists() and not folder.is_dir():
                    raise ValueError(f"This path is a file: {folder}")
        except (ValueError, OSError) as error:
            QMessageBox.warning(self, "Check folders", str(error))
            return
        self.accept()
