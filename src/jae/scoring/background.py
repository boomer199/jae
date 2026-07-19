"""Gated AI-scoring background run: resolves the user's key + profile, scores the capped
eligible set via a bounded worker pool (serial DB writes), logs one summed SpendLog row, and
exposes the threaded-run + progress-registry pattern the scoring API polls (mirrors
scraping/background.py).
"""

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any

from flask import Flask

from jae.core import crypto
from jae.core.models import Job, ScoringDimension, SpendLog, UserSettings
from jae.extensions import db
from jae.scoring import ai
from jae.scoring.defaults import MODEL_PRICES
from jae.scoring.estimate import eligible_jobs
from jae.scoring.profile import build_context, get_or_create_default_profile

# Bounded worker pool for the (network-only) API calls; identical cost serial vs parallel, so
# parallelize for latency. DB writes happen serially on the calling thread below.
_AI_WORKERS = 4

_RUNS: dict[str, dict[str, Any]] = {}
_RUNNING_USERS: set[int] = set()

_CallResult = tuple[Job, ai.AiResult | None, tuple[int, int] | None, str | None]


class NoApiKeyError(Exception):
    """Raised when the user has no encrypted Anthropic API key stored — no call ever fires."""


class AlreadyRunningError(Exception):
    """Raised when an AI-scoring run is already in progress for this user."""


def _call(client: Any, job: Job, system_prompt: str, model: str) -> _CallResult:
    try:
        result, usage = ai.score_one(client, job, system_prompt, model)
        return job, result, usage, None
    except Exception as exc:
        return job, None, None, str(exc)


def run_ai_scoring(user_id: int, *, progress: dict[str, Any] | None = None) -> int:
    """Resolve profile + key, score the capped eligible set, persist ai_* fields, and write
    one summed SpendLog row. Per-job failures are isolated (ai_flags=["scoring_error: ..."])
    and never abort the batch. Returns the number of jobs successfully scored."""
    settings = db.session.query(UserSettings).filter_by(user_id=user_id).one_or_none()
    if settings is None or not settings.anthropic_api_key_encrypted:
        raise NoApiKeyError(f"No Anthropic API key configured for user {user_id}.")

    profile = get_or_create_default_profile(user_id)
    dims = (
        db.session.query(ScoringDimension)
        .filter_by(profile_id=profile.id)
        .order_by(ScoringDimension.position)
        .all()
    )
    ctx = build_context(user_id)
    jobs = eligible_jobs(user_id, profile)[: profile.per_run_cap]

    if progress is not None:
        progress.update({"done": 0, "total": len(jobs), "stage": "scoring"})

    if not jobs:
        if progress is not None:
            progress.update({"stage": "done"})
        return 0

    model = profile.ai_model or settings.default_model_scoring
    client = ai.make_client(crypto.decrypt(settings.anthropic_api_key_encrypted))
    system_prompt = ai.build_system_prompt(ctx, dims)

    total_in = 0
    total_out = 0
    scored = 0

    with ThreadPoolExecutor(max_workers=min(_AI_WORKERS, len(jobs))) as pool:
        futures = [pool.submit(_call, client, job, system_prompt, model) for job in jobs]
        for i, future in enumerate(futures):
            job, result, usage, error = future.result()
            if error is not None or result is None or usage is None:
                job.ai_flags = [f"scoring_error: {(error or 'unknown error')[:500]}"]
            else:
                job.ai_score = result.score
                job.ai_explanation = result.explanation
                job.ai_strengths = result.strengths
                job.ai_concerns = result.concerns
                job.ai_flags = result.flags
                job.scored_at = datetime.now(UTC)
                total_in += usage[0]
                total_out += usage[1]
                scored += 1
            db.session.commit()
            if progress is not None:
                progress.update({"done": i + 1, "total": len(jobs), "stage": "scoring"})

    if scored:
        in_price, out_price = MODEL_PRICES[model]
        cost = (total_in / 1_000_000) * in_price + (total_out / 1_000_000) * out_price
        db.session.add(
            SpendLog(
                user_id=user_id,
                source="ai_scoring",
                model=model,
                input_tokens=total_in,
                output_tokens=total_out,
                cost_usd=cost,
                job_count=scored,
            )
        )
        db.session.commit()

    if progress is not None:
        progress.update({"done": len(jobs), "total": len(jobs), "stage": "done"})
    return scored


def _execute(app: Flask, user_id: int, token: str) -> None:
    state = _RUNS[token]
    with app.app_context():
        try:
            scored = run_ai_scoring(user_id, progress=state)
            state["scored"] = scored
            state["status"] = "done"
        except Exception as exc:
            state["status"] = "error"
            state["error"] = str(exc)[:2000]
        finally:
            _RUNNING_USERS.discard(user_id)


def start_run(app: Flask, user_id: int) -> str:
    """Spawn a daemon thread running the gated AI-scoring batch; return a progress token.
    Raises AlreadyRunningError if a run is already in progress for this user."""
    if user_id in _RUNNING_USERS:
        raise AlreadyRunningError(f"An AI-scoring run is already in progress for user {user_id}.")
    _RUNNING_USERS.add(user_id)
    token = uuid.uuid4().hex
    _RUNS[token] = {
        "status": "running",
        "done": 0,
        "total": 0,
        "stage": "starting",
        "scored": None,
    }
    thread = threading.Thread(target=_execute, args=(app, user_id, token), daemon=True)
    thread.start()
    return token


def progress(token: str) -> dict[str, Any] | None:
    """Return the live progress dict for *token*, or None if the token is unknown."""
    return _RUNS.get(token)
