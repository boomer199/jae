"""Tests for the Phase 5a data model — BudgetSettings."""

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
