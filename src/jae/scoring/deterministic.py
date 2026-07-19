"""Deterministic scoring aggregator: weighted sum of the registered dimension raw scores into
(deterministic_score, breakdown), the per-user batch runner, and the pure re-weight helper that
mirrors the frontend's free, instant live re-rank preview math.
"""

from typing import Any

from jae.core.models import Job, ScoringDimension, ScoringProfile
from jae.extensions import db
from jae.scoring import registry
from jae.scoring.profile import build_context, get_or_create_default_profile
from jae.scoring.registry import ScoreContext


def score_job(
    job: Job, profile: ScoringProfile, dims: list[ScoringDimension], ctx: ScoreContext
) -> tuple[int, dict[str, Any]]:
    """Weighted sum of each dimension's raw 0-100 score, over dims with weight > 0. `profile`
    is accepted for interface symmetry (per-role overrides later); unused today."""
    breakdown: dict[str, Any] = {}
    weighted_sum = 0
    weight_total = 0
    for dim in dims:
        fn = registry.get(dim.key)
        raw = fn(job, dim.config, ctx)
        breakdown[dim.key] = {"raw": raw, "weight": dim.weight}
        if dim.weight > 0:
            weighted_sum += dim.weight * raw
            weight_total += dim.weight
    score = round(weighted_sum / weight_total) if weight_total > 0 else 0
    return score, breakdown


def score_user_jobs(user_id: int, *, only_unscored: bool = False) -> int:
    """Score (and persist) a user's jobs deterministically. Loads profile+dims+ctx once, writes
    `deterministic_score`/`deterministic_breakdown`, commits, returns the number of jobs scored."""
    profile = get_or_create_default_profile(user_id)
    dims = (
        db.session.query(ScoringDimension)
        .filter_by(profile_id=profile.id)
        .order_by(ScoringDimension.position)
        .all()
    )
    ctx = build_context(user_id)

    query = db.session.query(Job).filter(Job.user_id == user_id)
    if only_unscored:
        query = query.filter(Job.deterministic_score.is_(None))
    jobs = query.all()

    for job in jobs:
        score, breakdown = score_job(job, profile, dims, ctx)
        job.deterministic_score = score
        job.deterministic_breakdown = breakdown
    db.session.commit()
    return len(jobs)


def recompute_from_breakdown(breakdown: dict[str, Any], weights: dict[str, int]) -> int:
    """Pure re-weight: re-sum stored per-dimension raws under new weights without re-running any
    dimension logic — the reference implementation for the frontend's live re-rank preview."""
    weighted_sum = 0
    weight_total = 0
    for key, entry in breakdown.items():
        weight = int(weights.get(key, entry.get("weight", 0)))
        if weight <= 0:
            continue
        raw = int(entry.get("raw", 0))
        weighted_sum += weight * raw
        weight_total += weight
    return round(weighted_sum / weight_total) if weight_total > 0 else 0
