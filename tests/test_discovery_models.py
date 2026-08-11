"""Tests for the discovery schema — global JobSource, shared-catalog Job (+ per-user overlay),
global ImportRun, ImportRunSource."""

from datetime import datetime

from flask import Flask

from jae.extensions import db


def test_job_source_global_and_job_roundtrip(app: Flask) -> None:
    from jae.core.models import ImportRun, Job, JobSource, User
    from jae.jobs.overlay import get_or_create_job_user_state

    with app.app_context():
        src = JobSource(key="stripe", source_type="greenhouse", config={"slug": "stripe"})
        db.session.add(src)  # global source: user_id stays None
        user = User(email="a@example.com", password_hash="x", display_name="A")
        db.session.add(user)
        db.session.flush()
        run = ImportRun(status="running")  # global run: discovery has no user scope
        db.session.add(run)
        db.session.flush()
        job = Job(
            dedup_hash="abc",
            company="Stripe",
            title="SWE Intern",
            location="SF",
            source_key="greenhouse",
            apply_url="https://x",
        )
        db.session.add(job)
        db.session.commit()
        # Per-user triage/scores live on the overlay now, not on the shared catalog Job.
        state = get_or_create_job_user_state(user.id, job.id)
        db.session.commit()

        assert db.session.get(JobSource, src.id).user_id is None
        loaded = db.session.query(Job).filter_by(dedup_hash="abc").one()
        assert state.review_status == "new"
        assert state.deterministic_score is None
        assert isinstance(loaded.discovered_at, datetime)


def test_job_dedup_hash_globally_unique(app: Flask) -> None:
    from sqlalchemy.exc import IntegrityError

    from jae.core.models import Job

    with app.app_context():
        for _ in range(2):
            db.session.add(
                Job(
                    dedup_hash="same",
                    company="C",
                    title="T",
                    location="L",
                    source_key="s",
                    apply_url="u",
                )
            )
        raised = False
        try:
            db.session.commit()
        except IntegrityError:
            raised = True
        assert raised
