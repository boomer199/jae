"""Tests for email verification + password reset -- register mints a verify token and calls the
(mocked) SES sender; verify consumes valid tokens and rejects tampered/expired ones; reset stays
enumeration-safe (always 200) and rotates the password. No real SES/email: the sender is mocked."""

from pathlib import Path
from unittest.mock import patch

from flask import Flask
from flask.testing import FlaskClient
from flask_migrate import upgrade
from sqlalchemy import text

from jae import create_app


def _register(client: FlaskClient, email: str = "u@example.com", password: str = "hunter2length"):
    return client.post(
        "/api/auth/register",
        json={"email": email, "password": password, "display_name": "U"},
    )


def test_register_mints_verify_token_and_calls_sender(client: FlaskClient) -> None:
    with patch("jae.api.auth.send_verification_email") as mock_send:
        resp = _register(client)
    assert resp.status_code == 201
    # New password signups start unverified.
    assert resp.get_json()["user"]["email_verified"] is False
    mock_send.assert_called_once()
    to_addr, token = mock_send.call_args.args
    assert to_addr == "u@example.com"
    assert isinstance(token, str) and token

    # The minted token is real: it verifies the freshly-created account end to end.
    verify = client.get(f"/api/auth/verify-email?token={token}")
    assert verify.status_code == 200
    assert verify.get_json()["email_verified"] is True


def test_resend_verification_sends_when_unverified_and_noops_when_verified(
    client: FlaskClient,
) -> None:
    with patch("jae.api.auth.send_verification_email"):
        reg = _register(client)
    h = {"Authorization": f"Bearer {reg.get_json()['access']}"}

    # Unverified: resend actually sends and returns 200.
    with patch("jae.api.auth.send_verification_email") as mock_send:
        resp = client.post("/api/auth/resend-verification", headers=h)
    assert resp.status_code == 200
    assert resp.get_json()["status"] == "ok"
    mock_send.assert_called_once()

    # Verify the account, then resend again: still 200, but nothing is sent (already verified).
    to_addr, token = mock_send.call_args.args
    client.get(f"/api/auth/verify-email?token={token}")
    with patch("jae.api.auth.send_verification_email") as mock_send_2:
        resp2 = client.post("/api/auth/resend-verification", headers=h)
    assert resp2.status_code == 200
    mock_send_2.assert_not_called()


def test_resend_verification_requires_auth(client: FlaskClient) -> None:
    assert client.post("/api/auth/resend-verification").status_code == 401


def test_verify_email_valid_token_marks_verified(client: FlaskClient, app: Flask) -> None:
    from jae.core.models import User
    from jae.core.tokens import generate_email_verify_token
    from jae.extensions import db

    with patch("jae.api.auth.send_verification_email"):
        _register(client)
    with app.app_context():
        user = db.session.query(User).filter_by(email="u@example.com").one()
        token = generate_email_verify_token(user.id)

    resp = client.post(f"/api/auth/verify-email?token={token}")
    assert resp.status_code == 200
    with app.app_context():
        assert db.session.query(User).filter_by(email="u@example.com").one().email_verified is True


def test_verify_email_rejects_tampered_token(client: FlaskClient, app: Flask) -> None:
    from jae.core.models import User
    from jae.core.tokens import generate_email_verify_token
    from jae.extensions import db

    with patch("jae.api.auth.send_verification_email"):
        _register(client)
    with app.app_context():
        user = db.session.query(User).filter_by(email="u@example.com").one()
        token = generate_email_verify_token(user.id)

    # Tamper the FIRST payload char (all 6 base64 bits significant, so the signed
    # payload always changes) — flipping the LAST char only alters padding bits ~6% of
    # the time, which decodes to the same signature and made this test flaky.
    tampered = ("A" if token[0] != "A" else "B") + token[1:]
    assert client.get(f"/api/auth/verify-email?token={tampered}").status_code == 400


def test_verify_email_rejects_expired_token(client: FlaskClient, app: Flask) -> None:
    from jae.core.models import User
    from jae.core.tokens import generate_email_verify_token
    from jae.extensions import db

    with patch("jae.api.auth.send_verification_email"):
        _register(client)
    with app.app_context():
        user = db.session.query(User).filter_by(email="u@example.com").one()
        token = generate_email_verify_token(user.id)

    # Negative max-age makes even a fresh token read as expired.
    app.config["EMAIL_VERIFY_MAX_AGE"] = -1
    assert client.get(f"/api/auth/verify-email?token={token}").status_code == 400


def test_password_reset_request_is_enumeration_safe(client: FlaskClient) -> None:
    with patch("jae.api.auth.send_verification_email"):
        _register(client, email="known@example.com")

    with patch("jae.api.auth.send_password_reset_email") as mock_send:
        known = client.post("/api/auth/password-reset/request", json={"email": "known@example.com"})
        unknown = client.post(
            "/api/auth/password-reset/request", json={"email": "nobody@example.com"}
        )

    # Identical 200 + body regardless of existence; sender only fires for the real account.
    assert known.status_code == unknown.status_code == 200
    assert known.get_json() == unknown.get_json()
    assert mock_send.call_count == 1
    assert mock_send.call_args.args[0] == "known@example.com"


def test_password_reset_confirm_rotates_password(client: FlaskClient, app: Flask) -> None:
    from jae.core.models import User
    from jae.core.tokens import generate_password_reset_token
    from jae.extensions import db

    with patch("jae.api.auth.send_verification_email"):
        _register(client, email="reset@example.com", password="oldpassword1")
    with app.app_context():
        user = db.session.query(User).filter_by(email="reset@example.com").one()
        token = generate_password_reset_token(user.id)

    confirm = client.post(
        "/api/auth/password-reset/confirm",
        json={"token": token, "new_password": "brandnewpass9"},
    )
    assert confirm.status_code == 200

    old = client.post(
        "/api/auth/login", json={"email": "reset@example.com", "password": "oldpassword1"}
    )
    assert old.status_code == 401
    new = client.post(
        "/api/auth/login", json={"email": "reset@example.com", "password": "brandnewpass9"}
    )
    assert new.status_code == 200


def test_password_reset_confirm_rejects_bad_token(client: FlaskClient) -> None:
    resp = client.post(
        "/api/auth/password-reset/confirm",
        json={"token": "not-a-real-token", "new_password": "brandnewpass9"},
    )
    assert resp.status_code == 400


def test_password_reset_confirm_rejects_expired_token(client: FlaskClient, app: Flask) -> None:
    from jae.core.models import User
    from jae.core.tokens import generate_password_reset_token
    from jae.extensions import db

    with patch("jae.api.auth.send_verification_email"):
        _register(client, email="reset2@example.com")
    with app.app_context():
        user = db.session.query(User).filter_by(email="reset2@example.com").one()
        token = generate_password_reset_token(user.id)

    app.config["PASSWORD_RESET_MAX_AGE"] = -1
    resp = client.post(
        "/api/auth/password-reset/confirm",
        json={"token": token, "new_password": "brandnewpass9"},
    )
    assert resp.status_code == 400


def test_migration_backfills_existing_users_verified(tmp_path: Path) -> None:
    """A user inserted before the email_verified migration must come out verified=True, so the
    current production accounts are never locked out or nagged."""
    app = create_app(
        {
            "TESTING": True,
            "ENABLE_SCHEDULER": False,
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'backfill.sqlite3'}",
        }
    )
    from jae.extensions import db

    with app.app_context():
        # Upgrade only to the revision *before* email_verified exists, then seed a legacy user.
        upgrade(revision="78d2e2e1faff")
        db.session.execute(
            text(
                'INSERT INTO "user" (email, password_hash, display_name, created_at, is_admin) '
                "VALUES ('legacy@example.com', 'x', 'Legacy', '2026-01-01 00:00:00', 0)"
            )
        )
        db.session.commit()
        # Now run the backfilling migration.
        upgrade()
        verified = db.session.execute(
            text('SELECT email_verified FROM "user" WHERE email = :e'),
            {"e": "legacy@example.com"},
        ).scalar()
        assert bool(verified) is True
