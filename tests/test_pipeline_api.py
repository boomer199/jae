"""Tests for the Phase 4a triage + stages/tags/applications API: track/reject, GET /api/stages,
GET/POST /api/tags, the review_status filter, and the applications board/detail/stage-move/
tags/notes endpoints."""

from datetime import UTC, datetime, timedelta
from typing import Any

from flask.testing import FlaskClient


def _auth(client: FlaskClient, email: str = "a@example.com") -> dict[str, str]:
    r = client.post(
        "/api/auth/register",
        json={"email": email, "password": "hunter2length", "display_name": "A"},
    ).get_json()
    return {"Authorization": f"Bearer {r['access']}"}


def _make_job(app: Any, email: str, dedup_hash: str = "h1") -> int:
    """A shared-catalog job. `email` is kept as a parameter for call-site continuity (most
    callers still read as "make a job for this user's flow") but no longer sets an owner --
    the catalog row itself is unowned; only the per-user job_user_state overlay is."""
    from jae.core.models import Job
    from jae.extensions import db

    with app.app_context():
        job = Job(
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


def test_track_survives_racing_duplicate_insert(client: FlaskClient, app: Any) -> None:
    """Simulates a genuine TOCTOU race: another request's Application row lands in the DB
    in the window between this request's existence check and its own insert. The insert
    must hit the unique constraint and be treated as idempotent (return the existing row),
    not bubble up as an uncaught IntegrityError / 500."""
    from sqlalchemy.orm import Query

    h = _auth(client)
    job_id = _make_job(app, "a@example.com")

    with app.app_context():
        from jae.core.models import Application, User
        from jae.extensions import db
        from jae.pipeline.stages import first_open_stage

        user = db.session.query(User).filter_by(email="a@example.com").one()
        stage = first_open_stage(user.id)
        db.session.add(Application(user_id=user.id, job_id=job_id, stage_id=stage.id))
        db.session.commit()
        winning_application_id = (
            db.session.query(Application).filter_by(user_id=user.id, job_id=job_id).one().id
        )

    # Force this request's existence-check query to miss the row that was just committed
    # above, reproducing the race window; it self-restores after firing once.
    original_one_or_none = Query.one_or_none

    def fake_one_or_none(self: Query[Any]) -> Any:
        Query.one_or_none = original_one_or_none  # type: ignore[method-assign]
        return None

    Query.one_or_none = fake_one_or_none  # type: ignore[method-assign]
    try:
        resp = client.post(f"/api/jobs/{job_id}/track", headers=h)
    finally:
        Query.one_or_none = original_one_or_none  # type: ignore[method-assign]

    assert resp.status_code == 200
    assert resp.get_json()["id"] == winning_application_id

    with app.app_context():
        from jae.core.models import Application
        from jae.extensions import db

        assert db.session.query(Application).filter_by(job_id=job_id).count() == 1


def test_track_and_reject_act_on_any_catalog_job_independently_per_user(
    client: FlaskClient, app: Any
) -> None:
    """Jobs are a shared catalog with no owner: user b tracking/rejecting the same job id
    user a created must succeed (200), and each user's triage state is isolated to their own
    job_user_state overlay row -- one doesn't see or overwrite the other's."""
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    job_id = _make_job(app, "a@example.com")

    track = client.post(f"/api/jobs/{job_id}/track", headers=hb)
    assert track.status_code == 200

    reject = client.post(f"/api/jobs/{job_id}/reject", headers=ha)
    assert reject.status_code == 200
    assert reject.get_json()["review_status"] == "rejected"

    # a's rejection didn't touch b's independent tracked state.
    b_detail = client.get(f"/api/jobs/{job_id}", headers=hb).get_json()
    assert b_detail["review_status"] == "tracked"


def test_track_and_reject_404_on_a_nonexistent_job(client: FlaskClient) -> None:
    h = _auth(client)
    assert client.post("/api/jobs/999999/track", headers=h).status_code == 404
    assert client.post("/api/jobs/999999/reject", headers=h).status_code == 404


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
        "ghosted",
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


def _track(client: FlaskClient, headers: dict[str, str], job_id: int) -> int:
    return int(client.post(f"/api/jobs/{job_id}/track", headers=headers).get_json()["id"])


def test_applications_list_returns_stage_tags_days_and_job_summary(
    client: FlaskClient, app: Any
) -> None:
    h = _auth(client)
    job_id = _make_job(app, "a@example.com")
    application_id = _track(client, h, job_id)

    with app.app_context():
        from jae.core.models import Application
        from jae.extensions import db

        row = db.session.get(Application, application_id)
        assert row is not None
        row.stage_entered_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=3)
        db.session.commit()

    items = client.get("/api/applications", headers=h).get_json()
    assert len(items) == 1
    item = items[0]
    assert item["id"] == application_id
    assert item["stage"]["key"] == "applied"
    assert item["days_in_stage"] == 3
    assert item["tags"] == []
    assert item["job"]["id"] == job_id
    assert item["job"]["company"] == "Acme"


def test_delete_application_untracks_and_keeps_the_catalog_job(
    client: FlaskClient, app: Any
) -> None:
    h = _auth(client)
    job_id = _make_job(app, "a@example.com")
    application_id = _track(client, h, job_id)
    # Give it children so the delete must clear them FK-safely.
    tag_id = client.post("/api/tags", headers=h, json={"name": "oops"}).get_json()["id"]
    client.post(f"/api/applications/{application_id}/tags", headers=h, json={"tag_id": tag_id})
    client.post(f"/api/applications/{application_id}/notes", headers=h, json={"body": "oops"})

    with app.app_context():
        from sqlalchemy import text

        from jae.extensions import db

        db.session.execute(text("PRAGMA foreign_keys=ON"))  # enforce FKs like Postgres does

    assert client.delete(f"/api/applications/{application_id}", headers=h).status_code == 204
    # Application is gone; the catalog job survives and can be tracked again.
    assert client.get(f"/api/applications/{application_id}", headers=h).status_code == 404
    with app.app_context():
        from jae.core.models import Application, Job
        from jae.extensions import db

        assert db.session.get(Application, application_id) is None
        assert db.session.get(Job, job_id) is not None
    assert client.post(f"/api/jobs/{job_id}/track", headers=h).status_code in (200, 201)


def test_delete_application_requires_ownership(client: FlaskClient, app: Any) -> None:
    ha = _auth(client, "owner@example.com")
    hb = _auth(client, "intruder@example.com")
    job_id = _make_job(app, "owner@example.com")
    application_id = _track(client, ha, job_id)
    assert client.delete(f"/api/applications/{application_id}", headers=hb).status_code == 404


def test_applications_list_is_user_scoped(client: FlaskClient, app: Any) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    job_id = _make_job(app, "a@example.com")
    _track(client, ha, job_id)

    assert client.get("/api/applications", headers=hb).get_json() == []
    assert len(client.get("/api/applications", headers=ha).get_json()) == 1


def test_application_detail_includes_notes_and_transitions(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    job_id = _make_job(app, "a@example.com")
    application_id = _track(client, h, job_id)

    client.post(f"/api/applications/{application_id}/notes", headers=h, json={"body": "First"})
    client.post(f"/api/applications/{application_id}/notes", headers=h, json={"body": "Second"})

    detail = client.get(f"/api/applications/{application_id}", headers=h).get_json()
    assert detail["id"] == application_id
    assert [n["body"] for n in detail["notes"]] == ["Second", "First"]  # newest first
    assert len(detail["transitions"]) == 1
    assert detail["transitions"][0]["from"] is None
    assert detail["transitions"][0]["to"] == detail["stage"]["id"]
    assert detail["job"]["company"] == "Acme"
    assert "description" in detail["job"]
    assert "apply_url" in detail["job"]


def test_application_stage_move_updates_stage_and_appends_transition(
    client: FlaskClient, app: Any
) -> None:
    h = _auth(client)
    job_id = _make_job(app, "a@example.com")
    application_id = _track(client, h, job_id)

    stages = {s["key"]: s for s in client.get("/api/stages", headers=h).get_json()}
    old_stage_id = stages["applied"]["id"]
    new_stage_id = stages["phone_screen"]["id"]

    moved = client.patch(
        f"/api/applications/{application_id}/stage",
        headers=h,
        json={"stage_id": new_stage_id, "note": "Recruiter call scheduled"},
    )
    assert moved.status_code == 200
    body = moved.get_json()
    assert body["stage"]["id"] == new_stage_id
    assert body["days_in_stage"] == 0
    assert len(body["transitions"]) == 2
    latest = body["transitions"][-1]
    assert latest["from"] == old_stage_id
    assert latest["to"] == new_stage_id
    assert latest["note"] == "Recruiter call scheduled"


def test_application_stage_move_unknown_stage_422(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    job_id = _make_job(app, "a@example.com")
    application_id = _track(client, h, job_id)

    resp = client.patch(
        f"/api/applications/{application_id}/stage", headers=h, json={"stage_id": 999999}
    )
    assert resp.status_code == 422


def test_application_tags_add_remove_idempotent(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    job_id = _make_job(app, "a@example.com")
    application_id = _track(client, h, job_id)
    tag_id = client.post("/api/tags", headers=h, json={"name": "remote"}).get_json()["id"]

    first = client.post(
        f"/api/applications/{application_id}/tags", headers=h, json={"tag_id": tag_id}
    )
    assert first.status_code == 200
    assert [t["id"] for t in first.get_json()] == [tag_id]

    second = client.post(
        f"/api/applications/{application_id}/tags", headers=h, json={"tag_id": tag_id}
    )
    assert [t["id"] for t in second.get_json()] == [tag_id]  # idempotent, no duplicate

    removed = client.delete(f"/api/applications/{application_id}/tags/{tag_id}", headers=h)
    assert removed.status_code == 204
    detail = client.get(f"/api/applications/{application_id}", headers=h).get_json()
    assert detail["tags"] == []


def test_application_tag_add_survives_racing_duplicate_insert(
    client: FlaskClient, app: Any
) -> None:
    """Simulates a racing duplicate tag-add: the ApplicationTag row already exists (another
    request won the race) by the time this request's own insert runs. Must not 500."""
    h = _auth(client)
    job_id = _make_job(app, "a@example.com")
    application_id = _track(client, h, job_id)
    tag_id = client.post("/api/tags", headers=h, json={"name": "remote"}).get_json()["id"]

    with app.app_context():
        from jae.core.models import ApplicationTag
        from jae.extensions import db

        db.session.add(ApplicationTag(application_id=application_id, tag_id=tag_id))
        db.session.commit()

        # Force this request's existence-check (db.session.get) to miss the row just
        # committed above, reproducing the race window; it self-restores after firing once.
        original_get = db.session.get

        def fake_get(entity: Any, ident: Any, **kw: Any) -> Any:
            if entity is ApplicationTag:
                db.session.get = original_get  # type: ignore[method-assign]
                return None
            return original_get(entity, ident, **kw)

        db.session.get = fake_get  # type: ignore[method-assign]

    try:
        resp = client.post(
            f"/api/applications/{application_id}/tags", headers=h, json={"tag_id": tag_id}
        )
    finally:
        db.session.get = original_get  # type: ignore[method-assign]

    assert resp.status_code == 200
    assert [t["id"] for t in resp.get_json()] == [tag_id]

    with app.app_context():
        from jae.core.models import ApplicationTag
        from jae.extensions import db

        assert (
            db.session.query(ApplicationTag)
            .filter_by(application_id=application_id, tag_id=tag_id)
            .count()
            == 1
        )


def test_application_add_note(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    job_id = _make_job(app, "a@example.com")
    application_id = _track(client, h, job_id)

    resp = client.post(
        f"/api/applications/{application_id}/notes", headers=h, json={"body": "Called recruiter."}
    )
    assert resp.status_code == 201
    assert resp.get_json()["body"] == "Called recruiter."


def _count_queries(app: Any, action: Any) -> int:
    """Counts SQL statements executed against the app's engine while `action()` runs, to
    assert the board list stays O(1) in query count regardless of application count."""
    from sqlalchemy import event

    with app.app_context():
        from jae.extensions import db

        engine = db.engine
        count = 0

        def _before_cursor_execute(*_args: Any, **_kwargs: Any) -> None:
            nonlocal count
            count += 1

        event.listen(engine, "before_cursor_execute", _before_cursor_execute)
    try:
        action()
    finally:
        with app.app_context():
            event.remove(engine, "before_cursor_execute", _before_cursor_execute)
    return count


def test_applications_list_matches_stage_tags_job_across_multiple_applications(
    client: FlaskClient, app: Any
) -> None:
    h = _auth(client)
    stages = {s["key"]: s for s in client.get("/api/stages", headers=h).get_json()}
    tag_remote = client.post("/api/tags", headers=h, json={"name": "remote"}).get_json()["id"]
    tag_urgent = client.post("/api/tags", headers=h, json={"name": "urgent"}).get_json()["id"]

    job1 = _make_job(app, "a@example.com", "j1")
    application1 = _track(client, h, job1)
    client.post(f"/api/applications/{application1}/tags", headers=h, json={"tag_id": tag_remote})

    job2 = _make_job(app, "a@example.com", "j2")
    application2 = _track(client, h, job2)
    client.patch(
        f"/api/applications/{application2}/stage",
        headers=h,
        json={"stage_id": stages["phone_screen"]["id"]},
    )
    client.post(f"/api/applications/{application2}/tags", headers=h, json={"tag_id": tag_remote})
    client.post(f"/api/applications/{application2}/tags", headers=h, json={"tag_id": tag_urgent})

    job3 = _make_job(app, "a@example.com", "j3")
    application3 = _track(client, h, job3)

    items = {item["id"]: item for item in client.get("/api/applications", headers=h).get_json()}
    assert set(items) == {application1, application2, application3}

    assert items[application1]["stage"]["key"] == "applied"
    assert [t["name"] for t in items[application1]["tags"]] == ["remote"]
    assert items[application1]["job"]["company"] == "Acme"

    assert items[application2]["stage"]["key"] == "phone_screen"
    assert sorted(t["name"] for t in items[application2]["tags"]) == ["remote", "urgent"]

    assert items[application3]["tags"] == []
    assert items[application3]["job"]["id"] == job3


def test_applications_list_query_count_is_bounded(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    tag_id = client.post("/api/tags", headers=h, json={"name": "remote"}).get_json()["id"]

    def _seed(n: int, prefix: str) -> None:
        for i in range(n):
            job_id = _make_job(app, "a@example.com", f"{prefix}{i}")
            application_id = _track(client, h, job_id)
            client.post(
                f"/api/applications/{application_id}/tags", headers=h, json={"tag_id": tag_id}
            )

    _seed(2, "q2-")
    small_count = _count_queries(app, lambda: client.get("/api/applications", headers=h))

    _seed(5, "q5-")
    large_count = _count_queries(app, lambda: client.get("/api/applications", headers=h))

    assert small_count == large_count
    assert small_count > 0


def test_application_endpoints_cross_user_404(client: FlaskClient, app: Any) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    job_id = _make_job(app, "a@example.com")
    application_id = _track(client, ha, job_id)

    assert client.get(f"/api/applications/{application_id}", headers=hb).status_code == 404
    assert (
        client.patch(
            f"/api/applications/{application_id}/stage", headers=hb, json={"stage_id": 1}
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/applications/{application_id}/tags", headers=hb, json={"tag_id": 1}
        ).status_code
        == 404
    )
    assert (
        client.delete(f"/api/applications/{application_id}/tags/1", headers=hb).status_code == 404
    )
    assert (
        client.post(
            f"/api/applications/{application_id}/notes", headers=hb, json={"body": "x"}
        ).status_code
        == 404
    )
