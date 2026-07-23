"""Tests for the Phase 5d data model -- IMAP fields on EmailIntakeSettings and the new
per-user NotificationSettings (+ get_or_create_notification_settings)."""

from datetime import UTC, datetime

from flask import Flask

from jae.core.models import User
from jae.extensions import db


def _make_user(email: str = "imap-a@example.com") -> User:
    user = User(email=email, password_hash="x", display_name="A")
    db.session.add(user)
    db.session.flush()
    return user


def test_email_intake_settings_imap_defaults(app: Flask) -> None:
    from jae.core.models import EmailIntakeSettings

    with app.app_context():
        user = _make_user()
        db.session.add(EmailIntakeSettings(user_id=user.id, inbound_token="tok-imap-a"))
        db.session.commit()

        loaded = db.session.query(EmailIntakeSettings).filter_by(user_id=user.id).one()
        assert loaded.imap_host == "imap.gmail.com"
        assert loaded.imap_port == 993
        assert loaded.imap_username is None
        assert loaded.imap_password_encrypted is None
        assert loaded.imap_folder == "INBOX"
        assert loaded.imap_last_uid is None
        assert loaded.imap_uidvalidity is None
        assert loaded.imap_last_poll_at is None
        assert loaded.imap_last_status is None
        assert loaded.imap_last_error is None


def test_email_intake_settings_imap_fields_roundtrip(app: Flask) -> None:
    from jae.core.models import EmailIntakeSettings

    with app.app_context():
        user = _make_user("imap-b@example.com")
        poll_at = datetime.now(UTC).replace(tzinfo=None)
        settings = EmailIntakeSettings(
            user_id=user.id,
            inbound_token="tok-imap-b",
            imap_host="imap.example.com",
            imap_port=143,
            imap_username="jobs@example.com",
            imap_password_encrypted="ciphertext-blob",
            imap_folder="Jobs",
            imap_last_uid=42,
            imap_uidvalidity=7,
            imap_last_poll_at=poll_at,
            imap_last_status="ok",
            imap_last_error=None,
        )
        db.session.add(settings)
        db.session.commit()
        settings_id = settings.id
        db.session.expunge_all()

        loaded = db.session.query(EmailIntakeSettings).filter_by(id=settings_id).one()
        assert loaded.imap_host == "imap.example.com"
        assert loaded.imap_port == 143
        assert loaded.imap_username == "jobs@example.com"
        assert loaded.imap_password_encrypted == "ciphertext-blob"
        assert loaded.imap_folder == "Jobs"
        assert loaded.imap_last_uid == 42
        assert loaded.imap_uidvalidity == 7
        assert loaded.imap_last_poll_at is not None
        assert loaded.imap_last_status == "ok"
        assert loaded.imap_last_error is None


def test_email_intake_settings_imap_last_error(app: Flask) -> None:
    from jae.core.models import EmailIntakeSettings

    with app.app_context():
        user = _make_user("imap-c@example.com")
        db.session.add(
            EmailIntakeSettings(
                user_id=user.id,
                inbound_token="tok-imap-c",
                imap_last_status="auth_error",
                imap_last_error="Login failed",
            )
        )
        db.session.commit()

        loaded = db.session.query(EmailIntakeSettings).filter_by(user_id=user.id).one()
        assert loaded.imap_last_status == "auth_error"
        assert loaded.imap_last_error == "Login failed"


def test_email_message_source_uid_unique_per_user_and_uidvalidity(app: Flask) -> None:
    """Finding #3: the durable per-message idempotency key -- two EmailMessage rows for the
    same user with the same (source_uidvalidity, source_uid) must be rejected at the DB level,
    making re-ingestion of an already-seen IMAP UID impossible by construction even across a
    crash/commit gap that leaves the watermark stale."""
    from sqlalchemy.exc import IntegrityError

    from jae.core.models import EmailMessage

    with app.app_context():
        user = _make_user("imap-uid-a@example.com")
        db.session.commit()
        received_at = datetime.now(UTC).replace(tzinfo=None)

        db.session.add(
            EmailMessage(
                user_id=user.id,
                from_addr="jobs@acme.com",
                from_domain="acme.com",
                received_at=received_at,
                source_uid=42,
                source_uidvalidity=100,
            )
        )
        db.session.commit()

        db.session.add(
            EmailMessage(
                user_id=user.id,
                from_addr="jobs@acme.com",
                from_domain="acme.com",
                received_at=received_at,
                source_uid=42,
                source_uidvalidity=100,
            )
        )
        raised = False
        try:
            db.session.commit()
        except IntegrityError:
            raised = True
            db.session.rollback()
        assert raised
        assert db.session.query(EmailMessage).filter_by(user_id=user.id).count() == 1


def test_email_message_null_source_uid_allowed_multiple_times(app: Flask) -> None:
    """Manual/HTTP-sourced rows (POST /api/email/inbound) always leave source_uid/
    source_uidvalidity None -- NULLs are distinct in a multi-column unique constraint in both
    SQLite and Postgres, so any number of them for the same user must remain unconstrained."""
    from jae.core.models import EmailMessage

    with app.app_context():
        user = _make_user("imap-uid-b@example.com")
        db.session.commit()
        received_at = datetime.now(UTC).replace(tzinfo=None)

        for _ in range(3):
            db.session.add(
                EmailMessage(
                    user_id=user.id,
                    from_addr="jobs@acme.com",
                    from_domain="acme.com",
                    received_at=received_at,
                    source_uid=None,
                    source_uidvalidity=None,
                )
            )
        db.session.commit()  # must not raise

        assert db.session.query(EmailMessage).filter_by(user_id=user.id).count() == 3


def test_get_or_create_notification_settings_creates_default(app: Flask) -> None:
    from jae.notifications.settings import get_or_create_notification_settings

    with app.app_context():
        user = _make_user("imap-d@example.com")
        db.session.commit()

        row = get_or_create_notification_settings(user.id)
        assert row.user_id == user.id
        assert row.favorites_watch_minutes == 30
        assert row.favorites_watch_last_at is None
        assert row.updated_at is not None


def test_get_or_create_notification_settings_idempotent(app: Flask) -> None:
    from jae.notifications.settings import get_or_create_notification_settings

    with app.app_context():
        user = _make_user("imap-e@example.com")
        db.session.commit()
        user_id = user.id

        first = get_or_create_notification_settings(user_id)
        first_id = first.id
        second = get_or_create_notification_settings(user_id)
        assert second.id == first_id

        from jae.core.models import NotificationSettings

        count = db.session.query(NotificationSettings).filter_by(user_id=user_id).count()
        assert count == 1


def test_notification_settings_unique_per_user(app: Flask) -> None:
    from sqlalchemy.exc import IntegrityError

    from jae.core.models import NotificationSettings

    with app.app_context():
        user = _make_user("imap-f@example.com")
        db.session.add(NotificationSettings(user_id=user.id))
        db.session.commit()

        db.session.add(NotificationSettings(user_id=user.id))
        raised = False
        try:
            db.session.commit()
        except IntegrityError:
            raised = True
        assert raised


def test_notification_settings_explicit_values_roundtrip(app: Flask) -> None:
    from jae.core.models import NotificationSettings

    with app.app_context():
        user = _make_user("imap-g@example.com")
        watch_at = datetime.now(UTC).replace(tzinfo=None)
        db.session.add(
            NotificationSettings(
                user_id=user.id,
                favorites_watch_minutes=15,
                favorites_watch_last_at=watch_at,
            )
        )
        db.session.commit()

        loaded = db.session.query(NotificationSettings).filter_by(user_id=user.id).one()
        assert loaded.favorites_watch_minutes == 15
        assert loaded.favorites_watch_last_at is not None
