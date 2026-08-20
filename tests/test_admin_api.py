"""Tests for the admin console API: admin-gating (403 for non-admins) on every endpoint, user
listing + system stats, grant/revoke admin (with last-admin lockout guard), enable/disable an
account (and that a disabled user can no longer log in), and the is_active default/backfill."""

from typing import Any

from flask.testing import FlaskClient


def _auth(client: FlaskClient, email: str = "u@example.com") -> dict[str, str]:
    r = client.post(
        "/api/auth/register",
        json={"email": email, "password": "hunter2length", "display_name": "U"},
    ).get_json()
    return {"Authorization": f"Bearer {r['access']}"}


def _make_admin(app: Any, email: str) -> None:
    from jae.core.models import User
    from jae.extensions import db

    with app.app_context():
        user = db.session.query(User).filter_by(email=email).one()
        user.is_admin = True
        db.session.commit()


def _auth_admin(client: FlaskClient, app: Any, email: str = "admin@example.com") -> dict[str, str]:
    headers = _auth(client, email)
    _make_admin(app, email)
    return headers


def _user_id(app: Any, email: str) -> int:
    from jae.core.models import User
    from jae.extensions import db

    with app.app_context():
        return db.session.query(User).filter_by(email=email).one().id


# --- admin-gating: every endpoint is 403 for a non-admin ---------------------------------------


def test_all_endpoints_403_for_non_admin(client: FlaskClient, app: Any) -> None:
    h = _auth(client, "plain@example.com")
    uid = _user_id(app, "plain@example.com")
    probes = [
        ("get", "/api/admin/users", None),
        ("get", f"/api/admin/users/{uid}", None),
        ("post", f"/api/admin/users/{uid}/admin", {"is_admin": True}),
        ("post", f"/api/admin/users/{uid}/active", {"is_active": False}),
        ("get", "/api/admin/stats", None),
        ("get", "/api/admin/sources", None),
        ("post", "/api/admin/sources/1/active", {"is_active": False}),
    ]
    for method, path, body in probes:
        resp = getattr(client, method)(path, headers=h, json=body)
        assert resp.status_code == 403, f"{method} {path} -> {resp.status_code}"


def test_endpoints_require_auth(client: FlaskClient) -> None:
    assert client.get("/api/admin/users").status_code == 401
    assert client.get("/api/admin/stats").status_code == 401


# --- users list + detail -----------------------------------------------------------------------


def test_admin_lists_users_with_counts(client: FlaskClient, app: Any) -> None:
    _auth(client, "one@example.com")
    h_admin = _auth_admin(client, app)
    body = client.get("/api/admin/users", headers=h_admin).get_json()
    emails = {row["email"] for row in body}
    assert "one@example.com" in emails
    assert "admin@example.com" in emails
    row = next(r for r in body if r["email"] == "one@example.com")
    assert row["is_active"] is True
    assert row["is_admin"] is False
    assert row["application_count"] == 0
    assert row["overlay_count"] == 0
    assert row["ai_spend_usd"] == 0.0


def test_admin_user_detail_has_activity(client: FlaskClient, app: Any) -> None:
    h_admin = _auth_admin(client, app)
    uid = _user_id(app, "admin@example.com")
    body = client.get(f"/api/admin/users/{uid}", headers=h_admin).get_json()
    assert body["id"] == uid
    assert "activity" in body
    assert body["activity"]["last_application_at"] is None


def test_admin_user_detail_404(client: FlaskClient, app: Any) -> None:
    h_admin = _auth_admin(client, app)
    assert client.get("/api/admin/users/999999", headers=h_admin).status_code == 404


def test_admin_user_spend_count_aggregates(client: FlaskClient, app: Any) -> None:
    _auth(client, "spender@example.com")
    h_admin = _auth_admin(client, app)
    uid = _user_id(app, "spender@example.com")
    with app.app_context():
        from jae.core.models import SpendLog
        from jae.extensions import db

        db.session.add(SpendLog(user_id=uid, source="scoring", model="m", cost_usd=1.25))
        db.session.add(SpendLog(user_id=uid, source="drafting", model="m", cost_usd=0.75))
        db.session.commit()
    body = client.get("/api/admin/users", headers=h_admin).get_json()
    row = next(r for r in body if r["id"] == uid)
    assert row["ai_spend_usd"] == 2.0


# --- stats -------------------------------------------------------------------------------------


def test_admin_stats_shape(client: FlaskClient, app: Any) -> None:
    _auth(client, "s1@example.com")
    h_admin = _auth_admin(client, app)
    body = client.get("/api/admin/stats", headers=h_admin).get_json()
    assert body["total_users"] >= 2
    assert body["active_users"] >= 2
    assert body["admin_users"] >= 1
    assert body["total_jobs"] == 0
    assert body["total_applications"] == 0
    assert body["total_ai_spend_usd"] == 0.0
    assert "last_import_run" in body
    assert body["last_import_run"]["status"] is None


# --- grant/revoke admin + last-admin lockout ---------------------------------------------------


def test_grant_and_revoke_admin(client: FlaskClient, app: Any) -> None:
    _auth(client, "target@example.com")
    h_admin = _auth_admin(client, app)
    uid = _user_id(app, "target@example.com")

    granted = client.post(
        f"/api/admin/users/{uid}/admin", headers=h_admin, json={"is_admin": True}
    ).get_json()
    assert granted["is_admin"] is True

    revoked = client.post(
        f"/api/admin/users/{uid}/admin", headers=h_admin, json={"is_admin": False}
    ).get_json()
    assert revoked["is_admin"] is False


def test_cannot_remove_last_admin(client: FlaskClient, app: Any) -> None:
    h_admin = _auth_admin(client, app)
    uid = _user_id(app, "admin@example.com")
    resp = client.post(f"/api/admin/users/{uid}/admin", headers=h_admin, json={"is_admin": False})
    assert resp.status_code == 409
    # Still an admin after the refused demotion.
    body = client.get(f"/api/admin/users/{uid}", headers=h_admin).get_json()
    assert body["is_admin"] is True


def test_can_demote_when_another_admin_exists(client: FlaskClient, app: Any) -> None:
    h_admin = _auth_admin(client, app, "admin@example.com")
    _auth(client, "second@example.com")
    second_id = _user_id(app, "second@example.com")
    client.post(f"/api/admin/users/{second_id}/admin", headers=h_admin, json={"is_admin": True})
    # Now two admins -- demoting the original is allowed.
    my_id = _user_id(app, "admin@example.com")
    resp = client.post(f"/api/admin/users/{my_id}/admin", headers=h_admin, json={"is_admin": False})
    assert resp.status_code == 200
    assert resp.get_json()["is_admin"] is False


# --- enable/disable account blocks login -------------------------------------------------------


def test_disable_user_blocks_login(client: FlaskClient, app: Any) -> None:
    _auth(client, "blocked@example.com")
    h_admin = _auth_admin(client, app)
    uid = _user_id(app, "blocked@example.com")

    resp = client.post(f"/api/admin/users/{uid}/active", headers=h_admin, json={"is_active": False})
    assert resp.status_code == 200
    assert resp.get_json()["is_active"] is False

    login = client.post(
        "/api/auth/login", json={"email": "blocked@example.com", "password": "hunter2length"}
    )
    assert login.status_code == 403

    # Re-enabling restores login.
    client.post(f"/api/admin/users/{uid}/active", headers=h_admin, json={"is_active": True})
    login2 = client.post(
        "/api/auth/login", json={"email": "blocked@example.com", "password": "hunter2length"}
    )
    assert login2.status_code == 200


def test_cannot_disable_self(client: FlaskClient, app: Any) -> None:
    h_admin = _auth_admin(client, app)
    uid = _user_id(app, "admin@example.com")
    resp = client.post(f"/api/admin/users/{uid}/active", headers=h_admin, json={"is_active": False})
    assert resp.status_code == 409


# --- is_active default/backfill ----------------------------------------------------------------


def test_new_user_is_active_by_default(client: FlaskClient, app: Any) -> None:
    _auth(client, "fresh@example.com")
    with app.app_context():
        from jae.core.models import User
        from jae.extensions import db

        user = db.session.query(User).filter_by(email="fresh@example.com").one()
        assert user.is_active is True


def test_me_exposes_is_admin(client: FlaskClient, app: Any) -> None:
    h = _auth(client, "meadmin@example.com")
    me = client.get("/api/auth/me", headers=h).get_json()
    assert me["setup"]["is_admin"] is False
    _make_admin(app, "meadmin@example.com")
    me2 = client.get("/api/auth/me", headers=h).get_json()
    assert me2["setup"]["is_admin"] is True


# --- sources -----------------------------------------------------------------------------------


def test_admin_lists_and_toggles_sources(client: FlaskClient, app: Any) -> None:
    h_admin = _auth_admin(client, app)
    with app.app_context():
        from jae.core.models import JobSource
        from jae.extensions import db

        src = JobSource(user_id=None, key="acme", source_type="greenhouse", config={})
        db.session.add(src)
        db.session.commit()
        src_id = src.id

    body = client.get("/api/admin/sources", headers=h_admin).get_json()
    assert any(r["id"] == src_id and r["is_active"] is True for r in body)

    toggled = client.post(
        f"/api/admin/sources/{src_id}/active", headers=h_admin, json={"is_active": False}
    ).get_json()
    assert toggled["is_active"] is False


def test_toggle_missing_source_404(client: FlaskClient, app: Any) -> None:
    h_admin = _auth_admin(client, app)
    resp = client.post(
        "/api/admin/sources/999999/active", headers=h_admin, json={"is_active": False}
    )
    assert resp.status_code == 404


def test_admin_impersonate_mints_working_target_tokens(client: FlaskClient, app: Any) -> None:
    """Impersonate returns access+refresh JWTs that act as the target user (verified via /me)."""
    _auth(client, "target@example.com")  # create the target user
    h_admin = _auth_admin(client, app)
    uid = _user_id(app, "target@example.com")

    r = client.post(f"/api/admin/users/{uid}/impersonate", headers=h_admin)
    assert r.status_code == 200
    body = r.get_json()
    assert body["access"] and body["refresh"]

    me = client.get(
        "/api/auth/me", headers={"Authorization": f"Bearer {body['access']}"}
    ).get_json()
    assert me["user"]["email"] == "target@example.com"


def test_admin_impersonate_unknown_user_404(client: FlaskClient, app: Any) -> None:
    h_admin = _auth_admin(client, app)
    assert client.post("/api/admin/users/999999/impersonate", headers=h_admin).status_code == 404


def test_impersonate_403_for_non_admin(client: FlaskClient, app: Any) -> None:
    _auth(client, "target@example.com")
    uid = _user_id(app, "target@example.com")
    h = _auth(client, "plain@example.com")
    assert client.post(f"/api/admin/users/{uid}/impersonate", headers=h).status_code == 403
