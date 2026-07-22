"""AI-drafting cost estimator: eligible-follow-up selection (pending, due, undrafted) and the
local (no-Anthropic-call) dry-run estimate the run endpoint returns before the cost-confirm
gate — mirrors scoring/estimate.py.
"""

import math
from datetime import UTC, datetime
from typing import Any

from jae.core.models import (
    Application,
    CandidateProfile,
    FollowUp,
    Job,
    UserSettings,
    WritingSample,
)
from jae.drafting import ai
from jae.extensions import db
from jae.scoring.defaults import MODEL_PRICES, OUTPUT_BUDGET
from jae.scoring.estimate import tokens_for

# UserSettings.default_model_drafting already carries this as its column default; kept here too
# as the explicit fallback (mirrors scoring.estimate's _DEFAULT_MODEL pattern) and as the price
# fallback for an unpriced/legacy model in estimate_run below.
DEFAULT_MODEL = "claude-sonnet-5"

# There's no per-user configurable cap for drafting (unlike ScoringProfile.per_run_cap) — a
# fixed batch ceiling keeps one run bounded regardless of how many follow-ups fall due at once.
PER_RUN_CAP = 50


def _aware(moment: datetime) -> datetime:
    """Tolerates naive datetimes read back from SQLite (mirrors api/followups.py's _aware)."""
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def eligible_followups(user_id: int) -> list[FollowUp]:
    """The user's due-for-drafting FollowUps: pending, due now-or-earlier, and not yet drafted.
    Ordered by due_at. The due_at<=now comparison happens in Python, not SQL — SQLite's
    DATETIME type strips tzinfo on write, so comparing an aware `now` against it in SQL is
    unreliable (mirrors api/followups.py's list-endpoint `due` filter)."""
    now = datetime.now(UTC)
    rows = (
        db.session.query(FollowUp)
        .filter(FollowUp.user_id == user_id)
        .filter(FollowUp.status == "pending")
        .filter(FollowUp.draft_body == "")
        .all()
    )
    due = [row for row in rows if _aware(row.due_at) <= now]
    due.sort(key=lambda row: _aware(row.due_at))
    return due


def resolve_model(user_id: int) -> str:
    """The user's configured drafting model, falling back to DEFAULT_MODEL if no settings row
    exists yet (e.g. before the user has ever visited Settings)."""
    configured = (
        db.session.query(UserSettings.default_model_drafting).filter_by(user_id=user_id).scalar()
    )
    return configured or DEFAULT_MODEL


def estimate_run(user_id: int, model: str) -> dict[str, Any]:
    """Local (no Anthropic call) cost estimate for drafting the capped eligible set at `model`:
    system-prompt tokens (cached per follow-up kind — the intent block varies by kind) + each
    follow-up's user-turn tokens, priced via MODEL_PRICES against a fixed OUTPUT_BUDGET."""
    eligible = eligible_followups(user_id)
    capped = eligible[:PER_RUN_CAP]

    candidate = db.session.query(CandidateProfile).filter_by(user_id=user_id).one_or_none()
    profile = candidate.structured_profile if candidate is not None else {}
    samples = db.session.query(WritingSample).filter_by(user_id=user_id).all()

    # A legacy/unpriced model must not crash the estimate endpoint — this is a dry-run, no
    # paid call is made here, so a reasonable fallback price keeps it a plain (if approximate)
    # 200 instead of a 500.
    in_price, out_price = MODEL_PRICES.get(model, MODEL_PRICES[DEFAULT_MODEL])

    system_prompts: dict[str, str] = {}
    total_cost = 0.0
    for followup in capped:
        if followup.kind not in system_prompts:
            system_prompts[followup.kind] = ai.build_system_prompt(profile, samples, followup.kind)
        application = db.session.get(Application, followup.application_id)
        assert application is not None
        job = db.session.get(Job, application.job_id)
        assert job is not None
        user_content = ai.build_user_content(followup, application, job)

        input_tokens = tokens_for(system_prompts[followup.kind]) + tokens_for(user_content)
        total_cost += (input_tokens / 1_000_000) * in_price
        total_cost += (OUTPUT_BUDGET / 1_000_000) * out_price

    return {
        "eligible": len(eligible),
        "capped": len(capped),
        "model": model,
        "est_cost_usd": math.ceil(total_cost * 100) / 100,
    }
