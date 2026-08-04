"""Tests for the Phase 5d notification-settings API: GET/PUT the per-user live favorites-watch
cadence (favorites_watch_minutes); jwt + user-scoped, lazy get-or-create, min-5 validation."""

from flask.testing import FlaskClient


def _auth(client: FlaskClient, email: str = "a@example.com") -> dict[str, str]:
    r = client.post(
        "/api/auth/register",
        json={"email": email, "password": "hunter2length", "display_name": "A"},
    ).get_json()
    return {"Authorization": f"Bearer {r['access']}"}


def test_get_lazily_creates_default_30(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.get("/api/notification-settings", headers=h)
    assert resp.status_code == 200
    assert resp.get_json() == {"favorites_watch_minutes": 30, "notify_urgent_emails": True}


def test_put_updates_favorites_watch_minutes(client: FlaskClient) -> None:
    h = _auth(client)
    client.get("/api/notification-settings", headers=h)

    resp = client.put("/api/notification-settings", headers=h, json={"favorites_watch_minutes": 15})
    assert resp.status_code == 200
    assert resp.get_json() == {"favorites_watch_minutes": 15, "notify_urgent_emails": True}

    # persisted
    after = client.get("/api/notification-settings", headers=h).get_json()
    assert after == {"favorites_watch_minutes": 15, "notify_urgent_emails": True}


def test_put_below_minimum_422(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.put("/api/notification-settings", headers=h, json={"favorites_watch_minutes": 3})
    assert resp.status_code == 422


def test_put_at_minimum_ok(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.put("/api/notification-settings", headers=h, json={"favorites_watch_minutes": 5})
    assert resp.status_code == 200
    assert resp.get_json()["favorites_watch_minutes"] == 5


def test_put_omitting_field_leaves_value_unchanged(client: FlaskClient) -> None:
    h = _auth(client)
    client.put("/api/notification-settings", headers=h, json={"favorites_watch_minutes": 45})

    resp = client.put("/api/notification-settings", headers=h, json={})
    assert resp.status_code == 200
    assert resp.get_json() == {"favorites_watch_minutes": 45, "notify_urgent_emails": True}

    after = client.get("/api/notification-settings", headers=h).get_json()
    assert after == {"favorites_watch_minutes": 45, "notify_urgent_emails": True}


def test_settings_isolated_per_user(client: FlaskClient) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")

    client.put("/api/notification-settings", headers=ha, json={"favorites_watch_minutes": 60})
    b_after = client.get("/api/notification-settings", headers=hb).get_json()
    assert b_after == {"favorites_watch_minutes": 30, "notify_urgent_emails": True}
