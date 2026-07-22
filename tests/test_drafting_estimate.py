"""Tests for the drafting cost estimator: eligible-follow-up selection (pending, due,
undrafted) and the local token/cost math against MODEL_PRICES — no Anthropic call anywhere
here.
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


def _make_application(user_id: int, dedup_hash: str) -> Any:
    from jae.core.models import Application, Job, Stage

    stage = db.session.query(Stage).filter_by(user_id=user_id).one_or_none()
    if stage is None:
        stage = Stage(
            user_id=user_id, key="applied", display_name="Applied", order=0, group_="open"
        )
        db.session.add(stage)
        db.session.flush()
    job = Job(
        user_id=user_id,
        dedup_hash=dedup_hash,
        company="Acme",
        title="Backend Engineer",
        description="d" * 40,
        source_key="greenhouse",
    )
    db.session.add(job)
    db.session.flush()
    application = Application(user_id=user_id, job_id=job.id, stage_id=stage.id)
    db.session.add(application)
    db.session.flush()
    return application


def _make_followup(
    user_id: int,
    application_id: int,
    *,
    status: str = "pending",
    due_delta_days: int = -1,
    draft_body: str = "",
) -> Any:
    from jae.core.models import FollowUp

    followup = FollowUp(
        user_id=user_id,
        application_id=application_id,
        kind="nudge",
        title="Nudge",
        due_at=datetime.now(UTC) + timedelta(days=due_delta_days),
        status=status,
        draft_body=draft_body,
    )
    db.session.add(followup)
    return followup


def test_eligible_followups_filters_pending_due_and_undrafted(app: Flask) -> None:
    from jae.drafting import estimate

    with app.app_context():
        user = _make_user("a@example.com")
        application = _make_application(user.id, "h1")

        due_pending = _make_followup(user.id, application.id, due_delta_days=-2)
        _make_followup(user.id, application.id, due_delta_days=5)  # not due yet
        _make_followup(user.id, application.id, due_delta_days=-1, draft_body="already drafted")
        _make_followup(user.id, application.id, due_delta_days=-1, status="done")
        db.session.commit()

        eligible = estimate.eligible_followups(user.id)
        assert [f.id for f in eligible] == [due_pending.id]


def test_estimate_run_eligible_capped_and_cost(app: Flask, monkeypatch: Any) -> None:
    from jae.drafting import estimate
    from jae.scoring.defaults import MODEL_PRICES, OUTPUT_BUDGET

    monkeypatch.setattr(
        estimate.ai, "build_system_prompt", lambda profile, samples, kind: "x" * 400
    )
    monkeypatch.setattr(
        estimate.ai, "build_user_content", lambda followup, application, job: "y" * 80
    )

    with app.app_context():
        user = _make_user("b@example.com")
        application = _make_application(user.id, "h2")
        _make_followup(user.id, application.id, due_delta_days=-3)
        _make_followup(user.id, application.id, due_delta_days=-2)
        _make_followup(user.id, application.id, due_delta_days=-1)
        db.session.commit()

        result = estimate.estimate_run(user.id, "claude-sonnet-5")

        assert result["eligible"] == 3
        assert result["capped"] == 3
        assert result["model"] == "claude-sonnet-5"

        in_price, out_price = MODEL_PRICES["claude-sonnet-5"]
        input_tokens = 100 + 20  # tokens_for("x"*400) + tokens_for("y"*80)
        per_item_cost = (input_tokens / 1_000_000) * in_price + (
            OUTPUT_BUDGET / 1_000_000
        ) * out_price
        expected_cost = math.ceil(per_item_cost * 3 * 100) / 100

        assert result["est_cost_usd"] == expected_cost


def test_estimate_run_respects_the_per_run_cap(app: Flask, monkeypatch: Any) -> None:
    from jae.drafting import estimate

    monkeypatch.setattr(estimate, "PER_RUN_CAP", 1)
    monkeypatch.setattr(
        estimate.ai, "build_system_prompt", lambda profile, samples, kind: "x" * 400
    )
    monkeypatch.setattr(
        estimate.ai, "build_user_content", lambda followup, application, job: "y" * 80
    )

    with app.app_context():
        user = _make_user("cap@example.com")
        application = _make_application(user.id, "hcap")
        _make_followup(user.id, application.id, due_delta_days=-3)
        _make_followup(user.id, application.id, due_delta_days=-2)
        db.session.commit()

        result = estimate.estimate_run(user.id, "claude-sonnet-5")
        assert result["eligible"] == 2
        assert result["capped"] == 1


def test_estimate_run_zero_cost_when_no_eligible_followups(app: Flask) -> None:
    from jae.drafting import estimate

    with app.app_context():
        user = _make_user("c@example.com")
        db.session.commit()

        result = estimate.estimate_run(user.id, "claude-sonnet-5")
        assert result == {
            "eligible": 0,
            "capped": 0,
            "model": "claude-sonnet-5",
            "est_cost_usd": 0.0,
        }


def test_estimate_run_does_not_crash_for_an_unpriced_model(app: Flask, monkeypatch: Any) -> None:
    from jae.drafting import estimate

    monkeypatch.setattr(
        estimate.ai, "build_system_prompt", lambda profile, samples, kind: "x" * 400
    )
    monkeypatch.setattr(
        estimate.ai, "build_user_content", lambda followup, application, job: "y" * 80
    )

    with app.app_context():
        user = _make_user("d@example.com")
        application = _make_application(user.id, "h3")
        _make_followup(user.id, application.id, due_delta_days=-1)
        db.session.commit()

        result = estimate.estimate_run(user.id, "some-unpriced-model")
        assert result["model"] == "some-unpriced-model"
        assert result["eligible"] == 1
        assert result["est_cost_usd"] > 0.0


def test_resolve_model_falls_back_to_default_when_no_settings_row(app: Flask) -> None:
    from jae.drafting import estimate

    with app.app_context():
        user = _make_user("e@example.com")
        db.session.commit()
        assert estimate.resolve_model(user.id) == estimate.DEFAULT_MODEL


def test_resolve_model_uses_user_settings_default_model_drafting(app: Flask) -> None:
    from jae.core.models import UserSettings
    from jae.drafting import estimate

    with app.app_context():
        user = _make_user("f@example.com")
        db.session.add(UserSettings(user_id=user.id, default_model_drafting="claude-opus-4-8"))
        db.session.commit()
        assert estimate.resolve_model(user.id) == "claude-opus-4-8"
