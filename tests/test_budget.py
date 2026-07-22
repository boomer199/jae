"""Tests for the Phase 5a budget module: lazy get_or_create, month-to-date spend (current
calendar month only), remaining (clamped >= 0), and the max_jobs-capped scoring run. The
Anthropic SDK seam (ai.make_client / ai.score_content) is patched throughout; no network calls.
"""

from datetime import UTC, datetime, timedelta
from typing import Any

from flask import Flask

from jae import budget
from jae.core import crypto
from jae.core.models import BudgetSettings, Job, ScheduleSettings, SpendLog, UserSettings
from jae.extensions import db
from jae.scoring import ai, background
from jae.scoring.profile import get_or_create_default_profile


def _make_user(email: str) -> Any:
    from jae.core.models import User

    user = User(email=email, password_hash="x", display_name="U")
    db.session.add(user)
    db.session.flush()
    return user


def test_get_or_create_budget_is_idempotent(app: Flask) -> None:
    with app.app_context():
        user = _make_user("budget-idem@example.com")
        db.session.commit()

        first = budget.get_or_create_budget(user.id)
        second = budget.get_or_create_budget(user.id)

        assert first.id == second.id
        assert db.session.query(BudgetSettings).filter_by(user_id=user.id).count() == 1
        assert first.monthly_budget_usd == 0
        assert first.hard_stop is True


def test_get_or_create_schedule_is_idempotent(app: Flask) -> None:
    with app.app_context():
        user = _make_user("sched-idem@example.com")
        db.session.commit()

        first = budget.get_or_create_schedule(user.id)
        second = budget.get_or_create_schedule(user.id)

        assert first.id == second.id
        assert db.session.query(ScheduleSettings).filter_by(user_id=user.id).count() == 1
        assert first.enabled is False
        assert first.run_times == ["07:00", "19:00"]


def test_month_to_date_spend_sums_only_this_months_rows(app: Flask) -> None:
    with app.app_context():
        user = _make_user("mtd@example.com")
        db.session.commit()

        now = datetime.now(UTC)
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        last_month_moment = month_start - timedelta(days=1)

        db.session.add(
            SpendLog(
                user_id=user.id,
                source="ai_scoring",
                model="claude-haiku-4-5",
                cost_usd=3.0,
                job_count=1,
            )
        )
        db.session.add(
            SpendLog(
                user_id=user.id,
                source="ai_scoring",
                model="claude-haiku-4-5",
                cost_usd=100.0,
                job_count=1,
                created_at=last_month_moment,
            )
        )
        db.session.commit()

        assert budget.month_to_date_spend(user.id) == 3.0


def test_remaining_clamps_at_zero_when_spend_exceeds_budget(app: Flask) -> None:
    with app.app_context():
        user = _make_user("remaining-a@example.com")
        db.session.commit()
        b = budget.get_or_create_budget(user.id)
        b.monthly_budget_usd = 5.0
        db.session.add(
            SpendLog(
                user_id=user.id,
                source="ai_scoring",
                model="claude-haiku-4-5",
                cost_usd=9.0,
                job_count=1,
            )
        )
        db.session.commit()

        assert budget.remaining(user.id) == 0


def test_remaining_is_budget_minus_month_to_date_spend(app: Flask) -> None:
    with app.app_context():
        user = _make_user("remaining-b@example.com")
        db.session.commit()
        b = budget.get_or_create_budget(user.id)
        b.monthly_budget_usd = 20.0
        db.session.add(
            SpendLog(
                user_id=user.id,
                source="ai_scoring",
                model="claude-haiku-4-5",
                cost_usd=7.5,
                job_count=1,
            )
        )
        db.session.commit()

        assert budget.remaining(user.id) == 12.5


def _add_settings(user_id: int, *, with_key: bool) -> None:
    settings = UserSettings(user_id=user_id)
    if with_key:
        settings.anthropic_api_key_encrypted = crypto.encrypt("sk-ant-test")
        settings.anthropic_api_key_last4 = "test"
    db.session.add(settings)


def _add_job(user_id: int, dedup_hash: str, score: int) -> Job:
    job = Job(
        user_id=user_id,
        dedup_hash=dedup_hash,
        company="Acme",
        title="Backend Engineer",
        description=f"Great role {dedup_hash}",
        source_key="greenhouse",
        deterministic_score=score,
    )
    db.session.add(job)
    return job


def test_run_ai_scoring_with_max_jobs_caps_the_run_and_matches_spendlog(
    app: Flask, monkeypatch: Any
) -> None:
    with app.app_context():
        user = _make_user("maxjobs@example.com")
        _add_settings(user.id, with_key=True)
        get_or_create_default_profile(user.id)
        for i in range(5):
            _add_job(user.id, f"h{i}", 90 - i)
        db.session.commit()

        monkeypatch.setattr(background.ai, "make_client", lambda key: object())
        monkeypatch.setattr(
            background.ai,
            "score_content",
            lambda client, content, system_prompt, model: (
                ai.AiResult(score=88, explanation="ok", strengths=[], concerns=[], flags=[]),
                (10, 5),
            ),
        )

        scored = background.run_ai_scoring(user.id, max_jobs=2)
        assert scored == 2

        scored_jobs = (
            db.session.query(Job).filter_by(user_id=user.id).filter(Job.ai_score.isnot(None)).all()
        )
        assert len(scored_jobs) == 2

        logs = db.session.query(SpendLog).filter_by(user_id=user.id).all()
        assert len(logs) == 1
        assert logs[0].job_count == 2


def test_run_ai_scoring_max_jobs_none_leaves_existing_behavior_unchanged(
    app: Flask, monkeypatch: Any
) -> None:
    with app.app_context():
        user = _make_user("maxjobs-none@example.com")
        _add_settings(user.id, with_key=True)
        get_or_create_default_profile(user.id)
        for i in range(3):
            _add_job(user.id, f"h{i}", 90 - i)
        db.session.commit()

        monkeypatch.setattr(background.ai, "make_client", lambda key: object())
        monkeypatch.setattr(
            background.ai,
            "score_content",
            lambda client, content, system_prompt, model: (
                ai.AiResult(score=88, explanation="ok", strengths=[], concerns=[], flags=[]),
                (10, 5),
            ),
        )

        scored = background.run_ai_scoring(user.id)
        assert scored == 3
