"""sweep_ghosted moves idle open applications into Ghosted, honoring the day threshold."""

from datetime import UTC, datetime, timedelta

from jae.core.models import Application, Job, StageTransition, User
from jae.extensions import db
from jae.pipeline.automation_settings import get_or_create_pipeline_automation_settings
from jae.pipeline.ghosting import sweep_ghosted
from jae.pipeline.stages import get_or_create_default_stages


def _app_in(user_id: int, stage_id: int, *, days_ago: int, job_key: str) -> Application:
    job = Job(user_id=user_id, dedup_hash=job_key, company="Acme", title="Eng", source_key="s")
    db.session.add(job)
    db.session.commit()
    row = Application(
        user_id=user_id,
        job_id=job.id,
        stage_id=stage_id,
        stage_entered_at=datetime.now(UTC) - timedelta(days=days_ago),
    )
    db.session.add(row)
    db.session.commit()
    return row


def _user(email: str, *, enabled: bool = True, days: int = 21) -> int:
    user = User(email=email, password_hash="x", display_name="S")
    db.session.add(user)
    db.session.commit()
    get_or_create_default_stages(user.id)
    settings = get_or_create_pipeline_automation_settings(user.id)
    settings.ghosting_enabled = enabled
    settings.ghosting_days = days
    db.session.commit()
    return user.id


def test_idle_open_app_is_ghosted(app):
    with app.app_context():
        user_id = _user("s1@example.com")
        by_key = {s.key: s for s in get_or_create_default_stages(user_id)}
        stale = _app_in(user_id, by_key["applied"].id, days_ago=22, job_key="stale")
        fresh = _app_in(user_id, by_key["applied"].id, days_ago=20, job_key="fresh")
        assert sweep_ghosted(user_id) == 1
        db.session.refresh(stale)
        db.session.refresh(fresh)
        assert stale.stage_id == by_key["ghosted"].id
        assert fresh.stage_id == by_key["applied"].id
        note = (
            db.session.query(StageTransition)
            .filter_by(application_id=stale.id, to_stage_id=by_key["ghosted"].id)
            .first()
        )
        assert note is not None and "21 days" in note.note


def test_closed_and_already_ghosted_untouched(app):
    with app.app_context():
        user_id = _user("s2@example.com")
        by_key = {s.key: s for s in get_or_create_default_stages(user_id)}
        rejected = _app_in(user_id, by_key["rejected"].id, days_ago=99, job_key="rej")
        already = _app_in(user_id, by_key["ghosted"].id, days_ago=99, job_key="gho")
        assert sweep_ghosted(user_id) == 0
        db.session.refresh(rejected)
        db.session.refresh(already)
        assert rejected.stage_id == by_key["rejected"].id
        assert already.stage_id == by_key["ghosted"].id


def test_disabled_is_noop(app):
    with app.app_context():
        user_id = _user("s3@example.com", enabled=False)
        by_key = {s.key: s for s in get_or_create_default_stages(user_id)}
        row = _app_in(user_id, by_key["applied"].id, days_ago=99, job_key="x")
        assert sweep_ghosted(user_id) == 0
        db.session.refresh(row)
        assert row.stage_id == by_key["applied"].id


def test_custom_threshold_honored(app):
    with app.app_context():
        user_id = _user("s4@example.com", days=31)
        by_key = {s.key: s for s in get_or_create_default_stages(user_id)}
        at25 = _app_in(user_id, by_key["applied"].id, days_ago=25, job_key="a25")
        at32 = _app_in(user_id, by_key["applied"].id, days_ago=32, job_key="a32")
        assert sweep_ghosted(user_id) == 1
        db.session.refresh(at25)
        db.session.refresh(at32)
        assert at25.stage_id == by_key["applied"].id
        assert at32.stage_id == by_key["ghosted"].id
