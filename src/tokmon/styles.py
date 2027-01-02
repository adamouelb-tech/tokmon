from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtGui import QImage


STYLES = ("dark", "light", "tinted", "image")
TINT_PRESETS = ("#1e88e5", "#7b1fa2", "#00897b", "#d84315", "#5e35b1")
_HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")


@dataclass(frozen=True)
class Palette:
    background: str
    foreground: str
    muted: str
    accent: str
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


def text_color_for(color: str) -> str:
    color = validate_color(color)
    return "#ffffff" if contrast_ratio(color, "#ffffff") >= contrast_ratio(color, "#000000") else "#000000"


def palette_for(style: str, tint_color: str = "#1e88e5", background_image: str = "", overlay_opacity: int = 35) -> Palette:
    validate_color(tint_color)
    validate_opacity(overlay_opacity)
    if style == "dark":
        return Palette("#1c1c1e", "#f5f5f7", "#a9abb3", "#70b7ff")
    if style == "light":
        return Palette("#f5f5f7", "#1c1c1e", "#5e6068", "#1769aa")
    if style == "tinted":
        foreground = text_color_for(tint_color)
        return Palette(tint_color, foreground, foreground, "#ffffff")
    if style == "image":
        path = Path(background_image).expanduser()
        if not background_image or not path.is_file() or QImage(str(path)).isNull():
            return Palette("#1c1c1e", "#f5f5f7", "#a9abb3", "#70b7ff", warning="Background image is unavailable; using Dark style.")
        return Palette("#1c1c1e", "#ffffff", "#e0e0e0", "#ffffff", str(path), overlay_opacity)
    raise ValueError(f"unknown widget style: {style}")
