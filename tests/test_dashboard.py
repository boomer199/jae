"""Tests for GET /api/dashboard: the aggregate morning-briefing payload — counts, pipeline stage
stats, top matches, due follow-ups, and budget (must equal GET /api/spend/status)."""

from datetime import UTC, datetime, timedelta
from typing import Any

from flask.testing import FlaskClient


def _auth(client: FlaskClient, email: str = "a@example.com") -> dict[str, str]:
    r = client.post(
        "/api/auth/register",
        json={"email": email, "password": "hunter2length", "display_name": "A"},
    ).get_json()
    return {"Authorization": f"Bearer {r['access']}"}


def _user_id(app: Any, email: str) -> int:
    with app.app_context():
        from jae.core.models import User
        from jae.extensions import db

        return int(db.session.query(User).filter_by(email=email).one().id)


def _make_job(app: Any, user_id: int, dedup_hash: str, **overrides: Any) -> int:
    """Creates a catalog Job plus (unless the job stays untouched/"new") this user's overlay
    row carrying the per-user bits (`review_status`, `deterministic_score`, `ai_score`) that
    used to live on Job itself. Catalog-only overrides (e.g. `is_active`, `discovered_at`) are
    passed straight to Job; overlay overrides are popped off and written to job_user_state."""
    from jae.core.models import Job
    from jae.extensions import db
    from jae.jobs.overlay import get_or_create_job_user_state

    overlay_keys = {"review_status", "deterministic_score", "ai_score"}
    overlay_overrides = {k: v for k, v in overrides.items() if k in overlay_keys}
    job_overrides = {k: v for k, v in overrides.items() if k not in overlay_keys}

    job_defaults: dict[str, Any] = dict(
        dedup_hash=dedup_hash,
        company="Acme",
        title="Engineer",
        source_key="greenhouse",
        location="US, CA",
        apply_url="https://example.com/apply",
    )
    job_defaults.update(job_overrides)
    with app.app_context():
        job = Job(**job_defaults)
        db.session.add(job)
        db.session.commit()
        if overlay_overrides:
            state = get_or_create_job_user_state(user_id, job.id)
            for key, value in overlay_overrides.items():
                setattr(state, key, value)
            db.session.commit()
        return int(job.id)


def _stage_id(client: FlaskClient, headers: dict[str, str], key: str) -> int:
    stages = {s["key"]: s for s in client.get("/api/stages", headers=headers).get_json()}
    return int(stages[key]["id"])


def _track(client: FlaskClient, headers: dict[str, str], job_id: int) -> int:
    return int(client.post(f"/api/jobs/{job_id}/track", headers=headers).get_json()["id"])


def _move_stage(
    client: FlaskClient, headers: dict[str, str], application_id: int, stage_id: int
) -> None:
    resp = client.patch(
        f"/api/applications/{application_id}/stage",
        headers=headers,
        json={"stage_id": stage_id},
    )
    assert resp.status_code == 200


def _add_followup(
    client: FlaskClient,
    headers: dict[str, str],
    application_id: int,
    *,
    due_in_days: int,
    kind: str = "custom",
    title: str = "Follow up",
) -> int:
    due_at = (datetime.now(UTC) + timedelta(days=due_in_days)).isoformat()
    resp = client.post(
        f"/api/applications/{application_id}/followups",
        headers=headers,
        json={"title": title, "due_at": due_at, "kind": kind},
    )
    assert resp.status_code == 201
    return int(resp.get_json()["id"])


def _make_email(app: Any, user_id: int, **overrides: Any) -> int:
    from jae.core.models import EmailMessage
    from jae.extensions import db

    defaults: dict[str, Any] = dict(
        user_id=user_id,
        from_addr="jobs@stripe.com",
        from_domain="stripe.com",
        subject="Update on your application",
        body_text="body",
        received_at=datetime.now(UTC).replace(tzinfo=None),
    )
    defaults.update(overrides)
    with app.app_context():
        email = EmailMessage(**defaults)
        db.session.add(email)
        db.session.commit()
        return int(email.id)


def _add_spend(app: Any, user_id: int, cost_usd: float) -> None:
    from jae.core.models import SpendLog
    from jae.extensions import db

    with app.app_context():
        db.session.add(
            SpendLog(
                user_id=user_id, source="ai_scoring", model="claude-haiku-4-5", cost_usd=cost_usd
            )
        )
        db.session.commit()


def test_dashboard_requires_auth(client: FlaskClient) -> None:
    assert client.get("/api/dashboard").status_code == 401


def _seed_full_scenario(client: FlaskClient, app: Any) -> dict[str, Any]:
    h = _auth(client, "dash@example.com")
    uid = _user_id(app, "dash@example.com")

    # 8 "new" jobs with mixed ai/deterministic scores (some null) to drive top_matches
    # ordering + the limit=6 cap.
    j1 = _make_job(app, uid, "j1", company="J1", title="T1", ai_score=95, deterministic_score=10)
    j2 = _make_job(app, uid, "j2", company="J2", title="T2", ai_score=90, deterministic_score=99)
    j3 = _make_job(app, uid, "j3", company="J3", title="T3", ai_score=90, deterministic_score=50)
    j4 = _make_job(app, uid, "j4", company="J4", title="T4", ai_score=None, deterministic_score=99)
    _make_job(app, uid, "j5", company="J5", title="T5", ai_score=None, deterministic_score=80)
    _make_job(app, uid, "j6", company="J6", title="T6", ai_score=None, deterministic_score=None)
    j7 = _make_job(app, uid, "j7", company="J7", title="T7", ai_score=70, deterministic_score=None)
    j8 = _make_job(app, uid, "j8", company="J8", title="T8", ai_score=60, deterministic_score=60)
    # Separate jobs for the application/pipeline scenario -- tracking flips review_status to
    # "tracked", so these must stay distinct from the j1..j8 new_jobs/top_matches candidates.
    applied_job = _make_job(app, uid, "japplied", company="Applied Co", title="Applied Title")
    interview_job = _make_job(
        app, uid, "jinterview", company="Interview Co", title="Interview Title"
    )
    rejected_job = _make_job(app, uid, "jrejected", company="Rejected Co", title="Rejected Title")

    # Applications across stages, incl. an empty stage (phone_screen).
    applied_id = _track(client, h, applied_job)
    interview_app_id = _track(client, h, interview_job)
    _move_stage(client, h, interview_app_id, _stage_id(client, h, "interview"))
    rejected_app_id = _track(client, h, rejected_job)
    _move_stage(client, h, rejected_app_id, _stage_id(client, h, "rejected"))

    # Follow-ups: one due (past), one not due (future), one past-due but completed (excluded).
    due_id = _add_followup(
        client, h, applied_id, due_in_days=-2, kind="thank_you", title="Thank you"
    )
    _add_followup(client, h, applied_id, due_in_days=5, kind="nudge", title="Not due yet")
    done_id = _add_followup(
        client, h, interview_app_id, due_in_days=-1, kind="custom", title="Done one"
    )
    client.patch(f"/api/followups/{done_id}", headers=h, json={"status": "done"})

    # A favorite.
    client.post("/api/favorites", headers=h, json={"company": "Nvidia"})

    # Unread emails (new + classified count; actioned/dismissed don't).
    _make_email(app, uid, status="new")
    _make_email(app, uid, status="classified")
    _make_email(app, uid, status="actioned")
    _make_email(app, uid, status="dismissed")

    # Spend + budget.
    client.put("/api/budget", headers=h, json={"monthly_budget_usd": 10.0})
    _add_spend(app, uid, 1.42)

    return {
        "headers": h,
        "uid": uid,
        "top_match_ids_in_order": [j1, j2, j3, j7, j8, j4],
        "applied_id": applied_id,
        "due_followup_id": due_id,
    }


def test_dashboard_counts(client: FlaskClient, app: Any) -> None:
    ctx = _seed_full_scenario(client, app)
    body = client.get("/api/dashboard", headers=ctx["headers"]).get_json()

    # j1..j8 stay "new"; tracked_job/rejected_job flip to "tracked" once /track is called.
    assert body["counts"]["new_jobs"] == 8
    assert body["counts"]["active_applications"] == 2  # applied + interview, not rejected
    assert body["counts"]["followups_due"] == 1
    assert body["counts"]["emails_unread"] == 2
    assert body["counts"]["favorites"] == 1


def test_dashboard_pipeline_includes_empty_stage_ordered(client: FlaskClient, app: Any) -> None:
    ctx = _seed_full_scenario(client, app)
    body = client.get("/api/dashboard", headers=ctx["headers"]).get_json()

    pipeline = body["pipeline"]
    assert [p["order"] for p in pipeline] == sorted(p["order"] for p in pipeline)
    by_key = {p["stage_key"]: p for p in pipeline}
    assert by_key["applied"]["count"] == 1
    assert by_key["interview"]["count"] == 1
    assert by_key["rejected"]["count"] == 1
    assert by_key["phone_screen"]["count"] == 0  # empty stage still present
    assert by_key["applied"]["group"] == "open"
    assert by_key["rejected"]["group"] == "closed"
    assert by_key["applied"]["stage_name"] == "Applied"


def test_dashboard_top_matches_ordering_and_limit(client: FlaskClient, app: Any) -> None:
    ctx = _seed_full_scenario(client, app)
    body = client.get("/api/dashboard", headers=ctx["headers"]).get_json()

    top = body["top_matches"]
    assert len(top) == 6
    assert [m["job_id"] for m in top] == ctx["top_match_ids_in_order"]
    assert top[0]["company"] == "J1"
    assert top[0]["ai_score"] == 95
    assert top[0]["location"] == "US, CA"
    assert top[0]["apply_url"] == "https://example.com/apply"


def test_dashboard_excludes_delisted_jobs(client: FlaskClient, app: Any) -> None:
    # A delisted (is_active=False) new job must not be counted or surfaced, matching the Inbox
    # (/api/jobs excludes is_active=False by default). Give it a top score so a missing filter
    # would visibly break both new_jobs and top_matches.
    ctx = _seed_full_scenario(client, app)
    _make_job(
        app,
        ctx["uid"],
        "jdelisted",
        company="Delisted Co",
        title="Delisted",
        ai_score=100,
        deterministic_score=100,
        is_active=False,
    )
    body = client.get("/api/dashboard", headers=ctx["headers"]).get_json()
    assert body["counts"]["new_jobs"] == 8  # delisted new job excluded
    assert all(m["company"] != "Delisted Co" for m in body["top_matches"])
    assert body["top_matches"][0]["company"] == "J1"  # score-100 delisted did not jump to #1


def test_dashboard_top_matches_are_recent_high_fit_untracked(client: FlaskClient, app: Any) -> None:
    # The dashboard's top matches are recent (last 14 days), still-new jobs ranked by score: a
    # 2-days-old score-100 job is included and ranks first; one older than the window is excluded.
    from datetime import UTC, datetime, timedelta

    ctx = _seed_full_scenario(client, app)
    _make_job(
        app,
        ctx["uid"],
        "jrecent",
        company="Recent Co",
        title="Recent",
        ai_score=100,
        discovered_at=datetime.now(UTC).replace(tzinfo=None) - timedelta(days=2),
    )
    _make_job(
        app,
        ctx["uid"],
        "jold",
        company="Old Co",
        title="Old",
        ai_score=100,
        discovered_at=datetime.now(UTC).replace(tzinfo=None) - timedelta(days=40),
    )
    body = client.get("/api/dashboard", headers=ctx["headers"]).get_json()
    companies = [m["company"] for m in body["top_matches"]]
    assert "Old Co" not in companies  # older than the recent window -> excluded
    assert "Recent Co" in companies  # within the window -> included
    assert body["top_matches"][0]["company"] == "Recent Co"  # score-100 recent ranks first


def test_dashboard_followups_due_only_due_ordered_limited(client: FlaskClient, app: Any) -> None:
    ctx = _seed_full_scenario(client, app)
    body = client.get("/api/dashboard", headers=ctx["headers"]).get_json()

    due = body["followups_due"]
    assert len(due) == 1
    assert due[0]["followup_id"] == ctx["due_followup_id"]
    assert due[0]["application_id"] == ctx["applied_id"]
    assert due[0]["company"] == "Applied Co"
    assert due[0]["title"] == "Applied Title"
    assert due[0]["kind"] == "thank_you"
    assert due[0]["due_at"] is not None


def test_dashboard_budget_matches_spend_status(client: FlaskClient, app: Any) -> None:
    ctx = _seed_full_scenario(client, app)
    dashboard_body = client.get("/api/dashboard", headers=ctx["headers"]).get_json()
    spend_status_body = client.get("/api/spend/status", headers=ctx["headers"]).get_json()

    assert dashboard_body["budget"] == spend_status_body
    assert dashboard_body["budget"]["month_to_date_usd"] == 1.42
    assert dashboard_body["budget"]["budget_usd"] == 10.0


def test_dashboard_has_generated_at(client: FlaskClient, app: Any) -> None:
    ctx = _seed_full_scenario(client, app)
    body = client.get("/api/dashboard", headers=ctx["headers"]).get_json()
    assert body["generated_at"] is not None


def test_dashboard_applications_are_isolated_but_shared_catalog_is_visible_to_both(
    client: FlaskClient, app: Any
) -> None:
    """Applications/follow-ups/favorites/spend stay genuinely per-user, but `job` is now a
    shared catalog: a second user with no job_user_state overlay at all sees every one of the
    first user's catalog jobs -- including the 3 the first user already tracked/rejected -- as
    "new" too, since "new" is a property of *this user's* overlay row (missing = new), not of
    the job itself."""
    ctx = _seed_full_scenario(client, app)

    h2 = _auth(client, "dash-other@example.com")
    body2 = client.get("/api/dashboard", headers=h2).get_json()

    # j1..j8 (8) + applied_job/interview_job/rejected_job (3, tracked/rejected for user 1 only)
    # = 11 catalog jobs, all still "new" for user 2.
    assert body2["counts"] == {
        "new_jobs": 11,
        "active_applications": 0,
        "followups_due": 0,
        "emails_unread": 0,
        "favorites": 0,
        "reminders_due": 0,
    }
    assert len(body2["top_matches"]) == 6
    assert all(
        m["ai_score"] is None and m["deterministic_score"] is None for m in body2["top_matches"]
    )
    assert body2["followups_due"] == []
    assert body2["reminders_due"] == []
    assert all(p["count"] == 0 for p in body2["pipeline"])
    assert body2["budget"]["month_to_date_usd"] == 0

    # User 1's own dashboard is unaffected by user 2 registering and viewing the same catalog.
    body1 = client.get("/api/dashboard", headers=ctx["headers"]).get_json()
    assert body1["counts"]["new_jobs"] == 8


def test_dashboard_counts_due_contact_reminders(client: FlaskClient, app: Any) -> None:
    h = _auth(client, "reminders@example.com")
    cid = client.post("/api/contacts", headers=h, json={"name": "Dana"}).get_json()["id"]

    overdue = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    future = (datetime.now(UTC) + timedelta(days=30)).isoformat()
    client.post(
        f"/api/contacts/{cid}/interactions",
        headers=h,
        json={"kind": "reminder", "body": "Ping Dana", "due_at": overdue},
    )
    client.post(
        f"/api/contacts/{cid}/interactions",
        headers=h,
        json={"kind": "reminder", "body": "Later", "due_at": future},
    )
    # A logged note is never a due reminder.
    client.post(f"/api/contacts/{cid}/interactions", headers=h, json={"kind": "note", "body": "hi"})

    data = client.get("/api/dashboard", headers=h).get_json()
    assert data["counts"]["reminders_due"] == 1
    assert [r["contact_id"] for r in data["reminders_due"]] == [cid]
    assert data["reminders_due"][0]["name"] == "Dana"
    assert data["reminders_due"][0]["body"] == "Ping Dana"
