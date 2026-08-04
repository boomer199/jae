"""The scheduled batch worker: discovery + budget-gated AI scoring for one user, run inside
an app context. Never raises -- a batch failure is logged and recorded, not propagated.
"""

import math
from datetime import UTC, datetime

import structlog
from flask import Flask
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from jae import budget
from jae.core.models import (
    EmailMessage,
    FavoriteCompany,
    ImportRun,
    Job,
    NotificationChannel,
    WatchRule,
)
from jae.email_intake import mailbox, pipeline
from jae.extensions import db
from jae.notifications.engine import notify_after_run
from jae.pipeline.ghosting import sweep_ghosted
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
            run_id = run_discovery(user_id)
            _run_budget_gated_ai(user_id)
            # Best-effort: dedup via NotificationLog makes a second notify pass a no-op for
            # jobs already pinged (e.g. by run_discovery's own post-run hook above), so this
            # never double-sends -- it just makes sure a matching job still gets notified even
            # if the AI step ran long enough to matter.
            run = db.session.get(ImportRun, run_id)
            if run is not None:
                notify_after_run(user_id, run.started_at)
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


def _favorite_source_ids_for_watch(user_id: int) -> list[int]:
    """The user's favorited job_source_ids, but only when there's at least one active
    favorites-scope WatchRule and at least one active NotificationChannel -- otherwise nothing
    could ever notify, so the intraday watch has no reason to spend a discovery pass.

    A favorite carries job_source_id only when it was starred from a job row (Tier A can then
    scope discovery to that exact source); a favorite starred by name alone via the jobs UI --
    the only way the UI creates favorites, since the jobs list API doesn't serialize
    job_source_id -- always has job_source_id None. For those, resolve a source id by matching
    the favorite's company name (case-insensitively) against the user's own Job rows, so a
    UI-starred company isn't a permanent no-op for this watch."""
    has_active_rule = (
        db.session.query(WatchRule)
        .filter_by(user_id=user_id, is_active=True, scope="favorites")
        .first()
        is not None
    )
    has_active_channel = (
        db.session.query(NotificationChannel).filter_by(user_id=user_id, is_active=True).first()
        is not None
    )
    if not has_active_rule or not has_active_channel:
        return []

    favorites = db.session.query(FavoriteCompany).filter_by(user_id=user_id).all()
    source_ids = {f.job_source_id for f in favorites if f.job_source_id is not None}

    favorite_company_names = {f.company.lower() for f in favorites}
    if favorite_company_names:
        rows = (
            db.session.query(Job.job_source_id)
            .filter(
                Job.user_id == user_id,
                func.lower(Job.company).in_(favorite_company_names),
                Job.job_source_id.isnot(None),
            )
            .distinct()
            .all()
        )
        source_ids.update(source_id for (source_id,) in rows if source_id is not None)

    return sorted(source_ids)


def run_favorites_watch(app: Flask, user_id: int) -> None:
    """Tier-A intraday favorites watch: a free (no AI), sources-scoped discovery pass over the
    user's favorited job sources, followed by notify_after_run. Reuses the same run-guard
    pattern as run_scheduled_batch so it can never collide with a manual run or a Tier-B batch
    for the same user -- skips entirely if the guard is already held, and only releases the
    entry it acquired itself. No ScheduleSettings stamp (this isn't Tier B); best-effort,
    logged, never raises."""
    with app.app_context():
        acquired = False
        with scoring_background._RUNNING_USERS_LOCK:
            if user_id in scoring_background._RUNNING_USERS:
                _log.info("favorites_watch_skipped_run_in_progress", user_id=user_id)
                return
            scoring_background._RUNNING_USERS.add(user_id)
            acquired = True

        try:
            source_ids = _favorite_source_ids_for_watch(user_id)
            if not source_ids:
                return
            run_id = run_discovery(user_id, source_ids=source_ids)
            run = db.session.get(ImportRun, run_id)
            if run is not None:
                notify_after_run(user_id, run.started_at)
        except Exception:
            db.session.rollback()
            _log.warning("favorites_watch_error", user_id=user_id, exc_info=True)
        finally:
            if acquired:
                with scoring_background._RUNNING_USERS_LOCK:
                    scoring_background._RUNNING_USERS.discard(user_id)


def run_email_poll(app: Flask, user_id: int) -> int:
    """Phase 5d IMAP poll for one user, in an app context: return 0 unless intake is enabled
    and a mailbox is configured (imap_username + imap_password_encrypted); otherwise fetch new
    mail since the watermark and run each not-already-ingested message through pipeline.ingest
    (full 5c match/budget-gated classify/guardrail), in ascending UID order. Guarded by the
    SAME check-and-add pattern as run_scheduled_batch/run_favorites_watch on
    scoring_background._RUNNING_USERS: a manual POST /api/email/settings/sync (which calls this
    directly on a request thread) racing the 5-min tick, or two concurrent syncs, must not
    double-fetch/double-classify -- returns 0 immediately if the user is already running, and
    only releases the guard entry this call itself acquired.

    Each fetched message is looked up by its (user_id, source_uidvalidity, source_uid) key
    BEFORE ingesting: a UID already ingested (e.g. re-fetched after a crash/commit gap left the
    watermark stale) is skipped entirely -- no ingest, no paid classify, just keep advancing
    the watermark. A racing IntegrityError on the insert itself (another poll/sync ingesting
    the same UID concurrently) is caught, rolled back, and skipped rather than raised. Any
    OTHER per-message failure (e.g. a column-length overflow) is likewise logged and skipped,
    never retried. The watermark is advanced and committed after EVERY message (ingested,
    deduped, or skipped) so a crash mid-batch can never lose progress. Always writes
    imap_uidvalidity/imap_last_poll_at/imap_last_status/imap_last_error back --
    mailbox.fetch_new_messages already preserves the prior watermark on a failed poll, so this
    write-back is a safe no-op on failure. The ENTIRE body (including settings lookup and the
    enabled/creds gate) is wrapped so nothing -- not even a transient DB error from
    get_or_create_intake -- ever raises out of this function; a bad mailbox or a broken message
    must not kill the scheduler tick."""
    with app.app_context():
        acquired = False
        with scoring_background._RUNNING_USERS_LOCK:
            if user_id in scoring_background._RUNNING_USERS:
                _log.info("email_poll_skipped_run_in_progress", user_id=user_id)
                return 0
            scoring_background._RUNNING_USERS.add(user_id)
            acquired = True

        try:
            settings = pipeline.get_or_create_intake(user_id)
            if not (
                settings.enabled and settings.imap_username and settings.imap_password_encrypted
            ):
                return 0

            fetch = mailbox.fetch_new_messages(settings)
            count = 0
            high_water = settings.imap_last_uid or 0
            for message in sorted(fetch.messages, key=lambda m: m.uid):
                try:
                    exists = (
                        db.session.query(EmailMessage.id)
                        .filter_by(
                            user_id=user_id,
                            source_uidvalidity=fetch.uidvalidity,
                            source_uid=message.uid,
                        )
                        .first()
                        is not None
                    )
                    if not exists:
                        pipeline.ingest(
                            user_id,
                            from_field=message.from_field,
                            subject=message.subject,
                            body=message.body_text,
                            received_at=message.received_at,
                            source_uid=message.uid,
                            source_uidvalidity=fetch.uidvalidity,
                        )
                        count += 1
                except IntegrityError:
                    db.session.rollback()
                    _log.info(
                        "email_poll_ingest_duplicate_skipped",
                        user_id=user_id,
                        uid=message.uid,
                    )
                except Exception:
                    db.session.rollback()
                    _log.warning(
                        "email_poll_ingest_failed",
                        user_id=user_id,
                        uid=message.uid,
                        exc_info=True,
                    )

                high_water = max(high_water, message.uid)
                settings.imap_last_uid = high_water
                db.session.commit()

            settings.imap_last_uid = fetch.last_uid
            settings.imap_uidvalidity = fetch.uidvalidity
            settings.imap_last_poll_at = datetime.now(UTC)
            settings.imap_last_status = fetch.status
            settings.imap_last_error = fetch.error
            db.session.commit()
            return count
        except Exception:
            db.session.rollback()
            _log.warning("email_poll_error", user_id=user_id, exc_info=True)
            return 0
        finally:
            if acquired:
                with scoring_background._RUNNING_USERS_LOCK:
                    scoring_background._RUNNING_USERS.discard(user_id)


def run_ghosting_sweep(app: Flask, user_id: int) -> int:
    """Move the user's idle open applications into Ghosted (see pipeline.ghosting.sweep_ghosted),
    in an app context. Best-effort: any error is logged and swallowed so a sweep failure never
    kills the scheduler tick. Returns the number moved (0 on error or when disabled)."""
    with app.app_context():
        try:
            return sweep_ghosted(user_id)
        except Exception:
            db.session.rollback()
            _log.warning("ghosting_sweep_error", user_id=user_id, exc_info=True)
            return 0
