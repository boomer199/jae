"""Tests for Flask app factory, config overrides, DB initialization, JWT/encryption setup."""

from pathlib import Path

from cryptography.fernet import Fernet

from jae import create_app


def test_app_factory_boots() -> None:
    app = create_app({"TESTING": True, "ENABLE_SCHEDULER": False})
    assert app.testing
    assert app.config["API_TITLE"] == "JAE API"


def test_overrides_apply() -> None:
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite://", "ENABLE_SCHEDULER": False})
    assert app.config["SQLALCHEMY_DATABASE_URI"] == "sqlite://"


def test_sqlite_parent_dir_created(tmp_path: Path) -> None:
    db_path = tmp_path / "nested" / "db" / "jae.sqlite3"
    create_app({"SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_path}", "ENABLE_SCHEDULER": False})
    assert (tmp_path / "nested" / "db").is_dir()


def test_jwt_and_encryption_config_present() -> None:
    app = create_app({"TESTING": True, "ENABLE_SCHEDULER": False})
    assert app.config["JWT_SECRET_KEY"]
    assert isinstance(app.config["JWT_ACCESS_TOKEN_EXPIRES"], int)
    assert isinstance(app.config["JWT_REFRESH_TOKEN_EXPIRES"], int)
    Fernet(app.config["ENCRYPTION_KEY"])  # must be a valid Fernet key


def test_base_has_naming_convention() -> None:
    from jae.extensions import db

    assert db.metadata.naming_convention.get("uq") is not None
