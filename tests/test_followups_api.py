"""Tests for the Phase 4b follow-up-rules CRUD API (GET/POST/PUT/DELETE /api/followup-rules)."""

from typing import Any

from flask.testing import FlaskClient


def _auth(client: FlaskClient, email: str = "a@example.com") -> dict[str, str]:
    r = client.post(
        "/api/auth/register",
        json={"email": email, "password": "hunter2length", "display_name": "A"},
    ).get_json()
    return {"Authorization": f"Bearer {r['access']}"}


def _stage_id(client: FlaskClient, headers: dict[str, str], key: str) -> int:
    stages = {s["key"]: s for s in client.get("/api/stages", headers=headers).get_json()}
    return int(stages[key]["id"])


def test_get_followup_rules_lazily_seeds_two_defaults(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.get("/api/followup-rules", headers=h)
    assert resp.status_code == 200
    rules = resp.get_json()
    assert len(rules) == 2
    assert {r["kind"] for r in rules} == {"nudge", "thank_you"}

    again = client.get("/api/followup-rules", headers=h).get_json()
    assert [r["id"] for r in again] == [r["id"] for r in rules]


def test_post_followup_rule_creates(client: FlaskClient) -> None:
    h = _auth(client)
    stage_id = _stage_id(client, h, "offer")
    client.get("/api/followup-rules", headers=h)  # seed the 2 defaults first

    resp = client.post(
        "/api/followup-rules",
        headers=h,
        json={
            "name": "Offer check-in",
            "trigger_stage_id": stage_id,
            "delay_days": 2,
            "kind": "check_in",
        },
    )
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["name"] == "Offer check-in"
    assert body["trigger_stage_id"] == stage_id
    assert body["delay_days"] == 2
    assert body["kind"] == "check_in"
    assert body["is_active"] is True
    assert body["role_type_id"] is None

    listed = client.get("/api/followup-rules", headers=h).get_json()
    assert len(listed) == 3  # 2 lazily-seeded defaults + this one


def test_put_followup_rule_updates_delay_and_active(client: FlaskClient) -> None:
    h = _auth(client)
    rules = client.get("/api/followup-rules", headers=h).get_json()
    rule_id = rules[0]["id"]

    resp = client.put(
        f"/api/followup-rules/{rule_id}", headers=h, json={"delay_days": 10, "is_active": False}
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["delay_days"] == 10
    assert body["is_active"] is False


def test_delete_followup_rule_removes(client: FlaskClient) -> None:
    h = _auth(client)
    rules = client.get("/api/followup-rules", headers=h).get_json()
    rule_id = rules[0]["id"]

    resp = client.delete(f"/api/followup-rules/{rule_id}", headers=h)
    assert resp.status_code == 204

    remaining = client.get("/api/followup-rules", headers=h).get_json()
    assert rule_id not in [r["id"] for r in remaining]
    assert len(remaining) == 1


def test_post_followup_rule_foreign_trigger_stage_422(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.post(
        "/api/followup-rules",
        headers=h,
        json={"name": "Bad rule", "trigger_stage_id": 999999, "kind": "custom"},
    )
    assert resp.status_code == 422


def test_post_followup_rule_foreign_role_type_422(client: FlaskClient) -> None:
    h = _auth(client)
    stage_id = _stage_id(client, h, "applied")
    resp = client.post(
        "/api/followup-rules",
        headers=h,
        json={
            "name": "Bad role rule",
            "trigger_stage_id": stage_id,
            "kind": "custom",
            "role_type_id": 999999,
        },
    )
    assert resp.status_code == 422


def test_followup_rule_cross_user_404_on_put_and_delete(client: FlaskClient, app: Any) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    rules = client.get("/api/followup-rules", headers=ha).get_json()
    rule_id = rules[0]["id"]

    assert (
        client.put(f"/api/followup-rules/{rule_id}", headers=hb, json={"delay_days": 1}).status_code
        == 404
    )
    assert client.delete(f"/api/followup-rules/{rule_id}", headers=hb).status_code == 404
