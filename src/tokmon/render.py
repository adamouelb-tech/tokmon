from __future__ import annotations

import json
import re
import unicodedata

from .providers import ProviderResult, usage_percent
from .theme import bg, fg, rgb, status_color

_ANSI = re.compile(r"\x1b\[[0-9;]*m")


def display_width(text: str) -> int:
    text = _ANSI.sub("", text)
    return sum(2 if unicodedata.east_asian_width(ch) in {"W", "F"} else 0 if unicodedata.combining(ch) else 1 for ch in text)


def fit(text: str, width: int) -> str:
    if width <= 0:
        return ""
    if display_width(text) <= width:
        return text + " " * (width - display_width(text))
    out, used, index = "", 0, 0
    while index < len(text):
        match = _ANSI.match(text, index)
        if match:
            out += match.group()
            index = match.end()
            continue
        char = text[index]
        index += 1
        size = 2 if unicodedata.east_asian_width(char) in {"W", "F"} else 0 if unicodedata.combining(char) else 1
        if used + size > max(0, width - 1):
            break
        out, used = out + char, used + size
    if "\x1b[" in out:
        out += "\x1b[0m"
    return out + "…" + " " * max(0, width - used - 1)


def center(text: str, width: int) -> str:
    padding = max(0, width - display_width(text))
    return " " * (padding // 2) + text + " " * (padding - padding // 2)


def table_lines(results: list[ProviderResult], width: int = 120, color: bool = False) -> list[str]:
    headers = ["Provider", "Status", "Latency", "tok/s", "Tokens", "Last update"]
    widths = [18, 8, 10, 9, 10, 12]
    widths[0] = max(8, min(widths[0], width - sum(widths[1:]) - 5))
    widths[-1] = max(5, min(widths[-1], width - sum(widths[:-1]) - 5))
    widths[-2] = max(5, min(widths[-2], width - sum(widths[:-2]) - widths[-1] - 4))
    sep = " "
    lines = [sep.join(fit(h, w) for h, w in zip(headers, widths)).rstrip()]
    for item in results:
        values = [
            item.name,
            item.status,
            f"{item.latency_ms:.0f} ms" if item.latency_ms is not None else "—",
            f"{item.tokens_per_second:.1f}" if item.tokens_per_second is not None else "—",
            str(item.total_tokens) if item.total_tokens else "—",
            item.updated,
        ]
        values = [fit(value, w) for value, w in zip(values, widths)]
        if color:
            values[1] = fg(values[1], status_color(item.status))
        lines.append(sep.join(values).rstrip())
    return [fit(line, width) for line in lines]


def json_report(results: list[ProviderResult], budget: int, requests: int | None = None, errors: int | None = None) -> str:
    reqs = len(results) if requests is None else requests
    errs = sum(item.status not in {"OK", "WAIT"} for item in results) if errors is None else errors
    return json.dumps({
        "usage_percent": usage_percent(results, budget),
        "session": {
            "requests": reqs,
            "prompt_tokens": sum(item.prompt_tokens for item in results),
            "completion_tokens": sum(item.completion_tokens for item in results),
            "tokens": sum(item.total_tokens for item in results),
            "errors": errs,
        },
        "providers": [{
            "name": item.name, "status": item.status, "latency_ms": item.latency_ms,
            "tokens_per_second": item.tokens_per_second, "prompt_tokens": item.prompt_tokens,
            "completion_tokens": item.completion_tokens, "total_tokens": item.total_tokens,
            "usage_percent": item.usage_percent, "last_update": item.updated, "error": item.error,
        } for item in results],
    }, indent=2)


def render_dashboard(
    results: list[ProviderResult], width: int = 100, height: int = 30, style: str = "glass",
    accent: str = "#1e88e5", budget: int = 100000, warning: str = "",
    requests: int = 0, prompt_tokens: int = 0, completion_tokens: int = 0, errors: int = 0,
    color: bool = True,
) -> str:
    width = max(1, width)
    height = max(1, height)
    amount = usage_percent(results, budget)
    shown = "—" if amount is None else f"{amount:.0f}%"
    if width < 24:
        compact = [fit(f"Usage {shown}", width)]
        compact.extend(fit(line, width) for line in table_lines(results, width, color))
        compact.append(fit(f"{requests} req · {errors} errors", width))
        return "\n".join(compact[:height])
    card_width = min(94, width - 4)
    inner = card_width - 4
    accent_rgb = rgb(accent)
    title = fg("Usage", accent_rgb, color)
    if style == "solid":
        title = fg("Usage", (255, 255, 255), color)
    content = [title, f"        ◉  {shown}", ""]
    content.extend(table_lines(results, inner, color))
    content += ["", f"Session: {requests} requests  |  {prompt_tokens} prompt + {completion_tokens} completion tokens  |  {errors} errors"]
    if warning:
        content.append(warning)
    content.append("Keys: q quit  ·  t cycle style")
    content = [fit(line, inner) for line in content]
    height = max(8, height)
    top = "╭" + "─" * (card_width - 2) + "╮"
    bottom = "╰" + "─" * (card_width - 2) + "╯"
    blank = "│" + " " * (card_width - 2) + "│"
    rows = [top, blank]
    rows.extend("│ " + line + " │" for line in content)
    rows.extend([blank, bottom])
    if style in {"solid", "glass"} and color:
        surface = accent_rgb if style == "solid" else tuple(int(channel * .28 + 12 * .72) for channel in accent_rgb)
        rows = [bg(fg(center(row, width), (255, 255, 255)), surface, True) for row in rows]
    else:
        rows = [center(row, width) for row in rows]
    start = max(0, (height - len(rows)) // 2)
    dots = fit("· " * ((width + 1) // 2), width)
    screen = [fg(dots, (48, 57, 70), color)]
    screen += [" " * width for _ in range(max(0, start - 1))]
    screen += rows[:height - len(screen)]
    return "\n".join(screen[:height])
