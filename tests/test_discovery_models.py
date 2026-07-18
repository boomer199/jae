"""Tests for the Phase 2 discovery schema — JobSource, RawJob, Job, ImportRun, ImportRunSource."""

from datetime import datetime

from flask import Flask

from jae.extensions import db


def test_job_source_global_and_job_roundtrip(app: Flask) -> None:
    from jae.core.models import ImportRun, Job, JobSource, User

    with app.app_context():
        src = JobSource(key="stripe", source_type="greenhouse", config={"slug": "stripe"})
        db.session.add(src)  # global source: user_id stays None
        user = User(email="a@example.com", password_hash="x", display_name="A")
        db.session.add(user)
        db.session.flush()
        run = ImportRun(user_id=user.id, status="running")
        db.session.add(run)
        db.session.flush()
        job = Job(
            user_id=user.id,
            dedup_hash="abc",
            company="Stripe",
            title="SWE Intern",
            location="SF",
            source_key="greenhouse",
            apply_url="https://x",
            review_status="new",
        )
        db.session.add(job)
        db.session.commit()

        assert db.session.get(JobSource, src.id).user_id is None
        loaded = db.session.query(Job).filter_by(user_id=user.id).one()
        assert loaded.review_status == "new"
        assert loaded.deterministic_score is None
        assert isinstance(loaded.discovered_at, datetime)


def test_job_unique_per_user_dedup_hash(app: Flask) -> None:
    from sqlalchemy.exc import IntegrityError

    from jae.core.models import Job, User

    with app.app_context():
        u = User(email="b@example.com", password_hash="x", display_name="B")
        db.session.add(u)
        db.session.flush()
        for _ in range(2):
            db.session.add(
                Job(
                    user_id=u.id,
                    dedup_hash="same",
                    company="C",
                    title="T",
                    location="L",
                    source_key="s",
                    apply_url="u",
                    review_status="new",
                )
            )
        raised = False
        try:
            db.session.commit()
        except IntegrityError:
            raised = True
        assert raised
