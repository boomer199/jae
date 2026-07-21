"""Tests for the Phase 4a pipeline schema — Application, StageTransition, ApplicationTag, Note."""

from flask import Flask
from sqlalchemy.exc import IntegrityError

from jae.core.models import Job, Stage, User
from jae.extensions import db


def _make_user_job_stage(email: str = "a@example.com") -> tuple[User, Job, Stage]:
    user = User(email=email, password_hash="x", display_name="A")
    db.session.add(user)
    db.session.flush()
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
    return user, job, stage


def test_application_roundtrips(app: Flask) -> None:
    from jae.core.models import Application

    with app.app_context():
        user, job, stage = _make_user_job_stage()
        application = Application(user_id=user.id, job_id=job.id, stage_id=stage.id)
        db.session.add(application)
        db.session.commit()

        loaded = db.session.query(Application).filter_by(user_id=user.id).one()
        assert loaded.job_id == job.id
        assert loaded.stage_id == stage.id
        assert loaded.created_at is not None
        assert loaded.updated_at is not None
        assert loaded.stage_entered_at is not None


def test_application_unique_per_user_job(app: Flask) -> None:
    from jae.core.models import Application

    with app.app_context():
        user, job, stage = _make_user_job_stage()
        db.session.add(Application(user_id=user.id, job_id=job.id, stage_id=stage.id))
        db.session.commit()

        db.session.add(Application(user_id=user.id, job_id=job.id, stage_id=stage.id))
        raised = False
        try:
            db.session.commit()
        except IntegrityError:
            raised = True
        assert raised


def test_stage_transition_from_none_persists(app: Flask) -> None:
    from jae.core.models import Application, StageTransition

    with app.app_context():
        user, job, stage = _make_user_job_stage()
        application = Application(user_id=user.id, job_id=job.id, stage_id=stage.id)
        db.session.add(application)
        db.session.flush()
        db.session.add(
            StageTransition(application_id=application.id, from_stage_id=None, to_stage_id=stage.id)
        )
        db.session.commit()

        loaded = db.session.query(StageTransition).filter_by(application_id=application.id).one()
        assert loaded.from_stage_id is None
        assert loaded.to_stage_id == stage.id
        assert loaded.note == ""
        assert loaded.created_at is not None


def test_application_tag_pair_unique(app: Flask) -> None:
    from jae.core.models import Application, ApplicationTag, Tag

    with app.app_context():
        user, job, stage = _make_user_job_stage()
        application = Application(user_id=user.id, job_id=job.id, stage_id=stage.id)
        tag = Tag(user_id=user.id, name="remote")
        db.session.add_all([application, tag])
        db.session.flush()

        db.session.add(ApplicationTag(application_id=application.id, tag_id=tag.id))
        db.session.commit()

        db.session.add(ApplicationTag(application_id=application.id, tag_id=tag.id))
        raised = False
        try:
            db.session.commit()
        except IntegrityError:
            raised = True
        assert raised


def test_note_persists(app: Flask) -> None:
    from jae.core.models import Application, Note

    with app.app_context():
        user, job, stage = _make_user_job_stage()
        application = Application(user_id=user.id, job_id=job.id, stage_id=stage.id)
        db.session.add(application)
        db.session.flush()
        db.session.add(Note(application_id=application.id, body="Called recruiter."))
        db.session.commit()

        loaded = db.session.query(Note).filter_by(application_id=application.id).one()
        assert loaded.body == "Called recruiter."
        assert loaded.created_at is not None
