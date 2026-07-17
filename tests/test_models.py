"""Tests for ORM models, relationships, and uniqueness constraints."""

from datetime import datetime

from flask import Flask

from jae.extensions import db


def test_user_and_settings_roundtrip(app: Flask) -> None:
    from jae.core.models import CandidateProfile, User, UserSettings

    with app.app_context():
        user = User(email="a@example.com", password_hash="x", display_name="A")
        db.session.add(user)
        db.session.flush()
        db.session.add(UserSettings(user_id=user.id))
        db.session.add(CandidateProfile(user_id=user.id))
        db.session.commit()

        loaded = db.session.get(User, user.id)
        assert loaded is not None
        assert loaded.email == "a@example.com"
        assert isinstance(loaded.created_at, datetime)
        settings = db.session.query(UserSettings).filter_by(user_id=user.id).one()
        assert settings.default_model_scoring == "claude-haiku-4-5"
        assert settings.default_model_drafting == "claude-sonnet-5"
        assert settings.timezone == "UTC"


def test_stage_and_tag_uniqueness(app: Flask) -> None:
    from sqlalchemy.exc import IntegrityError

    from jae.core.models import Stage, Tag, User

    with app.app_context():
        user = User(email="b@example.com", password_hash="x", display_name="B")
        db.session.add(user)
        db.session.flush()
        db.session.add(
            Stage(user_id=user.id, key="new", display_name="New", order=0, group_="open")
        )
        db.session.add(
            Stage(user_id=user.id, key="new", display_name="Dup", order=1, group_="open")
        )
        try:
            db.session.commit()
            raised = False
        except IntegrityError:
            raised = True
        assert raised
        db.session.rollback()

        db.session.add(Tag(user_id=user.id, name="onsite", color="#6E5DE7"))
        db.session.commit()
        assert db.session.query(Tag).filter_by(user_id=user.id, name="onsite").count() == 1
