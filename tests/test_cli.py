"""Tests for CLI commands — seed data and OpenAPI spec export."""

import json
from pathlib import Path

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
