from __future__ import annotations

import argparse
import concurrent.futures
import sys
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from .config import AppConfig, load_config
from .persistence import WidgetConfig, load_widget_config, save_widget_config, widget_config_path
from .probe import probe
from .settings_window import SettingsWindow
from .widget import UsageWidget


class RefreshSignals(QObject):
    finished = Signal(object)
    failed = Signal(str)


class RefreshTask(QRunnable):
    def __init__(self, providers, timeout: float):
        super().__init__()
        self.providers = providers
        self.timeout = timeout
        self.signals = RefreshSignals()

    def run(self) -> None:
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(self.providers))) as executor:
                futures = [executor.submit(probe, provider, self.timeout) for provider in self.providers]
                results = [future.result() for future in futures]
            self.signals.finished.emit(results)
        except Exception as exc:
            self.signals.failed.emit(f"Provider refresh failed: {exc}")


def _app_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tokmon-widget", description="Floating desktop monitor for AI API usage.")
    parser.add_argument("--config", metavar="PATH", help="provider TOML configuration path")
    parser.add_argument("--timeout", type=float, default=10.0, help="per-provider request timeout in seconds")
    return parser


def _tray_icon() -> QIcon:
    pixmap = QPixmap(64, 64)
    pixmap.fill(QColor(0, 0, 0, 0))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QColor("#70b7ff"))
    painter.setBrush(QColor("#1c1c1e"))
    painter.drawEllipse(5, 5, 54, 54)
    painter.setPen(QColor("#70b7ff"))
    painter.drawArc(14, 14, 36, 36, 90 * 16, -230 * 16)
    painter.end()
    return QIcon(pixmap)


class TokmonApplication:
    def __init__(self, app: QApplication, provider_config: AppConfig, timeout: float):
        self.app = app
        self.provider_config = provider_config
        self.timeout = timeout
        self.widget_path = widget_config_path()
        self.widget_config = load_widget_config(self.widget_path)
        self.thread_pool = QThreadPool()
        self.thread_pool.setMaxThreadCount(1)
        self.refresh_in_progress = False
        self.settings_window: SettingsWindow | None = None
        self.widget = UsageWidget(self.widget_config)
        self.widget.token_budget = provider_config.ui.token_budget
        self.widget.refresh_requested.connect(self.refresh_now)
        self.widget.settings_requested.connect(self.open_settings)
        self.widget.context_menu_requested.connect(self.show_menu)
        self.widget.geometry_changed.connect(self.persist_geometry)

        self.timer = QTimer()
        self.timer.timeout.connect(self.refresh_now)
        self.timer.start(max(1, self.widget_config.interval_seconds) * 1000)

        self.tray = QSystemTrayIcon(_tray_icon(), app)
        self.tray.setToolTip("Tokmon — AI API usage")
        self.menu = QMenu()
        self.visibility_action = QAction("Hide Widget", self.menu)
        self.visibility_action.triggered.connect(self.toggle_widget)
        self.menu.addAction(self.visibility_action)
        settings_action = QAction("Settings…", self.menu)
        settings_action.triggered.connect(self.open_settings)
        self.menu.addAction(settings_action)
        refresh_action = QAction("Refresh Now", self.menu)
        refresh_action.triggered.connect(self.refresh_now)
        self.menu.addAction(refresh_action)
        self.menu.addSeparator()
        quit_action = QAction("Quit", self.menu)
        quit_action.triggered.connect(self.app.quit)
        self.menu.addAction(quit_action)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self._tray_activated)
        self.tray.show()
        self.widget.show()
        self.refresh_now()
        self.app.aboutToQuit.connect(self.shutdown)

    def toggle_widget(self) -> None:
        if self.widget.isVisible():
            self.widget.hide()
            self.visibility_action.setText("Show Widget")
        else:
            self.widget.show()
            self.widget.raise_()
            self.visibility_action.setText("Hide Widget")

    def show_menu(self, global_position) -> None:
        self.visibility_action.setText("Hide Widget" if self.widget.isVisible() else "Show Widget")
        self.menu.popup(global_position)

    def _tray_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.toggle_widget()

    def refresh_now(self) -> None:
        if self.refresh_in_progress:
            return
        self.refresh_in_progress = True
        self.widget.set_refreshing(True)
        task = RefreshTask(self.provider_config.providers, self.timeout)
        task.signals.finished.connect(self._refresh_finished)
        task.signals.failed.connect(self._refresh_failed)
        self.thread_pool.start(task)

    def _refresh_finished(self, results) -> None:
        self.refresh_in_progress = False
        self.widget.set_results(results, self.provider_config.ui.token_budget)

    def _refresh_failed(self, message: str) -> None:
        self.refresh_in_progress = False
        self.widget.set_refreshing(False)
        print(f"tokmon-widget: {message}", file=sys.stderr)

    def open_settings(self) -> None:
        if self.settings_window is not None and self.settings_window.isVisible():
            self.settings_window.raise_()
            self.settings_window.activateWindow()
            return
        self.settings_window = SettingsWindow(
            self.widget_config,
            provider_configs=self.provider_config.providers,
            default_budget=self.provider_config.ui.token_budget,
        )
        self.settings_window.config_saved.connect(self._settings_saved)
        self.settings_window.finished.connect(self._settings_closed)
        self.settings_window.show()

    def _settings_saved(self, config: WidgetConfig) -> None:
        try:
            save_widget_config(config, self.widget_path)
        except OSError as exc:
            if self.settings_window is not None:
                self.settings_window.save_error = str(exc)
            QMessageBox.critical(self.settings_window, "Settings could not be saved", str(exc))
            return
        self.widget_config = config
        self.widget.apply_config(config)
        self.timer.setInterval(max(1, config.interval_seconds) * 1000)
        self.timer.start()

    def _settings_closed(self, _result: int) -> None:
        self.settings_window = None

    def persist_geometry(self, x: int, y: int, width: int, height: int) -> None:
        config = replace(self.widget_config, x=x, y=y, width=width, height=height)
        if config == self.widget_config:
            return
        self.widget_config = config
        try:
            save_widget_config(config, self.widget_path)
        except OSError as exc:
            print(f"tokmon-widget: could not persist window geometry: {exc}", file=sys.stderr)

    def shutdown(self) -> None:
        self.timer.stop()
        self.widget._emit_geometry()
        self.tray.hide()
        self.thread_pool.waitForDone(-1)


def main(argv: list[str] | None = None) -> int:
    args = _app_parser().parse_args(argv)
    if args.timeout <= 0:
        _app_parser().error("--timeout must be positive")
    try:
        provider_config = load_config(args.config)
    except (OSError, ValueError) as exc:
        print(f"tokmon-widget: could not load provider configuration: {exc}", file=sys.stderr)
        provider_config = AppConfig(path=Path(args.config).expanduser() if args.config else None)
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Tokmon")
    app.setQuitOnLastWindowClosed(False)
    TokmonApplication(app, provider_config, args.timeout)
    return app.exec()
