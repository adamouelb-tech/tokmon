from __future__ import annotations

import os
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PySide6.QtCore import QRect
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication

from tokmon.persistence import WidgetConfig, load_widget_config, save_widget_config
from tokmon.providers import ProviderResult
from tokmon.settings_window import SettingsWindow
from tokmon.styles import STYLES, contrast_ratio, palette_for, text_color_for, validate_color, validate_opacity
from tokmon.widget import UsageWidget, clamp_position, snap_position


class WidgetConfigTests(unittest.TestCase):
    def test_widget_json_round_trip_and_defaults(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "widget.json"
            self.assertEqual(load_widget_config(path), WidgetConfig())
            config = WidgetConfig(style="tinted", tint_color="#abcdef", interval_seconds=12, x=50, y=70, width=400, height=250)
            save_widget_config(config, path)
            self.assertEqual(load_widget_config(path), config)
            path.write_text("{invalid", encoding="utf-8")
            self.assertEqual(load_widget_config(path), WidgetConfig())

    def test_color_and_opacity_validation(self):
        self.assertEqual(validate_color("#1E88E5"), "#1e88e5")
        for value in ("blue", "#fff", "#gg0000", ""):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_color(value)
        self.assertEqual(validate_opacity(0), 0)
        self.assertEqual(validate_opacity(70), 70)
        for value in (-1, 71, True, 3.5):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_opacity(value)

    def test_palette_contrast_meets_aa(self):
        for style in ("dark", "light"):
            palette = palette_for(style)
            with self.subTest(style=style):
                self.assertGreaterEqual(contrast_ratio(palette.foreground, palette.background), 4.5)
        for color in ("#1e88e5", "#7b1fa2", "#00897b", "#d84315", "#f4d03f", "#000000", "#ffffff"):
            foreground = text_color_for(color)
            with self.subTest(color=color):
                self.assertGreaterEqual(contrast_ratio(foreground, color), 4.5)

    def test_missing_image_falls_back_to_dark(self):
        palette = palette_for("image", background_image="/not/a/real/tokmon-image.jpg")
        self.assertEqual(palette.background, palette_for("dark").background)
        self.assertIn("unavailable", palette.warning)
        with tempfile.TemporaryDirectory() as temp:
            invalid_image = Path(temp) / "broken.jpg"
            invalid_image.write_bytes(b"not an image")
            self.assertIn("unavailable", palette_for("image", background_image=str(invalid_image)).warning)


class WidgetGeometryTests(unittest.TestCase):
    def test_clamping_and_corner_snap(self):
        screen = QRect(0, 0, 1000, 800)
        self.assertEqual(clamp_position(-20, 900, 340, 220, screen, 16).x(), 16)
        self.assertEqual(clamp_position(-20, 900, 340, 220, screen, 16).y(), 564)
        self.assertEqual(snap_position(25, 30, 340, 220, screen), QPoint(16, 16))
        self.assertEqual(snap_position(640, 550, 340, 220, screen), QPoint(644, 564))
        self.assertEqual(snap_position(-100, 400, 340, 220, screen), QPoint(16, 400))


class WidgetGuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_hot_style_change_and_settings_smoke(self):
        actual_widget = UsageWidget(WidgetConfig())
        actual_widget.show()
        self.app.processEvents()
        screen = self.app.primaryScreen().availableGeometry()
        self.assertGreaterEqual(actual_widget.x(), screen.left())
        self.assertGreaterEqual(actual_widget.y(), screen.top())
        self.assertFalse(actual_widget.grab().isNull())

        widget = UsageWidget(WidgetConfig(), preview=True)
        widget.set_results([ProviderResult("Demo API", "OK", 123.0, 20, 8, 28, 64.0, "12:00:00")])
        for style in STYLES:
            with self.subTest(style=style):
                config = replace(WidgetConfig(), style=style, background_image="/missing.png")
                widget.apply_config(config)
                self.app.processEvents()
                self.assertEqual(widget.config.style, style)
                self.assertFalse(widget.grab().isNull())
        settings = SettingsWindow(WidgetConfig())
        settings.show()
        self.app.processEvents()
        for style in STYLES:
            settings.style_combo.setCurrentIndex(settings.style_combo.findData(style))
            self.app.processEvents()
            self.assertEqual(settings.preview.config.style, style)
            self.assertFalse(settings.grab().isNull())
        settings.interval_spin.setValue(1)
        self.assertEqual(settings.draft.interval_seconds, 1)
        settings.reject()
        widget.close()
        actual_widget.close()


if __name__ == "__main__":
    unittest.main()
