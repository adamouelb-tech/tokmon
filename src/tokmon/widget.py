from __future__ import annotations

import math
import time
from dataclasses import dataclass

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QToolButton, QWidget

from .persistence import WidgetConfig
from .providers import ProviderResult, provider_usage
from .styles import DESIGN, Palette, palette_for, status_color, system_font_family


@dataclass(frozen=True)
class ProviderCardLayout:
    card: QRect
    status_dot: QRect
    name: QRect
    model: QRect
    ring: QRect
    usage: QRect
    metrics: tuple[QRect, QRect, QRect]
    state: QRect
    error: QRect
    updated: QRect


@dataclass(frozen=True)
class WidgetLayout:
    width: int
    height: int
    header: QRect
    viewport: QRect
    footer: QRect
    empty_message: QRect
    empty_button: QRect
    cards: tuple[ProviderCardLayout, ...]
    scroll_max: int
    content_height: int


def layout_provider_card(card: QRect) -> ProviderCardLayout:
    pad = DESIGN.card_padding
    ring = QRect(card.right() - pad - DESIGN.ring_diameter + 1, card.top() + pad, DESIGN.ring_diameter, DESIGN.ring_diameter)
    left = card.left() + pad
    right = ring.left() - DESIGN.spacing_2
    top = card.top() + pad
    available = max(0, right - left)
    row_height = 18
    metrics_top = top + 65
    metric_width = max(1, (card.width() - 2 * pad) // 3)
    return ProviderCardLayout(
        card=card,
        status_dot=QRect(left, top + 6, 8, 8),
        name=QRect(left + 14, top, max(1, available - 14), row_height),
        model=QRect(left + 14, top + row_height, max(1, available - 14), 16),
        ring=ring,
        usage=QRect(left, top + 43, max(1, available), 18),
        metrics=tuple(
            QRect(left + index * metric_width, metrics_top, metric_width, 32)
            for index in range(3)
        ),
        state=QRect(left, card.bottom() - pad - 18 + 1, max(1, available * 2 // 3), 18),
        error=QRect(left + 54, card.bottom() - pad - 18 + 1, max(1, available - 120), 18),
        updated=QRect(card.right() - pad - 76 + 1, card.bottom() - pad - 18 + 1, 76, 18),
    )


def compute_widget_layout(
    provider_count: int,
    width: int,
    available_height: int,
    scroll_offset: int = 0,
    preview: bool = False,
) -> WidgetLayout:
    width = min(520, max(300, width))
    shadow = DESIGN.shadow_margin
    pad = DESIGN.spacing_4
    content_width = width - shadow * 2
    header = QRect(shadow + pad, shadow + pad, content_width - pad * 2, DESIGN.header_height)
    footer = QRect(shadow + pad, 0, content_width - pad * 2, DESIGN.footer_height)
    card_count = max(0, provider_count)
    card_gap = DESIGN.card_gap
    content_height = card_count * DESIGN.card_height + max(0, card_count - 1) * card_gap
    if not card_count:
        content_height = 88
    desired_height = (
        shadow * 2 + pad * 2 + DESIGN.header_height + DESIGN.spacing_2
        + content_height + DESIGN.spacing_2 + DESIGN.footer_height
    )
    screen_cap = max(180, int(max(available_height, 180) * 0.70))
    height = desired_height if preview else min(desired_height, screen_cap)
    height = max(min(180, screen_cap), height)
    footer.moveTop(height - shadow - pad - DESIGN.footer_height)
    viewport_top = header.bottom() + 1 + DESIGN.spacing_2
    viewport_bottom = footer.top() - DESIGN.spacing_2
    viewport = QRect(shadow + pad, viewport_top, content_width - pad * 2, max(1, viewport_bottom - viewport_top))
    scroll_max = max(0, content_height - viewport.height())
    scroll_offset = min(max(scroll_offset, 0), scroll_max)
    cards = []
    for index in range(card_count):
        y = viewport.top() + index * (DESIGN.card_height + card_gap) - scroll_offset
        card = QRect(viewport.left(), y, viewport.width(), DESIGN.card_height)
        cards.append(layout_provider_card(card))
    empty_message = QRect(viewport.left(), viewport.top() + 8, viewport.width(), 28)
    empty_button = QRect(viewport.center().x() - 60, viewport.top() + 42, 120, 32)
    return WidgetLayout(
        width, height, header, viewport, footer, empty_message, empty_button,
        tuple(cards), scroll_max, content_height,
    )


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


def _icon(kind: str, color: str) -> QImage:
    image = QImage(64, 64, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor(color), 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    if kind == "refresh":
        painter.drawArc(QRectF(13, 13, 38, 38), 45 * 16, 280 * 16)
        painter.drawLine(41, 12, 51, 13)
        painter.drawLine(51, 13, 49, 23)
    else:
        painter.drawEllipse(QRectF(20, 20, 24, 24))
        for angle in range(0, 360, 45):
            radians = math.radians(angle)
            painter.drawLine(
                QPointF(32 + 13 * math.cos(radians), 32 + 13 * math.sin(radians)),
                QPointF(32 + 19 * math.cos(radians), 32 + 19 * math.sin(radians)),
            )
    painter.end()
    return image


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
        self._scroll_offset = 0
        self._scroll_start = 0.0
        self._scroll_from = 0
        self._scroll_to = 0
        self._scroll_duration = 0.16
        self._ring_start = 0.0
        self._ring_from: dict[str, float] = {}
        self._ring_to: dict[str, float] = {}
        self._ring_current: dict[str, float] = {}
        self._hover_button = ""
        self._layout = compute_widget_layout(0, self.config.width, 800, preview=preview)
        flags = Qt.WindowType.Widget if preview else (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedWidth(self.config.width)
        self.setMinimumHeight(180)
        self.resize(self.config.width, self._layout.height)
        self.setAccessibleName("Tokmon provider usage widget")
        self.setAccessibleDescription("Provider cards show independent API usage, request health, latency, throughput, and tokens.")
        self.setToolTip("Right-click for widget options")
        application_font = QFont(system_font_family(), 10)
        if QApplication.instance():
            QApplication.instance().setFont(application_font)
        self.setFont(application_font)
        self._animation_timer = QTimer(self)
        self._animation_timer.setInterval(16)
        self._animation_timer.timeout.connect(self._animate)
        self._pulse_timer = QTimer(self)
        self._pulse_timer.setInterval(900)
        self._pulse_timer.timeout.connect(self.update)
        self._settings_button = self._make_button("settings", "Open Settings", "Open Tokmon settings")
        self._refresh_button = self._make_button("refresh", "Refresh", "Refresh provider usage now")
        self._empty_button = self._make_button("empty", "Open Settings", "Open settings to configure providers")
        self._update_button_palette()
        if not preview:
            self._restore_position()
        self._relayout()

    def _make_button(self, kind: str, name: str, description: str) -> QToolButton:
        button = QToolButton(self)
        button.setText(name if kind == "empty" else "")
        button.setIconSize(QSize(18, 18))
        button.setAutoRaise(True)
        button.setAccessibleName(name)
        button.setAccessibleDescription(description)
        button.setToolTip(description)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        if kind == "settings":
            button.clicked.connect(self.settings_requested)
        elif kind == "refresh":
            button.clicked.connect(self.refresh_requested)
        else:
            button.clicked.connect(self.settings_requested)
        self._style_button(button, kind)
        return button

    def _style_button(self, button: QToolButton, kind: str) -> None:
        palette = palette_for(self.config.style, self.config.tint_color, self.config.background_image, self.config.overlay_opacity)
        color = QColor(palette.foreground)
        button.setStyleSheet(
            f"QToolButton {{ color: {palette.foreground}; border: 1px solid transparent; border-radius: 9px; padding: 3px; }} "
            f"QToolButton:hover {{ background: rgba({color.red()}, {color.green()}, {color.blue()}, 28); }} "
            f"QToolButton:focus {{ border: 2px solid {palette.accent}; }}"
        )
        if kind != "empty":
            button.setIcon(QPixmap.fromImage(_icon(kind, palette.foreground)))

    def _update_button_palette(self) -> None:
        self._style_button(self._settings_button, "settings")
        self._style_button(self._refresh_button, "refresh")
        self._style_button(self._empty_button, "empty")

    def apply_config(self, config: WidgetConfig) -> None:
        self.config = config
        self.setFixedWidth(config.width)
        self._update_button_palette()
        self._relayout()
        self.update()

    def set_results(self, results: list[ProviderResult], token_budget: int = 100000) -> None:
        old_values = {key: value for key, value in self._ring_current.items()}
        self.results = results
        self.token_budget = max(1, token_budget)
        updated = [result.updated for result in results if result.updated and result.updated != "—"]
        if updated:
            self.last_updated = updated[-1]
        self.refreshing = False
        self._ring_from = {}
        self._ring_to = {}
        for result in results:
            value, _source = provider_usage(result, self.token_budget)
            target = value or 0
            key = result.name
            self._ring_from[key] = old_values.get(key, target)
            self._ring_to[key] = target
            self._ring_current[key] = self._ring_from[key]
        if any(self._ring_from.get(key) != value for key, value in self._ring_to.items()):
            self._ring_start = time.monotonic()
            self._animation_timer.start()
        self.set_refreshing(False)
        self._relayout()
        self.update()

    def set_refreshing(self, refreshing: bool) -> None:
        self.refreshing = refreshing
        if refreshing:
            self._pulse_timer.start()
        else:
            self._pulse_timer.stop()
        self.update()

    def scroll_to(self, offset: int) -> None:
        target = min(max(0, int(offset)), self._layout.scroll_max)
        if target == self._scroll_offset:
            return
        self._scroll_from = self._scroll_offset
        self._scroll_to = target
        self._scroll_start = time.monotonic()
        self._animation_timer.start()

    def _animate(self) -> None:
        now = time.monotonic()
        elapsed = (now - self._ring_start) / 0.25 if self._ring_start else 1.0
        progress = min(1.0, max(0.0, elapsed))
        ease = 1 - (1 - progress) ** 3
        for key, target in self._ring_to.items():
            start = self._ring_from.get(key, target)
            self._ring_current[key] = start + (target - start) * ease
        scroll_elapsed = (now - self._scroll_start) / self._scroll_duration if self._scroll_start else 1.0
        scroll_progress = min(1.0, max(0.0, scroll_elapsed))
        scroll_ease = 1 - (1 - scroll_progress) ** 3
        if scroll_progress < 1:
            self._scroll_offset = round(self._scroll_from + (self._scroll_to - self._scroll_from) * scroll_ease)
            self._relayout()
        if progress >= 1:
            self._ring_current.update(self._ring_to)
            self._ring_start = 0.0
        if progress >= 1 and scroll_progress >= 1:
            if not self.refreshing:
                self._animation_timer.stop()
        self.update()

    def _screen_height(self) -> int:
        screen = QApplication.screenAt(self.frameGeometry().center()) or QApplication.primaryScreen()
        return screen.availableGeometry().height() if screen else 800

    def _relayout(self) -> None:
        previous_height = self.height()
        self._layout = compute_widget_layout(
            len(self.results), self.config.width, self._screen_height(), self._scroll_offset, self.preview
        )
        self._scroll_offset = min(self._scroll_offset, self._layout.scroll_max)
        if self.height() != self._layout.height:
            self.resize(self.config.width, self._layout.height)
        if not self.preview and QApplication.screens():
            bounds = self._screen_bounds()
            position = clamp_position(self.x(), self.y(), self.width(), self.height(), bounds, DESIGN.shadow_margin)
            if position != self.pos():
                self.move(position)
        if hasattr(self, "_settings_button"):
            self._settings_button.setGeometry(self._layout.header.right() - 34, self._layout.header.top(), 34, 34)
            self._refresh_button.setGeometry(self._layout.footer.right() - 32, self._layout.footer.top() - 4, 32, 32)
            self._empty_button.setGeometry(self._layout.empty_button)
            self._empty_button.setVisible(not self.results)
        if previous_height != self._layout.height and not self.preview:
            self._emit_geometry()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        palette = palette_for(self.config.style, self.config.tint_color, self.config.background_image, self.config.overlay_opacity)
        self._paint_shadow(painter)
        outer = QRectF(
            DESIGN.shadow_margin + 0.5,
            DESIGN.shadow_margin + 0.5,
            self.width() - 2 * DESIGN.shadow_margin - 1,
            self.height() - 2 * DESIGN.shadow_margin - 1,
        )
        outer_path = QPainterPath()
        outer_path.addRoundedRect(outer, DESIGN.container_radius, DESIGN.container_radius)
        painter.save()
        painter.setClipPath(outer_path)
        if palette.image_path:
            self._paint_background_image(painter, palette, outer)
            painter.fillPath(outer_path, QColor(0, 0, 0, round(palette.overlay_opacity * 255 / 100)))
        else:
            painter.fillPath(outer_path, QColor(palette.background))
        outer_border = QColor(palette.border)
        outer_border.setAlpha(DESIGN.border_alpha)
        painter.setPen(QPen(outer_border, 1))
        painter.drawPath(outer_path)
        painter.restore()
        self._paint_header(painter, palette)
        self._paint_cards(painter, palette)
        self._paint_footer(painter, palette)
        painter.end()

    def _paint_shadow(self, painter: QPainter) -> None:
        outer = QRectF(
            DESIGN.shadow_margin,
            DESIGN.shadow_margin,
            self.width() - 2 * DESIGN.shadow_margin,
            self.height() - 2 * DESIGN.shadow_margin,
        )
        for spread, alpha in ((6, 5), (4, 8), (2, 13), (0, 18)):
            path = QPainterPath()
            path.addRoundedRect(outer.adjusted(-spread, -spread, spread, spread), DESIGN.container_radius + spread, DESIGN.container_radius + spread)
            painter.fillPath(path, QColor(0, 0, 0, alpha))

    @staticmethod
    def _paint_background_image(painter: QPainter, palette: Palette, bounds: QRectF) -> None:
        image = QImage(palette.image_path)
        if image.isNull():
            return
        target_size = bounds.size().toSize()
        scaled = image.scaled(
            target_size,
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        source = QRect(
            max(0, (scaled.width() - target_size.width()) // 2),
            max(0, (scaled.height() - target_size.height()) // 2),
            target_size.width(),
            target_size.height(),
        )
        painter.drawImage(bounds, scaled, QRectF(source))

    def _font(self, points: float, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
        scale = max(0.9, min(1.12, self.width() / 340))
        return QFont(system_font_family(), max(8, round(points * scale)), weight)

    def _paint_header(self, painter: QPainter, palette: Palette) -> None:
        painter.save()
        if palette.image_path:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, 140))
            painter.drawRoundedRect(QRectF(self._layout.header.adjusted(-4, 0, 4, 0)), 12, 12)
        self._set_text(painter, palette.foreground, self._font(14, QFont.Weight.DemiBold))
        header = self._layout.header
        painter.drawText(QRect(header.left(), header.top(), 70, header.height()), Qt.AlignmentFlag.AlignVCenter, "Tokmon")
        ok_count = sum(result.status == "OK" for result in self.results)
        total_tokens = sum(result.total_tokens for result in self.results)
        summary = f"{ok_count}/{len(self.results)} OK · {total_tokens} tokens" if self.results else "0/0 OK · 0 tokens"
        summary_rect = QRect(header.left() + 76, header.top(), max(1, header.width() - 126), header.height())
        painter.setFont(self._font(8))
        summary = painter.fontMetrics().elidedText(summary, Qt.TextElideMode.ElideRight, summary_rect.width())
        painter.setPen(QColor(palette.muted))
        painter.drawText(summary_rect, Qt.AlignmentFlag.AlignVCenter, summary)
        painter.restore()

    def _paint_cards(self, painter: QPainter, palette: Palette) -> None:
        painter.save()
        viewport_path = QPainterPath()
        viewport_path.addRect(QRectF(self._layout.viewport))
        painter.setClipPath(viewport_path)
        if not self.results:
            painter.setFont(self._font(12, QFont.Weight.DemiBold))
            painter.setPen(QColor(palette.foreground))
            painter.drawText(self._layout.empty_message, Qt.AlignmentFlag.AlignCenter, "No providers configured")
            painter.restore()
            return
        for index, (result, card) in enumerate(zip(self.results, self._layout.cards)):
            if not card.card.intersects(self._layout.viewport):
                continue
            self._paint_provider_card(painter, result, card, palette, index)
        painter.restore()

    def _paint_provider_card(self, painter: QPainter, result: ProviderResult, layout: ProviderCardLayout, palette: Palette, index: int) -> None:
        painter.save()
        card_path = QPainterPath()
        card_path.addRoundedRect(QRectF(layout.card), DESIGN.card_radius, DESIGN.card_radius)
        painter.setClipPath(card_path)
        surface = QColor(palette.surface)
        if palette.image_path:
            surface.setAlpha(160)
        painter.fillPath(card_path, surface)
        border = QColor(palette.border)
        border.setAlpha(DESIGN.border_alpha)
        painter.setPen(QPen(border, 1))
        painter.drawPath(card_path)

        font = self._font(10, QFont.Weight.DemiBold)
        self._set_text(painter, palette.foreground, font)
        name = painter.fontMetrics().elidedText(result.name, Qt.TextElideMode.ElideRight, layout.name.width())
        painter.drawText(layout.name, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, name)
        model = result.config.model if result.config else "Model unavailable"
        painter.setFont(self._font(8))
        painter.setPen(QColor(palette.muted))
        painter.drawText(layout.model, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, painter.fontMetrics().elidedText(model, Qt.TextElideMode.ElideRight, layout.model.width()))
        dot_color = QColor(status_color(result.status, palette.surface, palette.foreground))
        if self.refreshing:
            pulse = 0.72 + 0.28 * (0.5 + 0.5 * math.sin(time.monotonic() * math.tau / 1.8))
            dot_color.setAlpha(round(255 * pulse))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(dot_color)
        painter.drawEllipse(QRectF(layout.status_dot))

        value, source = provider_usage(result, self.token_budget)
        usage = "Usage —" if value is None else f"Usage {value:.0f}% · {'API' if source == 'api' else 'session'}"
        painter.setFont(self._font(9, QFont.Weight.Medium))
        painter.setPen(QColor(palette.foreground))
        painter.drawText(layout.usage, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, usage)
        self._paint_ring(painter, layout.ring, self._ring_current.get(result.name, value or 0), result.status, palette)
        metrics = (
            ("LATENCY", f"{result.latency_ms:.0f} ms" if result.latency_ms is not None else "—"),
            ("TOK/S", f"{result.tokens_per_second:.1f}" if result.tokens_per_second is not None else "—"),
            ("TOKENS", f"{result.total_tokens}" if result.total_tokens else "—"),
        )
        for metric_rect, (label, metric_value) in zip(layout.metrics, metrics):
            painter.setFont(self._font(7, QFont.Weight.DemiBold))
            painter.setPen(QColor(palette.muted))
            painter.drawText(metric_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, label)
            value_rect = QRect(metric_rect.left(), metric_rect.top() + 13, metric_rect.width(), 18)
            painter.setFont(self._font(9, QFont.Weight.Medium))
            painter.setPen(QColor(palette.foreground))
            painter.drawText(value_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, painter.fontMetrics().elidedText(metric_value, Qt.TextElideMode.ElideRight, value_rect.width()))

        state_color = status_color(result.status, palette.surface, palette.foreground)
        painter.setFont(self._font(8, QFont.Weight.DemiBold))
        painter.setPen(QColor(state_color))
        painter.drawText(layout.state, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, result.status)
        if result.error:
            painter.setFont(self._font(7))
            painter.setPen(QColor(palette.muted))
            painter.drawText(layout.error, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, painter.fontMetrics().elidedText(result.error, Qt.TextElideMode.ElideRight, layout.error.width()))
        painter.setFont(self._font(7))
        painter.setPen(QColor(palette.muted))
        painter.drawText(layout.updated, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, result.updated)
        painter.restore()

    def _paint_ring(self, painter: QPainter, rect: QRect, value: float | None, status: str, palette: Palette) -> None:
        ring_rect = QRectF(rect).adjusted(2.5, 2.5, -2.5, -2.5)
        base = QColor(palette.muted)
        base.setAlpha(100)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(base, 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawEllipse(ring_rect)
        if value is not None and status == "OK":
            painter.setPen(QPen(QColor(palette.accent), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawArc(ring_rect, 90 * 16, -round(360 * 16 * value / 100))
        self._set_text(painter, palette.foreground, self._font(9, QFont.Weight.DemiBold))
        shown = "—" if value is None else f"{value:.0f}%"
        painter.drawText(QRectF(rect), Qt.AlignmentFlag.AlignCenter, shown)

    def _paint_footer(self, painter: QPainter, palette: Palette) -> None:
        painter.save()
        if palette.image_path:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, 140))
            painter.drawRoundedRect(QRectF(self._layout.footer.adjusted(-4, 0, 4, 0)), 12, 12)
        painter.setFont(self._font(8))
        painter.setPen(QColor(palette.muted))
        label = "Updating…" if self.refreshing else f"Updated {self.last_updated}"
        painter.drawText(self._layout.footer, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, label)
        painter.restore()

    @staticmethod
    def _set_text(painter: QPainter, color: str, font: QFont) -> None:
        painter.setPen(QColor(color))
        painter.setFont(font)

    def wheelEvent(self, event) -> None:
        step = DESIGN.card_height + DESIGN.card_gap
        self.scroll_to(self._scroll_offset - (event.angleDelta().y() // 120) * step)
        event.accept()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.position().toPoint()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton and not self.preview:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        point = event.position().toPoint()
        tooltip = ""
        for result, card in zip(self.results, self._layout.cards):
            if card.name.contains(point):
                tooltip = result.name
                break
            if card.model.contains(point):
                tooltip = result.config.model if result.config else ""
                break
            if card.error.contains(point):
                tooltip = result.error
                break
        self.setToolTip(tooltip or "Right-click for widget options")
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
        if hasattr(self, "_settings_button"):
            self._relayout()
        if not self.preview:
            self._emit_geometry()

    def closeEvent(self, event) -> None:
        self._animation_timer.stop()
        self._pulse_timer.stop()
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
            from PySide6.QtGui import QCursor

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
