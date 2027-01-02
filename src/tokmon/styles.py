from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PySide6.QtGui import QColor, QFontDatabase


STYLES = ("dark", "light", "tinted", "image")
TINT_PRESETS = ("#1e88e5", "#7b1fa2", "#00897b", "#d84315", "#5e35b1")
_HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
@dataclass(frozen=True)
class Design:
    spacing_1: int = 4
    spacing_2: int = 8
    spacing_3: int = 12
    spacing_4: int = 16
    container_radius: int = 24
    card_radius: int = 16
    border_alpha: int = 30
    shadow_margin: int = 8
    header_height: int = 38
    footer_height: int = 26
    card_height: int = 168
    card_gap: int = 10
    card_padding: int = 12
    card_radius: int = 16
    panel_radius: int = 10
    ring_diameter: int = 34
    panel_fill_alpha: int = 12
    panel_border_alpha: int = 22


DESIGN = Design()


@lru_cache(maxsize=1)
def system_font_family() -> str:
    families = set(QFontDatabase.families())
    if sys.platform == "darwin" and ".AppleSystemUIFont" in families:
        return ".AppleSystemUIFont"
    candidates = (
        ("SF Pro Text", "Helvetica Neue", "Helvetica", "Arial")
        if sys.platform == "darwin"
        else ("Segoe UI Variable Text", "Segoe UI", "Arial")
        if sys.platform.startswith("win")
        else ("Inter", "Cantarell", "Noto Sans", "Ubuntu", "DejaVu Sans")
    )
    for candidate in candidates:
        if candidate in families:
            return candidate
    default = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont).family()
    return default if default in families else next(iter(sorted(families)), default)


@dataclass(frozen=True)
class Palette:
    background: str
    foreground: str
    muted: str
    accent: str
    surface: str
    border: str
    image_path: str = ""
    overlay_opacity: int = 35
    warning: str = ""


def validate_color(value: str) -> str:
    if not isinstance(value, str) or not _HEX_COLOR.fullmatch(value):
        raise ValueError("color must be a #RRGGBB hex value")
    return value.lower()


def validate_opacity(value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 70:
        raise ValueError("overlay opacity must be between 0 and 70")
    return value


def contrast_ratio(first: str, second: str) -> float:
    def luminance(color: str) -> float:
        rgb = [int(color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
        linear = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in rgb]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    lighter, darker = sorted((luminance(validate_color(first)), luminance(validate_color(second))), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def _best_text(backgrounds: tuple[str, ...]) -> str:
    return max(("#ffffff", "#000000"), key=lambda candidate: min(contrast_ratio(candidate, background) for background in backgrounds))


def text_color_for(color: str) -> str:
    return _best_text((validate_color(color),))


def status_color(status: str, surface: str, foreground: str) -> str:
    raw = {
        "OK": "#50d287",
        "AUTH": "#ffbe4b",
        "RATE": "#ff9641",
        "TIMEOUT": "#f5be4b",
        "ERROR": "#ff5a64",
        "NO_KEY": "#969baa",
        "WAIT": "#969baa",
    }.get(status, "#969baa")
    if contrast_ratio(raw, surface) >= 3:
        return raw
    darker = QColor(raw).darker(150).name()
    if contrast_ratio(darker, surface) >= 3:
        return darker
    lighter = QColor(raw).lighter(150).name()
    if contrast_ratio(lighter, surface) >= 3:
        return lighter
    return foreground


def palette_for(style: str, tint_color: str = "#1e88e5", background_image: str = "", overlay_opacity: int = 35) -> Palette:
    tint_color = validate_color(tint_color)
    validate_opacity(overlay_opacity)
    if style == "dark":
        return Palette("#1c1c1e", "#f5f5f7", "#a9abb3", "#70b7ff", "#26262a", "#ffffff")
    if style == "light":
        return Palette("#f5f5f7", "#1c1c1e", "#5e6068", "#1769aa", "#ffffff", "#000000")
    if style == "tinted":
        base = QColor(tint_color)
        base.setRed(round(base.red() * 0.65))
        base.setGreen(round(base.green() * 0.65))
        base.setBlue(round(base.blue() * 0.65))
        background = base.name()
        surface = base.lighter(108).name()
        foreground = _best_text((background, surface))
        return Palette(background, foreground, foreground, foreground, surface, "#ffffff")
    if style == "image":
        path = Path(background_image).expanduser()
        from PySide6.QtGui import QImage

        if not background_image or not path.is_file() or QImage(str(path)).isNull():
            return Palette(
                "#1c1c1e", "#f5f5f7", "#a9abb3", "#70b7ff", "#26262a", "#ffffff",
                warning="Background image is unavailable; using Dark style.",
            )
        return Palette(
            "#1c1c1e", "#ffffff", "#ffffff", "#ffffff", "#000000", "#ffffff",
            str(path), overlay_opacity,
        )
    raise ValueError(f"unknown widget style: {style}")
