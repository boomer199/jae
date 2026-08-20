"""Gated AI-scoring background run: resolves the user's key + profile, scores the capped
eligible set (read from the job_user_state overlay) via a bounded worker pool (serial DB
writes onto that same overlay), logs a SpendLog row for whatever was actually scored, and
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
from jae.core.models import ScoringDimension, SpendLog, UserSettings
from jae.extensions import db
from jae.jobs.overlay import get_or_create_job_user_state
from jae.scoring import ai
from jae.scoring.defaults import MODEL_PRICES
from jae.scoring.estimate import DEFAULT_SINCE_DAYS, eligible_jobs
from jae.scoring.profile import build_context, get_or_create_default_profile

# Bounded worker pool for the (network-only) API calls; identical cost serial vs parallel, so
# parallelize for latency. DB writes happen serially on the calling thread below.
_AI_WORKERS = 4

_RUNS: dict[str, dict[str, Any]] = {}
_RUNNING_USERS: set[int] = set()
# Guards the check-then-add on _RUNNING_USERS in start_run: Flask's dev server is threaded, so
# two concurrent POST /ai/run requests for the same user could otherwise both observe "not
# running" and both start a run (double spend).
_RUNNING_USERS_LOCK = threading.Lock()

# job_id (not a Job — worker threads never touch ORM objects) + the parsed result/usage/error.
_CallResult = tuple[int, ai.AiResult | None, tuple[int, int] | None, str | None]


class NoApiKeyError(Exception):
    """Raised when the user has no encrypted Anthropic API key stored — no call ever fires."""


class AlreadyRunningError(Exception):
    """Raised when an AI-scoring run is already in progress for this user."""


class UnknownModelError(Exception):
    """Raised when the resolved AI model has no configured price. Raised BEFORE any paid call
    so a mispriced/unrecognized model can never be run against — refusing to run beats running
    at an unaudited or guessed price."""


def _call(
    client: Any, job_id: int, user_content: str, system_prompt: str, model: str
) -> _CallResult:
    """Runs on a worker thread. Takes plain data only (job_id + pre-built user_content) — never
    a Job ORM instance, which would be a cross-thread access into the main thread's Session."""
    try:
        result, usage = ai.score_content(client, user_content, system_prompt, model)
        return job_id, result, usage, None
    except Exception as exc:
        return job_id, None, None, str(exc)


def run_ai_scoring(
    user_id: int,
    *,
    progress: dict[str, Any] | None = None,
    expected_count: int | None = None,
    max_jobs: int | None = None,
    since_days: int | None = DEFAULT_SINCE_DAYS,
) -> int:
    """Resolve profile + key, score the capped eligible set, persist ai_*/scored_at onto each
    job's job_user_state overlay row for this user (via get_or_create_job_user_state, never onto
    the shared Job row), and write a SpendLog row covering whatever was actually scored. Per-job
    failures are isolated (ai_flags=["scoring_error: ..."]) and never abort the batch.
    `expected_count`, when given,
    clamps the run to at most that many jobs — the count the user confirmed at estimate time —
    so a growing eligible set between estimate and run can never silently score more than was
    shown in the cost-confirm dialog. `max_jobs`, when given, is a second independent cap (the
    budget-derived count for a scheduled run): the effective run size is
    min(eligible, per_run_cap, max_jobs); `None` (the manual/API path) leaves the cap unchanged.
    `since_days` is the recency window forwarded to eligible_jobs (default 7 days; None = no
    cap) so the run never scores further back than what the estimate the user confirmed showed.
    Returns the number of jobs successfully scored."""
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
    eligible = eligible_jobs(user_id, profile, since_days=since_days)
    jobs = eligible[: profile.per_run_cap]
    if expected_count is not None:
        jobs = jobs[: max(0, expected_count)]
    if max_jobs is not None:
        jobs = jobs[: max(0, max_jobs)]

    if progress is not None:
        progress.update(
            {
                "done": 0,
                "total": len(jobs),
                "stage": "scoring",
                "eligible": len(eligible),
                "capped": len(jobs),
            }
        )

    if not jobs:
        if progress is not None:
            progress.update({"stage": "done"})
        return 0

    model = profile.ai_model or settings.default_model_scoring
    if model not in MODEL_PRICES:
        raise UnknownModelError(
            f"No price configured for model {model!r}; refusing to run before any paid call."
        )

    # Snapshot plain data the workers need BEFORE submitting to the pool — the workers must
    # never read a Job ORM instance directly (expire_on_commit expires it after every commit()
    # below, and a cross-thread lazy-load on an expired instance through the shared Session is
    # unsafe). The serial write-back loop below re-derives each job's overlay row from job_id
    # alone, so no Job/JobUserState mapping needs to survive the pool submission.
    work = [(job.id, ai.build_user_content(job)) for job in jobs]

    client = ai.make_client(
        crypto.decrypt(settings.anthropic_api_key_encrypted), settings.ai_provider
    )
    system_prompt = ai.build_system_prompt(ctx, dims)

    total_in = 0
    total_out = 0
    scored = 0

    try:
        with ThreadPoolExecutor(max_workers=min(_AI_WORKERS, len(jobs))) as pool:
            futures = [
                pool.submit(_call, client, job_id, user_content, system_prompt, model)
                for job_id, user_content in work
            ]
            for i, future in enumerate(futures):
                job_id, result, usage, error = future.result()
                state = get_or_create_job_user_state(user_id, job_id)
                if error is not None or result is None or usage is None:
                    state.ai_flags = [f"scoring_error: {(error or 'unknown error')[:500]}"]
                else:
                    state.ai_score = result.score
                    state.ai_explanation = result.explanation
                    state.ai_strengths = result.strengths
                    state.ai_concerns = result.concerns
                    state.ai_flags = result.flags
                    state.scored_at = datetime.now(UTC)
                    total_in += usage[0]
                    total_out += usage[1]
                    scored += 1
                db.session.commit()
                if progress is not None:
                    progress.update(
                        {
                            "done": i + 1,
                            "total": len(jobs),
                            "stage": "scoring",
                            "eligible": len(eligible),
                            "capped": len(jobs),
                        }
                    )
    finally:
        # Record spend for every SUCCESSFUL call made so far even if the batch above raised
        # partway through (e.g. a future.result() or commit() failure) — the audit trail for
        # calls that already spent money must never be lost.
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
        progress.update(
            {
                "done": len(jobs),
                "total": len(jobs),
                "stage": "done",
                "eligible": len(eligible),
                "capped": len(jobs),
            }
        )
    return scored


def _execute(
    app: Flask,
    user_id: int,
    token: str,
    expected_count: int | None,
    since_days: int | None,
) -> None:
    state = _RUNS[token]
    with app.app_context():
        try:
            scored = run_ai_scoring(
                user_id, progress=state, expected_count=expected_count, since_days=since_days
            )
            state["scored"] = scored
            state["status"] = "done"
        except Exception as exc:
            state["status"] = "error"
            state["error"] = str(exc)[:2000]
        finally:
            _RUNNING_USERS.discard(user_id)


def start_run(
    app: Flask,
    user_id: int,
    *,
    expected_count: int | None = None,
    since_days: int | None = DEFAULT_SINCE_DAYS,
) -> str:
    """Spawn a daemon thread running the gated AI-scoring batch; return a progress token.
    Raises AlreadyRunningError if a run is already in progress for this user. `expected_count`
    is the confirmed count from the cost-confirm dialog, threaded through to run_ai_scoring to
    clamp the run and close the estimate-to-run TOCTOU window. `since_days` is the recency
    window (default 7 days; None = no cap), also threaded straight through to run_ai_scoring."""
    with _RUNNING_USERS_LOCK:
        if user_id in _RUNNING_USERS:
            raise AlreadyRunningError(
                f"An AI-scoring run is already in progress for user {user_id}."
            )
        _RUNNING_USERS.add(user_id)
    token = uuid.uuid4().hex
    _RUNS[token] = {
        "status": "running",
        "done": 0,
        "total": 0,
        "stage": "starting",
        "scored": None,
        "eligible": None,
        "capped": None,
        "user_id": user_id,
    }
    thread = threading.Thread(
        target=_execute, args=(app, user_id, token, expected_count, since_days), daemon=True
    )
    thread.start()
    return token


def progress(token: str, *, user_id: int | None = None) -> dict[str, Any] | None:
    """Return the live progress dict for *token*, or None if the token is unknown OR
    (when `user_id` is given) belongs to a different user."""
    state = _RUNS.get(token)
    if state is None:
        return None
    if user_id is not None and state.get("user_id") != user_id:
        return None
    return state
