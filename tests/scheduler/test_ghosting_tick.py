"""_ghosting_tick sweeps only ghosting-enabled users."""

from datetime import UTC, datetime, timedelta

from jae.core.models import Application, Job, User
from jae.extensions import db
from jae.pipeline.automation_settings import get_or_create_pipeline_automation_settings
from jae.pipeline.stages import get_or_create_default_stages
from jae.scheduler import _ghosting_tick


def test_tick_ghosts_enabled_user(app):
    with app.app_context():
        user = User(email="t1@example.com", password_hash="x", display_name="T")
        db.session.add(user)
        db.session.commit()
        by_key = {s.key: s for s in get_or_create_default_stages(user.id)}
        settings = get_or_create_pipeline_automation_settings(user.id)
        settings.ghosting_enabled = True
        job = Job(user_id=user.id, dedup_hash="j", company="Acme", title="Eng", source_key="s")
        db.session.add(job)
        db.session.commit()
        row = Application(
            user_id=user.id,
            job_id=job.id,
            stage_id=by_key["applied"].id,
            stage_entered_at=datetime.now(UTC) - timedelta(days=30),
        )
        db.session.add(row)
        db.session.commit()
        row_id, ghosted_id = row.id, by_key["ghosted"].id

    _ghosting_tick(app)

    with app.app_context():
        assert db.session.get(Application, row_id).stage_id == ghosted_id
