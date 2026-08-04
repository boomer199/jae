"""PipelineAutomationSettings lazy get-or-create: disabled default with a 21-day threshold."""

from jae.core.models import User
from jae.extensions import db
from jae.pipeline.automation_settings import get_or_create_pipeline_automation_settings


def _user(email: str = "pa@example.com") -> User:
    user = User(email=email, password_hash="x", display_name="PA")
    db.session.add(user)
    db.session.commit()
    return user


def test_default_row_is_disabled_21_days(app):
    with app.app_context():
        user = _user()
        row = get_or_create_pipeline_automation_settings(user.id)
        assert row.ghosting_enabled is False
        assert row.ghosting_days == 21


def test_idempotent(app):
    with app.app_context():
        user = _user("pa2@example.com")
        first = get_or_create_pipeline_automation_settings(user.id)
        first.ghosting_days = 31
        db.session.commit()
        second = get_or_create_pipeline_automation_settings(user.id)
        assert second.id == first.id
        assert second.ghosting_days == 31
