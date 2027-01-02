from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class ProviderConfig:
    name: str
    base_url: str
    model: str
    api_key_env: str = ""
    token_budget: int | None = None


@dataclass(frozen=True)
class UIConfig:
    style: str = "glass"
    accent: str = "#1e88e5"
    background_image: str = ""
    token_budget: int = 100000


@dataclass(frozen=True)
class AppConfig:
    providers: list[ProviderConfig] = field(default_factory=list)
    ui: UIConfig = field(default_factory=UIConfig)
    path: Path | None = None


def default_config_path(environ: dict[str, str] | None = None) -> Path:
    env = os.environ if environ is None else environ
    root = Path(env.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return root / "tokmon" / "config.toml"


def resolve_config_path(explicit: str | None = None, environ: dict[str, str] | None = None) -> Path:
    env = os.environ if environ is None else environ
    if explicit:
        return Path(explicit).expanduser()
    if env.get("TOKMON_CONFIG"):
        return Path(env["TOKMON_CONFIG"]).expanduser()
    return default_config_path(env)


def load_config(path: str | Path | None = None, environ: dict[str, str] | None = None) -> AppConfig:
    resolved = resolve_config_path(str(path) if path is not None else None, environ)
    try:
        with resolved.open("rb") as stream:
            data = tomllib.load(stream)
    except FileNotFoundError:
        return AppConfig(path=resolved)
    raw_providers = data.get("providers", [])
    if not isinstance(raw_providers, list):
        raise ValueError("'providers' must be an array of tables")
    providers = []
    for index, item in enumerate(raw_providers):
        if not isinstance(item, dict):
            raise ValueError(f"provider {index + 1} must be a table")
        try:
            name, url, model = (str(item[key]).strip() for key in ("name", "base_url", "model"))
        except KeyError as exc:
            raise ValueError(f"provider {index + 1} is missing {exc.args[0]}") from exc
        if not name or not url or not model:
            raise ValueError(f"provider {index + 1} name, base_url, and model cannot be empty")
        token_budget = item.get("token_budget")
        if token_budget is not None and (
            isinstance(token_budget, bool) or not isinstance(token_budget, int) or token_budget <= 0
        ):
            raise ValueError(f"provider {index + 1} token_budget must be a positive integer")
        providers.append(
            ProviderConfig(name, url.rstrip("/"), model, str(item.get("api_key_env", "")).strip(), token_budget)
        )
    raw_ui = data.get("ui", {})
    if not isinstance(raw_ui, dict):
        raise ValueError("'ui' must be a table")
    ui = UIConfig(
        style=str(raw_ui.get("style", "glass")),
        accent=str(raw_ui.get("accent", "#1e88e5")),
        background_image=str(raw_ui.get("background_image", "")),
        token_budget=max(1, int(raw_ui.get("token_budget", 100000))),
    )
    if ui.style not in {"solid", "glass", "image"}:
        raise ValueError("ui.style must be solid, glass, or image")
    if len(ui.accent) != 7 or not ui.accent.startswith("#"):
        raise ValueError("ui.accent must be a #RRGGBB color")
    try:
        int(ui.accent[1:], 16)
    except ValueError as exc:
        raise ValueError("ui.accent must be a #RRGGBB color") from exc
    return AppConfig(providers, ui, resolved)
