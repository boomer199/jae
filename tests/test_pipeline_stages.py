"""Tests for lazy default pipeline-stage seeding: get_or_create_default_stages, first_open_stage."""

from flask import Flask

from jae.core.models import Stage, User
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
        assert len(first) == 8
        assert [s.key for s in first] == [
            "applied",
            "phone_screen",
            "interview",
            "offer",
            "rejected",
            "withdrawn",
            "accepted",
            "ghosted",
        ]

        second = get_or_create_default_stages(user.id)
        assert len(second) == 8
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
        assert db.session.query(Stage).filter_by(user_id=user.id).count() == 8


def test_get_or_create_default_stages_does_not_merge_into_legacy_set(app: Flask) -> None:
    """A user who already has ANY stages (e.g. a legacy account with a different stage
    set) must be returned unchanged, never topped up with missing DEFAULT_STAGES keys."""
    from jae.pipeline.stages import get_or_create_default_stages

    with app.app_context():
        user = _make_user()
        legacy = [
            Stage(
                user_id=user.id,
                key="new",
                display_name="New",
                order=0,
                group_="active",
                closed_reason=None,
            ),
            Stage(
                user_id=user.id,
                key="applied",
                display_name="Applied",
                order=1,
                group_="active",
                closed_reason=None,
            ),
            Stage(
                user_id=user.id,
                key="closed",
                display_name="Closed",
                order=2,
                group_="done",
                closed_reason="closed",
            ),
        ]
        db.session.add_all(legacy)
        db.session.commit()
        legacy_ids = [s.id for s in legacy]

        result = get_or_create_default_stages(user.id)
        assert [s.id for s in result] == legacy_ids
        assert [s.key for s in result] == ["new", "applied", "closed"]
        assert db.session.query(Stage).filter_by(user_id=user.id).count() == 3

        # Idempotent: a second call still doesn't mutate the legacy set.
        result2 = get_or_create_default_stages(user.id)
        assert [s.id for s in result2] == legacy_ids
        assert db.session.query(Stage).filter_by(user_id=user.id).count() == 3


def test_first_open_stage_on_legacy_stages_uses_legacy_order_only(app: Flask) -> None:
    """Reproduces the reported bug: a legacy 3-stage account (no `applied`/`phone_screen`
    keys) must keep its own stages untouched, and first_open_stage must pick the legacy
    account's actual lowest-order open stage, not a newly merged-in default."""
    from jae.pipeline.stages import first_open_stage

    with app.app_context():
        user = _make_user()
        db.session.add_all(
            [
                Stage(
                    user_id=user.id,
                    key="interview",
                    display_name="Interview",
                    order=0,
                    group_="open",
                    closed_reason=None,
                ),
                Stage(
                    user_id=user.id,
                    key="offer",
                    display_name="Offer",
                    order=1,
                    group_="open",
                    closed_reason=None,
                ),
                Stage(
                    user_id=user.id,
                    key="rejected",
                    display_name="Rejected",
                    order=2,
                    group_="closed",
                    closed_reason="rejected",
                ),
            ]
        )
        db.session.commit()

        stage = first_open_stage(user.id)

        assert stage.key == "interview"
        assert db.session.query(Stage).filter_by(user_id=user.id).count() == 3
