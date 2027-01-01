from __future__ import annotations

import argparse
import concurrent.futures
import json
import math
import os
import sys
from pathlib import Path

from . import __version__
from .config import AppConfig, ProviderConfig, load_config
from .probe import probe
from .providers import ProviderResult
from .render import json_report, table_lines
from .theme import color_enabled
from .ui import run_dashboard


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tokmon", description="Minimal monitor for OpenAI-compatible AI APIs.")
    parser.add_argument("--config", metavar="PATH")
    parser.add_argument("--interval", type=float, default=5.0, help="refresh interval in seconds (minimum 1)")
    parser.add_argument("--timeout", type=float, default=10.0, help="per-provider request timeout in seconds")
    parser.add_argument("--style", choices=("solid", "glass", "image"))
    parser.add_argument("--accent", metavar="#RRGGBB")
    parser.add_argument("--image", metavar="PATH")
    parser.add_argument("--once", action="store_true", help="probe once and print a table")
    parser.add_argument("--json", action="store_true", help="print one JSON report")
    parser.add_argument("--version", action="version", version=f"tokmon {__version__}")
    return parser


def _probe_all(providers: list[ProviderConfig], timeout: float) -> list[ProviderResult]:
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(providers))) as pool:
        futures = [pool.submit(probe, provider, timeout) for provider in providers]
        return [future.result() for future in futures]


def resolve_ui(config: AppConfig, args: argparse.Namespace) -> tuple[str, str, str]:
    style = args.style or config.ui.style
    accent = args.accent or config.ui.accent
    image = args.image or config.ui.background_image
    if style == "image" and not image:
        raise ValueError("--style image requires --image or ui.background_image")
    if len(accent) != 7 or not accent.startswith("#"):
        raise ValueError("--accent must be a #RRGGBB color")
    try:
        int(accent[1:], 16)
    except ValueError as exc:
        raise ValueError("--accent must be a #RRGGBB color") from exc
    return style, accent, image


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if not math.isfinite(args.interval) or args.interval < 1:
        _parser().error("--interval must be at least 1")
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        _parser().error("--timeout must be positive")
    try:
        config = load_config(args.config)
    except (OSError, ValueError) as exc:
        print(f"tokmon: {exc}", file=sys.stderr)
        return 2
    try:
        style, accent, image = resolve_ui(config, args)
    except ValueError as exc:
        print(f"tokmon: {exc}", file=sys.stderr)
        return 2
    if args.once or args.json or not config.providers or not (sys.stdin.isatty() and sys.stdout.isatty()) or os.environ.get("TERM") == "dumb":
        results = _probe_all(config.providers, args.timeout)
        if args.json:
            print(json_report(results, config.ui.token_budget))
        else:
            for line in table_lines(results, color=color_enabled()):
                print(line)
            if not results:
                print("No providers configured. Copy tokmon.example.toml to your config path to get started.")
        return 0
    return run_dashboard(config, args.interval, args.timeout, style, accent, image)
