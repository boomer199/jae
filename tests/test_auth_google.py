"""Tests for Google OAuth sign-in -- login redirect, callback find-or-create/link, JWT issue,
verified-marking, and the feature-off 404. The single Google network seam (_profile_from_google)
is always mocked: no live OAuth in tests."""

from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import pytest
from flask import Flask
from flask.testing import FlaskClient
from flask_migrate import upgrade

from jae import create_app

_GOOGLE_CFG = {
    "TESTING": True,
    "ENABLE_SCHEDULER": False,
    "GOOGLE_CLIENT_ID": "test-client-id",
    "GOOGLE_CLIENT_SECRET": "test-client-secret",
    "GOOGLE_REDIRECT_URI": "http://localhost:5001/api/auth/google/callback",
    "FRONTEND_BASE_URL": "http://localhost:4200",
}


@pytest.fixture()
def google_app(tmp_path: Path) -> Flask:
    app = create_app(
        {**_GOOGLE_CFG, "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'g.sqlite3'}"}
    )
    with app.app_context():
        upgrade()
    return app


@pytest.fixture()
def google_client(google_app: Flask) -> FlaskClient:
    return google_app.test_client()


def _fragment_tokens(location: str) -> dict[str, str]:
    fragment = urlsplit(location).fragment
    return {k: v[0] for k, v in parse_qs(fragment).items()}


def test_google_login_redirects_to_consent(google_client: FlaskClient) -> None:
    resp = google_client.get("/api/auth/google/login")
    assert resp.status_code == 302
    assert resp.headers["Location"].startswith("https://accounts.google.com/o/oauth2/v2/auth")


def test_google_callback_creates_verified_user_and_issues_jwt(
    google_app: Flask, google_client: FlaskClient
) -> None:
    from jae.core.models import User

    with patch(
        "jae.api.google_auth._profile_from_google", return_value=("new@example.com", "New Person")
    ):
        resp = google_client.get("/api/auth/google/callback?code=abc&state=xyz")

    assert resp.status_code == 302
    location = resp.headers["Location"]
    assert location.startswith("http://localhost:4200/auth/callback#")
    tokens = _fragment_tokens(location)
    assert tokens["access"] and tokens["refresh"]

    with google_app.app_context():
        from jae.extensions import db

        user = db.session.query(User).filter_by(email="new@example.com").one()
        assert user.email_verified is True
        assert user.display_name == "New Person"

    # The issued access token is a real, usable JWT.
    me = google_client.get("/api/auth/me", headers={"Authorization": f"Bearer {tokens['access']}"})
    assert me.status_code == 200
    assert me.get_json()["user"]["email"] == "new@example.com"


def test_google_callback_links_existing_account(
    google_app: Flask, google_client: FlaskClient
) -> None:
    from jae.core.models import User
    from jae.extensions import db

    google_client.post(
        "/api/auth/register",
        json={"email": "existing@example.com", "password": "hunter2length", "display_name": "Ex"},
    )
    with google_app.app_context():
        user = db.session.query(User).filter_by(email="existing@example.com").one()
        assert user.email_verified is False
        original_id = user.id

    with patch(
        "jae.api.google_auth._profile_from_google", return_value=("existing@example.com", "Ex G")
    ):
        resp = google_client.get("/api/auth/google/callback?code=abc")
    assert resp.status_code == 302

    with google_app.app_context():
        users = db.session.query(User).filter_by(email="existing@example.com").all()
        assert len(users) == 1  # linked, not duplicated
        assert users[0].id == original_id
        assert users[0].email_verified is True  # Google verified -> flipped on


def test_google_endpoints_404_when_disabled(client: FlaskClient) -> None:
    """The default app fixture leaves GOOGLE_CLIENT_ID unset -> the feature is cleanly off."""
    assert client.get("/api/auth/google/login").status_code == 404
    assert client.get("/api/auth/google/callback?code=x").status_code == 404
