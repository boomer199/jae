"""Tests for the Phase 5c data model — EmailMessage, EmailIntakeSettings."""

from flask import Flask
from sqlalchemy.exc import IntegrityError

from jae.core.models import Application, Job, Stage, User
from jae.extensions import db


def _make_user(email: str = "email-a@example.com") -> User:
    user = User(email=email, password_hash="x", display_name="A")
    db.session.add(user)
    db.session.flush()
    return user


def _make_application(user: User) -> Application:
    job = Job(
        user_id=user.id,
        dedup_hash="hash1",
        company="Acme",
        title="Engineer",
        source_key="greenhouse",
    )
    stage = Stage(user_id=user.id, key="applied", display_name="Applied", order=0, group_="open")
    db.session.add_all([job, stage])
    db.session.flush()
    application = Application(user_id=user.id, job_id=job.id, stage_id=stage.id)
    db.session.add(application)
    db.session.flush()
    return application


def test_email_message_roundtrip_with_defaults(app: Flask) -> None:
    from datetime import UTC, datetime

    from jae.core.models import EmailMessage

    with app.app_context():
        user = _make_user()
        received = datetime.now(UTC).replace(tzinfo=None)
        db.session.add(
            EmailMessage(
                user_id=user.id,
                from_addr="jobs@stripe.com",
                from_domain="stripe.com",
                subject="Update on your application",
                body_text="We regret to inform you...",
                received_at=received,
            )
        )
        db.session.commit()

        loaded = db.session.query(EmailMessage).filter_by(user_id=user.id).one()
        assert loaded.from_addr == "jobs@stripe.com"
        assert loaded.from_domain == "stripe.com"
        assert loaded.subject == "Update on your application"
        assert loaded.body_text == "We regret to inform you..."
        assert loaded.received_at is not None
        assert loaded.matched_application_id is None
        assert loaded.classification is None
        assert loaded.status == "new"
        assert loaded.proposed_action is None
        assert loaded.auto_applied is False
        assert loaded.applied_transition_id is None
        assert loaded.prev_stage_id is None
        assert loaded.created_at is not None


def test_email_message_json_fields_survive_roundtrip(app: Flask) -> None:
    """classification/proposed_action are JSON columns -- must persist through a fresh query,
    not just be readable off the still-attached in-memory instance."""
    from datetime import UTC, datetime

    from jae.core.models import EmailMessage

    with app.app_context():
        user = _make_user("email-b@example.com")
        application = _make_application(user)
        received = datetime.now(UTC).replace(tzinfo=None)
        classification = {
            "type": "rejection",
            "importance": "high",
            "confidence": 0.95,
            "summary": "Not moving forward.",
        }
        proposed_action = {"kind": "move_stage", "target_stage_id": None}
        application_id = application.id
        email = EmailMessage(
            user_id=user.id,
            from_addr="jobs@stripe.com",
            from_domain="stripe.com",
            subject="Re: your application",
            body_text="Body",
            received_at=received,
            matched_application_id=application_id,
            classification=classification,
            proposed_action=proposed_action,
        )
        db.session.add(email)
        db.session.commit()
        email_id = email.id
        db.session.expunge_all()

        loaded = db.session.query(EmailMessage).filter_by(id=email_id).one()
        assert loaded.classification == classification
        assert loaded.proposed_action == proposed_action
        assert loaded.matched_application_id == application_id


def test_email_message_auto_applied_fields(app: Flask) -> None:
    from datetime import UTC, datetime

    from jae.core.models import EmailMessage, StageTransition

    with app.app_context():
        user = _make_user("email-c@example.com")
        application = _make_application(user)
        rejected_stage = Stage(
            user_id=user.id,
            key="rejected",
            display_name="Rejected",
            order=1,
            group_="closed",
            closed_reason="rejected",
        )
        db.session.add(rejected_stage)
        db.session.flush()
        transition = StageTransition(
            application_id=application.id,
            from_stage_id=application.stage_id,
            to_stage_id=rejected_stage.id,
            note="Auto-closed from email: Not moving forward.",
        )
        db.session.add(transition)
        db.session.flush()
        received = datetime.now(UTC).replace(tzinfo=None)
        db.session.add(
            EmailMessage(
                user_id=user.id,
                from_addr="jobs@stripe.com",
                from_domain="stripe.com",
                subject="Re: your application",
                body_text="Body",
                received_at=received,
                matched_application_id=application.id,
                status="actioned",
                auto_applied=True,
                applied_transition_id=transition.id,
                prev_stage_id=application.stage_id,
            )
        )
        db.session.commit()

        loaded = db.session.query(EmailMessage).filter_by(user_id=user.id).one()
        assert loaded.status == "actioned"
        assert loaded.auto_applied is True
        assert loaded.applied_transition_id == transition.id
        assert loaded.prev_stage_id == application.stage_id


def test_email_intake_settings_roundtrip_with_defaults(app: Flask) -> None:
    from jae.core.models import EmailIntakeSettings

    with app.app_context():
        user = _make_user("email-d@example.com")
        db.session.add(EmailIntakeSettings(user_id=user.id, inbound_token="tok-abc123"))
        db.session.commit()

        loaded = db.session.query(EmailIntakeSettings).filter_by(user_id=user.id).one()
        assert loaded.enabled is False
        assert loaded.auto_reject_enabled is False
        assert loaded.inbound_token == "tok-abc123"
        assert loaded.reject_confidence == 0.9
        assert loaded.updated_at is not None


def test_email_intake_settings_unique_per_user(app: Flask) -> None:
    from jae.core.models import EmailIntakeSettings

    with app.app_context():
        user = _make_user("email-e@example.com")
        db.session.add(EmailIntakeSettings(user_id=user.id, inbound_token="tok-1"))
        db.session.commit()

        db.session.add(EmailIntakeSettings(user_id=user.id, inbound_token="tok-2"))
        raised = False
        try:
            db.session.commit()
        except IntegrityError:
            raised = True
        assert raised


def test_email_intake_settings_token_unique(app: Flask) -> None:
    from jae.core.models import EmailIntakeSettings

    with app.app_context():
        user_a = _make_user("email-f@example.com")
        user_b = _make_user("email-g@example.com")
        db.session.add(EmailIntakeSettings(user_id=user_a.id, inbound_token="dup-token"))
        db.session.commit()

        db.session.add(EmailIntakeSettings(user_id=user_b.id, inbound_token="dup-token"))
        raised = False
        try:
            db.session.commit()
        except IntegrityError:
            raised = True
        assert raised
