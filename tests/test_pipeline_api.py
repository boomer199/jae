"""Tests for the Phase 4a triage + stages/tags API: track/reject, GET /api/stages, GET/POST
/api/tags, and the review_status filter on GET /api/jobs."""

from typing import Any

from flask.testing import FlaskClient


def _auth(client: FlaskClient, email: str = "a@example.com") -> dict[str, str]:
    r = client.post(
        "/api/auth/register",
        json={"email": email, "password": "hunter2length", "display_name": "A"},
    ).get_json()
    return {"Authorization": f"Bearer {r['access']}"}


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


def test_track_creates_application_at_first_open_stage(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    job_id = _make_job(app, "a@example.com")

    resp = client.post(f"/api/jobs/{job_id}/track", headers=h)
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["job_id"] == job_id

    stages = {s["key"]: s for s in client.get("/api/stages", headers=h).get_json()}
    assert body["stage_id"] == stages["applied"]["id"]

    job = client.get(f"/api/jobs/{job_id}", headers=h).get_json()
    assert job["review_status"] == "tracked"

    with app.app_context():
        from jae.core.models import Application, StageTransition
        from jae.extensions import db

        application = db.session.get(Application, body["id"])
        assert application is not None
        transitions = (
            db.session.query(StageTransition).filter_by(application_id=application.id).all()
        )
        assert len(transitions) == 1
        assert transitions[0].from_stage_id is None
        assert transitions[0].to_stage_id == stages["applied"]["id"]


def test_track_is_idempotent(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    job_id = _make_job(app, "a@example.com")

    first = client.post(f"/api/jobs/{job_id}/track", headers=h).get_json()
    second = client.post(f"/api/jobs/{job_id}/track", headers=h).get_json()
    assert first["id"] == second["id"]

    with app.app_context():
        from jae.core.models import Application
        from jae.extensions import db

        assert db.session.query(Application).filter_by(job_id=job_id).count() == 1


def test_reject_flips_status_without_application(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    job_id = _make_job(app, "a@example.com")

    resp = client.post(f"/api/jobs/{job_id}/reject", headers=h)
    assert resp.status_code == 200
    assert resp.get_json()["review_status"] == "rejected"

    with app.app_context():
        from jae.core.models import Application
        from jae.extensions import db

        assert db.session.query(Application).filter_by(job_id=job_id).count() == 0


def test_track_and_reject_cross_user_404(client: FlaskClient, app: Any) -> None:
    _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    job_id = _make_job(app, "a@example.com")

    assert client.post(f"/api/jobs/{job_id}/track", headers=hb).status_code == 404
    assert client.post(f"/api/jobs/{job_id}/reject", headers=hb).status_code == 404


def test_jobs_review_status_filter(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    tracked_id = _make_job(app, "a@example.com", "h-tracked")
    rejected_id = _make_job(app, "a@example.com", "h-rejected")
    new_id = _make_job(app, "a@example.com", "h-new")

    client.post(f"/api/jobs/{tracked_id}/track", headers=h)
    client.post(f"/api/jobs/{rejected_id}/reject", headers=h)

    default_items = client.get("/api/jobs", headers=h).get_json()["items"]
    assert [j["id"] for j in default_items] == [new_id]

    tracked_items = client.get("/api/jobs?review_status=tracked", headers=h).get_json()["items"]
    assert [j["id"] for j in tracked_items] == [tracked_id]

    rejected_items = client.get("/api/jobs?review_status=rejected", headers=h).get_json()["items"]
    assert [j["id"] for j in rejected_items] == [rejected_id]

    all_items = client.get("/api/jobs?review_status=all", headers=h).get_json()["items"]
    assert {j["id"] for j in all_items} == {tracked_id, rejected_id, new_id}


def test_get_stages_seeds_and_returns_seven(client: FlaskClient) -> None:
    h = _auth(client)
    stages = client.get("/api/stages", headers=h).get_json()
    assert [s["key"] for s in stages] == [
        "applied",
        "phone_screen",
        "interview",
        "offer",
        "rejected",
        "withdrawn",
        "accepted",
    ]
    assert stages[4]["closed_reason"] == "rejected"
    assert stages[0]["group"] == "open"
    assert stages[4]["group"] == "closed"

    again = client.get("/api/stages", headers=h).get_json()
    assert [s["id"] for s in again] == [s["id"] for s in stages]


def test_tags_create_and_list_and_duplicate_409(client: FlaskClient) -> None:
    h = _auth(client)
    assert client.get("/api/tags", headers=h).get_json() == []

    created = client.post("/api/tags", headers=h, json={"name": "remote", "color": "#111111"})
    assert created.status_code == 201
    assert created.get_json()["name"] == "remote"

    assert len(client.get("/api/tags", headers=h).get_json()) == 1

    dup = client.post("/api/tags", headers=h, json={"name": "remote"})
    assert dup.status_code == 409
