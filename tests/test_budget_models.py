"""Tests for the Phase 5a data model — BudgetSettings, ScheduleSettings."""

from flask import Flask

from jae.extensions import db


def test_budget_settings_roundtrip_with_defaults(app: Flask) -> None:
    from jae.core.models import BudgetSettings, User

    with app.app_context():
        user = User(email="budget-a@example.com", password_hash="x", display_name="A")
        db.session.add(user)
        db.session.flush()
        db.session.add(BudgetSettings(user_id=user.id))
        db.session.commit()

        loaded = db.session.query(BudgetSettings).filter_by(user_id=user.id).one()
        assert loaded.monthly_budget_usd == 0
        assert loaded.hard_stop is True
        assert loaded.alert_threshold_pct == 80
        assert loaded.updated_at is not None


def test_budget_settings_roundtrip_with_explicit_values(app: Flask) -> None:
    from jae.core.models import BudgetSettings, User

    with app.app_context():
        user = User(email="budget-b@example.com", password_hash="x", display_name="B")
        db.session.add(user)
        db.session.flush()
        db.session.add(
            BudgetSettings(
                user_id=user.id,
                monthly_budget_usd=25.5,
                hard_stop=False,
                alert_threshold_pct=50,
            )
        )
        db.session.commit()

        loaded = db.session.query(BudgetSettings).filter_by(user_id=user.id).one()
        assert loaded.monthly_budget_usd == 25.5
        assert loaded.hard_stop is False
        assert loaded.alert_threshold_pct == 50


def test_budget_settings_unique_per_user(app: Flask) -> None:
    from sqlalchemy.exc import IntegrityError

    from jae.core.models import BudgetSettings, User

    with app.app_context():
        user = User(email="budget-c@example.com", password_hash="x", display_name="C")
        db.session.add(user)
        db.session.flush()
        db.session.add(BudgetSettings(user_id=user.id))
        db.session.add(BudgetSettings(user_id=user.id))
        raised = False
        try:
            db.session.commit()
        except IntegrityError:
            raised = True
        assert raised


def test_schedule_settings_roundtrip_with_defaults(app: Flask) -> None:
    from jae.core.models import ScheduleSettings, User

    with app.app_context():
        user = User(email="sched-a@example.com", password_hash="x", display_name="A")
        db.session.add(user)
        db.session.flush()
        db.session.add(ScheduleSettings(user_id=user.id))
        db.session.commit()

        loaded = db.session.query(ScheduleSettings).filter_by(user_id=user.id).one()
        assert loaded.enabled is False
        assert loaded.run_times == ["07:00", "19:00"]
        assert loaded.timezone == "UTC"
        assert loaded.last_run_at is None
        assert loaded.last_status is None


def test_schedule_settings_run_times_json_survives_roundtrip(app: Flask) -> None:
    """run_times is a JSON list column -- a non-default list must persist through a fresh
    query (not just be readable off the still-attached in-memory instance)."""
    from jae.core.models import ScheduleSettings, User

    with app.app_context():
        user = User(email="sched-b@example.com", password_hash="x", display_name="B")
        db.session.add(user)
        db.session.flush()
        user_id = user.id
        db.session.add(ScheduleSettings(user_id=user_id, run_times=["06:30", "12:00", "22:15"]))
        db.session.commit()
        db.session.expunge_all()

        loaded = db.session.query(ScheduleSettings).filter_by(user_id=user_id).one()
        assert loaded.run_times == ["06:30", "12:00", "22:15"]


def test_schedule_settings_enabled_and_last_run_fields(app: Flask) -> None:
    from datetime import UTC, datetime

    from jae.core.models import ScheduleSettings, User

    with app.app_context():
        user = User(email="sched-c@example.com", password_hash="x", display_name="C")
        db.session.add(user)
        db.session.flush()
        now = datetime.now(UTC).replace(tzinfo=None)
        db.session.add(
            ScheduleSettings(
                user_id=user.id,
                enabled=True,
                timezone="America/New_York",
                last_run_at=now,
                last_status="ok",
            )
        )
        db.session.commit()

        loaded = db.session.query(ScheduleSettings).filter_by(user_id=user.id).one()
        assert loaded.enabled is True
        assert loaded.timezone == "America/New_York"
        assert loaded.last_run_at is not None
        assert loaded.last_status == "ok"


def test_schedule_settings_unique_per_user(app: Flask) -> None:
    from sqlalchemy.exc import IntegrityError

    from jae.core.models import ScheduleSettings, User

    with app.app_context():
        user = User(email="sched-d@example.com", password_hash="x", display_name="D")
        db.session.add(user)
        db.session.flush()
        db.session.add(ScheduleSettings(user_id=user.id))
        db.session.add(ScheduleSettings(user_id=user.id))
        raised = False
        try:
            db.session.commit()
        except IntegrityError:
            raised = True
        assert raised
