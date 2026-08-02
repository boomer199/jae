"""Tests for GET /api/insights: auth required, range validation, default range, and the full
payload shape for a seeded user."""

from flask.testing import FlaskClient


def _auth(client: FlaskClient, email: str = "api@example.com") -> dict[str, str]:
    r = client.post(
        "/api/auth/register",
        json={"email": email, "password": "hunter2length", "display_name": "A"},
    ).get_json()
    return {"Authorization": f"Bearer {r['access']}"}


def test_insights_requires_auth(client: FlaskClient) -> None:
    assert client.get("/api/insights").status_code == 401


def test_insights_rejects_bad_range(client: FlaskClient) -> None:
    h = _auth(client)
    assert client.get("/api/insights?range=nope", headers=h).status_code == 422


def test_insights_default_range_returns_full_shape(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.get("/api/insights", headers=h)
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["range"] == "90d"
    assert set(body) == {"range", "funnel", "activity", "scoring", "sources", "companies", "spend"}
    assert body["funnel"]["total_applications"] == 0
    assert body["scoring"]["threshold"] >= 0
    assert isinstance(body["sources"], list)
