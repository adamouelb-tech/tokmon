from __future__ import annotations

import contextlib
import io
import json
import os
import struct
import sys
import tempfile
import threading
import time
import unittest
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tokmon.cli import _parser, main, resolve_ui
from tokmon.config import AppConfig, ProviderConfig, UIConfig, load_config, resolve_config_path
from tokmon.image import decode_png
from tokmon.probe import probe
from tokmon.providers import ProviderResult, provider_usage, usage_percent
from tokmon.render import display_width, json_report, render_dashboard, table_lines
from tokmon.theme import color_enabled
from tokmon.ui import image_warning


class FakeHandler(BaseHTTPRequestHandler):
    state: dict = {}

    def log_message(self, _format, *_args):
        pass

    def do_POST(self):
        self.state["calls"] = self.state.get("calls", 0) + 1
        self.state["body"] = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        if self.state.get("delay"):
            time.sleep(self.state["delay"])
        body = self.state.get("body_response", b'{"usage":{"prompt_tokens":12,"completion_tokens":4,"total_tokens":16}}')
        self.send_response(self.state.get("status", 200))
        if self.state.get("rate_headers"):
            self.send_header("x-ratelimit-remaining-tokens", str(self.state["remaining"]))
            self.send_header("x-ratelimit-limit-tokens", str(self.state["limit"]))
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass


class ProbeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = f"http://127.0.0.1:{cls.server.server_port}/v1"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=1)

    def setUp(self):
        FakeHandler.state = {}

    def provider(self, key_env=""):
        return ProviderConfig("Fake", self.url, "unit-model", key_env)

    def test_success_usage_and_openai_payload(self):
        FakeHandler.state.update(rate_headers=True, remaining=36, limit=100)
        result = probe(self.provider(), timeout=1)
        self.assertEqual(result.status, "OK")
        self.assertEqual((result.prompt_tokens, result.completion_tokens, result.total_tokens), (12, 4, 16))
        self.assertAlmostEqual(result.usage_percent, 64)
        self.assertGreater(result.latency_ms, 0)
        request = json.loads(FakeHandler.state["body"])
        self.assertEqual(request["model"], "unit-model")
        self.assertEqual(request["messages"], [{"role": "user", "content": "ping"}])
        self.assertEqual((request["max_tokens"], request["stream"]), (1, False))

    def test_http_statuses_auth_rate_and_server_error(self):
        for status, expected in ((401, "AUTH"), (403, "AUTH"), (429, "RATE"), (500, "ERROR")):
            with self.subTest(status=status):
                FakeHandler.state["status"] = status
                self.assertEqual(probe(self.provider(), timeout=1).status, expected)

    def test_timeout_invalid_json_and_missing_usage(self):
        FakeHandler.state.update(delay=0.15)
        self.assertEqual(probe(self.provider(), timeout=0.02).status, "TIMEOUT")
        FakeHandler.state.clear()
        FakeHandler.state["body_response"] = b"not-json"
        invalid = probe(self.provider(), timeout=1)
        self.assertEqual((invalid.status, invalid.error), ("ERROR", "invalid JSON response"))
        FakeHandler.state["body_response"] = b'{"choices":[]}'
        no_usage = probe(self.provider(), timeout=1)
        self.assertEqual(no_usage.status, "OK")
        self.assertEqual(no_usage.total_tokens, 0)
        self.assertIsNone(no_usage.tokens_per_second)

    def test_missing_key_skips_request_and_does_not_expose_secret(self):
        result = probe(self.provider("TOKMON_TEST_KEY"), environ={"TOKMON_TEST_KEY": ""})
        self.assertEqual(result.status, "NO_KEY")
        self.assertEqual(FakeHandler.state.get("calls", 0), 0)
        FakeHandler.state["status"] = 401
        result = probe(self.provider(), environ={"": "never-display-this"})
        self.assertNotIn("never-display-this", result.error)


class ConfigTests(unittest.TestCase):
    def test_parse_config_and_path_precedence(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            xdg = root / "xdg"
            xdg_path = xdg / "tokmon" / "config.toml"
            env_path = root / "from-env.toml"
            explicit = root / "explicit.toml"
            for path, model in ((xdg_path, "xdg"), (env_path, "env"), (explicit, "explicit")):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(
                    f'[[providers]]\nname="Test"\nbase_url="http://localhost/v1/"\nmodel="{model}"\n'
                    '[ui]\nstyle="solid"\naccent="#abcdef"\ntoken_budget=64\n'
                )
            environ = {"XDG_CONFIG_HOME": str(xdg), "TOKMON_CONFIG": str(env_path)}
            self.assertEqual(resolve_config_path(environ=environ), env_path)
            self.assertEqual(resolve_config_path(str(explicit), environ), explicit)
            config = load_config(env_path, environ)
            self.assertEqual(config.providers[0].model, "env")
            self.assertEqual(config.providers[0].base_url, "http://localhost/v1")
            self.assertEqual((config.ui.style, config.ui.accent, config.ui.token_budget), ("solid", "#abcdef", 64))

    def test_provider_budgets_are_validated_and_optional(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "providers.toml"
            path.write_text(
                '[ui]\ntoken_budget=800\n'
                '[[providers]]\nname="Fallback"\nbase_url="http://localhost/v1"\nmodel="m"\n'
                '[[providers]]\nname="Custom"\nbase_url="http://localhost/v1"\nmodel="m"\ntoken_budget=200\n',
                encoding="utf-8",
            )
            config = load_config(path)
            self.assertIsNone(config.providers[0].token_budget)
            self.assertEqual(config.providers[1].token_budget, 200)
            self.assertEqual(config.ui.token_budget, 800)
            fallback_result = ProviderResult("Fallback", total_tokens=200, config=config.providers[0])
            self.assertEqual(provider_usage(fallback_result, config.ui.token_budget), (25, "session"))
            for value in ("0", "-1", "1.5", '"100"', "true"):
                with self.subTest(value=value):
                    path.write_text(
                        f'[[providers]]\nname="Bad"\nbase_url="http://localhost/v1"\nmodel="m"\ntoken_budget={value}\n',
                        encoding="utf-8",
                    )
                    with self.assertRaisesRegex(ValueError, "token_budget must be a positive integer"):
                        load_config(path)


class ProviderUsageTests(unittest.TestCase):
    def test_api_session_fallback_independence_and_bounds(self):
        from tokmon.config import ProviderConfig

        one = ProviderResult("one", total_tokens=200, config=ProviderConfig("one", "url", "m", token_budget=1000))
        two = ProviderResult("two", total_tokens=500, config=ProviderConfig("two", "url", "m", token_budget=2000))
        api = ProviderResult("api", usage_percent=64, total_tokens=200)
        no_usage = ProviderResult("empty")
        self.assertEqual(provider_usage(api, 100), (64, "api"))
        self.assertEqual(provider_usage(one, 100), (20, "session"))
        self.assertEqual(provider_usage(two, 100), (25, "session"))
        self.assertEqual(provider_usage(no_usage, 0), (None, None))
        self.assertEqual(provider_usage(ProviderResult("zero", usage_percent=-5), 10), (0, "api"))
        self.assertEqual(provider_usage(ProviderResult("full", usage_percent=150), 10), (100, "api"))
        self.assertEqual(provider_usage(ProviderResult("default", total_tokens=25), 0), (100, "session"))


def _chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)


def _tiny_png(color_type=2) -> bytes:
    pixel = bytes((20, 40, 60)) if color_type == 2 else bytes((20, 40, 60, 255))
    header = struct.pack(">IIBBBBB", 1, 1, 8, color_type, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", header) + _chunk(b"IDAT", zlib.compress(b"\x00" + pixel)) + _chunk(b"IEND", b"")


class RenderAndImageTests(unittest.TestCase):
    def test_png_rgb_and_rgba_decode(self):
        self.assertEqual(decode_png(_tiny_png()), (1, 1, [(20, 40, 60)]))
        self.assertEqual(decode_png(_tiny_png(6)), (1, 1, [(20, 40, 60)]))
        with self.assertRaises(ValueError):
            decode_png(b"bad")

    def test_card_fits_requested_terminal_sizes_and_styles(self):
        results = [ProviderResult("a-long-provider-name-that-will-truncate", "OK", 123.4, 8, 4, 12, updated="12:00:00")]
        for width, height in ((80, 24), (120, 40)):
            for style in ("solid", "glass", "image"):
                with self.subTest(width=width, height=height, style=style):
                    output = render_dashboard(results, width, height, style, "#1e88e5", 100, color=False)
                    lines = output.splitlines()
                    self.assertLessEqual(len(lines), height)
                    self.assertTrue(all(display_width(line) <= width for line in lines))
                    self.assertIn("Usage", output)
                    self.assertIn("OK", output)
        narrow = render_dashboard(results, 20, 10, color=False)
        self.assertTrue(all(display_width(line) <= 20 for line in narrow.splitlines()))
        with patch.dict(os.environ, {"COLORTERM": ""}):
            colored = render_dashboard(results, 80, 24, "solid", color=True)
            self.assertNotIn("\x1b[48;2", colored)
            self.assertTrue(all(display_width(line) <= 80 for line in colored.splitlines()))

    def test_usage_percent_bounds_and_no_data(self):
        self.assertIsNone(usage_percent([], 100))
        for percentage in (0, 64, 100, -20, 140):
            with self.subTest(percentage=percentage):
                result = ProviderResult("p", usage_percent=percentage)
                expected = min(100, max(0, percentage))
                self.assertEqual(usage_percent([result], 100), expected)
        self.assertEqual(usage_percent([ProviderResult("p", total_tokens=64)], 100), 64)

    def test_no_color_table_and_json_report(self):
        result = ProviderResult("p", "NO_KEY")
        self.assertNotIn("\x1b", "\n".join(table_lines([result], color=False)))
        self.assertFalse(color_enabled({"NO_COLOR": ""}))
        report = json.loads(json_report([ProviderResult("p", total_tokens=64)], 100))
        self.assertEqual(report["usage_percent"], 64)
        self.assertEqual(report["providers"][0]["name"], "p")

    def test_image_fallbacks_and_flag_overrides(self):
        env = {"COLORTERM": "truecolor"}
        with tempfile.TemporaryDirectory() as temp:
            unsupported = Path(temp) / "not.png"
            unsupported.write_bytes(b"not png")
            self.assertIn("Image unavailable", image_warning("image", str(unsupported), env))
            self.assertIn("Image unavailable", image_warning("image", str(unsupported.with_name("missing.png")), env))
            unsupported.write_bytes(_tiny_png(color_type=3))
            self.assertIn("Image unavailable", image_warning("image", str(unsupported), env))
            valid = Path(temp) / "valid.png"
            valid.write_bytes(_tiny_png())
            config = AppConfig(ui=UIConfig(style="glass", accent="#111111", background_image="", token_budget=10))
            args = _parser().parse_args(["--style", "image", "--accent", "#abcdef", "--image", str(valid)])
            self.assertEqual(resolve_ui(config, args), ("image", "#abcdef", str(valid)))
        self.assertIn("COLORTERM", image_warning("image", "missing.png", {}))

    def test_table_truncates_provider_without_exceeding_width(self):
        rows = table_lines([ProviderResult("provider-name-longer-than-column", "ERROR")], width=72)
        self.assertTrue(all(display_width(row) <= 72 for row in rows))
        self.assertIn("provider-name-l", rows[1])


class CliTests(ProbeTests):
    def test_cli_once_json_and_no_config(self):
        with tempfile.TemporaryDirectory() as temp:
            config_file = Path(temp) / "config.toml"
            config_file.write_text(
                f'[[providers]]\nname="Fake"\nbase_url="{self.url}"\nmodel="unit"\n'
            )
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(main(["--config", str(config_file), "--once"]), 0)
            self.assertIn("Fake", output.getvalue())
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(main(["--config", str(config_file), "--style", "glass", "--accent", "#abcdef", "--json"]), 0)
            parsed = json.loads(output.getvalue())
            self.assertEqual(parsed["providers"][0]["status"], "OK")
            image = Path(temp) / "background.png"
            image.write_bytes(_tiny_png())
            for style in ("solid", "glass", "image"):
                with self.subTest(style=style):
                    output = io.StringIO()
                    flags = ["--config", str(config_file), "--once", "--style", style]
                    if style == "image":
                        flags.extend(("--image", str(image)))
                    with contextlib.redirect_stdout(output):
                        self.assertEqual(main(flags), 0)
                    self.assertIn("Fake", output.getvalue())
        output = io.StringIO()
        with patch.dict(os.environ, {"TERM": "dumb"}), contextlib.redirect_stdout(output):
            self.assertEqual(main(["--json"]), 0)
        self.assertEqual(json.loads(output.getvalue())["providers"], [])


if __name__ == "__main__":
    unittest.main()
