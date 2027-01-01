from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .persistence import WidgetConfig
from .styles import STYLES, TINT_PRESETS, palette_for, validate_color
from .widget import UsageWidget


STYLE_LABELS = {"dark": "Dark", "light": "Light", "tinted": "Tinted", "image": "Image"}


class DottedCanvas(QWidget):
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), Qt.GlobalColor.transparent)
        painter.setPen(Qt.GlobalColor.gray)
        for x in range(8, self.width(), 18):
            for y in range(8, self.height(), 18):
                painter.drawPoint(x, y)


class SettingsWindow(QDialog):
    config_saved = Signal(object)

    def __init__(self, config: WidgetConfig, parent=None):
        super().__init__(parent)
        self.saved_config = config
        self.draft = config
        self.save_error = ""
        self.setWindowTitle("Tokmon Settings")
        self.setMinimumSize(660, 430)
        self.setAccessibleName("Tokmon widget settings")
        self.setStyleSheet(
            "QDialog { background: #202124; color: #f5f5f7; } "
            "QLabel { color: #f5f5f7; } "
            "QLineEdit, QComboBox { background: #303238; color: #fff; padding: 7px; border: 1px solid #656870; border-radius: 6px; } "
            "QLineEdit:focus, QComboBox:focus, QPushButton:focus, QSlider:focus { border: 2px solid #70b7ff; } "
            "QPushButton { background: #34363c; color: #fff; border: 1px solid #62656c; border-radius: 7px; padding: 7px 10px; } "
            "QPushButton:hover { background: #454850; }"
        )
        canvas = DottedCanvas(self)
        root = QHBoxLayout(canvas)
        root.setContentsMargins(22, 22, 22, 22)
        root.setSpacing(22)
        controls = QWidget()
        controls.setMinimumWidth(255)
        form = QFormLayout(controls)
        form.setVerticalSpacing(14)

        self.style_combo = QComboBox()
        for style in STYLES:
            self.style_combo.addItem(STYLE_LABELS[style], style)
        form.addRow(self._label("Style", self.style_combo), self.style_combo)

        self.tint_combo = QComboBox()
        for color in TINT_PRESETS:
            self.tint_combo.addItem(color, color)
        self.tint_edit = QLineEdit(config.tint_color)
        self.tint_edit.setAccessibleName("Tint color hex")
        tint_row = QHBoxLayout()
        tint_row.addWidget(self.tint_combo)
        tint_row.addWidget(self.tint_edit)
        tint_widget = QWidget()
        tint_widget.setLayout(tint_row)
        form.addRow(self._label("Tint color", self.tint_combo), tint_widget)

        self.image_label = QLabel("No image selected")
        self.image_label.setWordWrap(True)
        self.choose_image_button = QPushButton("Choose Image…")
        self.choose_image_button.setAccessibleName("Choose background image")
        self.remove_image_button = QPushButton("Remove image")
        image_row = QHBoxLayout()
        image_row.addWidget(self.choose_image_button)
        image_row.addWidget(self.remove_image_button)
        image_widget = QWidget()
        image_widget.setLayout(image_row)
        form.addRow(self._label("Background", self.choose_image_button), image_widget)
        form.addRow("", self.image_label)

        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setRange(0, 70)
        self.opacity_slider.setAccessibleName("Image overlay opacity")
        self.opacity_label = QLabel(f"{config.overlay_opacity}%")
        opacity_row = QHBoxLayout()
        opacity_row.addWidget(self.opacity_slider)
        opacity_row.addWidget(self.opacity_label)
        opacity_widget = QWidget()
        opacity_widget.setLayout(opacity_row)
        form.addRow(self._label("Image overlay", self.opacity_slider), opacity_widget)

        self.interval_spin = QSpinBox()
        self.interval_spin.setRange(1, 3600)
        self.interval_spin.setSuffix(" s")
        self.interval_spin.setAccessibleName("Refresh interval in seconds")
        form.addRow(self._label("Refresh interval", self.interval_spin), self.interval_spin)

        self.warning_label = QLabel()
        self.warning_label.setStyleSheet("color: #ffcc80;")
        self.warning_label.setWordWrap(True)
        form.addRow("", self.warning_label)

        buttons = QHBoxLayout()
        self.reset_button = QPushButton("Reset")
        self.cancel_button = QPushButton("Cancel")
        self.save_button = QPushButton("Save")
        self.save_button.setDefault(True)
        buttons.addWidget(self.reset_button)
        buttons.addStretch(1)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.save_button)
        button_widget = QWidget()
        button_widget.setLayout(buttons)
        form.addRow("", button_widget)
        root.addWidget(controls, 1)

        self.preview = UsageWidget(config, preview=True)
        self.preview.set_results([], 100000)
        self.preview.setMinimumSize(300, 194)
        self.preview.setMaximumSize(400, 270)
        root.addWidget(self.preview, 1, Qt.AlignmentFlag.AlignCenter)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(canvas)

        self.style_combo.currentIndexChanged.connect(self._controls_changed)
        self.tint_combo.currentIndexChanged.connect(self._preset_changed)
        self.tint_edit.textEdited.connect(self._controls_changed)
        self.tint_edit.editingFinished.connect(self._controls_changed)
        self.opacity_slider.valueChanged.connect(self._controls_changed)
        self.interval_spin.valueChanged.connect(self._controls_changed)
        self.choose_image_button.clicked.connect(self._choose_image)
        self.remove_image_button.clicked.connect(self._remove_image)
        self.save_button.clicked.connect(self._save)
        self.cancel_button.clicked.connect(self.reject)
        self.reset_button.clicked.connect(self._reset)
        self._set_controls(config)
        self._controls_changed()

    @staticmethod
    def _label(text: str, buddy: QWidget) -> QLabel:
        label = QLabel(text)
        label.setBuddy(buddy)
        return label

    def _set_controls(self, config: WidgetConfig) -> None:
        index = self.style_combo.findData(config.style)
        self.style_combo.setCurrentIndex(max(0, index))
        self.tint_edit.setText(config.tint_color)
        self.opacity_slider.setValue(config.overlay_opacity)
        self.interval_spin.setValue(max(1, config.interval_seconds))
        self.image_label.setText(Path(config.background_image).name if config.background_image else "No image selected")

    def _controls_changed(self, *_args) -> None:
        color_text = self.tint_edit.text().strip()
        try:
            color = validate_color(color_text)
            self.tint_edit.setStyleSheet("")
        except ValueError:
            self.tint_edit.setStyleSheet("border: 2px solid #ff6b6b;")
            color = self.draft.tint_color
        style = self.style_combo.currentData() or "dark"
        self.draft = replace(
            self.draft,
            style=style,
            tint_color=color,
            overlay_opacity=self.opacity_slider.value(),
            interval_seconds=self.interval_spin.value(),
        )
        self.opacity_label.setText(f"{self.opacity_slider.value()}%")
        palette = palette_for(style, color, self.draft.background_image, self.opacity_slider.value())
        self.warning_label.setText(palette.warning)
        self.preview.apply_config(self.draft)

    def _preset_changed(self, *_args) -> None:
        color = self.tint_combo.currentData()
        if color:
            self.tint_edit.setText(color)
            self._controls_changed()

    def _choose_image(self) -> None:
        path, _filter = QFileDialog.getOpenFileName(
            self,
            "Choose a background image",
            "",
            "Images (*.png *.jpg *.jpeg *.webp)",
        )
        if not path:
            return
        from PySide6.QtGui import QImage

        if QImage(path).isNull():
            QMessageBox.warning(self, "Image unavailable", "The selected image could not be loaded.")
            return
        self.draft = replace(self.draft, background_image=path)
        self.image_label.setText(Path(path).name)
        self._controls_changed()

    def _remove_image(self) -> None:
        self.draft = replace(self.draft, background_image="")
        self.image_label.setText("No image selected")
        self._controls_changed()

    def _reset(self) -> None:
        self.draft = WidgetConfig()
        self._set_controls(self.draft)
        self._controls_changed()

    def _save(self) -> None:
        try:
            validate_color(self.tint_edit.text().strip())
        except ValueError:
            QMessageBox.warning(self, "Invalid color", "Enter a color in #RRGGBB format.")
            self.tint_edit.setFocus()
            return
        self.save_error = ""
        self.config_saved.emit(self.draft)
        if self.save_error:
            return
        self.accept()

    def reject(self) -> None:
        self.draft = self.saved_config
        super().reject()
