"""Tests for settings config API — writing samples, role types, stages, tags with isolation."""

from flask.testing import FlaskClient


def _auth(client: FlaskClient, email: str = "a@example.com") -> dict:
    reg = client.post(
        "/api/auth/register",
        json={"email": email, "password": "hunter2length", "display_name": "A"},
    ).get_json()
    return {"Authorization": f"Bearer {reg['access']}"}


def test_writing_sample_crud(client: FlaskClient) -> None:
    h = _auth(client)
    assert client.get("/api/settings/writing-samples", headers=h).get_json() == []
    created = client.post(
        "/api/settings/writing-samples",
        headers=h,
        json={"kind": "cover_letter", "title": "Grad app", "body": "Dear ..."},
    )
    assert created.status_code == 201
    sid = created.get_json()["id"]
    client.put(
        f"/api/settings/writing-samples/{sid}",
        headers=h,
        json={"kind": "cover_letter", "title": "Edited", "body": "Dear ..."},
    )
    assert client.get("/api/settings/writing-samples", headers=h).get_json()[0]["title"] == "Edited"
    client.delete(f"/api/settings/writing-samples/{sid}", headers=h)
    assert client.get("/api/settings/writing-samples", headers=h).get_json() == []


def test_role_type_crud(client: FlaskClient) -> None:
    h = _auth(client)
    created = client.post(
        "/api/settings/role-types",
        headers=h,
        json={"key": "swe_intern", "display_name": "SWE Internship"},
    )
    assert created.status_code == 201
    rid = created.get_json()["id"]
    toggled = client.put(f"/api/settings/role-types/{rid}", headers=h, json={"is_active": False})
    assert toggled.get_json()["is_active"] is False
    client.delete(f"/api/settings/role-types/{rid}", headers=h)
    assert client.get("/api/settings/role-types", headers=h).get_json() == []


def test_stage_seeded_then_reorder(client: FlaskClient) -> None:
    h = _auth(client)
    stages = client.get("/api/settings/stages", headers=h).get_json()
    assert [s["key"] for s in stages] == [
        "applied",
        "phone_screen",
        "interview",
        "offer",
        "rejected",
        "withdrawn",
        "accepted",
    ]
    reversed_ids = [s["id"] for s in reversed(stages)]
    client.put("/api/settings/stages/order", headers=h, json={"ordered_ids": reversed_ids})
    after = client.get("/api/settings/stages", headers=h).get_json()
    assert [s["id"] for s in after] == reversed_ids


def test_tag_crud(client: FlaskClient) -> None:
    h = _auth(client)
    created = client.post(
        "/api/settings/tags", headers=h, json={"name": "onsite", "color": "#6E5DE7"}
    )
    assert created.status_code == 201
    tid = created.get_json()["id"]
    client.put(f"/api/settings/tags/{tid}", headers=h, json={"color": "#55B87E"})
    assert client.get("/api/settings/tags", headers=h).get_json()[0]["color"] == "#55B87E"


def test_cross_user_mutation_is_404(client: FlaskClient) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    tid = client.post(
        "/api/settings/tags", headers=ha, json={"name": "onsite", "color": "#6E5DE7"}
    ).get_json()["id"]
    assert client.delete(f"/api/settings/tags/{tid}", headers=hb).status_code == 404
    assert client.get("/api/settings/tags", headers=ha).get_json()[0]["id"] == tid


def test_duplicate_creates_return_409(client: FlaskClient) -> None:
    h = _auth(client)
    client.post("/api/settings/tags", headers=h, json={"name": "onsite", "color": "#6E5DE7"})
    dup_tag = client.post(
        "/api/settings/tags", headers=h, json={"name": "onsite", "color": "#111111"}
    )
    assert dup_tag.status_code == 409
    client.post(
        "/api/settings/role-types", headers=h, json={"key": "swe_intern", "display_name": "SWE"}
    )
    dup_role = client.post(
        "/api/settings/role-types", headers=h, json={"key": "swe_intern", "display_name": "Dup"}
    )
    assert dup_role.status_code == 409
    client.get("/api/settings/stages", headers=h)  # lazily seeds the defaults
    dup_stage = client.post(
        "/api/settings/stages",
        headers=h,
        json={"key": "applied", "display_name": "Dup", "group": "open"},
    )
    assert dup_stage.status_code == 409  # 'applied' lazily seeded above


def test_cross_user_isolation_all_families(client: FlaskClient) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")

    ws = client.post(
        "/api/settings/writing-samples",
        headers=ha,
        json={"kind": "cover_letter", "title": "A", "body": "x"},
    ).get_json()["id"]
    rt = client.post(
        "/api/settings/role-types", headers=ha, json={"key": "swe_intern", "display_name": "A"}
    ).get_json()["id"]
    a_stage = client.get("/api/settings/stages", headers=ha).get_json()[0]["id"]

    # B cannot delete or update A's rows
    assert client.delete(f"/api/settings/writing-samples/{ws}", headers=hb).status_code == 404
    assert (
        client.put(
            f"/api/settings/role-types/{rt}", headers=hb, json={"is_active": False}
        ).status_code
        == 404
    )
    assert client.delete(f"/api/settings/stages/{a_stage}", headers=hb).status_code == 404
    # B reordering with A's stage id is rejected and does not mutate A's order
    b_stages = client.get("/api/settings/stages", headers=hb).get_json()
    assert (
        client.put(
            "/api/settings/stages/order",
            headers=hb,
            json={"ordered_ids": [a_stage] + [s["id"] for s in b_stages]},
        ).status_code
        == 404
    )
    # A's rows are intact
    assert client.get("/api/settings/writing-samples", headers=ha).get_json()[0]["id"] == ws
    assert client.get("/api/settings/role-types", headers=ha).get_json()[0]["is_active"] is True
