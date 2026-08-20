"""Tests for Task 6 AI-scoring cost estimator: the chars/4 token heuristic, eligible-set
selection (read from the job_user_state overlay) + safety cap + recency window, and the local
cost math — no Anthropic call anywhere here.
"""

import math
from datetime import UTC, datetime, timedelta
from typing import Any

from flask import Flask

from jae.extensions import db


def _make_user(email: str) -> Any:
    from jae.core.models import User

    user = User(email=email, password_hash="x", display_name="U")
    db.session.add(user)
    db.session.flush()
    return user


def _add_scored_job(
    user_id: int,
    dedup_hash: str,
    *,
    deterministic_score: int,
    description: str = "",
    discovered_at: Any = None,
) -> Any:
    """A catalog Job plus this user's overlay row carrying `deterministic_score`, ai_score
    still NULL -- the shape `eligible_jobs` selects on. `discovered_at`, when given, overrides
    the default (now) so tests can place a job inside/outside the recency window."""
    from jae.core.models import Job
    from jae.jobs.overlay import get_or_create_job_user_state

    job = Job(
        dedup_hash=dedup_hash,
        company="A",
        title=dedup_hash,
        description=description,
        source_key="greenhouse",
    )
    if discovered_at is not None:
        job.discovered_at = discovered_at
    db.session.add(job)
    db.session.flush()
    state = get_or_create_job_user_state(user_id, job.id)
    state.deterministic_score = deterministic_score
    return job


def test_tokens_for_is_chars_over_four() -> None:
    from jae.scoring.estimate import tokens_for

    assert tokens_for("x" * 400) == 100
    assert tokens_for("") == 1
    assert tokens_for("abc") == 1


def test_estimate_run_eligible_capped_and_cost(app: Flask, monkeypatch: Any) -> None:
    from jae.scoring import estimate
    from jae.scoring.defaults import MODEL_PRICES, OUTPUT_BUDGET
    from jae.scoring.profile import get_or_create_default_profile

    monkeypatch.setattr(estimate.ai, "build_system_prompt", lambda ctx, dims: "x" * 400)

    with app.app_context():
        user = _make_user("a@example.com")
        profile = get_or_create_default_profile(user.id)
        profile.ai_model = "claude-haiku-4-5"
        profile.per_run_cap = 2
        _add_scored_job(user.id, "h1", deterministic_score=90, description="d" * 40)
        _add_scored_job(user.id, "h2", deterministic_score=85, description="d" * 80)
        _add_scored_job(user.id, "h3", deterministic_score=80, description="d" * 120)
        db.session.commit()

        result = estimate.estimate_run(user.id, profile)

        assert result["eligible"] == 3
        assert result["capped"] == 2
        assert result["model"] == "claude-haiku-4-5"

        # top 2 by deterministic_score desc: score=90 (desc len 40 -> 10 tok), score=85
        # (desc len 80 -> 20 tok); system_tokens is fixed at 100 by the monkeypatch above.
        in_price, out_price = MODEL_PRICES["claude-haiku-4-5"]
        expected_cost = 0.0
        for desc_tokens in (10, 20):
            input_tokens = 100 + desc_tokens
            expected_cost += (input_tokens / 1_000_000) * in_price
            expected_cost += (OUTPUT_BUDGET / 1_000_000) * out_price
        expected_cost = math.ceil(expected_cost * 100) / 100

        assert result["est_cost_usd"] == expected_cost


def test_estimate_run_zero_cost_when_no_eligible_jobs(app: Flask, monkeypatch: Any) -> None:
    from jae.scoring import estimate
    from jae.scoring.profile import get_or_create_default_profile

    monkeypatch.setattr(estimate.ai, "build_system_prompt", lambda ctx, dims: "x" * 400)

    with app.app_context():
        user = _make_user("b@example.com")
        profile = get_or_create_default_profile(user.id)
        db.session.commit()

        result = estimate.estimate_run(user.id, profile)

        assert result == {
            "eligible": 0,
            "capped": 0,
            "model": "claude-haiku-4-5",
            "est_cost_usd": 0.0,
        }


def test_estimate_run_does_not_crash_for_an_unpriced_model(app: Flask, monkeypatch: Any) -> None:
    """A legacy/unpriced profile.ai_model (e.g. data written before OneOf validation was
    added) must not 500 the dry-run estimate endpoint -- it's a local computation, no paid
    call is made here, so a fallback price keeps it a plain 200."""
    from jae.scoring import estimate
    from jae.scoring.profile import get_or_create_default_profile

    monkeypatch.setattr(estimate.ai, "build_system_prompt", lambda ctx, dims: "x" * 400)

    with app.app_context():
        user = _make_user("unpriced@example.com")
        profile = get_or_create_default_profile(user.id)
        profile.ai_model = "some-unpriced-model"
        _add_scored_job(user.id, "h1", deterministic_score=90, description="d" * 40)
        db.session.commit()

        result = estimate.estimate_run(user.id, profile)

        assert result["model"] == "some-unpriced-model"
        assert result["eligible"] == 1
        assert result["est_cost_usd"] > 0.0


def test_estimate_run_falls_back_to_default_model_when_profile_has_none(
    app: Flask, monkeypatch: Any
) -> None:
    from jae.scoring import estimate
    from jae.scoring.profile import get_or_create_default_profile

    monkeypatch.setattr(estimate.ai, "build_system_prompt", lambda ctx, dims: "x" * 400)

    with app.app_context():
        user = _make_user("c@example.com")
        profile = get_or_create_default_profile(user.id)
        assert profile.ai_model is None
        db.session.commit()

        result = estimate.estimate_run(user.id, profile)
        assert result["model"] == "claude-haiku-4-5"


def test_eligible_jobs_filters_by_threshold_ai_score_active_and_user(app: Flask) -> None:
    """eligible_jobs joins job to this user's job_user_state overlay: only active catalog jobs
    whose overlay row clears ai_threshold AND has no ai_score yet, scoped to this user alone."""
    from jae.jobs.overlay import get_or_create_job_user_state
    from jae.scoring import estimate
    from jae.scoring.profile import get_or_create_default_profile

    with app.app_context():
        user = _make_user("thresh@example.com")
        other = _make_user("other@example.com")
        profile = get_or_create_default_profile(user.id)
        profile.ai_threshold = 70

        _add_scored_job(user.id, "above", deterministic_score=80)
        _add_scored_job(user.id, "below", deterministic_score=50)
        already_ai_scored = _add_scored_job(user.id, "already", deterministic_score=90)
        get_or_create_job_user_state(user.id, already_ai_scored.id).ai_score = 77
        inactive = _add_scored_job(user.id, "inactive", deterministic_score=95)
        inactive.is_active = False
        # Scored highly for `other`; `user` has no overlay row on this job at all.
        _add_scored_job(other.id, "other-only", deterministic_score=99)
        db.session.commit()

        eligible = estimate.eligible_jobs(user.id, profile)
        assert [job.dedup_hash for job in eligible] == ["above"]


def test_eligible_jobs_default_recency_window_is_seven_days(app: Flask) -> None:
    """Default since_days=7: a threshold-passing, unscored job discovered 30 days ago is
    excluded; one discovered 2 days ago is included."""
    from jae.scoring import estimate
    from jae.scoring.profile import get_or_create_default_profile

    with app.app_context():
        user = _make_user("recency@example.com")
        profile = get_or_create_default_profile(user.id)
        profile.ai_threshold = 70
        now = datetime.now(UTC)

        _add_scored_job(
            user.id, "recent", deterministic_score=90, discovered_at=now - timedelta(days=2)
        )
        _add_scored_job(
            user.id, "old", deterministic_score=90, discovered_at=now - timedelta(days=30)
        )
        db.session.commit()

        eligible = estimate.eligible_jobs(user.id, profile)
        assert [job.dedup_hash for job in eligible] == ["recent"]


def test_eligible_jobs_since_days_none_includes_jobs_outside_the_default_window(
    app: Flask,
) -> None:
    """since_days=None disables the recency cap entirely -- the old (pre-window) behavior."""
    from jae.scoring import estimate
    from jae.scoring.profile import get_or_create_default_profile

    with app.app_context():
        user = _make_user("recency-all@example.com")
        profile = get_or_create_default_profile(user.id)
        profile.ai_threshold = 70
        now = datetime.now(UTC)

        _add_scored_job(
            user.id, "recent", deterministic_score=90, discovered_at=now - timedelta(days=2)
        )
        _add_scored_job(
            user.id, "old", deterministic_score=90, discovered_at=now - timedelta(days=30)
        )
        db.session.commit()

        eligible = estimate.eligible_jobs(user.id, profile, since_days=None)
        assert {job.dedup_hash for job in eligible} == {"recent", "old"}


def test_eligible_jobs_since_days_is_configurable(app: Flask) -> None:
    """A wider explicit window (e.g. 90) includes a job the 7-day default would exclude."""
    from jae.scoring import estimate
    from jae.scoring.profile import get_or_create_default_profile

    with app.app_context():
        user = _make_user("recency-wide@example.com")
        profile = get_or_create_default_profile(user.id)
        profile.ai_threshold = 70
        now = datetime.now(UTC)

        _add_scored_job(
            user.id, "old", deterministic_score=90, discovered_at=now - timedelta(days=30)
        )
        db.session.commit()

        assert estimate.eligible_jobs(user.id, profile, since_days=7) == []
        eligible_90 = estimate.eligible_jobs(user.id, profile, since_days=90)
        assert [job.dedup_hash for job in eligible_90] == ["old"]


def test_estimate_run_reflects_the_recency_window(app: Flask, monkeypatch: Any) -> None:
    """The estimate's eligible/capped counts AND $ figure change with since_days, so what the
    user confirms in the cost-confirm dialog matches what the run will actually score."""
    from jae.scoring import estimate
    from jae.scoring.defaults import MODEL_PRICES, OUTPUT_BUDGET
    from jae.scoring.profile import get_or_create_default_profile

    monkeypatch.setattr(estimate.ai, "build_system_prompt", lambda ctx, dims: "x" * 400)

    with app.app_context():
        user = _make_user("recency-estimate@example.com")
        profile = get_or_create_default_profile(user.id)
        now = datetime.now(UTC)

        # description lengths are multiples of 4 so tokens_for gives clean chars/4 counts.
        _add_scored_job(
            user.id,
            "recent",
            deterministic_score=90,
            description="d" * 40,
            discovered_at=now - timedelta(days=2),
        )
        _add_scored_job(
            user.id,
            "old",
            deterministic_score=85,
            description="d" * 24000,
            discovered_at=now - timedelta(days=30),
        )
        db.session.commit()

        default_result = estimate.estimate_run(user.id, profile)
        assert default_result["eligible"] == 1
        assert default_result["capped"] == 1

        all_time_result = estimate.estimate_run(user.id, profile, since_days=None)
        assert all_time_result["eligible"] == 2
        assert all_time_result["capped"] == 2

        in_price, out_price = MODEL_PRICES["claude-haiku-4-5"]
        expected_all_time_cost = 0.0
        for desc_tokens in (10, 6000):  # 40/4, 24000/4; system_tokens fixed at 100
            input_tokens = 100 + desc_tokens
            expected_all_time_cost += (input_tokens / 1_000_000) * in_price
            expected_all_time_cost += (OUTPUT_BUDGET / 1_000_000) * out_price
        expected_all_time_cost = math.ceil(expected_all_time_cost * 100) / 100

        assert all_time_result["est_cost_usd"] == expected_all_time_cost
        assert all_time_result["est_cost_usd"] > default_result["est_cost_usd"]
