"""The scheduled batch worker: discovery + budget-gated AI scoring for one user, run inside
an app context. Never raises -- a batch failure is logged and recorded, not propagated.
"""

import math
from datetime import UTC, datetime

import structlog
from flask import Flask

from jae import budget
from jae.extensions import db
from jae.scoring import background as scoring_background
from jae.scoring import estimate
from jae.scoring.profile import get_or_create_default_profile
from jae.scraping.runner import run_discovery

_log = structlog.get_logger("jae.scheduler")


def _run_budget_gated_ai(user_id: int) -> None:
    """Compute this run's job cap from the user's remaining monthly budget and call the
    synchronous scoring path directly. Does NOT touch scoring.background._RUNNING_USERS --
    run_scheduled_batch is the sole owner of the guard entry for the whole batch's duration,
    so this function adding/discarding it too would let a scheduled batch discard a
    concurrent manual run's guard entry (or vice versa)."""
    row = budget.get_or_create_budget(user_id)
    remaining = budget.remaining(user_id)
    if remaining <= 0 and row.hard_stop:
        _log.info("scheduled_ai_skipped_over_budget", user_id=user_id, remaining=remaining)
        return

    # Local (no paid call) per-job cost estimate, from the same dry-run math the AI
    # cost-confirm dialog uses.
    profile = get_or_create_default_profile(user_id)
    estimated = estimate.estimate_run(user_id, profile)
    capped = int(estimated["capped"])
    per_job_cost = float(estimated["est_cost_usd"]) / capped if capped else 0.0

    if not row.hard_stop:
        # hard_stop off means the budget must not clamp the run -- the documented
        # soft-overshoot: allow one run up to the profile's own per-run cap even if it would
        # spend past the remaining budget.
        max_jobs = profile.per_run_cap
    elif per_job_cost > 0:
        max_jobs = math.floor(remaining / per_job_cost)
    else:
        # Nothing eligible/priced to divide the budget by -- score nothing rather than
        # falling back to an unbudgeted per_run_cap (closes a TOCTOU on the eligible set).
        max_jobs = 0

    try:
        scoring_background.run_ai_scoring(user_id, max_jobs=max_jobs)
    except scoring_background.NoApiKeyError:
        _log.info("scheduled_ai_skipped_no_key", user_id=user_id)


def run_scheduled_batch(app: Flask, user_id: int) -> None:
    """Run discovery + budget-gated AI scoring for `user_id`, then stamp ScheduleSettings.
    Atomically checks-and-adds `user_id` into scoring.background._RUNNING_USERS (under its
    lock) BEFORE doing anything else, and holds that guard for the ENTIRE batch -- discovery
    (which can take minutes of I/O) through the budget-gated AI run -- so this batch is the
    sole owner of the guard entry for its duration: a concurrent manual run or another tick
    can never start over it, and this batch never discards a guard entry it didn't add (e.g.
    a manual run's). Wrapped so a failure anywhere in the batch is logged and never escapes (a
    batch error must not kill the scheduler's tick loop)."""
    with app.app_context():
        acquired = False
        with scoring_background._RUNNING_USERS_LOCK:
            if user_id in scoring_background._RUNNING_USERS:
                _log.info("scheduled_batch_skipped_run_in_progress", user_id=user_id)
                return
            scoring_background._RUNNING_USERS.add(user_id)
            acquired = True

        schedule_row = budget.get_or_create_schedule(user_id)
        status = "ok"
        try:
            run_discovery(user_id)
            _run_budget_gated_ai(user_id)
        except Exception:
            status = "error"
            db.session.rollback()
            _log.warning("scheduled_batch_error", user_id=user_id, exc_info=True)
        finally:
            if acquired:
                with scoring_background._RUNNING_USERS_LOCK:
                    scoring_background._RUNNING_USERS.discard(user_id)
            schedule_row.last_run_at = datetime.now(UTC)
            schedule_row.last_status = status
            db.session.commit()
