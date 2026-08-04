"""_propose Slack push respects notify_urgent_emails; _auto_reject's notification does not."""

from typing import Any

from jae.core.models import (
    Application,
    EmailIntakeSettings,
    EmailMessage,
    Job,
    NotificationChannel,
    User,
)
from jae.email_intake import actions
from jae.email_intake.ai import Classification
from jae.extensions import db
from jae.notifications.settings import get_or_create_notification_settings
from jae.pipeline.stages import get_or_create_default_stages


def _fixture(
    email_addr: str, *, notify: bool
) -> tuple[EmailMessage, Application, EmailIntakeSettings]:
    user = User(email=email_addr, password_hash="x", display_name="U")
    db.session.add(user)
    db.session.commit()
    stages = get_or_create_default_stages(user.id)
    by_key = {s.key: s for s in stages}
    ns = get_or_create_notification_settings(user.id)
    ns.notify_urgent_emails = notify
    db.session.add(
        NotificationChannel(
            user_id=user.id,
            type="slack",
            config_encrypted="x",
            config_hint="hook",
            is_active=True,
        )
    )
    job = Job(user_id=user.id, dedup_hash=email_addr, company="Acme", title="Eng", source_key="s")
    db.session.add(job)
    db.session.commit()
    app_row = Application(user_id=user.id, job_id=job.id, stage_id=by_key["applied"].id)
    db.session.add(app_row)
    settings = EmailIntakeSettings(
        user_id=user.id, inbound_token=email_addr, auto_reject_enabled=True
    )
    db.session.add(settings)
    email = EmailMessage(
        user_id=user.id,
        from_addr="hr@acme.com",
        from_domain="acme.com",
        received_at=db.func.now(),
        matched_application_id=None,
    )
    db.session.add(email)
    db.session.commit()
    email.matched_application_id = app_row.id
    db.session.commit()
    return email, app_row, settings


def _capture(monkeypatch: Any) -> list[str]:
    sent: list[str] = []
    monkeypatch.setattr(
        "jae.notifications.notifier.send_to_channel",
        lambda channel, text: sent.append(text),
    )
    return sent


def test_propose_notifies_when_enabled(app, monkeypatch):
    with app.app_context():
        sent = _capture(monkeypatch)
        email, app_row, settings = _fixture("n1@example.com", notify=True)
        c = Classification(
            type="interview_invite", importance="medium", confidence=0.5, summary="Come in"
        )
        actions.apply_actions(email, c, [app_row], settings)
        assert any("Action needed" in m for m in sent)


def test_propose_silent_when_disabled(app, monkeypatch):
    with app.app_context():
        sent = _capture(monkeypatch)
        email, app_row, settings = _fixture("n2@example.com", notify=False)
        c = Classification(
            type="interview_invite", importance="medium", confidence=0.5, summary="Come in"
        )
        actions.apply_actions(email, c, [app_row], settings)
        assert sent == []


def test_auto_reject_notifies_regardless_of_setting(app, monkeypatch):
    with app.app_context():
        sent = _capture(monkeypatch)
        email, app_row, settings = _fixture("n3@example.com", notify=False)
        c = Classification(type="rejection", importance="low", confidence=0.99, summary="No thanks")
        actions.apply_actions(email, c, [app_row], settings)
        assert any("Auto-closed" in m for m in sent)
