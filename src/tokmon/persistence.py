from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class WidgetConfig:
    style: str = "dark"
    tint_color: str = "#1e88e5"
    background_image: str = ""
    overlay_opacity: int = 35
    interval_seconds: int = 5
    x: int | None = None
    y: int | None = None
    width: int = 340
    height: int = 220


def widget_config_path(environ: dict[str, str] | None = None) -> Path:
    env = os.environ if environ is None else environ
    root = Path(env.get("XDG_CONFIG_HOME") or Path.home() / ".config").expanduser()
    return root / "tokmon" / "widget.json"


def load_widget_config(path: str | Path | None = None, environ: dict[str, str] | None = None) -> WidgetConfig:
    resolved = Path(path).expanduser() if path is not None else widget_config_path(environ)
    try:
        raw = json.loads(resolved.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return WidgetConfig()
        defaults = asdict(WidgetConfig())
        values = {key: raw.get(key, value) for key, value in defaults.items()}
        config = WidgetConfig(**values)
        from .styles import validate_color, validate_opacity

        if config.style not in {"dark", "light", "tinted", "image"}:
            raise ValueError("invalid widget style")
        validate_color(config.tint_color)
        validate_opacity(config.overlay_opacity)
        if isinstance(config.interval_seconds, bool) or not isinstance(config.interval_seconds, int) or config.interval_seconds < 1:
            raise ValueError("invalid refresh interval")
        if isinstance(config.width, bool) or not isinstance(config.width, int) or not 280 <= config.width <= 620:
            raise ValueError("invalid widget width")
        if isinstance(config.height, bool) or not isinstance(config.height, int) or not 190 <= config.height <= 600:
            raise ValueError("invalid widget height")
        for coordinate in (config.x, config.y):
            if coordinate is not None and (isinstance(coordinate, bool) or not isinstance(coordinate, int)):
                raise ValueError("invalid widget position")
        if not isinstance(config.background_image, str):
            raise ValueError("invalid image path")
        return config
    except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError):
        return WidgetConfig()


def save_widget_config(config: WidgetConfig, path: str | Path | None = None) -> Path:
    resolved = Path(path).expanduser() if path is not None else widget_config_path()
    resolved.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(asdict(config), indent=2, sort_keys=True) + "\n"
    temporary_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=resolved.parent, delete=False) as stream:
            temporary_path = stream.name
            stream.write(payload)
        os.replace(temporary_path, resolved)
    except OSError:
        if temporary_path is not None:
            try:
                os.unlink(temporary_path)
            except OSError:
                pass
        raise
    return resolved
