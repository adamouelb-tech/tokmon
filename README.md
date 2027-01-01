# tokmon

**A floating desktop widget for monitoring AI API usage across macOS, Linux, and Windows, with a headless CLI for diagnostics.**

Tokmon shows provider health, request latency, completion throughput, token counts, and usage in a compact always-on-top widget. It probes configured OpenAI-compatible endpoints directly from your computer and does not send telemetry.

## Widget styles

The widget opens near the active screen's top-right corner. Drag it to move, resize it within its limits, or release it near a screen corner to snap it into place. Its position and size are saved between runs. Use the tray/menu-bar icon or right-click the widget to show or hide it, open Settings, refresh, or quit.

| Dark | Light |
| --- | --- |
| ![Dark tokmon widget](docs/widget-dark.png) | ![Light tokmon widget](docs/widget-light.png) |

| Tinted | Image |
| --- | --- |
| ![Tinted tokmon widget](docs/widget-tinted.png) | ![Image tokmon widget](docs/widget-image.png) |

Settings offers four styles: **Dark** (default), **Light**, **Tinted**, and **Image**. Tinted uses an editable hex color and selects a foreground color with WCAG AA contrast. Image accepts PNG, JPEG, or WebP and uses a cover crop with an adjustable 0–70% dark overlay (35% by default). A missing or unreadable image falls back to Dark and is reported in Settings. Set the refresh interval there (minimum 1 second). Changes are previewed live and applied only when saved; Cancel discards them.

## Install and run

Python 3.11 or newer is required. Install tokmon and its Qt 6 widget dependency:

```sh
python -m pip install ".[gui]"
tokmon-widget
```

`python -m pip install .` installs the same dependency. `tokmon` remains available as a command-line diagnostic:

```sh
tokmon --once
tokmon --json
```

Use the system tray/menu-bar menu to access Settings even when the widget is hidden. If no providers are configured, the widget displays that state and offers a shortcut to Settings.

## Provider configuration

Provider definitions stay in the existing TOML file; widget appearance and geometry are stored separately. Copy `tokmon.example.toml` to `$XDG_CONFIG_HOME/tokmon/config.toml` or `~/.config/tokmon/config.toml` and edit the providers. `TOKMON_CONFIG` or the `--config PATH` option overrides that path. The `tokmon-widget` command also accepts `--config PATH`.

```toml
[[providers]]
name = "OpenAI"
base_url = "https://api.openai.com/v1"
model = "gpt-4o-mini"
api_key_env = "OPENAI_API_KEY"

[[providers]]
name = "Ollama"
base_url = "http://localhost:11434/v1"
model = "llama3.2"
```

Set keys only in environment variables, for example `export OPENAI_API_KEY="..."`. A missing configured key is reported as `NO_KEY` without sending a request. Widget settings are saved to `$XDG_CONFIG_HOME/tokmon/widget.json` (or `~/.config/tokmon/widget.json`) and include style, tint, image, overlay, refresh interval, position, and dimensions. Defaults are used if this file is missing or invalid.

## CLI

The existing `tokmon` command remains a terminal dashboard when run interactively and supports diagnostic output for scripts:

```sh
tokmon --once
tokmon --json
tokmon --config ./providers.toml --once
```

`--interval` controls dashboard refresh cadence (default 5 seconds, minimum 1); `--timeout` sets the per-provider timeout (default 10 seconds). Each probe sends a fixed one-token `ping` request and may consume about one token per provider. Providers are probed concurrently. Statuses include `OK`, `AUTH`, `RATE`, `TIMEOUT`, `ERROR`, and `NO_KEY`.

## Security and privacy

Tokmon has no telemetry and does not persist provider responses. It sends a minimal request to each configured endpoint. API keys are read only from named environment variables and are never displayed or written to disk. Protect your configuration and environment as you would any application that accesses your API accounts.

## License

MIT. See [LICENSE](LICENSE).
