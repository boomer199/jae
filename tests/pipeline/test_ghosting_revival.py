"""Email revival: an inbound email matching a ghosted application moves it back to its
pre-ghost stage before classification; gated by ghosting_enabled."""

from datetime import UTC, datetime

from jae.core.models import Application, Job, StageTransition, User
from jae.extensions import db
from jae.pipeline.automation_settings import get_or_create_pipeline_automation_settings
from jae.pipeline.ghosting import revive_if_ghosted
from jae.pipeline.stages import get_or_create_default_stages


def _fixture(email: str = "r@example.com", *, enabled: bool = True) -> tuple[int, Application]:
    user = User(email=email, password_hash="x", display_name="R")
    db.session.add(user)
    db.session.commit()
    stages = get_or_create_default_stages(user.id)
    by_key = {s.key: s for s in stages}
    settings = get_or_create_pipeline_automation_settings(user.id)
    settings.ghosting_enabled = enabled
    job = Job(user_id=user.id, dedup_hash=email, company="Acme", title="Eng", source_key="s")
    db.session.add(job)
    db.session.commit()
    app_row = Application(
        user_id=user.id,
        job_id=job.id,
        stage_id=by_key["ghosted"].id,
        stage_entered_at=datetime.now(UTC),
    )
    db.session.add(app_row)
    db.session.commit()
    # Record the transition that ghosted it (from phone_screen -> ghosted).
    db.session.add(
        StageTransition(
            application_id=app_row.id,
            from_stage_id=by_key["phone_screen"].id,
            to_stage_id=by_key["ghosted"].id,
            note="Auto-ghosted after 21 days idle",
        )
    )
    db.session.commit()
    return user.id, app_row


def test_revives_to_pre_ghost_stage(app):
    with app.app_context():
        user_id, app_row = _fixture()
        by_key = {s.key: s for s in get_or_create_default_stages(user_id)}
        revived = revive_if_ghosted(user_id, [app_row])
        db.session.commit()
        assert revived is not None and revived.id == app_row.id
        assert app_row.stage_id == by_key["phone_screen"].id
        # A revival transition was recorded from ghosted.
        last = (
            db.session.query(StageTransition)
            .filter_by(application_id=app_row.id)
            .order_by(StageTransition.id.desc())
            .first()
        )
        assert last.from_stage_id == by_key["ghosted"].id
        assert last.to_stage_id == by_key["phone_screen"].id


def test_fallback_first_open_when_no_transition(app):
    with app.app_context():
        user_id, app_row = _fixture("r2@example.com")
        # Drop the ghosting transition so the fallback path is exercised.
        db.session.query(StageTransition).filter_by(application_id=app_row.id).delete()
        db.session.commit()
        by_key = {s.key: s for s in get_or_create_default_stages(user_id)}
        revived = revive_if_ghosted(user_id, [app_row])
        db.session.commit()
        assert revived is not None
        assert app_row.stage_id == by_key["applied"].id  # first open stage


def test_disabled_is_noop(app):
    with app.app_context():
        user_id, app_row = _fixture("r3@example.com", enabled=False)
        before = app_row.stage_id
        assert revive_if_ghosted(user_id, [app_row]) is None
        assert app_row.stage_id == before


def test_non_ghosted_match_is_noop(app):
    with app.app_context():
        user_id, app_row = _fixture("r4@example.com")
        by_key = {s.key: s for s in get_or_create_default_stages(user_id)}
        app_row.stage_id = by_key["interview"].id  # not ghosted
        db.session.commit()
        assert revive_if_ghosted(user_id, [app_row]) is None


def test_pipeline_revives_on_inbound(app):
    with app.app_context():
        from jae.email_intake import pipeline as email_pipeline

        user_id, app_row = _fixture("r5@example.com")
        by_key = {s.key: s for s in get_or_create_default_stages(user_id)}
        # An email whose from_domain matches the job's company won't match by default (no
        # domain on the Job), so drive _process with a direct matched_apps monkeypatch.
        from jae.email_intake import match

        original = match.match_applications
        match.match_applications = lambda *a, **k: [app_row]  # type: ignore[assignment]
        try:
            email = email_pipeline.ingest(
                user_id, from_field="hr@acme.com", subject="Re: your application", body="hi"
            )
        finally:
            match.match_applications = original  # type: ignore[assignment]
        db.session.refresh(app_row)
        assert app_row.stage_id == by_key["phone_screen"].id
        assert email.matched_application_id == app_row.id
