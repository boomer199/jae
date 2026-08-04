"""Tests for settings config API — writing samples, role types, stages, tags with isolation."""

from typing import Any

from flask.testing import FlaskClient


def _auth(client: FlaskClient, email: str = "a@example.com") -> dict:
    reg = client.post(
        "/api/auth/register",
        json={"email": email, "password": "hunter2length", "display_name": "A"},
    ).get_json()
    return {"Authorization": f"Bearer {reg['access']}"}


def _make_job(app: Any, email: str, dedup_hash: str = "h1") -> int:
    from jae.core.models import Job, User
    from jae.extensions import db

    with app.app_context():
        user = db.session.query(User).filter_by(email=email).one()
        job = Job(
            user_id=user.id,
            dedup_hash=dedup_hash,
            company="Acme",
            title="Engineer",
            source_key="greenhouse",
        )
        db.session.add(job)
        db.session.commit()
        return job.id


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
        "ghosted",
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


def test_delete_stage_in_use_by_application_is_409(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    job_id = _make_job(app, "a@example.com")
    stage_id = client.get("/api/settings/stages", headers=h).get_json()[0]["id"]
    client.post(f"/api/jobs/{job_id}/track", headers=h)

    resp = client.delete(f"/api/settings/stages/{stage_id}", headers=h)
    assert resp.status_code == 409
    assert "application" in resp.get_json()["message"].lower()

    stages = client.get("/api/settings/stages", headers=h).get_json()
    assert stage_id in [s["id"] for s in stages]


def test_delete_unused_stage_is_204(client: FlaskClient) -> None:
    h = _auth(client)
    stages = client.get("/api/settings/stages", headers=h).get_json()
    stage_id = stages[-1]["id"]  # "accepted" — unused, no application in it

    resp = client.delete(f"/api/settings/stages/{stage_id}", headers=h)
    assert resp.status_code == 204

    remaining = client.get("/api/settings/stages", headers=h).get_json()
    assert stage_id not in [s["id"] for s in remaining]


def test_delete_stage_referenced_by_followup_rule_is_409(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    stages = {s["key"]: s for s in client.get("/api/settings/stages", headers=h).get_json()}
    stage_id = stages["interview"]["id"]

    with app.app_context():
        from jae.core.models import FollowUpRule, User
        from jae.extensions import db

        user = db.session.query(User).filter_by(email="a@example.com").one()
        db.session.add(
            FollowUpRule(
                user_id=user.id,
                name="Interview follow-up",
                trigger_stage_id=stage_id,
                kind="email",
            )
        )
        db.session.commit()

    resp = client.delete(f"/api/settings/stages/{stage_id}", headers=h)
    assert resp.status_code == 409
    assert "rule" in resp.get_json()["message"].lower()


def test_delete_tag_in_use_by_application_is_409(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    job_id = _make_job(app, "a@example.com")
    application_id = client.post(f"/api/jobs/{job_id}/track", headers=h).get_json()["id"]
    tag_id = client.post(
        "/api/settings/tags", headers=h, json={"name": "onsite", "color": "#6E5DE7"}
    ).get_json()["id"]
    client.post(f"/api/applications/{application_id}/tags", headers=h, json={"tag_id": tag_id})

    resp = client.delete(f"/api/settings/tags/{tag_id}", headers=h)
    assert resp.status_code == 409
    assert "application" in resp.get_json()["message"].lower()

    tags = client.get("/api/settings/tags", headers=h).get_json()
    assert tag_id in [t["id"] for t in tags]


def test_delete_unused_tag_is_204(client: FlaskClient) -> None:
    h = _auth(client)
    tag_id = client.post(
        "/api/settings/tags", headers=h, json={"name": "onsite", "color": "#6E5DE7"}
    ).get_json()["id"]

    resp = client.delete(f"/api/settings/tags/{tag_id}", headers=h)
    assert resp.status_code == 204
    assert client.get("/api/settings/tags", headers=h).get_json() == []
