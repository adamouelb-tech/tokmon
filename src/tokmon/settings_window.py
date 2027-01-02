from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter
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
    QApplication,
    QVBoxLayout,
    QWidget,
)

from .config import ProviderConfig
from .persistence import WidgetConfig
from .providers import ProviderResult
from .styles import STYLES, TINT_PRESETS, palette_for, system_font_family, validate_color
from .widget import UsageWidget


STYLE_LABELS = {"dark": "Dark", "light": "Light", "tinted": "Tinted", "image": "Image"}
SAMPLE_PROVIDERS = (
    ProviderConfig("OpenAI", "https://api.openai.com/v1", "gpt-4o-mini", token_budget=100000),
    ProviderConfig("Ollama", "http://localhost:11434/v1", "llama3.2", token_budget=100000),
    ProviderConfig("Gemini", "https://generativelanguage.googleapis.com/v1beta/openai", "gemini-2.0-flash", token_budget=100000),
)


def sample_provider_results(
    provider_configs: tuple[ProviderConfig, ...] | list[ProviderConfig] = (),
    default_budget: int = 100000,
) -> list[ProviderResult]:
    configs = list(provider_configs[:3])
    configs.extend(SAMPLE_PROVIDERS[len(configs):])
    results = []
    for index, config in enumerate(configs):
        budget = config.token_budget or default_budget
        if index == 0:
            results.append(ProviderResult(
                config.name, "OK", 284, 32, 8, 40, 64, "12:45:06", config=config,
            ))
        elif index == 1:
            results.append(ProviderResult(
                config.name, "OK", 72, 220, 5, max(1, round(budget * 0.22)), None, "12:45:06", config=config,
            ))
        else:
            results.append(ProviderResult(
                config.name, "RATE", 412, 10, 0, 0, 0, "12:45:06", "Rate limit exceeded", config,
            ))
    return results


class DottedCanvas(QWidget):
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#202124"))
        painter.setPen(QColor("#3b3e44"))
        for x in range(8, self.width(), 18):
            for y in range(8, self.height(), 18):
                painter.drawPoint(x, y)


class SettingsWindow(QDialog):
    config_saved = Signal(object)

    def __init__(
        self,
        config: WidgetConfig,
        parent=None,
        provider_configs: tuple[ProviderConfig, ...] | list[ProviderConfig] = (),
        default_budget: int = 100000,
    ):
        super().__init__(parent)
        self.saved_config = config
        self.draft = config
        self.save_error = ""
        self.setWindowTitle("Tokmon Settings")
        self.resize(960, 760)
        self.setMinimumSize(900, 690)
        self.setAccessibleName("Tokmon widget settings")
        application_font = QFont(system_font_family(), 10)
        if QApplication.instance():
            QApplication.instance().setFont(application_font)
        self.setFont(application_font)
        self.setStyleSheet(
            "QDialog { background: #202124; color: #f5f5f7; } "
            "QLabel { color: #d6d8df; font-size: 13px; } "
            "QLabel[heading=\"true\"] { color: #ffffff; font-size: 17px; font-weight: 600; } "
            "QLineEdit, QComboBox, QSpinBox { background: #2c2f35; color: #fff; padding: 8px 10px; border: 1px solid #565a63; border-radius: 8px; min-height: 20px; } "
            "QLineEdit:hover, QComboBox:hover, QSpinBox:hover { border-color: #7b808b; } "
            "QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QPushButton:focus, QSlider:focus { border: 2px solid #70b7ff; } "
            "QPushButton { background: #34373e; color: #fff; border: 1px solid #5f636d; border-radius: 8px; padding: 8px 14px; } "
            "QPushButton:hover { background: #434752; border-color: #7b808b; } "
            "QPushButton#primary { background: #2f6fed; border-color: #2f6fed; font-weight: 600; } "
            "QPushButton#primary:hover { background: #3d7bff; border-color: #3d7bff; }"
        )
        canvas = DottedCanvas(self)
        root = QHBoxLayout(canvas)
        root.setContentsMargins(22, 22, 22, 22)
        root.setSpacing(22)
        controls = QWidget()
        controls.setMinimumWidth(255)
        form = QFormLayout(controls)
        form.setVerticalSpacing(10)

        appearance_heading = QLabel("Appearance")
        appearance_heading.setProperty("heading", True)
        form.addRow(appearance_heading)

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

        self.warning_label = QLabel()
        self.warning_label.setStyleSheet("color: #ffcc80;")
        self.warning_label.setWordWrap(True)
        form.addRow("", self.warning_label)

        behavior_heading = QLabel("Behavior")
        behavior_heading.setProperty("heading", True)
        form.addRow(behavior_heading)

        self.interval_spin = QSpinBox()
        self.interval_spin.setRange(1, 3600)
        self.interval_spin.setSuffix(" s")
        self.interval_spin.setAccessibleName("Refresh interval in seconds")
        form.addRow(self._label("Refresh interval", self.interval_spin), self.interval_spin)

        buttons = QHBoxLayout()
        self.reset_button = QPushButton("Reset")
        self.cancel_button = QPushButton("Cancel")
        self.save_button = QPushButton("Save")
        self.save_button.setObjectName("primary")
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
        self.preview.set_results(sample_provider_results(provider_configs, default_budget), default_budget)
        self.preview.setMinimumSize(340, self.preview.height())
        self.preview.setMaximumWidth(360)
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
