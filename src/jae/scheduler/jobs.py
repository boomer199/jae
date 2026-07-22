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
    row = budget.get_or_create_budget(user_id)
    remaining = budget.remaining(user_id)
    if remaining <= 0 and row.hard_stop:
        _log.info("scheduled_ai_skipped_over_budget", user_id=user_id, remaining=remaining)
        return

    # Local (no paid call) per-job cost estimate, from the same dry-run math the AI
    # cost-confirm dialog uses. A zero/undefined per-job cost (nothing eligible to price)
    # can't divide the budget into a job count -- fall back to the profile's own per-run cap
    # instead of blocking the run on a division by zero.
    profile = get_or_create_default_profile(user_id)
    estimated = estimate.estimate_run(user_id, profile)
    capped = int(estimated["capped"])
    per_job_cost = float(estimated["est_cost_usd"]) / capped if capped else 0.0
    max_jobs = math.floor(remaining / per_job_cost) if per_job_cost > 0 else profile.per_run_cap

    with scoring_background._RUNNING_USERS_LOCK:
        scoring_background._RUNNING_USERS.add(user_id)
    try:
        scoring_background.run_ai_scoring(user_id, max_jobs=max_jobs)
    except scoring_background.NoApiKeyError:
        _log.info("scheduled_ai_skipped_no_key", user_id=user_id)
    finally:
        scoring_background._RUNNING_USERS.discard(user_id)


def run_scheduled_batch(app: Flask, user_id: int) -> None:
    """Run discovery + budget-gated AI scoring for `user_id`, then stamp ScheduleSettings.
    Skips entirely (no collision) if a scoring run is already in progress for this user --
    reuses scoring.background's own per-user run guard rather than a second one. Wrapped so a
    failure anywhere in the batch is logged and never escapes (a batch error must not kill the
    scheduler's tick loop)."""
    with app.app_context():
        if user_id in scoring_background._RUNNING_USERS:
            _log.info("scheduled_batch_skipped_run_in_progress", user_id=user_id)
            return

        schedule_row = budget.get_or_create_schedule(user_id)
        status = "ok"
        try:
            run_discovery(user_id)
            _run_budget_gated_ai(user_id)
        except Exception:
            status = "error"
            _log.warning("scheduled_batch_error", user_id=user_id, exc_info=True)
        finally:
            schedule_row.last_run_at = datetime.now(UTC)
            schedule_row.last_status = status
            db.session.commit()
