"""Google OAuth sign-in (Authlib): /api/auth/google/login starts the consent redirect and
/callback exchanges the code, find-or-creates the User by verified Google email, and hands the
same JWT pair back to the SPA via a URL fragment. Feature is OFF (404) unless id+secret set."""

import secrets
from typing import Any
from urllib.parse import urlencode

import structlog
from authlib.integrations.flask_client import OAuth
from flask import Blueprint, abort, current_app, redirect
from werkzeug.wrappers import Response

from jae.core.security import hash_password
from jae.extensions import db

# Explicit Google endpoints (no OIDC discovery) so building the login redirect is a pure URL
# construction -- no network call, which keeps the login route testable offline.
_AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
_TOKEN_URL = "https://oauth2.googleapis.com/token"
_USERINFO_URL = "https://www.googleapis.com/oauth2/v2/userinfo"

oauth = OAuth()
bp = Blueprint("google_auth", __name__, url_prefix="/api/auth")
_log = structlog.get_logger("jae.auth.google")


def init_google_oauth(app: Any) -> None:
    """Wire Authlib to the app and register the Google client only when configured, so an
    unconfigured deploy simply has no `oauth.google` and the routes 404."""
    oauth.init_app(app)
    if app.config.get("GOOGLE_CLIENT_ID") and app.config.get("GOOGLE_CLIENT_SECRET"):
        oauth.register(
            name="google",
            client_id=app.config["GOOGLE_CLIENT_ID"],
            client_secret=app.config["GOOGLE_CLIENT_SECRET"],
            authorize_url=_AUTHORIZE_URL,
            access_token_url=_TOKEN_URL,
            userinfo_endpoint=_USERINFO_URL,
            client_kwargs={"scope": "email profile"},
        )


def _enabled() -> bool:
    return bool(current_app.config.get("GOOGLE_CLIENT_ID")) and hasattr(oauth, "google")


def _profile_from_google() -> tuple[str, str]:
    """The single network seam of the callback -- tests patch this. Exchanges the code (which
    also validates the CSRF state) and reads the Google email + display name."""
    oauth.google.authorize_access_token()
    info = oauth.google.userinfo()
    email = str(info["email"]).strip().lower()
    name = str(info.get("name") or email.split("@", 1)[0])
    return email, name


def _find_or_create_user(email: str, name: str) -> Any:
    """Link to the existing account with this email, or provision a new verified one (Google
    already verified the address). New accounts get an unusable random password hash -- the user
    can set a real password later via forgot-password."""
    from jae.api.auth import seed_new_user
    from jae.core.models import User

    user = db.session.query(User).filter_by(email=email).first()
    if user is not None:
        if not user.email_verified:
            user.email_verified = True
            db.session.commit()
        return user
    user = seed_new_user(
        email=email,
        password_hash=hash_password(secrets.token_urlsafe(32)),
        display_name=name,
        email_verified=True,
    )
    db.session.commit()
    return user


def _frontend(path: str) -> str:
    base = str(current_app.config["FRONTEND_BASE_URL"]).rstrip("/")
    return f"{base}{path}"


@bp.route("/google/login")
def google_login() -> Response:
    if not _enabled():
        abort(404, description="Google sign-in is not configured.")
    redirect_uri = str(current_app.config["GOOGLE_REDIRECT_URI"])
    return oauth.google.authorize_redirect(redirect_uri)  # type: ignore[no-any-return]


@bp.route("/google/callback")
def google_callback() -> Response:
    if not _enabled():
        abort(404, description="Google sign-in is not configured.")
    from flask_jwt_extended import create_access_token, create_refresh_token

    try:
        email, name = _profile_from_google()
    except Exception as exc:  # never leak provider internals -- bounce back to login
        _log.warning("google_oauth_failed", error=type(exc).__name__)
        return redirect(f"{_frontend('/login')}?oauth_error=1")
    user = _find_or_create_user(email, name)
    identity = str(user.id)
    # Tokens ride back in the URL fragment: never sent to a server, kept out of access logs
    # and the Referer header. The SPA's /auth/callback route reads and stores them.
    fragment = urlencode(
        {
            "access": create_access_token(identity=identity),
            "refresh": create_refresh_token(identity=identity),
        }
    )
    return redirect(f"{_frontend('/auth/callback')}#{fragment}")
