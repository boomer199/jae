"""AI-scoring cost estimator: eligible-job selection (active catalog jobs joined to this user's
job_user_state overlay) ordered by deterministic score, a coarse chars/4 token heuristic, and
the local (no-Anthropic-call) dry-run estimate the run endpoint returns before the cost-confirm
gate.
"""

import math
from datetime import UTC, datetime, timedelta
from typing import Any

from jae.core.models import Job, JobUserState, ScoringDimension, ScoringProfile, UserSettings
from jae.extensions import db
from jae.scoring import ai
from jae.scoring.defaults import MODEL_PRICES, OUTPUT_BUDGET
from jae.scoring.profile import build_context

_DEFAULT_MODEL = "claude-haiku-4-5"

# BYO-key AI scoring costs the user money, so new users default to only scoring recently
# discovered jobs rather than burning spend re-scoring a whole backlog on day one.
DEFAULT_SINCE_DAYS = 7


def eligible_jobs(
    user_id: int, profile: ScoringProfile, since_days: int | None = DEFAULT_SINCE_DAYS
) -> list[Job]:
    """Active catalog jobs whose overlay row for this user has cleared the deterministic
    threshold but hasn't been AI-scored yet, ranked by deterministic score descending.
    `since_days`, when not None, additionally requires Job.discovered_at to fall within that
    many days of now -- the recency window that caps how much a run can spend re-scoring old
    postings; None means no recency cap (score every eligible job, the pre-window behavior)."""
    query = (
        db.session.query(Job)
        .join(
            JobUserState,
            (JobUserState.job_id == Job.id) & (JobUserState.user_id == user_id),
        )
        .filter(Job.is_active.is_(True))
        .filter(JobUserState.deterministic_score >= profile.ai_threshold)
        .filter(JobUserState.ai_score.is_(None))
    )
    if since_days is not None:
        cutoff = datetime.now(UTC) - timedelta(days=since_days)
        query = query.filter(Job.discovered_at >= cutoff)
    return query.order_by(JobUserState.deterministic_score.desc()).all()


def tokens_for(text: str) -> int:
    return max(1, len(text) // 4)


def _resolve_model(user_id: int, profile: ScoringProfile) -> str:
    if profile.ai_model:
        return profile.ai_model
    configured = (
        db.session.query(UserSettings.default_model_scoring).filter_by(user_id=user_id).scalar()
    )
    return configured or _DEFAULT_MODEL


def estimate_run(
    user_id: int, profile: ScoringProfile, since_days: int | None = DEFAULT_SINCE_DAYS
) -> dict[str, Any]:
    jobs = eligible_jobs(user_id, profile, since_days=since_days)
    capped = jobs[: profile.per_run_cap]
    model = _resolve_model(user_id, profile)

    dims = (
        db.session.query(ScoringDimension)
        .filter_by(profile_id=profile.id)
        .order_by(ScoringDimension.position)
        .all()
    )
    ctx = build_context(user_id)
    system_tokens = tokens_for(ai.build_system_prompt(ctx, dims))

    # A legacy/unpriced model (e.g. profile.ai_model set before validation was added) must not
    # crash the estimate endpoint — this is a dry-run, no paid call is made here, so a
    # reasonable fallback price keeps it a plain (if approximate) 200 instead of a 500.
    in_price, out_price = MODEL_PRICES.get(model, MODEL_PRICES["claude-haiku-4-5"])
    total_cost = 0.0
    for job in capped:
        input_tokens = system_tokens + tokens_for(job.description)
        total_cost += (input_tokens / 1_000_000) * in_price
        total_cost += (OUTPUT_BUDGET / 1_000_000) * out_price

    return {
        "eligible": len(jobs),
        "capped": len(capped),
        "model": model,
        "est_cost_usd": math.ceil(total_cost * 100) / 100,
    }
