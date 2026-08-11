"""Tests for the notification-settings API: GET/PUT the per-user discrete notify cadence
(notify_interval_minutes); jwt + user-scoped, lazy get-or-create, OneOf(15..120) validation."""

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
    assert resp.get_json() == {"notify_interval_minutes": 30, "notify_urgent_emails": True}


def test_put_updates_notify_interval_minutes(client: FlaskClient) -> None:
    h = _auth(client)
    client.get("/api/notification-settings", headers=h)

    resp = client.put("/api/notification-settings", headers=h, json={"notify_interval_minutes": 15})
    assert resp.status_code == 200
    assert resp.get_json() == {"notify_interval_minutes": 15, "notify_urgent_emails": True}

    # persisted
    after = client.get("/api/notification-settings", headers=h).get_json()
    assert after == {"notify_interval_minutes": 15, "notify_urgent_emails": True}


def test_put_accepts_min_15(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.put("/api/notification-settings", headers=h, json={"notify_interval_minutes": 15})
    assert resp.status_code == 200
    assert resp.get_json()["notify_interval_minutes"] == 15


def test_put_accepts_max_120(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.put(
        "/api/notification-settings", headers=h, json={"notify_interval_minutes": 120}
    )
    assert resp.status_code == 200
    assert resp.get_json()["notify_interval_minutes"] == 120


def test_put_rejects_20_not_in_discrete_set(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.put("/api/notification-settings", headers=h, json={"notify_interval_minutes": 20})
    assert resp.status_code == 422


def test_put_rejects_0(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.put("/api/notification-settings", headers=h, json={"notify_interval_minutes": 0})
    assert resp.status_code == 422


def test_put_rejects_135_above_max(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.put(
        "/api/notification-settings", headers=h, json={"notify_interval_minutes": 135}
    )
    assert resp.status_code == 422


def test_put_omitting_field_leaves_value_unchanged(client: FlaskClient) -> None:
    h = _auth(client)
    client.put("/api/notification-settings", headers=h, json={"notify_interval_minutes": 45})

    resp = client.put("/api/notification-settings", headers=h, json={})
    assert resp.status_code == 200
    assert resp.get_json() == {"notify_interval_minutes": 45, "notify_urgent_emails": True}

    after = client.get("/api/notification-settings", headers=h).get_json()
    assert after == {"notify_interval_minutes": 45, "notify_urgent_emails": True}


def test_settings_isolated_per_user(client: FlaskClient) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")

    client.put("/api/notification-settings", headers=ha, json={"notify_interval_minutes": 60})
    b_after = client.get("/api/notification-settings", headers=hb).get_json()
    assert b_after == {"notify_interval_minutes": 30, "notify_urgent_emails": True}
