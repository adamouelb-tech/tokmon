from __future__ import annotations

import os
import re
import select
import shutil
import sys
import termios
import time
import tty
from concurrent.futures import Future, ThreadPoolExecutor
from functools import lru_cache

from .config import AppConfig
from .image import read_png, resize_pixels
from .probe import probe
from .providers import ProviderResult
from .render import render_dashboard
from .theme import color_enabled, truecolor_enabled


def image_warning(style: str, path: str, environ: dict[str, str] | None = None) -> str:
    env = os.environ if environ is None else environ
    if style != "image":
        return ""
    if not truecolor_enabled(env):
        return "Image style needs COLORTERM=truecolor; using glass."
    try:
        read_png(path)
    except (OSError, ValueError, EOFError) as exc:
        return f"Image unavailable ({type(exc).__name__}); using glass."
    return ""


@lru_cache(maxsize=8)
def _resized_image(path: str, modified: int, width: int, height: int) -> list[tuple[int, int, int]]:
    del modified
    iw, ih, pixels = read_png(path)
    return resize_pixels(iw, ih, pixels, width, height * 2)


def _image_background(path: str, width: int, height: int) -> list[list[str]]:
    modified = os.stat(path).st_mtime_ns
    scaled = _resized_image(path, modified, width, height)
    lines = []
    for y in range(height):
        line = []
        for x in range(width):
            top = scaled[(y * 2) * width + x]
            bottom = scaled[(y * 2 + 1) * width + x]
            line.append(f"\x1b[38;2;{top[0]};{top[1]};{top[2]}m\x1b[48;2;{bottom[0]};{bottom[1]};{bottom[2]}m▀")
        lines.append(line)
    return lines


def _overlay_text(background: list[list[str]], frame: str) -> list[str]:
    plain_lines = [re.sub(r"\x1b\[[0-9;]*m", "", line) for line in frame.splitlines()]
    output = []
    for y, base in enumerate(background):
        overlay = plain_lines[y] if y < len(plain_lines) else ""
        chars = list(base)
        for x, char in enumerate(overlay[:len(chars)]):
            if char != " " and char != "·":
                chars[x] = f"\x1b[38;2;255;255;255m{char}\x1b[0m"
        output.append("".join(chars) + "\x1b[0m")
    return output


def run_dashboard(config: AppConfig, interval: float, timeout: float, style: str, accent: str, image_path: str) -> int:
    if not sys.stdin.isatty() or not sys.stdout.isatty() or os.environ.get("TERM") == "dumb":
        return 0
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    results = [ProviderResult(item.name, config=item) for item in config.providers]
    totals_by_provider = [(0, 0, 0) for _ in config.providers]
    totals = {"requests": 0, "prompt": 0, "completion": 0, "errors": 0}
    pending: dict[Future[ProviderResult], int] = {}
    executor = ThreadPoolExecutor(max_workers=max(1, len(config.providers)))
    styles = ["solid", "glass"] + (["image"] if image_path else [])
    warning = image_warning(style, image_path)
    try:
        tty.setraw(fd)
        sys.stdout.write("\x1b[?1049h\x1b[?25l")
        sys.stdout.flush()
        for i, provider in enumerate(config.providers):
            pending[executor.submit(probe, provider, timeout)] = i
        last_start = time.monotonic()
        while True:
            for future, index in list(pending.items()):
                if future.done():
                    del pending[future]
                    result = future.result()
                    prompt, completion, tokens = totals_by_provider[index]
                    prompt += result.prompt_tokens
                    completion += result.completion_tokens
                    tokens += result.total_tokens
                    totals_by_provider[index] = (prompt, completion, tokens)
                    result.prompt_tokens, result.completion_tokens, result.total_tokens = prompt, completion, tokens
                    results[index] = result
                    totals["requests"] += 1
                    totals["prompt"] += result.prompt_tokens
                    totals["completion"] += result.completion_tokens
                    totals["errors"] += result.status not in {"OK", "WAIT"}
            size = shutil.get_terminal_size((80, 24))
            display_style = "glass" if warning else style
            frame = render_dashboard(
                results, size.columns, size.lines, display_style, accent, config.ui.token_budget, warning,
                totals["requests"], totals["prompt"], totals["completion"], totals["errors"],
                color_enabled() and display_style != "image",
            )
            if style == "image" and not warning:
                try:
                    frame = "\n".join(_overlay_text(_image_background(image_path, size.columns, size.lines), frame))
                except (OSError, ValueError, EOFError):
                    warning = "Image unavailable; using glass."
            sys.stdout.write("\x1b[H" + frame + "\x1b[J")
            sys.stdout.flush()
            readable, _, _ = select.select([fd], [], [], 0.15)
            if readable:
                key = os.read(fd, 1)
                if key in (b"q", b"\x03"):
                    break
                if key == b"t":
                    style = styles[(styles.index(style) + 1) % len(styles)] if style in styles else styles[0]
                    warning = image_warning(style, image_path)
            now = time.monotonic()
            if now - last_start >= interval:
                for index, provider in enumerate(config.providers):
                    if not any(i == index for i in pending.values()):
                        pending[executor.submit(probe, provider, timeout)] = index
                last_start = now
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
        sys.stdout.write("\x1b[?25h\x1b[?1049l")
        sys.stdout.flush()
        executor.shutdown(wait=False, cancel_futures=True)
    return 0
