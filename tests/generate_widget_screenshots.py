from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_SCALE_FACTOR"] = "2"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PySide6.QtGui import QColor, QLinearGradient, QPainter, QImage
from PySide6.QtWidgets import QApplication

from tokmon.persistence import WidgetConfig
from tokmon.settings_window import SettingsWindow, sample_provider_results
from tokmon.styles import STYLES
from tokmon.widget import UsageWidget


def main() -> None:
    app = QApplication.instance() or QApplication([])
    output = Path(__file__).resolve().parents[1] / "docs"
    output.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        image_path = Path(temp) / "generated-background.png"
        image = QImage(1000, 650, QImage.Format.Format_RGB32)
        painter = QPainter(image)
        gradient = QLinearGradient(0, 0, 1000, 650)
        gradient.setColorAt(0, QColor("#e76f51"))
        gradient.setColorAt(0.5, QColor("#264653"))
        gradient.setColorAt(1, QColor("#2a9d8f"))
        painter.fillRect(image.rect(), gradient)
        painter.end()
        if not image.save(str(image_path)):
            raise OSError("Could not save generated preview background")

        for style in STYLES:
            config = WidgetConfig(
                style=style,
                tint_color="#1e88e5",
                background_image=str(image_path) if style == "image" else "",
                overlay_opacity=35,
                width=340,
            )
            widget = UsageWidget(config, preview=True)
            widget.set_results(sample_provider_results(), 100000)
            widget.show()
            app.processEvents()
            if not widget.grab().save(str(output / f"widget-{style}.png")):
                raise OSError(f"Could not save {style} widget screenshot")
            widget.close()

        settings_config = WidgetConfig(
            style="image",
            tint_color="#1e88e5",
            background_image=str(image_path),
            overlay_opacity=35,
        )
        settings = SettingsWindow(settings_config)
        settings.show()
        app.processEvents()
        if not settings.grab().save(str(output / "settings.png")):
            raise OSError("Could not save settings screenshot")
        settings.close()
    app.processEvents()


if __name__ == "__main__":
    main()
