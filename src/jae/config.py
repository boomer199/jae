"""Env-driven Flask config loader — every setting has a local-dev default."""

import os
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]

_DEV_ONLY_JWT_SECRET_KEY = "dev-only-not-secret-jwt"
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
        # Off under pytest/CLI (see tests/conftest.py's app fixture override); the
        # dev/prod default is on -- Phase 5a's in-process APScheduler tick.
        "ENABLE_SCHEDULER": os.environ.get("ENABLE_SCHEDULER", "1") == "1",
        # Caps the whole request body Werkzeug will read before raising 413 -- mainly guards
        # the unauthenticated POST /api/email/inbound (see also EmailInboundSchema's per-field
        # validate.Length caps, which return a 422 well below this) and Phase 7's résumé/cover
        # letter DOCX uploads, which need headroom above the email cap.
        "MAX_CONTENT_LENGTH": int(os.environ.get("MAX_CONTENT_LENGTH", str(10 * 1024 * 1024))),
        # Scheduler tick intervals -- the hourly global-discovery crawl and the IMAP email-poll
        # tick. The notify tick's base granularity is a fixed 15 min (the actual per-user cadence
        # is NotificationSettings.notify_interval_minutes, checked against it in _notify_tick).
        "GLOBAL_DISCOVERY_MINUTES": int(os.environ.get("GLOBAL_DISCOVERY_MINUTES", "60")),
        "EMAIL_POLL_MINUTES": int(os.environ.get("EMAIL_POLL_MINUTES", "5")),
        # Socket timeout (connect + each read/write) for the IMAP4_SSL client -- without it, a
        # black-holed host or wrong port blocks forever, and since _email_poll_tick holds the
        # shared scheduler _tick_lock across mailbox._connect, a single hung mailbox host would
        # wedge every scheduler tick indefinitely.
        "IMAP_TIMEOUT_SECONDS": int(os.environ.get("IMAP_TIMEOUT_SECONDS", "20")),
        # Google OAuth sign-in (Authlib). The feature is OFF unless both id+secret are set:
        # /api/auth/google/* then 404s. Redirect URI is https://jae.evilliger.dev/api/auth/
        # google/callback in prod; the localhost default lets a dev consent flow round-trip.
        "GOOGLE_CLIENT_ID": os.environ.get("GOOGLE_CLIENT_ID", ""),
        "GOOGLE_CLIENT_SECRET": os.environ.get("GOOGLE_CLIENT_SECRET", ""),
        "GOOGLE_REDIRECT_URI": os.environ.get(
            "GOOGLE_REDIRECT_URI", "http://localhost:5001/api/auth/google/callback"
        ),
        # Where the SPA lives -- used to build verify/reset email links and the post-OAuth
        # redirect that hands JWTs back to the browser (via URL fragment, never a query/log).
        "FRONTEND_BASE_URL": os.environ.get("FRONTEND_BASE_URL", "http://localhost:4200"),
        # AWS SES transactional email. Email sending is OFF (logged + skipped, never a network
        # call) unless SES_SENDER is set -- so the whole test suite never touches SES.
        "SES_SENDER": os.environ.get("SES_SENDER", ""),
        "SES_REGION": os.environ.get("SES_REGION", "us-east-1"),
        # Signed-token lifetimes (itsdangerous, SECRET_KEY-derived): verify links last a day,
        # password-reset links an hour.
        "EMAIL_VERIFY_MAX_AGE": int(os.environ.get("EMAIL_VERIFY_MAX_AGE", str(24 * 3600))),
        "PASSWORD_RESET_MAX_AGE": int(os.environ.get("PASSWORD_RESET_MAX_AGE", str(3600))),
    }
