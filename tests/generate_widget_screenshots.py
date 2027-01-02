from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PySide6.QtGui import QColor, QLinearGradient, QPainter, QImage, QPen
from PySide6.QtWidgets import QApplication

from tokmon.persistence import WidgetConfig
from tokmon.providers import ProviderResult
from tokmon.widget import UsageWidget


def main() -> None:
    app = QApplication.instance() or QApplication([])
    output = Path(__file__).resolve().parents[1] / "docs"
    output.mkdir(exist_ok=True)
    sample_results = [
        ProviderResult("OpenAI", "OK", 284, 32, 8, 40, 64, "12:45:06"),
        ProviderResult("Ollama", "OK", 72, 20, 5, 25, None, "12:45:06"),
        ProviderResult("Gemini", "RATE", 412, 10, 2, 12, None, "12:45:06"),
    ]
    with tempfile.TemporaryDirectory() as temp:
        image_path = Path(temp) / "generated-background.png"
        image = QImage(800, 500, QImage.Format.Format_RGB32)
        painter = QPainter(image)
        gradient = QLinearGradient(0, 0, 800, 500)
        gradient.setColorAt(0, QColor("#e76f51"))
        gradient.setColorAt(0.5, QColor("#264653"))
        gradient.setColorAt(1, QColor("#2a9d8f"))
        painter.fillRect(image.rect(), gradient)
        painter.setPen(QPen(QColor("#ffffff"), 3))
        for x in range(60, 800, 110):
            painter.drawEllipse(x, (x * 3) % 450, 55, 55)
        painter.end()
        image.save(str(image_path))
        variants = (
            ("dark", WidgetConfig(style="dark")),
            ("light", WidgetConfig(style="light")),
            ("tinted", WidgetConfig(style="tinted", tint_color="#1e88e5")),
            ("image", WidgetConfig(style="image", background_image=str(image_path), overlay_opacity=35)),
        )
        for name, config in variants:
            widget = UsageWidget(config, preview=True)
            widget.resize(340, 220)
            widget.set_results(sample_results, 100000)
            widget.show()
            app.processEvents()
            if not widget.grab().save(str(output / f"widget-{name}.png")):
                raise OSError(f"Could not save {name} widget screenshot")
            widget.close()
    app.processEvents()
if __name__ == "__main__":
    main()
