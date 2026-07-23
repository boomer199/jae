"""Tests for the Phase 5b data model -- FavoriteCompany, WatchRule, NotificationChannel,
NotificationLog."""

from flask import Flask
from sqlalchemy.exc import IntegrityError

from jae.core.models import (
    FavoriteCompany,
    Job,
    JobSource,
    NotificationChannel,
    NotificationLog,
    User,
    WatchRule,
)
from jae.extensions import db


def _make_user(email: str = "a@example.com") -> User:
    user = User(email=email, password_hash="x", display_name="A")
    db.session.add(user)
    db.session.flush()
    return user


def test_favorite_company_roundtrip_with_defaults(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        fav = FavoriteCompany(user_id=user.id, company="Acme")
        db.session.add(fav)
        db.session.commit()

        loaded = db.session.query(FavoriteCompany).filter_by(user_id=user.id).one()
        assert loaded.company == "Acme"
        assert loaded.job_source_id is None
        assert loaded.created_at is not None


def test_favorite_company_with_job_source(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        source = JobSource(key="acme-workday", source_type="workday")
        db.session.add(source)
        db.session.flush()
        fav = FavoriteCompany(user_id=user.id, company="Acme", job_source_id=source.id)
        db.session.add(fav)
        db.session.commit()

        loaded = db.session.query(FavoriteCompany).filter_by(user_id=user.id).one()
        assert loaded.job_source_id == source.id


def test_favorite_company_unique_per_user_and_company(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        db.session.add(FavoriteCompany(user_id=user.id, company="Acme"))
        db.session.add(FavoriteCompany(user_id=user.id, company="Acme"))
        raised = False
        try:
            db.session.commit()
        except IntegrityError:
            raised = True
        assert raised


def test_favorite_company_same_company_different_user_allowed(app: Flask) -> None:
    with app.app_context():
        user_a = _make_user("fav-a@example.com")
        user_b = _make_user("fav-b@example.com")
        db.session.add(FavoriteCompany(user_id=user_a.id, company="Acme"))
        db.session.add(FavoriteCompany(user_id=user_b.id, company="Acme"))
        db.session.commit()

        assert db.session.query(FavoriteCompany).count() == 2


def test_watch_rule_roundtrip_and_json_lists_survive(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        user_id = user.id
        rule = WatchRule(
            user_id=user_id,
            name="Rust roles at favorites",
            title_keywords=["rust", "systems"],
            description_keywords=["distributed", "kernel"],
            scope="favorites",
            channel_ids=[1, 2, 3],
        )
        db.session.add(rule)
        db.session.commit()
        db.session.expunge_all()

        loaded = db.session.query(WatchRule).filter_by(user_id=user_id).one()
        assert loaded.name == "Rust roles at favorites"
        assert loaded.title_keywords == ["rust", "systems"]
        assert loaded.description_keywords == ["distributed", "kernel"]
        assert loaded.scope == "favorites"
        assert loaded.channel_ids == [1, 2, 3]
        assert loaded.is_active is True
        assert loaded.created_at is not None


def test_watch_rule_defaults(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = WatchRule(
            user_id=user.id,
            name="Empty rule",
            title_keywords=[],
            description_keywords=[],
            scope="all",
        )
        db.session.add(rule)
        db.session.commit()

        loaded = db.session.query(WatchRule).filter_by(user_id=user.id).one()
        assert loaded.channel_ids == []
        assert loaded.is_active is True


def test_notification_channel_roundtrip(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        channel = NotificationChannel(
            user_id=user.id,
            type="slack",
            config_encrypted="ciphertext-blob",
            config_hint="...xxxx",
            quiet_start="22:00",
            quiet_end="07:00",
        )
        db.session.add(channel)
        db.session.commit()

        loaded = db.session.query(NotificationChannel).filter_by(user_id=user.id).one()
        assert loaded.type == "slack"
        assert loaded.config_encrypted == "ciphertext-blob"
        assert loaded.config_hint == "...xxxx"
        assert loaded.is_active is True
        assert loaded.quiet_start == "22:00"
        assert loaded.quiet_end == "07:00"
        assert loaded.timezone == "UTC"
        assert loaded.created_at is not None


def test_notification_channel_defaults(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        channel = NotificationChannel(
            user_id=user.id,
            type="slack",
            config_encrypted="ciphertext-blob",
            config_hint="...xxxx",
        )
        db.session.add(channel)
        db.session.commit()

        loaded = db.session.query(NotificationChannel).filter_by(user_id=user.id).one()
        assert loaded.quiet_start is None
        assert loaded.quiet_end is None
        assert loaded.timezone == "UTC"
        assert loaded.is_active is True


def _make_job(user_id: int, source: JobSource) -> Job:
    job = Job(
        user_id=user_id,
        dedup_hash="h1",
        company="Acme",
        title="Engineer",
        source_key=source.key,
        job_source_id=source.id,
    )
    db.session.add(job)
    db.session.flush()
    return job


def test_notification_log_roundtrip(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        source = JobSource(key="acme-workday", source_type="workday")
        db.session.add(source)
        db.session.flush()
        job = _make_job(user.id, source)
        channel = NotificationChannel(
            user_id=user.id,
            type="slack",
            config_encrypted="ciphertext-blob",
            config_hint="...xxxx",
        )
        rule = WatchRule(
            user_id=user.id,
            name="Rule",
            title_keywords=["engineer"],
            description_keywords=["python"],
            scope="all",
        )
        db.session.add_all([channel, rule])
        db.session.flush()

        log = NotificationLog(
            user_id=user.id,
            channel_id=channel.id,
            job_id=job.id,
            rule_id=rule.id,
            status="sent",
        )
        db.session.add(log)
        db.session.commit()

        loaded = db.session.query(NotificationLog).filter_by(user_id=user.id).one()
        assert loaded.channel_id == channel.id
        assert loaded.job_id == job.id
        assert loaded.rule_id == rule.id
        assert loaded.status == "sent"
        assert loaded.error is None
        assert loaded.created_at is not None


def test_notification_log_rule_id_nullable(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        source = JobSource(key="acme-workday", source_type="workday")
        db.session.add(source)
        db.session.flush()
        job = _make_job(user.id, source)
        channel = NotificationChannel(
            user_id=user.id,
            type="slack",
            config_encrypted="ciphertext-blob",
            config_hint="...xxxx",
        )
        db.session.add(channel)
        db.session.flush()

        log = NotificationLog(
            user_id=user.id,
            channel_id=channel.id,
            job_id=job.id,
            status="failed",
            error="timeout",
        )
        db.session.add(log)
        db.session.commit()

        loaded = db.session.query(NotificationLog).filter_by(user_id=user.id).one()
        assert loaded.rule_id is None
        assert loaded.status == "failed"
        assert loaded.error == "timeout"


def test_notification_log_unique_per_channel_and_job(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        source = JobSource(key="acme-workday", source_type="workday")
        db.session.add(source)
        db.session.flush()
        job = _make_job(user.id, source)
        channel = NotificationChannel(
            user_id=user.id,
            type="slack",
            config_encrypted="ciphertext-blob",
            config_hint="...xxxx",
        )
        db.session.add(channel)
        db.session.flush()

        db.session.add(
            NotificationLog(user_id=user.id, channel_id=channel.id, job_id=job.id, status="sent")
        )
        db.session.add(
            NotificationLog(user_id=user.id, channel_id=channel.id, job_id=job.id, status="sent")
        )
        raised = False
        try:
            db.session.commit()
        except IntegrityError:
            raised = True
        assert raised
