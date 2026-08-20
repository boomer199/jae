"""Tests for authentication API — register, login, refresh, me endpoints; token flows."""

from flask.testing import FlaskClient


def _register(client: FlaskClient, email: str = "a@example.com") -> dict:
    resp = client.post(
        "/api/auth/register",
        json={"email": email, "password": "hunter2length", "display_name": "A"},
    )
    assert resp.status_code == 201, resp.get_json()
    return resp.get_json()


def test_register_returns_tokens_and_user(client: FlaskClient) -> None:
    body = _register(client)
    assert body["access"] and body["refresh"]
    assert body["user"]["email"] == "a@example.com"
    assert "password" not in body["user"]


def test_register_does_not_eagerly_seed_stages(client: FlaskClient, app) -> None:
    """Pipeline stages are seeded lazily (get_or_create_default_stages) on first use, not
    at registration — matching the scoring-profile pattern."""
    _register(client)
    from jae.core.models import Stage, User
    from jae.extensions import db

    with app.app_context():
        user = db.session.query(User).filter_by(email="a@example.com").one()
        assert db.session.query(Stage).filter_by(user_id=user.id).count() == 0


def test_register_duplicate_email_conflicts(client: FlaskClient) -> None:
    _register(client)
    resp = client.post(
        "/api/auth/register",
        json={"email": "a@example.com", "password": "hunter2length", "display_name": "A2"},
    )
    assert resp.status_code == 409


def test_login_and_me_flow(client: FlaskClient) -> None:
    _register(client)
    login = client.post(
        "/api/auth/login", json={"email": "a@example.com", "password": "hunter2length"}
    )
    assert login.status_code == 200
    access = login.get_json()["access"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {access}"})
    assert me.status_code == 200
    body = me.get_json()
    assert body["user"]["email"] == "a@example.com"
    assert body["setup"] == {"has_api_key": False, "role_type_count": 0, "is_admin": False}


def test_login_bad_password_401(client: FlaskClient) -> None:
    _register(client)
    resp = client.post("/api/auth/login", json={"email": "a@example.com", "password": "wrongwrong"})
    assert resp.status_code == 401


def test_refresh_issues_new_access(client: FlaskClient) -> None:
    refresh = _register(client)["refresh"]
    resp = client.post("/api/auth/refresh", headers={"Authorization": f"Bearer {refresh}"})
    assert resp.status_code == 200
    assert resp.get_json()["access"]
