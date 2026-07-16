from jae import create_app


def test_app_factory_boots() -> None:
    app = create_app({"TESTING": True})
    assert app.testing
    assert app.config["API_TITLE"] == "JAE API"


def test_overrides_apply() -> None:
    app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite://"})
    assert app.config["SQLALCHEMY_DATABASE_URI"] == "sqlite://"
