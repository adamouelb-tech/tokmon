from __future__ import annotations

import os


def color_enabled(environ: dict[str, str] | None = None) -> bool:
    env = os.environ if environ is None else environ
    return "NO_COLOR" not in env and env.get("TERM", "") != "dumb"


def truecolor_enabled(environ: dict[str, str] | None = None) -> bool:
    env = os.environ if environ is None else environ
    return env.get("COLORTERM", "").lower() in {"truecolor", "24bit"}


def rgb(value: str) -> tuple[int, int, int]:
    try:
        value = value.removeprefix("#")
        return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))
    except (ValueError, IndexError):
        return 30, 136, 229


def fg(text: str, color: tuple[int, int, int], enabled: bool = True) -> str:
    if not enabled:
        return text
    if truecolor_enabled():
        r, g, b = color
        code = f"38;2;{r};{g};{b}"
    else:
        palette = [
            (0, 0, 0), (205, 49, 49), (13, 188, 121), (229, 229, 16),
            (36, 114, 200), (188, 63, 188), (17, 168, 205), (229, 229, 229),
            (102, 102, 102), (241, 76, 76), (35, 209, 139), (245, 245, 67),
            (59, 142, 234), (214, 112, 214), (41, 184, 219), (255, 255, 255),
        ]
        index = min(range(16), key=lambda i: sum((color[j] - palette[i][j]) ** 2 for j in range(3)))
        code = str(30 + index if index < 8 else 90 + index - 8)
    return f"\x1b[{code}m{text}\x1b[39m"


def bg(text: str, color: tuple[int, int, int], enabled: bool = True) -> str:
    if not enabled:
        return text
    if truecolor_enabled():
        r, g, b = color
        code = f"48;2;{r};{g};{b}"
    else:
        palette = [
            (0, 0, 0), (205, 49, 49), (13, 188, 121), (229, 229, 16),
            (36, 114, 200), (188, 63, 188), (17, 168, 205), (229, 229, 229),
            (102, 102, 102), (241, 76, 76), (35, 209, 139), (245, 245, 67),
            (59, 142, 234), (214, 112, 214), (41, 184, 219), (255, 255, 255),
        ]
        index = min(range(16), key=lambda i: sum((color[j] - palette[i][j]) ** 2 for j in range(3)))
        code = str(40 + index if index < 8 else 100 + index - 8)
    return f"\x1b[{code}m{text}\x1b[49m"


def status_color(status: str) -> tuple[int, int, int]:
    return {
        "OK": (80, 210, 135), "AUTH": (255, 190, 75), "RATE": (255, 150, 65),
        "TIMEOUT": (245, 190, 75), "ERROR": (255, 90, 100), "NO_KEY": (150, 155, 170),
        "WAIT": (150, 155, 170),
    }.get(status, (200, 200, 200))
