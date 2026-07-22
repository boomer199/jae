"""Pytest fixtures — app factory with test DB, client for endpoint testing."""

from pathlib import Path

import pytest
from flask import Flask
from flask.testing import FlaskClient
from flask_migrate import upgrade

from jae import create_app


@pytest.fixture()
def app(tmp_path: Path) -> Flask:
    app = create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'test.sqlite3'}",
            # The scheduler must never run under pytest: no background threads, no real
            # timers, no chance of a scheduled batch racing a test's own DB session.
            "ENABLE_SCHEDULER": False,
        }
    )
    with app.app_context():
        upgrade()
    return app


@pytest.fixture()
def client(app: Flask) -> FlaskClient:
    return app.test_client()
