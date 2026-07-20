"""Tests for lazy default pipeline-stage seeding: get_or_create_default_stages, first_open_stage."""

from flask import Flask

from jae.core.models import User
from jae.extensions import db


def _make_user(email: str = "a@example.com") -> User:
    user = User(email=email, password_hash="x", display_name="A")
    db.session.add(user)
    db.session.commit()
    return user


def test_get_or_create_default_stages_seeds_seven_once(app: Flask) -> None:
    from jae.pipeline.stages import get_or_create_default_stages

    with app.app_context():
        user = _make_user()

        first = get_or_create_default_stages(user.id)
        assert len(first) == 7
        assert [s.key for s in first] == [
            "applied",
            "phone_screen",
            "interview",
            "offer",
            "rejected",
            "withdrawn",
            "accepted",
        ]

        second = get_or_create_default_stages(user.id)
        assert len(second) == 7
        assert [s.id for s in second] == [s.id for s in first]


def test_default_stages_groups_and_closed_reason(app: Flask) -> None:
    from jae.pipeline.stages import get_or_create_default_stages

    with app.app_context():
        user = _make_user()
        stages = {s.key: s for s in get_or_create_default_stages(user.id)}

        for key in ("applied", "phone_screen", "interview", "offer"):
            assert stages[key].group_ == "open"
            assert stages[key].closed_reason is None

        for key in ("rejected", "withdrawn", "accepted"):
            assert stages[key].group_ == "closed"
            assert stages[key].closed_reason == key


def test_first_open_stage_returns_applied(app: Flask) -> None:
    from jae.pipeline.stages import first_open_stage

    with app.app_context():
        user = _make_user()
        stage = first_open_stage(user.id)
        assert stage.key == "applied"
        assert stage.display_name == "Applied"
        assert stage.group_ == "open"


def test_first_open_stage_seeds_if_needed(app: Flask) -> None:
    from jae.core.models import Stage
    from jae.pipeline.stages import first_open_stage

    with app.app_context():
        user = _make_user()
        assert db.session.query(Stage).filter_by(user_id=user.id).count() == 0
        first_open_stage(user.id)
        assert db.session.query(Stage).filter_by(user_id=user.id).count() == 7
