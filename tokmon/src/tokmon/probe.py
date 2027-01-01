from __future__ import annotations

import json
import os
import time
from datetime import datetime
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .config import ProviderConfig
from .providers import ProviderResult


def probe(provider: ProviderConfig, timeout: float = 10.0, environ: dict[str, str] | None = None) -> ProviderResult:
    env = os.environ if environ is None else environ
    result = ProviderResult(name=provider.name, config=provider)
    api_key = env.get(provider.api_key_env, "") if provider.api_key_env else ""
    if provider.api_key_env and not api_key.strip():
        result.status, result.error, result.updated = "NO_KEY", "required environment variable is empty", _now()
        return result
    payload = json.dumps({
        "model": provider.model,
        "messages": [{"role": "user", "content": "ping"}],
        "max_tokens": 1,
        "stream": False,
    }).encode()
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    start = time.monotonic()
    try:
        req = Request(provider.base_url.rstrip("/") + "/chat/completions", data=payload, headers=headers, method="POST")
        with urlopen(req, timeout=timeout) as response:
            body, response_headers = response.read(), response.headers
        result.latency_ms = (time.monotonic() - start) * 1000
        try:
            payload = json.loads(body)
        except (json.JSONDecodeError, UnicodeDecodeError):
            result.status, result.error, result.updated = "ERROR", "invalid JSON response", _now()
            return result
        if not isinstance(payload, dict):
            result.status, result.error, result.updated = "ERROR", "invalid JSON response", _now()
            return result
        usage = payload.get("usage")
        if isinstance(usage, dict):
            result.prompt_tokens = _integer(usage.get("prompt_tokens"))
            result.completion_tokens = _integer(usage.get("completion_tokens"))
            result.total_tokens = _integer(usage.get("total_tokens")) or result.prompt_tokens + result.completion_tokens
        remaining = _header_number(response_headers, "x-ratelimit-remaining-tokens")
        limit = _header_number(response_headers, "x-ratelimit-limit-tokens")
        if remaining is not None and limit and limit > 0:
            result.usage_percent = 100 * (1 - remaining / limit)
        result.status = "OK"
    except HTTPError as exc:
        result.latency_ms = (time.monotonic() - start) * 1000
        result.status = "AUTH" if exc.code in (401, 403) else "RATE" if exc.code == 429 else "ERROR"
        result.error = f"HTTP {exc.code}"
    except (TimeoutError, URLError) as exc:
        result.latency_ms = (time.monotonic() - start) * 1000
        reason = getattr(exc, "reason", None)
        timed_out = isinstance(exc, TimeoutError) or isinstance(reason, TimeoutError) or "timed out" in str(reason).lower()
        result.status, result.error = ("TIMEOUT", "request timed out") if timed_out else ("ERROR", "connection failed")
    except (OSError, ValueError):
        result.latency_ms = (time.monotonic() - start) * 1000
        result.status, result.error = "ERROR", "connection failed"
    result.updated = _now()
    return result


def _integer(value: object) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError, OverflowError):
        return 0


def _header_number(headers: object, key: str) -> float | None:
    try:
        value = headers.get(key)
        return float(value) if value is not None else None
    except (ValueError, TypeError, AttributeError):
        return None


def _now() -> str:
    return datetime.now().strftime("%H:%M:%S")
