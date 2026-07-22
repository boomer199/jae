"""Tests for Alembic database migration up/down roundtrip."""

from pathlib import Path

from flask_migrate import downgrade, upgrade
from sqlalchemy import inspect

from jae import create_app


def _has_table(name: str) -> bool:
    from jae.extensions import db

    return inspect(db.engine).has_table(name)


def test_migration_round_trip(tmp_path: Path) -> None:
    app = create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'mig.sqlite3'}",
            "ENABLE_SCHEDULER": False,
        }
    )
    with app.app_context():
        upgrade()
        assert _has_table("app_meta")
        downgrade(revision="base")
        assert not _has_table("app_meta")
        upgrade()
        assert _has_table("app_meta")
