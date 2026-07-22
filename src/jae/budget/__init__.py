"""Budget module — lazy BudgetSettings/ScheduleSettings, and the month-to-date spend + remaining
math that gates Phase 5a's scheduled AI scoring."""

from datetime import UTC, datetime

from jae.core.models import BudgetSettings, ScheduleSettings, SpendLog
from jae.extensions import db


def get_or_create_budget(user_id: int) -> BudgetSettings:
    """Return the user's BudgetSettings row, lazily creating the $0/hard-stop default (= no
    autonomous AI spend) if missing. Idempotent."""
    row = db.session.query(BudgetSettings).filter_by(user_id=user_id).one_or_none()
    if row is None:
        row = BudgetSettings(user_id=user_id)
        db.session.add(row)
        db.session.commit()
    return row


def get_or_create_schedule(user_id: int) -> ScheduleSettings:
    """Return the user's ScheduleSettings row, lazily creating the disabled default if
    missing. Idempotent."""
    row = db.session.query(ScheduleSettings).filter_by(user_id=user_id).one_or_none()
    if row is None:
        row = ScheduleSettings(user_id=user_id)
        db.session.add(row)
        db.session.commit()
    return row


def _aware(moment: datetime) -> datetime:
    """Tolerates naive datetimes read back from SQLite (mirrors drafting.estimate's _aware)."""
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def _month_start(now: datetime) -> datetime:
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def month_to_date_spend(user_id: int) -> float:
    """Sum SpendLog.cost_usd for user_id from 00:00 UTC on the first day of the current
    calendar month through now. Filtered in Python, not SQL -- SQLite's DATETIME type strips
    tzinfo on write, so comparing an aware boundary against it in SQL is unreliable (mirrors
    drafting.estimate's due-date comparison pattern)."""
    start = _month_start(datetime.now(UTC))
    rows = db.session.query(SpendLog).filter(SpendLog.user_id == user_id).all()
    return sum(row.cost_usd for row in rows if _aware(row.created_at) >= start)


def remaining(user_id: int) -> float:
    """max(0, monthly_budget_usd - month_to_date_spend) for user_id."""
    row = get_or_create_budget(user_id)
    return max(0.0, row.monthly_budget_usd - month_to_date_spend(user_id))
