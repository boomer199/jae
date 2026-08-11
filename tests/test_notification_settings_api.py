"""Tests for the notification-settings API: GET/PUT the per-user discrete notify cadence
(notify_interval_minutes) and the daily watch-heartbeat opt-in (heartbeat_enabled/
heartbeat_hour); jwt + user-scoped, lazy get-or-create, OneOf(15..120)/Range(0..23) validation."""

from flask.testing import FlaskClient

_DEFAULTS = {
    "notify_interval_minutes": 30,
    "notify_urgent_emails": True,
    "heartbeat_enabled": False,
    "heartbeat_hour": 18,
}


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
    assert resp.get_json() == _DEFAULTS


def test_put_updates_notify_interval_minutes(client: FlaskClient) -> None:
    h = _auth(client)
    client.get("/api/notification-settings", headers=h)

    resp = client.put("/api/notification-settings", headers=h, json={"notify_interval_minutes": 15})
    assert resp.status_code == 200
    assert resp.get_json() == {**_DEFAULTS, "notify_interval_minutes": 15}

    # persisted
    after = client.get("/api/notification-settings", headers=h).get_json()
    assert after == {**_DEFAULTS, "notify_interval_minutes": 15}


def test_put_updates_heartbeat_enabled_and_hour(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.put(
        "/api/notification-settings",
        headers=h,
        json={"heartbeat_enabled": True, "heartbeat_hour": 9},
    )
    assert resp.status_code == 200
    assert resp.get_json() == {**_DEFAULTS, "heartbeat_enabled": True, "heartbeat_hour": 9}

    after = client.get("/api/notification-settings", headers=h).get_json()
    assert after == {**_DEFAULTS, "heartbeat_enabled": True, "heartbeat_hour": 9}


def test_put_rejects_heartbeat_hour_above_23(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.put("/api/notification-settings", headers=h, json={"heartbeat_hour": 24})
    assert resp.status_code == 422


def test_put_rejects_heartbeat_hour_below_0(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.put("/api/notification-settings", headers=h, json={"heartbeat_hour": -1})
    assert resp.status_code == 422


def test_put_accepts_heartbeat_hour_boundaries_0_and_23(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.put("/api/notification-settings", headers=h, json={"heartbeat_hour": 0})
    assert resp.status_code == 200
    assert resp.get_json()["heartbeat_hour"] == 0

    resp = client.put("/api/notification-settings", headers=h, json={"heartbeat_hour": 23})
    assert resp.status_code == 200
    assert resp.get_json()["heartbeat_hour"] == 23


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
    assert resp.get_json() == {**_DEFAULTS, "notify_interval_minutes": 45}

    after = client.get("/api/notification-settings", headers=h).get_json()
    assert after == {**_DEFAULTS, "notify_interval_minutes": 45}


def test_settings_isolated_per_user(client: FlaskClient) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")

    client.put("/api/notification-settings", headers=ha, json={"notify_interval_minutes": 60})
    b_after = client.get("/api/notification-settings", headers=hb).get_json()
    assert b_after == _DEFAULTS
