import os
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]

# Dev-only fallback secrets. Each is independent of SECRET_KEY and of each
# other so that a leak of one (e.g. SECRET_KEY, which also signs Flask
# sessions) does not automatically compromise JWT signing or Fernet
# encryption of secrets at rest. In any non-local environment, set
# JWT_SECRET_KEY and ENCRYPTION_KEY explicitly via env vars — do not rely on
# these defaults.
_DEV_ONLY_JWT_SECRET_KEY = "dev-only-not-secret-jwt"
# A fixed, valid Fernet key. Not derived from SECRET_KEY or any other secret.
_DEV_ONLY_ENCRYPTION_KEY = "xwk9Zwt7cFssfUUOTOYrgbhDzDQfTPQFOOmwgagluiA="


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
        "JWT_SECRET_KEY": os.environ.get("JWT_SECRET_KEY", _DEV_ONLY_JWT_SECRET_KEY),
        "JWT_ACCESS_TOKEN_EXPIRES": int(os.environ.get("JWT_ACCESS_MINUTES", "15")) * 60,
        "JWT_REFRESH_TOKEN_EXPIRES": int(os.environ.get("JWT_REFRESH_DAYS", "30")) * 86400,
        "ENCRYPTION_KEY": os.environ.get("ENCRYPTION_KEY", _DEV_ONLY_ENCRYPTION_KEY),
    }
