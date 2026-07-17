"""Tests for health check and OpenAPI spec endpoints."""

from flask.testing import FlaskClient


def test_health_ok(client: FlaskClient) -> None:
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["version"] == "0.1.0"
    assert body["db_ok"] is True
    assert isinstance(body["migration_head"], str) and body["migration_head"]


def test_openapi_spec_served(client: FlaskClient) -> None:
    resp = client.get("/api/openapi.json")
    assert resp.status_code == 200
    spec = resp.get_json()
    assert "/api/health" in spec["paths"]
    assert spec["paths"]["/api/health"]["get"]["operationId"] == "getHealth"
