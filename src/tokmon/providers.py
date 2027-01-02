from __future__ import annotations

from dataclasses import dataclass, field

from .config import ProviderConfig


@dataclass
class ProviderResult:
    name: str
    status: str = "WAIT"
    latency_ms: float | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    usage_percent: float | None = None
    updated: str = "—"
    error: str = ""
    config: ProviderConfig | None = field(default=None, repr=False)

    @property
    def tokens_per_second(self) -> float | None:
        if self.latency_ms is None or self.latency_ms <= 0 or self.completion_tokens <= 0:
            return None
        return self.completion_tokens * 1000 / self.latency_ms


def usage_percent(results: list[ProviderResult], token_budget: int) -> float | None:
    for result in reversed(results):
        if result.usage_percent is not None:
            return min(100.0, max(0.0, result.usage_percent))
    tokens = sum(item.total_tokens for item in results)
    return min(100.0, max(0.0, tokens * 100 / max(1, token_budget))) if tokens else None


def provider_usage(result: ProviderResult, default_budget: int) -> tuple[float | None, str | None]:
    if result.usage_percent is not None:
        return min(100.0, max(0.0, result.usage_percent)), "api"
    if result.total_tokens <= 0:
        return None, None
    configured_budget = result.config.token_budget if result.config else None
    budget = configured_budget if configured_budget is not None else default_budget
    return min(100.0, max(0.0, result.total_tokens * 100 / max(1, budget))), "session"
