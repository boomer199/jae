"""Deterministic scoring aggregator: weighted sum of the registered dimension raw scores into
(deterministic_score, breakdown), the required-dimension gate that bands the score into 60-100
(pass) / 0-59 (fail) when the profile marks any dimension `config.required`, the per-user batch
runner, and the pure re-weight helper that mirrors the frontend's free, instant live re-rank
preview math.
"""

from typing import Any

from jae.core.models import Job, ScoringDimension, ScoringProfile
from jae.extensions import db
from jae.scoring import registry
from jae.scoring.defaults import NEUTRAL
from jae.scoring.profile import build_context, get_or_create_default_profile
from jae.scoring.registry import ScoreContext

# Default floor a required dimension's raw must clear to pass the gate, when the dimension's
# own config doesn't specify `min_raw`.
DEFAULT_MIN_RAW = 50

# When at least one dimension is required: a passing job's quality base (0-100, averaged over
# the non-required "scoring" dims) is rescaled into this band...
_PASS_FLOOR = 60
_PASS_SPAN = 40
# ...and a failing job's base is rescaled into this one, so the two bands never overlap.
_FAIL_SPAN = 59


def _gate_band(base: int, gate_pass: bool) -> int:
    if gate_pass:
        return _PASS_FLOOR + round(base * _PASS_SPAN / 100)
    return round(base * _FAIL_SPAN / 100)


def score_job(
    job: Job, profile: ScoringProfile, dims: list[ScoringDimension], ctx: ScoreContext
) -> tuple[int, dict[str, Any]]:
    """Weighted sum of the "scoring" dimensions' raw 0-100 scores (those with weight > 0 AND a
    raw that isn't None -- a no-signal dimension is excluded from the average entirely rather
    than coerced to a neutral value, which is what opens the score up to the full 0-100 range
    instead of every job regressing toward 50).

    Dimensions whose config marks `required: true` are pulled out of that average and instead
    gate the score: every required dimension's raw must be non-null and >= its `min_raw`
    (default 50) for the job to "pass". With no required dimensions the gate is a no-op and the
    score is exactly the quality average, unchanged from before this gate existed. With at least
    one required dimension, a pass bands the quality average into 60-100 and a fail caps it into
    0-59 -- so a hard requirement (e.g. "must be a SWE internship") can never be out-averaged by
    unrelated quality dimensions. `profile` is accepted for interface symmetry (per-role
    overrides later); unused today."""
    breakdown: dict[str, Any] = {}
    weighted_sum = 0
    weight_total = 0
    required_checks: list[tuple[int | None, int]] = []
    required_keys: list[str] = []
    for dim in dims:
        fn = registry.get(dim.key)
        raw = fn(job, dim.config, ctx)
        required = bool(dim.config.get("required"))
        min_raw = int(dim.config.get("min_raw", DEFAULT_MIN_RAW))
        breakdown[dim.key] = {
            "raw": raw,
            "weight": dim.weight,
            "required": required,
            "min_raw": min_raw,
        }
        if required:
            required_keys.append(dim.key)
            required_checks.append((raw, min_raw))
        elif raw is not None and dim.weight > 0:
            weighted_sum += dim.weight * raw
            weight_total += dim.weight

    # No dimension had both signal and positive weight -- nothing to average, fall back neutral.
    base = round(weighted_sum / weight_total) if weight_total > 0 else NEUTRAL
    gate_pass = all(raw is not None and raw >= min_raw for raw, min_raw in required_checks)
    breakdown["_gate"] = {"passed": gate_pass, "required_keys": required_keys}

    if not required_keys:
        return base, breakdown
    return _gate_band(base, gate_pass), breakdown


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
    dimension logic — the reference implementation for the frontend's live re-rank preview.
    Excludes null (no-signal) raws from the average exactly like score_job, including the same
    NEUTRAL fallback when nothing is left to average, and replicates the same required-dimension
    gate/banding from each entry's stored `required`/`min_raw`/`raw` -- weight overrides never
    move a required dimension in or out of the average (it was never in it) or change whether it
    passes its own floor, so re-weighting can't be used to sneak a job past the gate."""
    weighted_sum = 0
    weight_total = 0
    required_checks: list[tuple[Any, int]] = []
    required_keys: list[str] = []
    for key, entry in breakdown.items():
        if key == "_gate":
            continue
        raw = entry.get("raw")
        if bool(entry.get("required")):
            required_keys.append(key)
            required_checks.append((raw, int(entry.get("min_raw", DEFAULT_MIN_RAW))))
            continue
        if raw is None:
            continue
        weight = int(weights.get(key, entry.get("weight", 0)))
        if weight <= 0:
            continue
        weighted_sum += weight * int(raw)
        weight_total += weight

    base = round(weighted_sum / weight_total) if weight_total > 0 else NEUTRAL
    if not required_keys:
        return base
    gate_pass = all(raw is not None and raw >= min_raw for raw, min_raw in required_checks)
    return _gate_band(base, gate_pass)
