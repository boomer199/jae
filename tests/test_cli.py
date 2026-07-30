"""Tests for CLI commands — seed data, OpenAPI spec export, and the run-scheduler entrypoint."""

import json
import signal
import threading
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest
from flask import Flask


def test_seed_runs(app: Flask) -> None:
    result = app.test_cli_runner().invoke(args=["seed"])
    assert result.exit_code == 0, result.output
    assert "Phase 1" in result.output


def test_openapi_export_writes_spec(app: Flask, tmp_path: Path) -> None:
    out = tmp_path / "openapi.json"
    result = app.test_cli_runner().invoke(args=["openapi-export", str(out)])
    assert result.exit_code == 0, result.output
    spec = json.loads(out.read_text())
    assert "/api/health" in spec["paths"]


def test_openapi_export_is_deterministic(app: Flask, tmp_path: Path) -> None:
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    app.test_cli_runner().invoke(args=["openapi-export", str(a)])
    app.test_cli_runner().invoke(args=["openapi-export", str(b)])
    assert a.read_text() == b.read_text()


# ---------------------------------------------------------------------------
# `flask run-scheduler` -- the dedicated jae-scheduler process: starts the scheduler with none
# of init_scheduler's dev guards, then blocks on a stop_event released by SIGTERM/SIGINT.
# ---------------------------------------------------------------------------


class _ImmediateEvent:
    """Stands in for threading.Event() so the test doesn't actually block forever: `.wait()`
    returns immediately, recording that it was called."""

    def __init__(self) -> None:
        self.waited = False

    def set(self) -> None:
        pass

    def wait(self) -> None:
        self.waited = True


def test_run_scheduler_command_starts_the_scheduler_then_blocks(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    from jae import scheduler as scheduler_module

    start_spy = Mock()
    monkeypatch.setattr(scheduler_module, "start_scheduler", start_spy)
    fake_event = _ImmediateEvent()
    monkeypatch.setattr(threading, "Event", lambda: fake_event)
    monkeypatch.setattr(signal, "signal", lambda *a, **k: None)

    result = app.test_cli_runner().invoke(args=["run-scheduler"])

    assert result.exit_code == 0, result.output
    start_spy.assert_called_once_with(app)
    assert fake_event.waited is True


def test_run_scheduler_shutdown_handler_stops_the_scheduler_and_releases_the_block(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The SIGTERM/SIGINT handler installed by run-scheduler must call the scheduler module's
    shutdown_scheduler() and set the stop_event -- proven here by capturing the handler
    `signal.signal` was given (instead of sending a real OS signal) and invoking it directly."""
    from jae import cli as cli_module
    from jae import scheduler as scheduler_module

    handlers: dict[int, Any] = {}
    monkeypatch.setattr(signal, "signal", lambda sig, handler: handlers.__setitem__(sig, handler))
    shutdown_spy = Mock()
    monkeypatch.setattr(scheduler_module, "shutdown_scheduler", shutdown_spy)

    stop_event = threading.Event()
    cli_module._install_shutdown_handler(stop_event)

    assert signal.SIGTERM in handlers
    assert signal.SIGINT in handlers

    handlers[signal.SIGTERM](signal.SIGTERM, None)

    shutdown_spy.assert_called_once()
    assert stop_event.is_set()
