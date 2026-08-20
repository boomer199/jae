"""Gated AI-drafting background run: resolves the user's key + writing voice, drafts the capped
eligible set of due follow-ups via a bounded worker pool (serial DB writes), logs a SpendLog row
for whatever was actually drafted, and exposes the threaded-run + progress-registry pattern the
drafting API polls (mirrors scoring/background.py).
"""

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any

from flask import Flask

from jae.core import crypto
from jae.core.models import (
    Application,
    CandidateProfile,
    Job,
    SpendLog,
    UserSettings,
    WritingSample,
)
from jae.drafting import ai, estimate
from jae.extensions import db
from jae.scoring import ai as scoring_ai
from jae.scoring.defaults import MODEL_PRICES

# Bounded worker pool for the (network-only) API calls; identical cost serial vs parallel, so
# parallelize for latency. DB writes happen serially on the calling thread below.
_DRAFT_WORKERS = 4

_RUNS: dict[str, dict[str, Any]] = {}
_RUNNING_USERS: set[int] = set()
# Guards the check-then-add on _RUNNING_USERS in start_run: Flask's dev server is threaded, so
# two concurrent POST /draft/run requests for the same user could otherwise both observe "not
# running" and both start a run (double spend) — the Phase-3 scoring hardening lesson.
_RUNNING_USERS_LOCK = threading.Lock()

# followup_id (not a FollowUp — worker threads never touch ORM objects) + the parsed
# result/usage/error.
_CallResult = tuple[int, ai.Draft | None, tuple[int, int] | None, str | None]


class NoApiKeyError(Exception):
    """Raised when the user has no encrypted Anthropic API key stored — no call ever fires."""


class AlreadyRunningError(Exception):
    """Raised when a drafting run is already in progress for this user."""


class UnknownModelError(Exception):
    """Raised when the resolved drafting model has no configured price. Raised BEFORE any paid
    call so a mispriced/unrecognized model can never be run against — refusing to run beats
    running at an unaudited or guessed price."""


def _call(
    client: Any, followup_id: int, user_content: str, system_prompt: str, model: str
) -> _CallResult:
    """Runs on a worker thread. Takes plain data only (followup_id + pre-built user_content) —
    never a FollowUp ORM instance, which would be a cross-thread access into the main thread's
    Session."""
    try:
        draft, usage = ai.draft_one(client, user_content, system_prompt, model)
        return followup_id, draft, usage, None
    except Exception as exc:
        return followup_id, None, None, str(exc)


def run_drafting(
    user_id: int,
    *,
    progress: dict[str, Any] | None = None,
    expected_count: int | None = None,
) -> int:
    """Resolve key + writing voice, draft the capped eligible set of due follow-ups, persist
    draft_subject/draft_body/drafted_at, and write a SpendLog row covering whatever was
    actually drafted. Per-item failures are isolated (the follow-up is left undrafted) and
    never abort the batch. `expected_count`, when given, clamps the run to at most that many
    follow-ups — the count the user confirmed at estimate time — so a growing eligible set
    between estimate and run can never silently draft more than was shown in the cost-confirm
    dialog. Returns the number of follow-ups successfully drafted."""
    settings = db.session.query(UserSettings).filter_by(user_id=user_id).one_or_none()
    if settings is None or not settings.anthropic_api_key_encrypted:
        raise NoApiKeyError(f"No Anthropic API key configured for user {user_id}.")

    eligible = estimate.eligible_followups(user_id)
    followups = eligible[: estimate.PER_RUN_CAP]
    if expected_count is not None:
        followups = followups[: max(0, expected_count)]

    if progress is not None:
        progress.update(
            {
                "done": 0,
                "total": len(followups),
                "stage": "drafting",
                "eligible": len(eligible),
                "capped": len(followups),
            }
        )

    if not followups:
        if progress is not None:
            progress.update({"stage": "done"})
        return 0

    model = estimate.resolve_model(user_id)
    if model not in MODEL_PRICES:
        raise UnknownModelError(
            f"No price configured for model {model!r}; refusing to run before any paid call."
        )

    candidate = db.session.query(CandidateProfile).filter_by(user_id=user_id).one_or_none()
    profile = candidate.structured_profile if candidate is not None else {}
    samples = db.session.query(WritingSample).filter_by(user_id=user_id).all()

    # Snapshot plain data the workers need BEFORE submitting to the pool — the workers must
    # never read a FollowUp/Application/Job ORM instance directly (expire_on_commit expires it
    # after every commit() below, and a cross-thread lazy-load on an expired instance through
    # the shared Session is unsafe). followups_by_id lets the main thread map results back for
    # the serial DB writes. System prompts are cached per kind — the intent block is the only
    # part that varies by kind, so this is effectively "build the system prompt once" per kind
    # rather than once per item.
    followups_by_id = {f.id: f for f in followups}
    system_prompts: dict[str, str] = {}
    work: list[tuple[int, str, str]] = []
    for followup in followups:
        if followup.kind not in system_prompts:
            system_prompts[followup.kind] = ai.build_system_prompt(profile, samples, followup.kind)
        application = db.session.get(Application, followup.application_id)
        assert application is not None
        job = db.session.get(Job, application.job_id)
        assert job is not None
        work.append(
            (
                followup.id,
                ai.build_user_content(followup, application, job),
                system_prompts[followup.kind],
            )
        )

    client = scoring_ai.make_client(
        crypto.decrypt(settings.anthropic_api_key_encrypted), settings.ai_provider
    )

    total_in = 0
    total_out = 0
    drafted = 0

    try:
        with ThreadPoolExecutor(max_workers=min(_DRAFT_WORKERS, len(work))) as pool:
            futures = [
                pool.submit(_call, client, followup_id, user_content, system_prompt, model)
                for followup_id, user_content, system_prompt in work
            ]
            for i, future in enumerate(futures):
                followup_id, draft, usage, error = future.result()
                followup = followups_by_id[followup_id]
                if error is not None or draft is None or usage is None:
                    # Per-item failure isolation: leave the follow-up undrafted and move on —
                    # the user can retry it in a later run.
                    pass
                else:
                    followup.draft_subject = draft.subject
                    followup.draft_body = draft.body
                    followup.drafted_at = datetime.now(UTC)
                    total_in += usage[0]
                    total_out += usage[1]
                    drafted += 1
                db.session.commit()
                if progress is not None:
                    progress.update(
                        {
                            "done": i + 1,
                            "total": len(followups),
                            "stage": "drafting",
                            "eligible": len(eligible),
                            "capped": len(followups),
                        }
                    )
    finally:
        # Record spend for every SUCCESSFUL call made so far even if the batch above raised
        # partway through — the audit trail for calls that already spent money must never be
        # lost.
        if drafted:
            in_price, out_price = MODEL_PRICES[model]
            cost = (total_in / 1_000_000) * in_price + (total_out / 1_000_000) * out_price
            db.session.add(
                SpendLog(
                    user_id=user_id,
                    source="drafting",
                    model=model,
                    input_tokens=total_in,
                    output_tokens=total_out,
                    cost_usd=cost,
                    job_count=drafted,
                )
            )
            db.session.commit()

    if progress is not None:
        progress.update(
            {
                "done": len(followups),
                "total": len(followups),
                "stage": "done",
                "eligible": len(eligible),
                "capped": len(followups),
            }
        )
    return drafted


def _execute(app: Flask, user_id: int, token: str, expected_count: int | None) -> None:
    state = _RUNS[token]
    with app.app_context():
        try:
            drafted = run_drafting(user_id, progress=state, expected_count=expected_count)
            state["drafted"] = drafted
            state["status"] = "done"
        except Exception as exc:
            state["status"] = "error"
            state["error"] = str(exc)[:2000]
        finally:
            _RUNNING_USERS.discard(user_id)


def start_run(app: Flask, user_id: int, *, expected_count: int | None = None) -> str:
    """Spawn a daemon thread running the gated drafting batch; return a progress token. Raises
    AlreadyRunningError if a run is already in progress for this user. `expected_count` is the
    confirmed count from the cost-confirm dialog, threaded through to run_drafting to clamp the
    run and close the estimate-to-run TOCTOU window."""
    with _RUNNING_USERS_LOCK:
        if user_id in _RUNNING_USERS:
            raise AlreadyRunningError(f"A drafting run is already in progress for user {user_id}.")
        _RUNNING_USERS.add(user_id)
    token = uuid.uuid4().hex
    _RUNS[token] = {
        "status": "running",
        "done": 0,
        "total": 0,
        "stage": "starting",
        "drafted": None,
        "eligible": None,
        "capped": None,
        "user_id": user_id,
    }
    thread = threading.Thread(
        target=_execute, args=(app, user_id, token, expected_count), daemon=True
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
