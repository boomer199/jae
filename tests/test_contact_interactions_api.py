"""Tests for the contact interaction timeline + reminders API
(POST/PATCH/DELETE /api/contacts/<id>/interactions)."""

from datetime import UTC, datetime, timedelta

from flask.testing import FlaskClient


def _auth(client: FlaskClient, email: str = "a@example.com") -> dict[str, str]:
    r = client.post(
        "/api/auth/register",
        json={"email": email, "password": "hunter2length", "display_name": "A"},
    ).get_json()
    return {"Authorization": f"Bearer {r['access']}"}


def _contact(client: FlaskClient, h: dict[str, str]) -> int:
    return int(client.post("/api/contacts", headers=h, json={"name": "Dana"}).get_json()["id"])


def test_add_note_interaction_is_done_with_no_due(client: FlaskClient) -> None:
    h = _auth(client)
    cid = _contact(client, h)
    resp = client.post(
        f"/api/contacts/{cid}/interactions",
        headers=h,
        json={"kind": "note", "body": "Met at a meetup"},
    )
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["kind"] == "note"
    assert body["status"] == "done"
    assert body["due_at"] is None
    # It shows up in the contact detail timeline.
    detail = client.get(f"/api/contacts/{cid}", headers=h).get_json()
    assert [i["id"] for i in detail["interactions"]] == [body["id"]]


def test_add_reminder_requires_due_and_is_pending(client: FlaskClient) -> None:
    h = _auth(client)
    cid = _contact(client, h)
    missing = client.post(f"/api/contacts/{cid}/interactions", headers=h, json={"kind": "reminder"})
    assert missing.status_code == 422
    due = (datetime.now(UTC) + timedelta(days=2)).isoformat()
    ok = client.post(
        f"/api/contacts/{cid}/interactions",
        headers=h,
        json={"kind": "reminder", "body": "Ask for referral", "due_at": due},
    )
    assert ok.status_code == 201
    body = ok.get_json()
    assert body["status"] == "pending"
    assert body["due_at"] is not None


def test_mark_reminder_done(client: FlaskClient) -> None:
    h = _auth(client)
    cid = _contact(client, h)
    due = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    created = client.post(
        f"/api/contacts/{cid}/interactions",
        headers=h,
        json={"kind": "reminder", "due_at": due},
    ).get_json()
    resp = client.patch(
        f"/api/contacts/{cid}/interactions/{created['id']}", headers=h, json={"status": "done"}
    )
    assert resp.status_code == 200
    assert resp.get_json()["status"] == "done"


def test_delete_interaction(client: FlaskClient) -> None:
    h = _auth(client)
    cid = _contact(client, h)
    created = client.post(
        f"/api/contacts/{cid}/interactions", headers=h, json={"kind": "note"}
    ).get_json()
    assert (
        client.delete(f"/api/contacts/{cid}/interactions/{created['id']}", headers=h).status_code
        == 204
    )
    detail = client.get(f"/api/contacts/{cid}", headers=h).get_json()
    assert detail["interactions"] == []


def test_interaction_cross_user_404(client: FlaskClient) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    cid = _contact(client, ha)
    created = client.post(
        f"/api/contacts/{cid}/interactions", headers=ha, json={"kind": "note"}
    ).get_json()
    assert (
        client.post(
            f"/api/contacts/{cid}/interactions", headers=hb, json={"kind": "note"}
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/contacts/{cid}/interactions/{created['id']}", headers=hb, json={"status": "done"}
        ).status_code
        == 404
    )


def test_add_interaction_unknown_contact_404(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.post("/api/contacts/999999/interactions", headers=h, json={"kind": "note"})
    assert resp.status_code == 404
