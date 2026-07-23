"""Tests for the Phase 5d IMAP poll job (scheduler.jobs.run_email_poll): mailbox and the
Anthropic SDK are always patched -- no live IMAP or AI call. Covers the enable+creds gate,
ingestion, budget-gated classification, watermark/status write-back, and never-raise."""

from datetime import UTC, datetime
from typing import Any

import pytest
from flask import Flask

from jae.core import crypto
from jae.core.models import EmailMessage, SpendLog, User, UserSettings
from jae.email_intake import pipeline
from jae.email_intake.mailbox import MailboxFetch, ParsedInbound
from jae.extensions import db
from jae.scheduler import jobs as jobs_module


@pytest.fixture(autouse=True)
def _no_live_ai(monkeypatch: pytest.MonkeyPatch) -> None:
    """Defense in depth: every scenario in this file already skips classify_email's paid call
    via its own key/budget gate, but patch the Anthropic seam too so a bug in that gate fails
    loudly here instead of ever reaching the network."""

    def _fail(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("no live Anthropic call should happen in test_email_poll.py")

    monkeypatch.setattr(pipeline.ai, "make_client", _fail)
    monkeypatch.setattr(pipeline.ai, "classify_one", _fail)


def _make_user(email: str) -> User:
    user = User(email=email, password_hash="x", display_name="U")
    db.session.add(user)
    db.session.flush()
    return user


def _configured_settings(user_id: int, *, enabled: bool = True) -> Any:
    settings = pipeline.get_or_create_intake(user_id)
    settings.enabled = enabled
    settings.imap_username = "jobs@example.com"
    settings.imap_password_encrypted = crypto.encrypt("app-password")
    db.session.commit()
    return settings


def _fetch(
    messages: list[ParsedInbound],
    *,
    last_uid: int | None,
    uidvalidity: int | None = 100,
    status: str = "ok",
    error: str | None = None,
) -> MailboxFetch:
    return MailboxFetch(
        messages=messages, last_uid=last_uid, uidvalidity=uidvalidity, status=status, error=error
    )


def _message(
    uid: int, from_field: str = "jobs@stripe.com", subject: str = "Update"
) -> ParsedInbound:
    return ParsedInbound(
        uid=uid,
        from_field=from_field,
        subject=subject,
        body_text="We regret to inform you the role has been filled.",
        received_at=datetime.now(UTC).replace(tzinfo=None),
    )


def test_run_email_poll_disabled_returns_zero_and_creates_no_rows(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app.app_context():
        user = _make_user("disabled@example.com")
        db.session.commit()
        _configured_settings(user.id, enabled=False)
        user_id = user.id

        called = False

        def _spy(settings: Any) -> MailboxFetch:
            nonlocal called
            called = True
            return _fetch([], last_uid=1)

        monkeypatch.setattr(jobs_module.mailbox, "fetch_new_messages", _spy)

        count = jobs_module.run_email_poll(app, user_id)

        assert count == 0
        assert called is False
        assert db.session.query(EmailMessage).filter_by(user_id=user_id).count() == 0


def test_run_email_poll_missing_creds_returns_zero_and_creates_no_rows(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app.app_context():
        user = _make_user("no-creds@example.com")
        db.session.commit()
        settings = pipeline.get_or_create_intake(user.id)
        settings.enabled = True  # enabled but no imap_username/imap_password_encrypted
        db.session.commit()
        user_id = user.id

        called = False

        def _spy(settings: Any) -> MailboxFetch:
            nonlocal called
            called = True
            return _fetch([], last_uid=1)

        monkeypatch.setattr(jobs_module.mailbox, "fetch_new_messages", _spy)

        count = jobs_module.run_email_poll(app, user_id)

        assert count == 0
        assert called is False
        assert db.session.query(EmailMessage).filter_by(user_id=user_id).count() == 0


def test_run_email_poll_ingests_new_messages_and_runs_the_pipeline(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app.app_context():
        user = _make_user("poll-ingest@example.com")
        db.session.commit()
        _configured_settings(user.id)
        user_id = user.id

        fetch = _fetch([_message(1)], last_uid=1, uidvalidity=100)
        monkeypatch.setattr(jobs_module.mailbox, "fetch_new_messages", lambda settings: fetch)

        count = jobs_module.run_email_poll(app, user_id)

        assert count == 1
        rows = db.session.query(EmailMessage).filter_by(user_id=user_id).all()
        assert len(rows) == 1
        assert rows[0].from_addr == "jobs@stripe.com"
        assert rows[0].from_domain == "stripe.com"
        assert rows[0].status == "new"  # no Anthropic key configured -> classify skipped

        settings = pipeline.get_or_create_intake(user_id)
        assert settings.imap_last_uid == 1
        assert settings.imap_uidvalidity == 100
        assert settings.imap_last_status == "ok"
        assert settings.imap_last_error is None
        assert settings.imap_last_poll_at is not None


def test_run_email_poll_is_budget_gated_over_budget_skips_classification(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app.app_context():
        user = _make_user("poll-over-budget@example.com")
        db.session.commit()
        _configured_settings(user.id)
        # An Anthropic key IS present, but the default BudgetSettings is $0/hard_stop, so
        # budget.remaining() is 0 -- classify_email's own gate must skip the paid call.
        db.session.add(
            UserSettings(
                user_id=user.id,
                anthropic_api_key_encrypted=crypto.encrypt("sk-ant-test"),
                anthropic_api_key_last4="test",
            )
        )
        db.session.commit()
        user_id = user.id

        fetch = _fetch([_message(1)], last_uid=1)
        monkeypatch.setattr(jobs_module.mailbox, "fetch_new_messages", lambda settings: fetch)

        count = jobs_module.run_email_poll(app, user_id)

        assert count == 1
        rows = db.session.query(EmailMessage).filter_by(user_id=user_id).all()
        assert len(rows) == 1
        assert rows[0].status == "new"
        assert rows[0].classification is None
        assert db.session.query(SpendLog).filter_by(user_id=user_id).count() == 0

        settings = pipeline.get_or_create_intake(user_id)
        assert settings.imap_last_status == "ok"


def test_run_email_poll_fetch_error_stamps_error_status_and_never_raises(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app.app_context():
        user = _make_user("poll-fetch-error@example.com")
        db.session.commit()
        _configured_settings(user.id)
        user_id = user.id

        fetch = _fetch([], last_uid=42, uidvalidity=100, status="error", error="connection reset")
        monkeypatch.setattr(jobs_module.mailbox, "fetch_new_messages", lambda settings: fetch)

        count = jobs_module.run_email_poll(app, user_id)  # must not raise

        assert count == 0
        assert db.session.query(EmailMessage).filter_by(user_id=user_id).count() == 0
        settings = pipeline.get_or_create_intake(user_id)
        assert settings.imap_last_status == "error"
        assert settings.imap_last_error == "connection reset"
        assert settings.imap_last_uid == 42


def test_run_email_poll_auth_error_preserves_watermark_and_never_raises(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app.app_context():
        user = _make_user("poll-auth-error@example.com")
        db.session.commit()
        settings = _configured_settings(user.id)
        settings.imap_last_uid = 7
        settings.imap_uidvalidity = 100
        db.session.commit()
        user_id = user.id

        fetch = _fetch([], last_uid=7, uidvalidity=100, status="auth_error", error="LOGIN failed")
        monkeypatch.setattr(jobs_module.mailbox, "fetch_new_messages", lambda settings: fetch)

        count = jobs_module.run_email_poll(app, user_id)  # must not raise

        assert count == 0
        assert db.session.query(EmailMessage).filter_by(user_id=user_id).count() == 0
        settings = pipeline.get_or_create_intake(user_id)
        assert settings.imap_last_uid == 7
        assert settings.imap_last_status == "auth_error"
        assert settings.imap_last_error == "LOGIN failed"


def test_run_email_poll_returns_zero_and_never_raises_when_setup_before_the_try_fails(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Important #1: get_or_create_intake (and the enabled/creds gate) must be INSIDE the
    never-raise try/except -- a transient DB error there (e.g. SQLite "database is locked"
    racing an HTTP handler) must not escape run_email_poll and abort the rest of
    _email_poll_tick's per-user loop."""
    with app.app_context():
        user = _make_user("setup-boom@example.com")
        db.session.commit()
        user_id = user.id

        def _boom(uid: int) -> Any:
            raise RuntimeError("database is locked")

        monkeypatch.setattr(jobs_module.pipeline, "get_or_create_intake", _boom)

        count = jobs_module.run_email_poll(app, user_id)  # must not raise

        assert count == 0


def test_run_email_poll_mid_batch_ingest_failure_advances_watermark_and_avoids_reingest(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Important #2: pipeline.ingest raising on the 2nd of 3 messages must not lose the
    watermark progress already made -- message 1 (and message 3, after the poison message is
    logged-and-skipped) must be ingested, run_email_poll must not raise, and the persisted
    imap_last_uid must advance past the failed uid so a second poll never re-fetches/re-ingests
    already-seen messages (there is no per-UID dedup on EmailMessage)."""
    with app.app_context():
        user = _make_user("poison-message@example.com")
        db.session.commit()
        _configured_settings(user.id)
        user_id = user.id

        messages = [_message(1), _message(2), _message(3)]
        fetch = _fetch(messages, last_uid=3)
        monkeypatch.setattr(jobs_module.mailbox, "fetch_new_messages", lambda settings: fetch)

        real_ingest = pipeline.ingest
        calls = {"n": 0}

        def _flaky_ingest(*args: Any, **kwargs: Any) -> Any:
            calls["n"] += 1
            if calls["n"] == 2:
                raise RuntimeError("value too long for type character varying(255)")
            return real_ingest(*args, **kwargs)

        monkeypatch.setattr(jobs_module.pipeline, "ingest", _flaky_ingest)

        count = jobs_module.run_email_poll(app, user_id)  # must not raise

        assert count == 2  # messages 1 and 3 ingested; message 2 logged-and-skipped
        rows = db.session.query(EmailMessage).filter_by(user_id=user_id).all()
        assert len(rows) == 2

        settings = pipeline.get_or_create_intake(user_id)
        assert settings.imap_last_uid is not None
        assert settings.imap_last_uid >= 1  # at least message 1's uid
        assert settings.imap_last_uid == 3  # ideally past the failed uid (2) -> here, to 3

        # A second poll: the (mocked) mailbox now only returns messages past the persisted
        # watermark -- must not re-ingest message 1 (or 3).
        second_fetch = _fetch([], last_uid=3)

        def _second(settings: Any) -> MailboxFetch:
            assert settings.imap_last_uid == 3
            return second_fetch

        monkeypatch.setattr(jobs_module.mailbox, "fetch_new_messages", _second)
        second_count = jobs_module.run_email_poll(app, user_id)

        assert second_count == 0
        assert db.session.query(EmailMessage).filter_by(user_id=user_id).count() == 2


def test_run_email_poll_second_poll_with_no_new_messages_ingests_nothing(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app.app_context():
        user = _make_user("poll-dedup@example.com")
        db.session.commit()
        _configured_settings(user.id)
        user_id = user.id

        first_fetch = _fetch([_message(1)], last_uid=1)
        monkeypatch.setattr(jobs_module.mailbox, "fetch_new_messages", lambda settings: first_fetch)
        first_count = jobs_module.run_email_poll(app, user_id)
        assert first_count == 1

        # Dedup: a real mailbox.fetch_new_messages would search "UID 2:*" against the now-
        # advanced watermark and find nothing new -- assert the persisted watermark was
        # actually passed through before returning the empty fetch.
        second_fetch = _fetch([], last_uid=1)

        def _second(settings: Any) -> MailboxFetch:
            assert settings.imap_last_uid == 1
            return second_fetch

        monkeypatch.setattr(jobs_module.mailbox, "fetch_new_messages", _second)
        second_count = jobs_module.run_email_poll(app, user_id)

        assert second_count == 0
        assert db.session.query(EmailMessage).filter_by(user_id=user_id).count() == 1
