from pathlib import Path

from jae import create_app


def test_app_factory_boots() -> None:
    app = create_app({"TESTING": True})
    assert app.testing
    assert app.config["API_TITLE"] == "JAE API"


def test_overrides_apply() -> None:
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite://"})
    assert app.config["SQLALCHEMY_DATABASE_URI"] == "sqlite://"


def test_sqlite_parent_dir_created(tmp_path: Path) -> None:
    db_path = tmp_path / "nested" / "db" / "jae.sqlite3"
    create_app({"SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_path}"})
    assert (tmp_path / "nested" / "db").is_dir()
