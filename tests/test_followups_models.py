"""Tests for the Phase 4b follow-up schema — FollowUpRule, FollowUp."""

from flask import Flask

from jae.core.models import Stage, User
from jae.extensions import db


def _make_user_and_stage(email: str = "a@example.com") -> tuple[User, Stage]:
    user = User(email=email, password_hash="x", display_name="A")
    db.session.add(user)
    db.session.flush()
    stage = Stage(user_id=user.id, key="applied", display_name="Applied", order=0, group_="open")
    db.session.add(stage)
    db.session.flush()
    return user, stage


def test_follow_up_rule_roundtrips(app: Flask) -> None:
    from jae.core.models import FollowUpRule

    with app.app_context():
        user, stage = _make_user_and_stage()
        rule = FollowUpRule(
            user_id=user.id,
            name="Application nudge",
            trigger_stage_id=stage.id,
            delay_days=5,
            kind="nudge",
        )
        db.session.add(rule)
        db.session.commit()

        loaded = db.session.query(FollowUpRule).filter_by(user_id=user.id).one()
        assert loaded.name == "Application nudge"
        assert loaded.trigger_stage_id == stage.id
        assert loaded.delay_days == 5
        assert loaded.kind == "nudge"
        assert loaded.role_type_id is None
        assert loaded.is_active is True
        assert loaded.created_at is not None


def test_follow_up_rule_role_type_nullable(app: Flask) -> None:
    from jae.core.models import FollowUpRule, RoleType

    with app.app_context():
        user, stage = _make_user_and_stage()
        role = RoleType(user_id=user.id, key="swe", display_name="Software Engineer")
        db.session.add(role)
        db.session.flush()

        rule = FollowUpRule(
            user_id=user.id,
            name="SWE-only nudge",
            trigger_stage_id=stage.id,
            delay_days=3,
            kind="custom",
            role_type_id=role.id,
        )
        db.session.add(rule)
        db.session.commit()

        loaded = db.session.query(FollowUpRule).filter_by(name="SWE-only nudge").one()
        assert loaded.role_type_id == role.id


def test_follow_up_roundtrips_with_defaults(app: Flask) -> None:
    from datetime import UTC, datetime

    from jae.core.models import Application, FollowUp, Job

    with app.app_context():
        user, stage = _make_user_and_stage()
        job = Job(
            user_id=user.id, dedup_hash="h1", company="Acme", title="Engineer", source_key="gh"
        )
        db.session.add(job)
        db.session.flush()
        application = Application(user_id=user.id, job_id=job.id, stage_id=stage.id)
        db.session.add(application)
        db.session.flush()

        due = datetime.now(UTC).replace(tzinfo=None)
        follow_up = FollowUp(
            user_id=user.id,
            application_id=application.id,
            kind="nudge",
            title="Follow up on application",
            due_at=due,
        )
        db.session.add(follow_up)
        db.session.commit()

        loaded = db.session.query(FollowUp).filter_by(application_id=application.id).one()
        assert loaded.rule_id is None
        assert loaded.status == "pending"
        assert loaded.draft_subject == ""
        assert loaded.draft_body == ""
        assert loaded.drafted_at is None
        assert loaded.completed_at is None
        assert loaded.created_at is not None


def test_follow_up_rule_id_set_when_created_from_rule(app: Flask) -> None:
    from datetime import UTC, datetime

    from jae.core.models import Application, FollowUp, FollowUpRule, Job

    with app.app_context():
        user, stage = _make_user_and_stage()
        job = Job(
            user_id=user.id, dedup_hash="h1", company="Acme", title="Engineer", source_key="gh"
        )
        rule = FollowUpRule(
            user_id=user.id,
            name="Application nudge",
            trigger_stage_id=stage.id,
            delay_days=5,
            kind="nudge",
        )
        db.session.add_all([job, rule])
        db.session.flush()
        application = Application(user_id=user.id, job_id=job.id, stage_id=stage.id)
        db.session.add(application)
        db.session.flush()

        follow_up = FollowUp(
            user_id=user.id,
            application_id=application.id,
            rule_id=rule.id,
            kind=rule.kind,
            title=rule.name,
            due_at=datetime.now(UTC).replace(tzinfo=None),
        )
        db.session.add(follow_up)
        db.session.commit()

        loaded = db.session.query(FollowUp).filter_by(application_id=application.id).one()
        assert loaded.rule_id == rule.id
