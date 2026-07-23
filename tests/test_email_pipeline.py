"""Tests for the Phase 5c auto-status guardrail (actions.apply_actions) and the intake pipeline
(pipeline.process / undo_auto_apply). The AI classifier (ai.classify_email) and the Slack
notifier (notifier.send_to_channel) are patched throughout -- no network, no paid calls.
"""

from datetime import UTC, datetime
from typing import Any

from flask import Flask

from jae.core.models import (
    Application,
    EmailIntakeSettings,
    EmailMessage,
    Job,
    NotificationChannel,
    Stage,
    StageTransition,
    User,
)
from jae.email_intake import actions, ai, pipeline
from jae.extensions import db
from jae.notifications import notifier


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _make_user(email: str = "guard-a@example.com") -> User:
    user = User(email=email, password_hash="x", display_name="A")
    db.session.add(user)
    db.session.flush()
    return user


def _seed_stages(user: User) -> tuple[Stage, Stage]:
    """An open "applied" stage and a closed "rejected" stage -- get_or_create_default_stages
    only seeds its 7 defaults when a user has zero Stage rows, so the guardrail's
    _rejected_stage lookup relies on a "rejected"-keyed stage existing among these."""
    open_stage = Stage(
        user_id=user.id, key="applied", display_name="Applied", order=0, group_="open"
    )
    rejected_stage = Stage(
        user_id=user.id,
        key="rejected",
        display_name="Rejected",
        order=1,
        group_="closed",
        closed_reason="rejected",
    )
    db.session.add_all([open_stage, rejected_stage])
    db.session.flush()
    return open_stage, rejected_stage


def _make_application(
    user: User,
    stage: Stage,
    *,
    company: str = "Stripe",
    apply_url: str = "",
    dedup_hash: str = "h1",
) -> Application:
    job = Job(
        user_id=user.id,
        dedup_hash=dedup_hash,
        company=company,
        title="Engineer",
        source_key="greenhouse",
        apply_url=apply_url,
    )
    db.session.add(job)
    db.session.flush()
    application = Application(user_id=user.id, job_id=job.id, stage_id=stage.id)
    db.session.add(application)
    db.session.flush()
    return application


def _settings(
    user_id: int, *, auto_reject_enabled: bool, reject_confidence: float = 0.9
) -> EmailIntakeSettings:
    settings = EmailIntakeSettings(
        user_id=user_id,
        inbound_token=f"tok-{user_id}-{auto_reject_enabled}",
        auto_reject_enabled=auto_reject_enabled,
        reject_confidence=reject_confidence,
    )
    db.session.add(settings)
    db.session.flush()
    return settings


def _email(user_id: int, **overrides: Any) -> EmailMessage:
    defaults: dict[str, Any] = dict(
        user_id=user_id,
        from_addr="jobs@stripe.com",
        from_domain="stripe.com",
        subject="Update on your application",
        body_text="We regret to inform you the role has been filled.",
        received_at=_now(),
    )
    defaults.update(overrides)
    return EmailMessage(**defaults)


def _rejection(confidence: float = 0.95) -> ai.Classification:
    return ai.Classification(
        type="rejection", importance="high", confidence=confidence, summary="Not moving forward."
    )


# --- actions.apply_actions -- the guardrail itself -----------------------------------------


def test_apply_actions_auto_rejects_single_open_match_when_enabled(
    app: Flask, monkeypatch: Any
) -> None:
    with app.app_context():
        user = _make_user()
        open_stage, rejected_stage = _seed_stages(user)
        application = _make_application(user, open_stage)
        settings = _settings(user.id, auto_reject_enabled=True)
        email = _email(user.id)
        db.session.add(
            NotificationChannel(
                user_id=user.id,
                type="slack",
                config_encrypted="irrelevant -- send_to_channel is patched",
                config_hint="hint",
            )
        )
        db.session.add(email)
        db.session.commit()

        notified: list[str] = []

        def fake_send(channel: Any, text: str) -> tuple[bool, str | None]:
            notified.append(text)
            return True, None

        monkeypatch.setattr(notifier, "send_to_channel", fake_send)

        actions.apply_actions(email, _rejection(0.95), [application], settings)
        db.session.commit()

        assert notified == ["Auto-closed Stripe: Not moving forward."]

        refreshed_app = db.session.get(Application, application.id)
        assert refreshed_app is not None
        assert refreshed_app.stage_id == rejected_stage.id

        assert email.auto_applied is True
        assert email.status == "actioned"
        assert email.matched_application_id == application.id
        assert email.prev_stage_id == open_stage.id
        assert email.applied_transition_id is not None

        transitions = (
            db.session.query(StageTransition).filter_by(application_id=application.id).all()
        )
        assert len(transitions) == 1
        assert transitions[0].from_stage_id == open_stage.id
        assert transitions[0].to_stage_id == rejected_stage.id
        assert "Auto-closed from email" in transitions[0].note


def test_apply_actions_does_not_auto_reject_when_disabled(app: Flask, monkeypatch: Any) -> None:
    with app.app_context():
        user = _make_user()
        open_stage, _rejected_stage = _seed_stages(user)
        application = _make_application(user, open_stage)
        settings = _settings(user.id, auto_reject_enabled=False)
        email = _email(user.id)
        db.session.add(email)
        db.session.commit()

        monkeypatch.setattr(notifier, "send_to_channel", lambda channel, text: (True, None))

        actions.apply_actions(email, _rejection(0.95), [application], settings)
        db.session.commit()

        refreshed_app = db.session.get(Application, application.id)
        assert refreshed_app is not None
        assert refreshed_app.stage_id == open_stage.id  # unchanged

        assert email.auto_applied is False
        assert email.status == "classified"
        assert email.proposed_action is not None  # importance == "high" -> proposed
        transitions_count = (
            db.session.query(StageTransition).filter_by(application_id=application.id).count()
        )
        assert transitions_count == 0


def test_apply_actions_does_not_auto_reject_with_two_open_matches(
    app: Flask, monkeypatch: Any
) -> None:
    with app.app_context():
        user = _make_user()
        open_stage, _rejected_stage = _seed_stages(user)
        app1 = _make_application(user, open_stage, dedup_hash="h1")
        app2 = _make_application(user, open_stage, dedup_hash="h2")
        settings = _settings(user.id, auto_reject_enabled=True)
        email = _email(user.id)
        db.session.add(email)
        db.session.commit()

        monkeypatch.setattr(notifier, "send_to_channel", lambda channel, text: (True, None))

        actions.apply_actions(email, _rejection(0.95), [app1, app2], settings)
        db.session.commit()

        assert db.session.get(Application, app1.id).stage_id == open_stage.id  # type: ignore[union-attr]
        assert db.session.get(Application, app2.id).stage_id == open_stage.id  # type: ignore[union-attr]
        assert email.auto_applied is False
        assert email.status == "classified"


def test_apply_actions_does_not_auto_reject_into_wrong_closed_stage_when_no_rejected_stage(
    app: Flask, monkeypatch: Any
) -> None:
    """When the user's stages have no "rejected"-keyed / closed_reason=="rejected" stage, the
    guardrail must NOT fall back to auto-closing into whatever closed stage happens to exist
    first (e.g. "withdrawn" or "accepted") -- it must fall through to a plain proposal instead,
    leaving the application's stage untouched."""
    with app.app_context():
        user = _make_user()
        open_stage = Stage(
            user_id=user.id, key="applied", display_name="Applied", order=0, group_="open"
        )
        withdrawn_stage = Stage(
            user_id=user.id,
            key="withdrawn",
            display_name="Withdrawn",
            order=1,
            group_="closed",
            closed_reason="withdrawn",
        )
        db.session.add_all([open_stage, withdrawn_stage])
        db.session.flush()
        application = _make_application(user, open_stage)
        settings = _settings(user.id, auto_reject_enabled=True)
        email = _email(user.id)
        db.session.add(email)
        db.session.commit()

        monkeypatch.setattr(notifier, "send_to_channel", lambda channel, text: (True, None))

        actions.apply_actions(email, _rejection(0.95), [application], settings)
        db.session.commit()

        refreshed_app = db.session.get(Application, application.id)
        assert refreshed_app is not None
        assert refreshed_app.stage_id == open_stage.id  # not stomped into "withdrawn"

        assert email.auto_applied is False
        assert email.status == "classified"
        assert email.proposed_action is not None  # falls through to a plain proposal

        transitions_count = (
            db.session.query(StageTransition).filter_by(application_id=application.id).count()
        )
        assert transitions_count == 0


def test_apply_actions_low_confidence_rejection_is_not_auto_applied(
    app: Flask, monkeypatch: Any
) -> None:
    with app.app_context():
        user = _make_user()
        open_stage, _rejected_stage = _seed_stages(user)
        application = _make_application(user, open_stage)
        settings = _settings(user.id, auto_reject_enabled=True, reject_confidence=0.9)
        email = _email(user.id)
        db.session.add(email)
        db.session.commit()

        monkeypatch.setattr(notifier, "send_to_channel", lambda channel, text: (True, None))

        classification = ai.Classification(
            type="rejection", importance="low", confidence=0.4, summary="Maybe a rejection."
        )
        actions.apply_actions(email, classification, [application], settings)
        db.session.commit()

        refreshed_app = db.session.get(Application, application.id)
        assert refreshed_app is not None
        assert refreshed_app.stage_id == open_stage.id
        assert email.auto_applied is False
        assert email.status == "classified"  # lands in the inbox, no proposal for a low-signal read


def test_apply_actions_interview_invite_proposes_move_stage_and_does_not_apply(
    app: Flask, monkeypatch: Any
) -> None:
    with app.app_context():
        user = _make_user()
        open_stage, _rejected_stage = _seed_stages(user)
        interview_stage = Stage(
            user_id=user.id, key="interview", display_name="Interview", order=2, group_="open"
        )
        db.session.add(interview_stage)
        db.session.flush()
        application = _make_application(user, open_stage)
        settings = _settings(user.id, auto_reject_enabled=True)
        email = _email(user.id)
        email.matched_application_id = application.id
        db.session.add(email)
        db.session.commit()

        monkeypatch.setattr(notifier, "send_to_channel", lambda channel, text: (True, None))

        classification = ai.Classification(
            type="interview_invite",
            importance="medium",
            confidence=0.8,
            summary="Interview scheduled for next week.",
        )
        actions.apply_actions(email, classification, [application], settings)
        db.session.commit()

        assert email.auto_applied is False
        assert email.status == "classified"
        assert email.proposed_action == {
            "kind": "move_stage",
            "target_stage_id": interview_stage.id,
        }
        refreshed_app = db.session.get(Application, application.id)
        assert refreshed_app is not None
        assert refreshed_app.stage_id == open_stage.id  # never applied automatically


# --- pipeline.process -- the full parse -> match -> classify -> act flow -------------------


def test_process_disabled_settings_stores_row_but_skips_classify_and_actions(
    app: Flask, monkeypatch: Any
) -> None:
    """enabled=False (the default -- see EmailIntakeSettings.enabled's column default) must
    still land the matched, raw row (status="new") but must never call ai.classify_email or
    run the auto-apply guardrail: no spend, no auto-apply, even for an otherwise-matching,
    otherwise-auto-reject-eligible email."""
    with app.app_context():
        user = _make_user()
        open_stage, _rejected_stage = _seed_stages(user)
        application = _make_application(
            user, open_stage, apply_url="https://boards.greenhouse.io/stripe/jobs/1"
        )
        db.session.add(
            EmailIntakeSettings(
                user_id=user.id, inbound_token="tok-disabled", auto_reject_enabled=True
            )
        )  # enabled left at its False default
        email = _email(
            user.id,
            from_addr="jobs@boards.greenhouse.io",
            from_domain="boards.greenhouse.io",
            subject="Stripe application update",
        )
        db.session.add(email)
        db.session.commit()
        email_id = email.id

        calls: list[int] = []
        monkeypatch.setattr(
            pipeline.ai, "classify_email", lambda user_id, email, matched_app: calls.append(1)
        )

        pipeline.process(email_id)

        assert calls == []
        refreshed_email = db.session.get(EmailMessage, email_id)
        assert refreshed_email is not None
        assert refreshed_email.status == "new"
        assert refreshed_email.classification is None
        assert refreshed_email.auto_applied is False

        refreshed_app = db.session.get(Application, application.id)
        assert refreshed_app is not None
        assert refreshed_app.stage_id == open_stage.id  # unchanged


def test_process_auto_rejects_via_full_pipeline(app: Flask, monkeypatch: Any) -> None:
    with app.app_context():
        user = _make_user()
        open_stage, rejected_stage = _seed_stages(user)
        application = _make_application(
            user, open_stage, apply_url="https://boards.greenhouse.io/stripe/jobs/1"
        )
        db.session.add(
            EmailIntakeSettings(
                user_id=user.id, inbound_token="tok-1", enabled=True, auto_reject_enabled=True
            )
        )
        email = _email(
            user.id,
            from_addr="jobs@boards.greenhouse.io",
            from_domain="",  # unset -- process() must derive it from from_addr
            subject="Stripe application update",
        )
        db.session.add(email)
        db.session.commit()
        email_id = email.id

        monkeypatch.setattr(
            pipeline.ai, "classify_email", lambda user_id, email, matched_app: _rejection(0.95)
        )
        monkeypatch.setattr(notifier, "send_to_channel", lambda channel, text: (True, None))

        pipeline.process(email_id)

        refreshed_email = db.session.get(EmailMessage, email_id)
        assert refreshed_email is not None
        assert refreshed_email.from_domain == "boards.greenhouse.io"
        assert refreshed_email.status == "actioned"
        assert refreshed_email.auto_applied is True
        assert refreshed_email.matched_application_id == application.id

        refreshed_app = db.session.get(Application, application.id)
        assert refreshed_app is not None
        assert refreshed_app.stage_id == rejected_stage.id


def test_process_sets_status_new_when_classification_is_none(app: Flask, monkeypatch: Any) -> None:
    """Budget $0/over or no key -- ai.classify_email returns None -- leaves the email
    unclassified rather than crashing the pipeline. Requires enabled=True, otherwise the
    enabled-gate itself (tested separately) would short-circuit before ever reaching
    classify_email."""
    with app.app_context():
        user = _make_user()
        db.session.add(EmailIntakeSettings(user_id=user.id, inbound_token="tok-none", enabled=True))
        email = _email(user.id, from_domain="nowhere.example", from_addr="jobs@nowhere.example")
        db.session.add(email)
        db.session.commit()
        email_id = email.id

        monkeypatch.setattr(pipeline.ai, "classify_email", lambda user_id, email, matched_app: None)

        pipeline.process(email_id)

        refreshed = db.session.get(EmailMessage, email_id)
        assert refreshed is not None
        assert refreshed.status == "new"
        assert refreshed.classification is None


def test_process_unknown_email_id_is_a_noop(app: Flask) -> None:
    with app.app_context():
        pipeline.process(999999)  # must not raise


# --- pipeline.undo_auto_apply ---------------------------------------------------------------


def test_undo_auto_apply_restores_prev_stage_and_clears_auto_applied(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        open_stage, rejected_stage = _seed_stages(user)
        application = _make_application(user, open_stage)

        transition = StageTransition(
            application_id=application.id,
            from_stage_id=open_stage.id,
            to_stage_id=rejected_stage.id,
            note="Auto-closed from email: Not moving forward.",
        )
        db.session.add(transition)
        db.session.flush()
        application.stage_id = rejected_stage.id

        email = _email(
            user.id,
            matched_application_id=application.id,
            auto_applied=True,
            applied_transition_id=transition.id,
            prev_stage_id=open_stage.id,
            status="actioned",
        )
        db.session.add(email)
        db.session.commit()

        pipeline.undo_auto_apply(email)

        refreshed_app = db.session.get(Application, application.id)
        assert refreshed_app is not None
        assert refreshed_app.stage_id == open_stage.id
        assert email.auto_applied is False

        transitions = (
            db.session.query(StageTransition)
            .filter_by(application_id=application.id)
            .order_by(StageTransition.id)
            .all()
        )
        assert len(transitions) == 2
        assert transitions[-1].to_stage_id == open_stage.id
        assert transitions[-1].note == "Undo auto-close from email"


def test_undo_auto_apply_does_not_stomp_a_later_manual_move(app: Flask) -> None:
    """If the application has since been moved again (manually, after the auto-close) to some
    other stage, undo must not silently drag it back to prev_stage_id -- that would stomp the
    user's later, deliberate action."""
    with app.app_context():
        user = _make_user()
        open_stage, rejected_stage = _seed_stages(user)
        interview_stage = Stage(
            user_id=user.id, key="interview", display_name="Interview", order=2, group_="open"
        )
        db.session.add(interview_stage)
        db.session.flush()
        application = _make_application(user, open_stage)

        transition = StageTransition(
            application_id=application.id,
            from_stage_id=open_stage.id,
            to_stage_id=rejected_stage.id,
            note="Auto-closed from email: Not moving forward.",
        )
        db.session.add(transition)
        db.session.flush()
        application.stage_id = rejected_stage.id

        email = _email(
            user.id,
            matched_application_id=application.id,
            auto_applied=True,
            applied_transition_id=transition.id,
            prev_stage_id=open_stage.id,
            status="actioned",
        )
        db.session.add(email)
        db.session.commit()

        # The user manually moves the app on to "interview" after the auto-close, superseding it.
        application.stage_id = interview_stage.id
        db.session.commit()

        pipeline.undo_auto_apply(email)

        refreshed_app = db.session.get(Application, application.id)
        assert refreshed_app is not None
        assert refreshed_app.stage_id == interview_stage.id  # not stomped back to open_stage

        transitions_count = (
            db.session.query(StageTransition).filter_by(application_id=application.id).count()
        )
        assert transitions_count == 1  # no new "undo" transition was recorded


def test_undo_auto_apply_is_noop_when_not_auto_applied(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        email = _email(user.id, auto_applied=False)
        db.session.add(email)
        db.session.commit()

        pipeline.undo_auto_apply(email)  # must not raise

        assert email.auto_applied is False
