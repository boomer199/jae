"""Pipeline-automation settings API: GET default, PUT updates, days>=1 validation, isolation."""

from flask.testing import FlaskClient


def _auth(client: FlaskClient, email: str = "a@example.com") -> dict[str, str]:
    r = client.post(
        "/api/auth/register",
        json={"email": email, "password": "hunter2length", "display_name": "A"},
    ).get_json()
    return {"Authorization": f"Bearer {r['access']}"}


def test_get_default(client: FlaskClient) -> None:
    h = _auth(client)
    body = client.get("/api/pipeline-automation", headers=h).get_json()
    assert body == {"ghosting_enabled": False, "ghosting_days": 21}


def test_put_updates(client: FlaskClient) -> None:
    h = _auth(client)
    body = client.put(
        "/api/pipeline-automation",
        headers=h,
        json={"ghosting_enabled": True, "ghosting_days": 31},
    ).get_json()
    assert body == {"ghosting_enabled": True, "ghosting_days": 31}
    assert client.get("/api/pipeline-automation", headers=h).get_json()["ghosting_days"] == 31


def test_days_below_one_rejected(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.put("/api/pipeline-automation", headers=h, json={"ghosting_days": 0})
    assert resp.status_code == 422


def test_user_isolation(client: FlaskClient) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    client.put("/api/pipeline-automation", headers=ha, json={"ghosting_days": 45})
    assert client.get("/api/pipeline-automation", headers=hb).get_json()["ghosting_days"] == 21
