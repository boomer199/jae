"""Tests for Task 6 AI-scoring cost estimator: the chars/4 token heuristic, eligible-set
selection + safety cap, and the local cost math — no Anthropic call anywhere here.
"""

import math
from typing import Any

from flask import Flask

from jae.extensions import db


def _make_user(email: str) -> Any:
    from jae.core.models import User

    user = User(email=email, password_hash="x", display_name="U")
    db.session.add(user)
    db.session.flush()
    return user


def test_tokens_for_is_chars_over_four() -> None:
    from jae.scoring.estimate import tokens_for

    assert tokens_for("x" * 400) == 100
    assert tokens_for("") == 1
    assert tokens_for("abc") == 1


def test_estimate_run_eligible_capped_and_cost(app: Flask, monkeypatch: Any) -> None:
    from jae.core.models import Job
    from jae.scoring import estimate
    from jae.scoring.defaults import MODEL_PRICES, OUTPUT_BUDGET
    from jae.scoring.profile import get_or_create_default_profile

    monkeypatch.setattr(estimate.ai, "build_system_prompt", lambda ctx, dims: "x" * 400)

    with app.app_context():
        user = _make_user("a@example.com")
        profile = get_or_create_default_profile(user.id)
        profile.ai_model = "claude-haiku-4-5"
        profile.per_run_cap = 2
        db.session.add_all(
            [
                Job(
                    user_id=user.id,
                    dedup_hash="h1",
                    company="A",
                    title="T1",
                    description="d" * 40,
                    deterministic_score=90,
                    source_key="greenhouse",
                ),
                Job(
                    user_id=user.id,
                    dedup_hash="h2",
                    company="A",
                    title="T2",
                    description="d" * 80,
                    deterministic_score=85,
                    source_key="greenhouse",
                ),
                Job(
                    user_id=user.id,
                    dedup_hash="h3",
                    company="A",
                    title="T3",
                    description="d" * 120,
                    deterministic_score=80,
                    source_key="greenhouse",
                ),
            ]
        )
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
    from jae.core.models import Job
    from jae.scoring import estimate
    from jae.scoring.profile import get_or_create_default_profile

    monkeypatch.setattr(estimate.ai, "build_system_prompt", lambda ctx, dims: "x" * 400)

    with app.app_context():
        user = _make_user("unpriced@example.com")
        profile = get_or_create_default_profile(user.id)
        profile.ai_model = "some-unpriced-model"
        db.session.add(
            Job(
                user_id=user.id,
                dedup_hash="h1",
                company="A",
                title="T1",
                description="d" * 40,
                deterministic_score=90,
                source_key="greenhouse",
            )
        )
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
