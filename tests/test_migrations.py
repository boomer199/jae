"""Tests for the Alembic migration chain. The shared-catalog migrations are deliberately
forward-only (a full downgrade can't reconstruct per-user job rows), so this asserts a clean
forward upgrade to the shared-catalog shape and that re-running it is a no-op -- not a
downgrade-to-base round trip."""

from pathlib import Path

from flask_migrate import upgrade
from sqlalchemy import inspect

from jae import create_app


def _has_table(name: str) -> bool:
    from jae.extensions import db

    return inspect(db.engine).has_table(name)


def test_migration_upgrade_reaches_the_shared_catalog_shape(tmp_path: Path) -> None:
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
        # The catalog + per-user overlay both exist; the deleted Tier-B table is gone.
        assert _has_table("job")
        assert _has_table("job_user_state")
        assert not _has_table("schedule_settings")
        # Re-running the head migration is an idempotent no-op (already at head).
        upgrade()
        assert _has_table("app_meta")
