from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PySide6.QtCore import QPoint, QRect, qInstallMessageHandler
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from tokmon.persistence import WidgetConfig, load_widget_config, save_widget_config
from tokmon.providers import ProviderResult
from tokmon.settings_window import SettingsWindow, sample_provider_results
from tokmon.styles import (
    STYLES,
    contrast_ratio,
    palette_for,
    status_color,
    text_color_for,
    validate_color,
    validate_opacity,
)
from tokmon.widget import UsageWidget, clamp_position, compute_widget_layout, snap_position


class WidgetConfigTests(unittest.TestCase):
    def test_widget_json_round_trip_and_defaults(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "widget.json"
            self.assertEqual(load_widget_config(path), WidgetConfig())
            config = WidgetConfig(style="tinted", tint_color="#abcdef", interval_seconds=12, x=50, y=70, width=400, height=250)
            save_widget_config(config, path)
            self.assertEqual(load_widget_config(path), config)
            config_data = path.read_text(encoding="utf-8")
            for width in (299, 521):
                path.write_text(config_data.replace('"width": 400', f'"width": {width}'), encoding="utf-8")
                self.assertEqual(load_widget_config(path), WidgetConfig())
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
                tinted = palette_for("tinted", color)
                self.assertGreaterEqual(contrast_ratio(tinted.foreground, tinted.background), 4.5)
                self.assertGreaterEqual(contrast_ratio(tinted.foreground, tinted.surface), 4.5)
        for style in STYLES:
            palette = palette_for(style, background_image="/missing.png")
            surface = "#000000" if style == "image" else palette.surface
            foreground = "#ffffff" if style == "image" else palette.foreground
            for status in ("OK", "AUTH", "RATE", "TIMEOUT", "ERROR", "NO_KEY"):
                with self.subTest(style=style, status=status):
                    accent = status_color(status, surface, foreground)
                    self.assertGreaterEqual(contrast_ratio(accent, surface), 3)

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

    def test_provider_card_geometry_and_scroll_clamps(self):
        screen_height = 1000
        heights = {}
        for width in (300, 340, 520):
            for count in (0, 1, 3, 8):
                layout = compute_widget_layout(count, width, screen_height)
                self.assertEqual(layout.width, width)
                self.assertLessEqual(layout.height, screen_height * 0.7)
                self.assertTrue(all(card.card.width() == layout.viewport.width() for card in layout.cards))
                for previous, following in zip(layout.cards, layout.cards[1:]):
                    self.assertGreaterEqual(following.card.top() - previous.card.bottom() - 1, 10)
                for card in layout.cards:
                    self.assertTrue(card.card.contains(card.usage_box))
                    self.assertTrue(card.usage_box.contains(card.ring))
                    self.assertEqual(len(card.metrics), 3)
                    for index, metric in enumerate(card.metrics):
                        self.assertTrue(card.card.contains(metric))
                        self.assertFalse(metric.intersects(card.usage_box))
                        for other in card.metrics[index + 1:]:
                            self.assertFalse(metric.intersects(other))
                heights[count] = layout.height
        self.assertLess(heights[0], heights[1])
        self.assertLess(heights[1], heights[3])
        self.assertLess(heights[3], heights[8])
        long_list = compute_widget_layout(8, 340, screen_height)
        self.assertGreater(long_list.scroll_max, 0)
        self.assertEqual(compute_widget_layout(8, 340, screen_height, -100).cards[0].card.top(), long_list.cards[0].card.top())
        clamped = compute_widget_layout(8, 340, screen_height, 100000)
        self.assertEqual(clamped.scroll_max, long_list.scroll_max)
        self.assertEqual(clamped.cards[0].card.top(), long_list.cards[0].card.top() - long_list.scroll_max)


class WidgetGuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_hot_style_change_and_settings_smoke(self):
        with tempfile.TemporaryDirectory() as temp:
            photo = Path(temp) / "photo.png"
            sample = QImage(500, 300, QImage.Format.Format_RGB32)
            sample.fill(QColor("#c357a5"))
            sample.save(str(photo))
            actual_widget = UsageWidget(WidgetConfig())
            actual_widget.show()
            self.app.processEvents()
            screen = self.app.primaryScreen().availableGeometry()
            self.assertGreaterEqual(actual_widget.x(), screen.left())
            self.assertGreaterEqual(actual_widget.y(), screen.top())
            self.assertFalse(actual_widget.grab().isNull())
            heights = []
            for count in (0, 1, 3, 5):
                results = sample_provider_results()[:count]
                if count == 5:
                    results.extend(ProviderResult(f"Extra {index}", "OK", total_tokens=10) for index in range(2))
                actual_widget.set_results(results, 100000)
                heights.append(actual_widget.height())
                for style in STYLES:
                    with self.subTest(style=style, providers=count):
                        config = replace(
                            WidgetConfig(),
                            style=style,
                            background_image=str(photo) if style == "image" else "",
                        )
                        actual_widget.apply_config(config)
                        self.app.processEvents()
                        self.assertEqual(actual_widget.config.style, style)
                        self.assertFalse(actual_widget.grab().isNull())
            self.assertLess(heights[0], heights[1])
            self.assertLess(heights[1], heights[2])
            self.assertLessEqual(heights[2], heights[3])
            actual_widget.set_results(sample_provider_results() + [
                ProviderResult(f"Extra {index}", "OK", total_tokens=10) for index in range(5)
            ], 100000)
            self.assertGreater(actual_widget._layout.scroll_max, 0)
            actual_widget.scroll_to(100000)
            deadline = time.monotonic() + 0.4
            while time.monotonic() < deadline and actual_widget._animation_timer.isActive():
                self.app.processEvents()
                time.sleep(0.01)
            self.assertEqual(actual_widget._scroll_offset, actual_widget._layout.scroll_max)
            actual_widget.close()

            settings = SettingsWindow(WidgetConfig())
            self.assertEqual(len(settings.preview.results), 3)
            self.assertEqual([result.status for result in settings.preview.results], ["OK", "OK", "RATE"])
            settings.show()
            self.app.processEvents()
            for style in STYLES:
                settings.style_combo.setCurrentIndex(settings.style_combo.findData(style))
                if style == "image":
                    settings.draft = replace(settings.draft, background_image=str(photo))
                settings._controls_changed()
                self.app.processEvents()
                self.assertEqual(settings.preview.config.style, style)
                self.assertFalse(settings.preview.grab().isNull())
                self.assertFalse(settings.grab().isNull())
            settings.interval_spin.setValue(1)
            self.assertEqual(settings.draft.interval_seconds, 1)
            settings.reject()
            settings.close()

    def test_qt_does_not_warn_about_missing_font_family(self):
        messages = []
        previous = qInstallMessageHandler(lambda _kind, _context, message: messages.append(message))
        try:
            widget = UsageWidget(WidgetConfig(), preview=True)
            widget.set_results(sample_provider_results(), 100000)
            self.app.processEvents()
            self.assertFalse(widget.grab().isNull())
            widget.close()
        finally:
            qInstallMessageHandler(previous)
        self.assertFalse(any("missing font family" in message.lower() for message in messages), messages)


if __name__ == "__main__":
    unittest.main()
