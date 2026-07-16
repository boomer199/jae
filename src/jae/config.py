import os
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]


def load_config() -> dict[str, object]:
    """Env-driven config; every value has a local-dev default."""
    return {
        "SQLALCHEMY_DATABASE_URI": os.environ.get(
            "DATABASE_URL", f"sqlite:///{_ROOT / 'instance' / 'jae.sqlite3'}"
        ),
        "SECRET_KEY": os.environ.get("SECRET_KEY", "dev-only-not-secret"),
        "LOG_LEVEL": os.environ.get("LOG_LEVEL", "INFO"),
        # required by flask-smorest
        "API_TITLE": "JAE API",
        "API_VERSION": "v1",
        "OPENAPI_VERSION": "3.0.3",
        "OPENAPI_URL_PREFIX": "/api",
    }
