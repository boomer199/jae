"""JAE package root — exposes `create_app`, the Flask application factory.

Wires config, logging, DB/JWT/migration extensions, and API blueprints together.
"""

from pathlib import Path
from typing import Any

import structlog
from flask import Flask, Response, request

from jae.config import load_config
from jae.logging import configure_logging

__version__ = "0.1.0"


def create_app(config_overrides: dict[str, Any] | None = None) -> Flask:
    app = Flask(__name__)
    app.config.update(load_config())
    if config_overrides:
        app.config.update(config_overrides)
    uri = str(app.config["SQLALCHEMY_DATABASE_URI"])
    if uri.startswith("sqlite:///"):
        Path(uri.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    configure_logging(str(app.config["LOG_LEVEL"]))

    from jae.extensions import db, migrate

    db.init_app(app)
    migrate.init_app(app, db)
    from jae.extensions import jwt

    jwt.init_app(app)
    from jae.api import register_blueprints
    from jae.core import models  # noqa: F401  (populate metadata for autogenerate)
    from jae.extensions import api
    from jae.scoring import dimensions  # noqa: F401  (populate the dimension registry)
    from jae.scraping import adapters  # noqa: F401  (populate the source-type registry)

    api.init_app(app)
    register_blueprints(api)

    # Google OAuth lives on a plain (non-smorest) blueprint: its routes issue redirects, not JSON,
    # so they stay out of the OpenAPI contract; the SPA reaches them by a plain <a href> link.
    from jae.api.google_auth import bp as google_bp
    from jae.api.google_auth import init_google_oauth

    init_google_oauth(app)
    app.register_blueprint(google_bp)

    from jae.cli import register_cli

    register_cli(app)

    @app.after_request
    def _log_request(response: Response) -> Response:
        structlog.get_logger("jae.request").info(
            "request", method=request.method, path=request.path, status=response.status_code
        )
        return response

    from jae.scheduler import init_scheduler

    init_scheduler(app)

    return app
