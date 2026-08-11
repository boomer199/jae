"""Scheduler job bodies, each in its own app context and best-effort (never raises): the global
discovery crawl, the per-user match/notify pass, the per-user daily watch-heartbeat pass, the
IMAP email poll, and the ghosting-staleness sweep. A failure is logged and swallowed so it can
never kill the scheduler's tick loop.
"""

from datetime import UTC, datetime

import structlog
from flask import Flask
from sqlalchemy.exc import IntegrityError

from jae.core.models import EmailMessage
from jae.email_intake import mailbox, pipeline
from jae.extensions import db
from jae.notifications import heartbeat
from jae.notifications.engine import notify_after_run
from jae.pipeline.ghosting import sweep_ghosted
from jae.scoring import background as scoring_background
from jae.scoring import deterministic
from jae.scraping import runner

_log = structlog.get_logger("jae.scheduler")


def run_global_discovery_job(app: Flask) -> None:
    """One global discovery crawl over the whole shared catalog (no user scope), in its own app
    context. Best-effort: any failure is rolled back, logged, and swallowed so the hourly tick
    never dies -- scoring and notification are per-user now and happen elsewhere."""
    with app.app_context():
        try:
            runner.run_global_discovery()
        except Exception:
            db.session.rollback()
            _log.warning("global_discovery_error", exc_info=True)


def run_user_notify(app: Flask, user_id: int) -> None:
    """Per-user match/notify pass (no crawling), in its own app context: first score this user's
    new unscored active catalog jobs into their overlay so matching has fresh scores, then match
    recent catalog jobs against their active WatchRules and send digests (notify_after_run dedups
    via NotificationLog and respects quiet hours). Best-effort: rolled back, logged, swallowed on
    any failure so the notify tick can't die on one bad user."""
    with app.app_context():
        try:
            deterministic.score_user_jobs(user_id, only_unscored=True)
            notify_after_run(user_id, datetime.now(UTC))
        except Exception:
            db.session.rollback()
            _log.warning("user_notify_error", user_id=user_id, exc_info=True)


def run_user_heartbeat(app: Flask, user_id: int) -> None:
    """Per-user daily watch-heartbeat pass, in its own app context: sends a per-favorite Slack
    status digest even when there are 0 new matches (heartbeat.send_heartbeat), so a stalled or
    misconfigured watch never fails silently. Best-effort: rolled back, logged, swallowed on any
    failure so the notify tick can't die on one bad user -- the caller stamps last_heartbeat_at
    regardless, same as run_user_notify/last_notify_at."""
    with app.app_context():
        try:
            heartbeat.send_heartbeat(user_id)
        except Exception:
            db.session.rollback()
            _log.warning("user_heartbeat_error", user_id=user_id, exc_info=True)


def run_email_poll(app: Flask, user_id: int) -> int:
    """Phase 5d IMAP poll for one user, in an app context: return 0 unless intake is enabled
    and a mailbox is configured (imap_username + imap_password_encrypted); otherwise fetch new
    mail since the watermark and run each not-already-ingested message through pipeline.ingest
    (full 5c match/budget-gated classify/guardrail), in ascending UID order. Guarded by a
    check-and-add on scoring_background._RUNNING_USERS: a manual POST /api/email/settings/sync
    (which calls this directly on a request thread) racing the 5-min tick, or two concurrent
    syncs, must not double-fetch/double-classify -- returns 0 immediately if the user is already
    running, and only releases the guard entry this call itself acquired.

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
