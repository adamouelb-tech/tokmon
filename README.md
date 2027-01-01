# tokmon

**Minimal terminal monitor for AI APIs: latency, tokens/s, token usage, and health for OpenAI-compatible models and local LLMs, with zero runtime dependencies.**

tokmon makes it easy to compare provider availability, latency, throughput, and session token use without a hosted dashboard or telemetry.

## Demo

```text
$ tokmon --once
Provider            Status   Latency    tok/s     Tokens     Last update
OpenAI              OK       284 ms     3.5       48         12:45:06
Ollama              OK       72 ms      13.9      31         12:45:06
```

Run `tokmon` in a terminal to see the central Usage card, rounded frame, dotted dark canvas, live provider table, and session totals. The `solid` style uses the accent as a strong card surface; `glass` uses a subdued translucent-color simulation; `image` paints a PNG behind the card with half-height truecolor cells. Glass is a terminal color simulation, not real blur or alpha compositing.

## Install

From this directory, choose one:

```sh
pipx install .
uv tool install .
python -m pip install .
```

Python 3.11 or newer is required. Runtime code uses only the standard library.

## Quick start

Copy `tokmon.example.toml` to `$XDG_CONFIG_HOME/tokmon/config.toml` (or `~/.config/tokmon/config.toml`) and set the environment variables for providers that need keys:

```sh
export OPENAI_API_KEY="..."
tokmon
tokmon --once
tokmon --json
```

The sample includes OpenAI, Gemini's OpenAI-compatible endpoint, Ollama, and LM Studio. Local endpoints need no API key. A missing or empty configured key marks that provider `NO_KEY` without sending a request.

## Customize

The `[ui]` table accepts `style = "solid" | "glass" | "image"`, `accent = "#RRGGBB"`, `background_image = "/path/to/image.png"`, and `token_budget = 100000`. CLI `--style`, `--accent`, and `--image` override those values. Press `t` in the dashboard to cycle styles; image appears in the cycle when an image path is configured.

An image must be a non-interlaced, 8-bit RGB or RGBA PNG. It is decoded with the standard library and resampled to terminal size. Without `COLORTERM=truecolor` (or `24bit`), or if the image is missing or unsupported, tokmon falls back to glass and displays a short warning. With no truecolor support, ordinary styles use a 16-color terminal fallback; setting `NO_COLOR` disables ANSI color.

## Flags

| Flag | Description |
| --- | --- |
| `--config PATH` | Read a particular TOML configuration file |
| `--interval N` | Dashboard refresh interval in seconds (default 5, minimum 1) |
| `--timeout N` | Per-provider request timeout in seconds (default 10) |
| `--style solid\|glass\|image` | Override the configured style |
| `--accent "#RRGGBB"` | Override the accent color |
| `--image PATH` | Override the configured background PNG |
| `--once` | Probe once and print a compact table |
| `--json` | Probe once and print a JSON report |
| `--version` | Print the installed version |
| `--help` | Show help |

`--config` takes precedence over `TOKMON_CONFIG`, which takes precedence over `$XDG_CONFIG_HOME/tokmon/config.toml` (default `~/.config/tokmon/config.toml`). Each `[[providers]]` entry requires `name`, `base_url`, and `model`; optional `api_key_env` names the environment variable containing the key. Keys themselves belong only in the environment, never in the TOML file.

## Provider behavior and limits

Every provider is probed with `POST {base_url}/chat/completions`, a `ping` user message, `max_tokens = 1`, and `stream = false`. tokmon reports total request latency, returned prompt/completion/total usage when present, and completion tokens divided by request latency for tok/s. The Usage percentage uses the latest token rate-limit headers when available; otherwise it is session tokens divided by the configured token budget, capped at 100%. With neither source of usage, it displays `—`.

Each probe may generate about one completion token and counts against your provider's rate limit. Error states are `AUTH` (401/403), `RATE` (429), `TIMEOUT`, `ERROR` (including server errors or malformed JSON), and `NO_KEY`. Requests run concurrently so an unresponsive provider does not hold up the others. If no configuration exists, `--once` prints a helpful message and `--json` emits an empty provider list.

## Security and privacy

tokmon has no telemetry and does not persist provider responses. It sends only the configured model and the fixed `ping` prompt to the configured endpoint. API keys are read from named environment variables and are never included in status/error text.

## License

MIT. See [LICENSE](LICENSE).
