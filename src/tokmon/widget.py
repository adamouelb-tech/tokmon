from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QWidget

from .persistence import WidgetConfig
from .providers import ProviderResult, usage_percent
from .styles import palette_for


def clamp_position(x: int, y: int, width: int, height: int, bounds: QRect, margin: int = 0) -> QPoint:
    max_x = bounds.x() + max(margin, bounds.width() - width - margin)
    max_y = bounds.y() + max(margin, bounds.height() - height - margin)
    return QPoint(
        min(max(x, bounds.x() + margin), max_x),
        min(max(y, bounds.y() + margin), max_y),
    )


def snap_position(x: int, y: int, width: int, height: int, bounds: QRect, threshold: int = 32, margin: int = 16) -> QPoint:
    position = clamp_position(x, y, width, height, bounds, margin)
    left = bounds.x() + margin
    top = bounds.y() + margin
    right = bounds.x() + bounds.width() - width - margin
    bottom = bounds.y() + bounds.height() - height - margin
    near_left = abs(position.x() - left) <= threshold
    near_right = abs(position.x() - right) <= threshold
    near_top = abs(position.y() - top) <= threshold
    near_bottom = abs(position.y() - bottom) <= threshold
    if near_left and near_top:
        return QPoint(left, top)
    if near_right and near_top:
        return QPoint(right, top)
    if near_left and near_bottom:
        return QPoint(left, bottom)
    if near_right and near_bottom:
        return QPoint(right, bottom)
    return position


class UsageWidget(QWidget):
    refresh_requested = Signal()
    settings_requested = Signal()
    context_menu_requested = Signal(QPoint)
    geometry_changed = Signal(int, int, int, int)

    def __init__(self, config: WidgetConfig | None = None, preview: bool = False):
        super().__init__()
        self.config = config or WidgetConfig()
        self.results: list[ProviderResult] = []
        self.token_budget = 100000
        self.last_updated = "—"
        self.refreshing = False
        self.preview = preview
        self._drag_offset: QPoint | None = None
        self._refresh_rect = QRect()
        self._settings_rect = QRect()
        flags = Qt.WindowType.Widget if preview else (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMinimumSize(280, 190)
        self.setMaximumSize(620, 600)
        self.resize(self.config.width, self.config.height)
        self.setAccessibleName("Tokmon usage widget")
        self.setAccessibleDescription("Floating summary of provider health, latency, throughput, and tokens.")
        self.setToolTip("Right-click for widget options")
        if not preview:
            self._restore_position()

    def apply_config(self, config: WidgetConfig) -> None:
        self.config = config
        self.resize(config.width, config.height)
        self.update()

    def set_results(self, results: list[ProviderResult], token_budget: int = 100000) -> None:
        self.results = results
        self.token_budget = token_budget
        updated = [result.updated for result in results if result.updated and result.updated != "—"]
        if updated:
            self.last_updated = updated[-1]
        self.refreshing = False
        self.update()

    def set_refreshing(self, refreshing: bool) -> None:
        self.refreshing = refreshing
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        bounds = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        radius = 22
        clip = QPainterPath()
        clip.addRoundedRect(bounds, radius, radius)
        painter.setClipPath(clip)
        palette = palette_for(self.config.style, self.config.tint_color, self.config.background_image, self.config.overlay_opacity)
        if palette.image_path:
            image = QImage(palette.image_path)
            if not image.isNull():
                scaled = image.scaled(
                    self.size(),
                    Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                    Qt.TransformationMode.SmoothTransformation,
                )
                source = QRect(
                    max(0, (scaled.width() - self.width()) // 2),
                    max(0, (scaled.height() - self.height()) // 2),
                    min(self.width(), scaled.width()),
                    min(self.height(), scaled.height()),
                )
                painter.drawImage(QRectF(self.rect()), scaled, QRectF(source))
                painter.fillPath(clip, QColor(0, 0, 0, round(palette.overlay_opacity * 255 / 100)))
            else:
                palette = palette_for("dark")
                painter.fillPath(clip, QColor(palette.background))
        else:
            painter.fillPath(clip, QColor(palette.background))
        painter.setClipping(False)
        painter.setPen(QPen(QColor(255, 255, 255, 38), 1))
        painter.drawPath(clip)
        self._paint_content(painter, palette)
        painter.end()

    def _paint_content(self, painter: QPainter, palette) -> None:
        width, height = self.width(), self.height()
        foreground, muted = QColor(palette.foreground), QColor(palette.muted)
        scale = max(0.85, min(1.25, min(width / 340, height / 220)))
        painter.setPen(foreground)
        title_font = QFont("Sans Serif", max(10, round(15 * scale)), QFont.Weight.DemiBold)
        painter.setFont(title_font)
        painter.drawText(18, 30, "Usage")
        self._paint_ring(painter, width - 49, 48, scale, palette)
        if not self.results:
            painter.setFont(QFont("Sans Serif", max(10, round(12 * scale))))
            painter.setPen(foreground)
            painter.drawText(QRect(18, 86, width - 36, 24), Qt.AlignmentFlag.AlignCenter, "No providers configured")
            self._settings_rect = QRect(width // 2 - 48, 113, 96, 27)
            self._button(painter, self._settings_rect, "Open Settings", palette, scale)
        else:
            self._settings_rect = QRect()
            rows = max(1, min(8, (height - 93) // 22))
            line_height = min(25, max(19, (height - 92) // rows))
            font_size = max(8, round(10 * scale))
            painter.setFont(QFont("Sans Serif", font_size))
            for index, result in enumerate(self.results[:rows]):
                y = 81 + index * line_height
                painter.setPen(QColor(*_status_rgb(result.status)))
                painter.setBrush(QColor(*_status_rgb(result.status)))
                painter.drawEllipse(QPointF(21, y + line_height / 2), 3.2, 3.2)
                painter.setPen(foreground)
                name = painter.fontMetrics().elidedText(result.name, Qt.TextElideMode.ElideRight, max(42, width - 222))
                painter.drawText(31, y + line_height - 5, name)
                painter.setPen(muted)
                latency = f"{result.latency_ms:.0f} ms" if result.latency_ms is not None else "—"
                speed = f"{result.tokens_per_second:.1f}/s" if result.tokens_per_second is not None else "—/s"
                painter.drawText(width - 177, y + line_height - 5, latency)
                painter.drawText(width - 119, y + line_height - 5, speed)
                painter.drawText(width - 61, y + line_height - 5, f"{result.total_tokens} tok")
            if len(self.results) > rows:
                painter.setPen(muted)
                painter.drawText(31, 81 + rows * line_height + 12, f"+ {len(self.results) - rows} more")
        footer_y = height - 14
        painter.setPen(muted)
        painter.setFont(QFont("Sans Serif", max(8, round(9 * scale))))
        state = "Updating…" if self.refreshing else f"Updated {self.last_updated}"
        painter.drawText(18, footer_y, state)
        self._refresh_rect = QRect(width - 83, height - 33, 65, 24)
        self._button(painter, self._refresh_rect, "Refresh", palette, scale)

    def _paint_ring(self, painter: QPainter, center_x: int, center_y: int, scale: float, palette) -> None:
        value = usage_percent(self.results, self.token_budget)
        diameter = max(43, round(53 * scale))
        rect = QRectF(center_x - diameter / 2, center_y - diameter / 2, diameter, diameter)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(255, 255, 255, 55), max(3, round(4 * scale))))
        painter.drawEllipse(rect)
        if value is not None:
            painter.setPen(QPen(QColor(palette.accent), max(3, round(4 * scale)), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawArc(rect, 90 * 16, -round(360 * 16 * value / 100))
        painter.setPen(QColor(palette.foreground))
        painter.setFont(QFont("Sans Serif", max(11, round(16 * scale)), QFont.Weight.DemiBold))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, f"{value:.0f}%" if value is not None else "—")

    def _button(self, painter: QPainter, rect: QRect, text: str, palette, scale: float) -> None:
        painter.setPen(QPen(QColor(255, 255, 255, 65), 1))
        painter.setBrush(QColor(255, 255, 255, 24))
        painter.drawRoundedRect(QRectF(rect), 8, 8)
        painter.setPen(QColor(palette.foreground))
        painter.setFont(QFont("Sans Serif", max(8, round(9 * scale))))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            point = event.position().toPoint()
            if self._refresh_rect.contains(point):
                self.refresh_requested.emit()
                event.accept()
                return
            if self._settings_rect.contains(point):
                self.settings_requested.emit()
                event.accept()
                return
            self._drag_offset = point
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton and not self.preview:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._drag_offset is not None:
            self._drag_offset = None
            if not self.preview:
                self._snap_to_corner()
                self._emit_geometry()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event) -> None:
        self.context_menu_requested.emit(event.globalPos())
        event.accept()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if not self.preview:
            self._emit_geometry()

    def closeEvent(self, event) -> None:
        if not self.preview:
            self._emit_geometry()
        super().closeEvent(event)

    def _restore_position(self) -> None:
        screens = QApplication.screens()
        if not screens:
            return
        if self.config.x is not None and self.config.y is not None:
            screen = QApplication.screenAt(QPoint(self.config.x, self.config.y)) or QApplication.primaryScreen()
        else:
            screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        bounds = screen.availableGeometry()
        if self.config.x is None or self.config.y is None:
            position = QPoint(bounds.right() - self.width() + 1 - 16, bounds.top() + 16)
        else:
            position = QPoint(self.config.x, self.config.y)
        self.move(clamp_position(position.x(), position.y(), self.width(), self.height(), bounds, 16))

    def _screen_bounds(self) -> QRect:
        screen = QApplication.screenAt(self.frameGeometry().center()) or QApplication.primaryScreen()
        return screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)

    def _snap_to_corner(self) -> None:
        bounds = self._screen_bounds()
        position = snap_position(self.x(), self.y(), self.width(), self.height(), bounds)
        self.move(position)

    def _emit_geometry(self) -> None:
        self.geometry_changed.emit(self.x(), self.y(), self.width(), self.height())


def _status_rgb(status: str) -> tuple[int, int, int]:
    return {
        "OK": (80, 210, 135),
        "AUTH": (255, 190, 75),
        "RATE": (255, 150, 65),
        "TIMEOUT": (245, 190, 75),
        "ERROR": (255, 90, 100),
        "NO_KEY": (150, 155, 170),
        "WAIT": (150, 155, 170),
    }.get(status, (200, 200, 200))
