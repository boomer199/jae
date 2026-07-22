"""Tests for the Phase 4b follow-up-rules CRUD API (GET/POST/PUT/DELETE /api/followup-rules)
and the follow-ups API (GET/POST/PATCH/DELETE /api/followups, POST on an application)."""

from datetime import UTC, datetime, timedelta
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


def _track(client: FlaskClient, headers: dict[str, str], job_id: int) -> int:
    return int(client.post(f"/api/jobs/{job_id}/track", headers=headers).get_json()["id"])


def _add_manual_followup(
    client: FlaskClient,
    headers: dict[str, str],
    application_id: int,
    title: str = "Follow up",
    kind: str = "custom",
    due_in_days: int = 3,
) -> dict[str, Any]:
    due_at = (datetime.now(UTC) + timedelta(days=due_in_days)).isoformat()
    resp = client.post(
        f"/api/applications/{application_id}/followups",
        headers=headers,
        json={"title": title, "due_at": due_at, "kind": kind},
    )
    assert resp.status_code == 201
    result: dict[str, Any] = resp.get_json()
    return result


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


def test_post_manual_followup_creates_pending_with_null_rule(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    job_id = _make_job(app, "a@example.com")
    application_id = _track(client, h, job_id)

    body = _add_manual_followup(client, h, application_id, title="Send thank-you", kind="thank_you")
    assert body["application_id"] == application_id
    assert body["title"] == "Send thank-you"
    assert body["kind"] == "thank_you"
    assert body["status"] == "pending"
    assert body["draft_subject"] == ""
    assert body["draft_body"] == ""
    assert body["drafted_at"] is None
    assert body["application"] == {"company": "Acme", "title": "Engineer"}

    with app.app_context():
        from jae.core.models import FollowUp
        from jae.extensions import db

        row = db.session.get(FollowUp, body["id"])
        assert row is not None
        assert row.rule_id is None


def test_post_manual_followup_unknown_application_404(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.post(
        "/api/applications/999999/followups",
        headers=h,
        json={"title": "x", "due_at": datetime.now(UTC).isoformat(), "kind": "custom"},
    )
    assert resp.status_code == 404


def test_post_manual_followup_cross_user_application_404(client: FlaskClient, app: Any) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    job_id = _make_job(app, "a@example.com")
    application_id = _track(client, ha, job_id)

    resp = client.post(
        f"/api/applications/{application_id}/followups",
        headers=hb,
        json={"title": "x", "due_at": datetime.now(UTC).isoformat(), "kind": "custom"},
    )
    assert resp.status_code == 404


def test_list_followups_defaults_to_pending_ordered_by_due_at(
    client: FlaskClient, app: Any
) -> None:
    h = _auth(client)
    job_id = _make_job(app, "a@example.com")
    application_id = _track(client, h, job_id)

    later = _add_manual_followup(client, h, application_id, title="Later", due_in_days=10)
    sooner = _add_manual_followup(client, h, application_id, title="Sooner", due_in_days=1)

    items = client.get("/api/followups", headers=h).get_json()
    assert [i["id"] for i in items] == [sooner["id"], later["id"]]


def test_list_followups_filtered_by_status(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    job_id = _make_job(app, "a@example.com")
    application_id = _track(client, h, job_id)

    pending = _add_manual_followup(client, h, application_id, title="Pending one")
    done = _add_manual_followup(client, h, application_id, title="Done one")
    client.patch(f"/api/followups/{done['id']}", headers=h, json={"status": "done"})

    pending_items = client.get("/api/followups", headers=h).get_json()
    assert [i["id"] for i in pending_items] == [pending["id"]]

    done_items = client.get("/api/followups?status=done", headers=h).get_json()
    assert [i["id"] for i in done_items] == [done["id"]]

    all_items = client.get("/api/followups?status=all", headers=h).get_json()
    assert {i["id"] for i in all_items} == {pending["id"], done["id"]}


def test_list_followups_due_filter_excludes_future(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    job_id = _make_job(app, "a@example.com")
    application_id = _track(client, h, job_id)

    overdue = _add_manual_followup(client, h, application_id, title="Overdue", due_in_days=-1)
    _add_manual_followup(client, h, application_id, title="Future", due_in_days=30)

    due_items = client.get("/api/followups?due=true", headers=h).get_json()
    assert [i["id"] for i in due_items] == [overdue["id"]]


def test_list_followups_is_user_scoped(client: FlaskClient, app: Any) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    job_id = _make_job(app, "a@example.com")
    application_id = _track(client, ha, job_id)
    _add_manual_followup(client, ha, application_id)

    assert client.get("/api/followups", headers=hb).get_json() == []
    assert len(client.get("/api/followups", headers=ha).get_json()) == 1


def test_patch_followup_edits_draft_and_marks_done_sets_completed_at(
    client: FlaskClient, app: Any
) -> None:
    h = _auth(client)
    job_id = _make_job(app, "a@example.com")
    application_id = _track(client, h, job_id)
    created = _add_manual_followup(client, h, application_id)

    resp = client.patch(
        f"/api/followups/{created['id']}",
        headers=h,
        json={"draft_subject": "Following up", "draft_body": "Hi there,", "status": "done"},
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["draft_subject"] == "Following up"
    assert body["draft_body"] == "Hi there,"
    assert body["status"] == "done"

    with app.app_context():
        from jae.core.models import FollowUp
        from jae.extensions import db

        row = db.session.get(FollowUp, created["id"])
        assert row is not None
        assert row.completed_at is not None


def test_patch_followup_clears_completed_at_when_status_leaves_done(
    client: FlaskClient, app: Any
) -> None:
    h = _auth(client)
    job_id = _make_job(app, "a@example.com")
    application_id = _track(client, h, job_id)
    created = _add_manual_followup(client, h, application_id)

    client.patch(f"/api/followups/{created['id']}", headers=h, json={"status": "done"})
    with app.app_context():
        from jae.core.models import FollowUp
        from jae.extensions import db

        row = db.session.get(FollowUp, created["id"])
        assert row is not None
        assert row.completed_at is not None

    resp = client.patch(f"/api/followups/{created['id']}", headers=h, json={"status": "pending"})
    assert resp.status_code == 200

    with app.app_context():
        from jae.core.models import FollowUp
        from jae.extensions import db

        row = db.session.get(FollowUp, created["id"])
        assert row is not None
        assert row.completed_at is None


def test_patch_followup_bad_status_422(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    job_id = _make_job(app, "a@example.com")
    application_id = _track(client, h, job_id)
    created = _add_manual_followup(client, h, application_id)

    resp = client.patch(
        f"/api/followups/{created['id']}", headers=h, json={"status": "not-a-status"}
    )
    assert resp.status_code == 422


def test_delete_followup_removes(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    job_id = _make_job(app, "a@example.com")
    application_id = _track(client, h, job_id)
    created = _add_manual_followup(client, h, application_id)

    resp = client.delete(f"/api/followups/{created['id']}", headers=h)
    assert resp.status_code == 204

    with app.app_context():
        from jae.core.models import FollowUp
        from jae.extensions import db

        assert db.session.get(FollowUp, created["id"]) is None


def test_followup_cross_user_404_on_get_patch_delete(client: FlaskClient, app: Any) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    job_id = _make_job(app, "a@example.com")
    application_id = _track(client, ha, job_id)
    created = _add_manual_followup(client, ha, application_id)

    assert client.get(f"/api/followups/{created['id']}", headers=hb).status_code == 404
    assert (
        client.patch(
            f"/api/followups/{created['id']}", headers=hb, json={"status": "done"}
        ).status_code
        == 404
    )
    assert client.delete(f"/api/followups/{created['id']}", headers=hb).status_code == 404
