"""Tests for the Phase 4b rule engine: get_or_create_default_rules, apply_rules_on_stage_entry,
and its wiring into the applications stage-move endpoint."""

from datetime import UTC, datetime, timedelta
from typing import Any

from flask import Flask
from flask.testing import FlaskClient

from jae.core.models import Application, Job, RoleType, User
from jae.extensions import db


def _make_user(email: str = "a@example.com") -> User:
    user = User(email=email, password_hash="x", display_name="A")
    db.session.add(user)
    db.session.commit()
    return user


def _make_application(
    user: User, dedup_hash: str = "h1", role_type_id: int | None = None
) -> Application:
    from jae.pipeline.stages import first_open_stage

    job = Job(
        user_id=user.id,
        dedup_hash=dedup_hash,
        company="Acme",
        title="Engineer",
        source_key="gh",
        role_type_id=role_type_id,
    )
    db.session.add(job)
    db.session.flush()
    stage = first_open_stage(user.id)
    application = Application(user_id=user.id, job_id=job.id, stage_id=stage.id)
    db.session.add(application)
    db.session.commit()
    return application


def test_get_or_create_default_rules_seeds_two_once(app: Flask) -> None:
    from jae.followups.rules import get_or_create_default_rules

    with app.app_context():
        user = _make_user()

        first = get_or_create_default_rules(user.id)
        assert len(first) == 2
        assert {r.kind for r in first} == {"nudge", "thank_you"}

        second = get_or_create_default_rules(user.id)
        assert [r.id for r in second] == [r.id for r in first]


def test_default_rules_resolve_to_the_users_stage_ids(app: Flask) -> None:
    from jae.followups.rules import get_or_create_default_rules
    from jae.pipeline.stages import get_or_create_default_stages

    with app.app_context():
        user = _make_user()
        stages = {s.key: s.id for s in get_or_create_default_stages(user.id)}

        rules = {r.kind: r for r in get_or_create_default_rules(user.id)}
        assert rules["nudge"].trigger_stage_id == stages["applied"]
        assert rules["nudge"].delay_days == 5
        assert rules["thank_you"].trigger_stage_id == stages["interview"]
        assert rules["thank_you"].delay_days == 1


def test_apply_rules_on_stage_entry_creates_follow_up_for_matching_rule(app: Flask) -> None:
    from jae.core.models import FollowUp
    from jae.followups.rules import apply_rules_on_stage_entry, get_or_create_default_rules

    with app.app_context():
        user = _make_user()
        get_or_create_default_rules(user.id)
        application = _make_application(user)  # lands at "applied" (first open stage)

        before = datetime.now(UTC)
        created = apply_rules_on_stage_entry(application, application.stage_id)
        after = datetime.now(UTC)

        assert created == 1
        follow_up = db.session.query(FollowUp).filter_by(application_id=application.id).one()
        assert follow_up.kind == "nudge"
        assert follow_up.status == "pending"
        due_at = follow_up.due_at
        due = due_at.replace(tzinfo=UTC) if due_at.tzinfo is None else due_at
        assert before + timedelta(days=5) <= due <= after + timedelta(days=5)


def test_apply_rules_on_stage_entry_idempotent_on_second_entry(app: Flask) -> None:
    from jae.core.models import FollowUp
    from jae.followups.rules import apply_rules_on_stage_entry, get_or_create_default_rules

    with app.app_context():
        user = _make_user()
        get_or_create_default_rules(user.id)
        application = _make_application(user)

        first = apply_rules_on_stage_entry(application, application.stage_id)
        second = apply_rules_on_stage_entry(application, application.stage_id)

        assert first == 1
        assert second == 0
        assert db.session.query(FollowUp).filter_by(application_id=application.id).count() == 1


def test_apply_rules_on_stage_entry_no_match_creates_none(app: Flask) -> None:
    from jae.core.models import FollowUp
    from jae.followups.rules import apply_rules_on_stage_entry, get_or_create_default_rules
    from jae.pipeline.stages import get_or_create_default_stages

    with app.app_context():
        user = _make_user()
        get_or_create_default_rules(user.id)
        application = _make_application(user)
        stages = {s.key: s.id for s in get_or_create_default_stages(user.id)}

        created = apply_rules_on_stage_entry(application, stages["offer"])

        assert created == 0
        assert db.session.query(FollowUp).filter_by(application_id=application.id).count() == 0


def test_apply_rules_on_stage_entry_respects_role_scoping(app: Flask) -> None:
    from jae.core.models import FollowUp, FollowUpRule
    from jae.followups.rules import apply_rules_on_stage_entry
    from jae.pipeline.stages import get_or_create_default_stages

    with app.app_context():
        user = _make_user()
        stages = {s.key: s.id for s in get_or_create_default_stages(user.id)}
        swe = RoleType(user_id=user.id, key="swe", display_name="Software Engineer")
        pm = RoleType(user_id=user.id, key="pm", display_name="Product Manager")
        db.session.add_all([swe, pm])
        db.session.flush()
        rule = FollowUpRule(
            user_id=user.id,
            name="SWE-only nudge",
            trigger_stage_id=stages["applied"],
            delay_days=2,
            kind="custom",
            role_type_id=swe.id,
        )
        db.session.add(rule)
        db.session.commit()

        pm_application = _make_application(user, dedup_hash="pm-job", role_type_id=pm.id)
        created_pm = apply_rules_on_stage_entry(pm_application, pm_application.stage_id)
        assert created_pm == 0

        swe_application = _make_application(user, dedup_hash="swe-job", role_type_id=swe.id)
        created_swe = apply_rules_on_stage_entry(swe_application, swe_application.stage_id)
        assert created_swe == 1
        follow_up = db.session.query(FollowUp).filter_by(application_id=swe_application.id).one()
        assert follow_up.kind == "custom"


def test_apply_rules_on_stage_entry_inactive_rule_skipped(app: Flask) -> None:
    from jae.core.models import FollowUp
    from jae.followups.rules import apply_rules_on_stage_entry, get_or_create_default_rules

    with app.app_context():
        user = _make_user()
        rules = get_or_create_default_rules(user.id)
        for rule in rules:
            rule.is_active = False
        db.session.commit()
        application = _make_application(user)

        created = apply_rules_on_stage_entry(application, application.stage_id)

        assert created == 0
        assert db.session.query(FollowUp).filter_by(application_id=application.id).count() == 0


def test_apply_rules_on_stage_entry_survives_two_non_dismissed_rows_for_same_pair(
    app: Flask,
) -> None:
    """PATCH /api/followups/<id> can move a follow-up's status back to "pending", so two
    non-dismissed FollowUps can legitimately exist for the same (application_id, rule_id).
    The idempotency check must be presence-only (.first()), not .one_or_none() — a second
    non-dismissed row must not raise MultipleResultsFound on the next stage entry."""
    from jae.core.models import FollowUp
    from jae.followups.rules import apply_rules_on_stage_entry, get_or_create_default_rules

    with app.app_context():
        user = _make_user()
        get_or_create_default_rules(user.id)
        application = _make_application(user)  # lands at "applied" (first open stage)

        # 1st entry: creates follow-up #1 (pending).
        assert apply_rules_on_stage_entry(application, application.stage_id) == 1
        first = db.session.query(FollowUp).filter_by(application_id=application.id).one()
        first.status = "dismissed"
        db.session.commit()

        # 2nd entry: #1 is dismissed, so a new follow-up #2 is created (pending).
        assert apply_rules_on_stage_entry(application, application.stage_id) == 1

        # Simulate PATCH /api/followups/<id> setting #1's status back to "pending" — now
        # there are two non-dismissed rows for the same (application_id, rule_id).
        first.status = "pending"
        db.session.commit()
        assert (
            db.session.query(FollowUp)
            .filter(FollowUp.application_id == application.id, FollowUp.status != "dismissed")
            .count()
            == 2
        )

        # 3rd entry must not raise MultipleResultsFound, and must not create a 3rd duplicate.
        third = apply_rules_on_stage_entry(application, application.stage_id)
        assert third == 0
        assert db.session.query(FollowUp).filter_by(application_id=application.id).count() == 2


def _auth(client: FlaskClient, email: str = "a@example.com") -> dict[str, str]:
    r = client.post(
        "/api/auth/register",
        json={"email": email, "password": "hunter2length", "display_name": "A"},
    ).get_json()
    return {"Authorization": f"Bearer {r['access']}"}


def test_stage_move_endpoint_creates_follow_up_via_hook(client: FlaskClient, app: Any) -> None:
    """The default 'Interview thank-you' rule (trigger=interview) must fire when the stage-move
    endpoint moves an application into that stage."""
    h = _auth(client)
    with app.app_context():
        from jae.core.models import Job, User
        from jae.followups.rules import get_or_create_default_rules

        user = db.session.query(User).filter_by(email="a@example.com").one()
        get_or_create_default_rules(user.id)
        job = Job(
            user_id=user.id, dedup_hash="h1", company="Acme", title="Engineer", source_key="gh"
        )
        db.session.add(job)
        db.session.commit()
        job_id = job.id

    application_id = client.post(f"/api/jobs/{job_id}/track", headers=h).get_json()["id"]
    stages = {s["key"]: s for s in client.get("/api/stages", headers=h).get_json()}

    moved = client.patch(
        f"/api/applications/{application_id}/stage",
        headers=h,
        json={"stage_id": stages["interview"]["id"]},
    )
    assert moved.status_code == 200

    with app.app_context():
        from jae.core.models import FollowUp

        follow_ups = db.session.query(FollowUp).filter_by(application_id=application_id).all()
        assert len(follow_ups) == 1
        assert follow_ups[0].kind == "thank_you"


def test_stage_move_never_fails_when_rule_engine_raises(client: FlaskClient, app: Any) -> None:
    """A rule-engine error must be swallowed (logged) and the stage move must still succeed."""
    h = _auth(client)
    with app.app_context():
        from jae.core.models import Job, User

        user = db.session.query(User).filter_by(email="a@example.com").one()
        job = Job(
            user_id=user.id, dedup_hash="h1", company="Acme", title="Engineer", source_key="gh"
        )
        db.session.add(job)
        db.session.commit()
        job_id = job.id

    application_id = client.post(f"/api/jobs/{job_id}/track", headers=h).get_json()["id"]
    stages = {s["key"]: s for s in client.get("/api/stages", headers=h).get_json()}

    import jae.api.applications as applications_module

    def _boom(*_args: Any, **_kwargs: Any) -> int:
        raise RuntimeError("simulated rule engine failure")

    original = applications_module.apply_rules_on_stage_entry
    applications_module.apply_rules_on_stage_entry = _boom  # type: ignore[assignment]
    try:
        resp = client.patch(
            f"/api/applications/{application_id}/stage",
            headers=h,
            json={"stage_id": stages["phone_screen"]["id"]},
        )
    finally:
        applications_module.apply_rules_on_stage_entry = original  # type: ignore[assignment]

    assert resp.status_code == 200
    assert resp.get_json()["stage"]["id"] == stages["phone_screen"]["id"]
