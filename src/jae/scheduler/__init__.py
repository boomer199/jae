"""In-process APScheduler wiring: started once from `create_app` (never under pytest/CLI) --
a 5-minute Tier-B scheduled-batch tick, a Phase 5d IMAP email-poll tick, and a Tier-A
favorites-watch tick with a live per-user cadence, each running its due/eligible users
sequentially."""

import os
import sys
import threading
from datetime import UTC, datetime, timedelta

import structlog
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger
from flask import Flask

from jae.core.models import EmailIntakeSettings, NotificationChannel, ScheduleSettings, WatchRule
from jae.extensions import db
from jae.notifications.settings import get_or_create_notification_settings
from jae.scheduler.due import is_due
from jae.scheduler.jobs import run_email_poll, run_favorites_watch, run_scheduled_batch

_TICK_MINUTES = 5
_TICK_JOB_ID = "jae-scheduler-tick"

_EMAIL_POLL_JOB_ID = "jae-email-poll-tick"

# Tier A: a much tighter intraday cadence than the Tier-B 5-minute due-time tick above, since
# it only ever does a free (no-AI) sources-scoped discovery pass for users actively watching
# favorites -- see scheduler.jobs.run_favorites_watch. The tick itself fires at a fixed base
# granularity (config FAVORITES_TICK_MINUTES); the actual per-user cadence is the live
# NotificationSettings.favorites_watch_minutes setting, checked in _favorites_tick.
_FAVORITES_TICK_JOB_ID = "jae-favorites-watch-tick"

# Module-level so init_scheduler can guard against starting a second one (e.g. a repeated
# create_app() call in the same process, or the Werkzeug reloader's parent process).
_scheduler: BackgroundScheduler | None = None

# _tick and _favorites_tick are two independent APScheduler jobs -- each one's own
# max_instances=1 only stops it from overlapping ITSELF, not the other job. Both share one
# SQLite writer, so both acquire this lock non-blockingly before doing any work and release it
# in a finally; whichever tick loses the race simply skips this run (APScheduler will call it
# again next interval; coalesce=True means a missed tick isn't queued up either).
_tick_lock = threading.Lock()


def _aware(moment: datetime) -> datetime:
    """Tolerates a naive datetime read back from SQLite (mirrors due._aware/budget._aware)."""
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def _tick(app: Flask) -> None:
    if not _tick_lock.acquire(blocking=False):
        return
    try:
        log = structlog.get_logger("jae.scheduler")
        with app.app_context():
            now = datetime.now(UTC)
            due_user_ids = [
                row.user_id
                for row in db.session.query(ScheduleSettings).filter_by(enabled=True).all()
                if is_due(now, row, tick_minutes=_TICK_MINUTES)
            ]
        # Sequentially, each in its own app context (run_scheduled_batch pushes one) -- one
        # SQLite writer at a time, never two scheduled batches racing each other.
        for user_id in due_user_ids:
            log.info("scheduled_tick_running_user", user_id=user_id)
            run_scheduled_batch(app, user_id)
    finally:
        _tick_lock.release()


def _users_with_active_favorites_watch() -> list[int]:
    """Users worth an intraday favorites-watch tick: at least one active favorites-scope
    WatchRule AND at least one active NotificationChannel (mirrors
    jobs._favorite_source_ids_for_watch's own gate, just at the per-user level here)."""
    rule_user_ids = {
        user_id
        for (user_id,) in db.session.query(WatchRule.user_id)
        .filter_by(is_active=True, scope="favorites")
        .distinct()
        .all()
    }
    if not rule_user_ids:
        return []
    channel_user_ids = {
        user_id
        for (user_id,) in db.session.query(NotificationChannel.user_id)
        .filter_by(is_active=True)
        .distinct()
        .all()
    }
    return sorted(rule_user_ids & channel_user_ids)


def _favorites_tick(app: Flask) -> None:
    if not _tick_lock.acquire(blocking=False):
        return
    try:
        log = structlog.get_logger("jae.scheduler")
        with app.app_context():
            now = datetime.now(UTC)
            due_user_ids = []
            for user_id in _users_with_active_favorites_watch():
                ns = get_or_create_notification_settings(user_id)
                if ns.favorites_watch_last_at is None or now - _aware(
                    ns.favorites_watch_last_at
                ) >= timedelta(minutes=ns.favorites_watch_minutes):
                    due_user_ids.append(user_id)
        # Sequentially, same reasoning as _tick: one SQLite writer at a time, never two runs
        # racing each other (run_favorites_watch also pushes its own app context per user).
        for user_id in due_user_ids:
            log.info("favorites_watch_tick_running_user", user_id=user_id)
            run_favorites_watch(app, user_id)
            with app.app_context():
                ns = get_or_create_notification_settings(user_id)
                ns.favorites_watch_last_at = datetime.now(UTC)
                db.session.commit()
    finally:
        _tick_lock.release()


def _email_poll_tick(app: Flask) -> None:
    if not _tick_lock.acquire(blocking=False):
        return
    try:
        log = structlog.get_logger("jae.scheduler")
        with app.app_context():
            user_ids = [
                row.user_id
                for row in db.session.query(EmailIntakeSettings).filter_by(enabled=True).all()
                if row.imap_username and row.imap_password_encrypted
            ]
        # Sequentially, same reasoning as _tick: one SQLite writer at a time (run_email_poll
        # also pushes its own app context per user).
        for user_id in user_ids:
            log.info("email_poll_tick_running_user", user_id=user_id)
            run_email_poll(app, user_id)
    finally:
        _tick_lock.release()


def _flask_cli_is_serving() -> bool:
    """True unless create_app() was reached via a non-`run` Flask CLI subcommand (`db
    upgrade`, `openapi-export`, `seed`, `seed-sources`, ...). Flask's CLI sets
    FLASK_RUN_FROM_CLI for every subcommand alike, so it alone can't tell `flask run` apart
    from a one-off maintenance command -- those must never start a live ticking scheduler as
    a side effect (discovered by `make codegen` actually starting one). A production WSGI
    import (gunicorn etc, no Flask CLI involved) leaves FLASK_RUN_FROM_CLI unset and is
    treated as serving."""
    if os.environ.get("FLASK_RUN_FROM_CLI") != "true":
        return True
    return "run" in sys.argv


def init_scheduler(app: Flask) -> None:
    """Start the module-level BackgroundScheduler, but only when
    `app.config["ENABLE_SCHEDULER"]` is true (false in the test config), we're not inside a
    one-off Flask CLI command other than `run` (see `_flask_cli_is_serving`), and, under the
    Werkzeug debug reloader, only in the reloader's main process (`WERKZEUG_RUN_MAIN`) so the
    parent+child reloader processes don't each start their own scheduler. Guards against a
    double start if called more than once."""
    global _scheduler
    if not app.config.get("ENABLE_SCHEDULER"):
        return
    if not _flask_cli_is_serving():
        return
    if app.debug and os.environ.get("WERKZEUG_RUN_MAIN") != "true":
        return
    if _scheduler is not None:
        return

    scheduler = BackgroundScheduler()
    scheduler.add_job(
        _tick,
        trigger=IntervalTrigger(minutes=_TICK_MINUTES),
        args=[app],
        id=_TICK_JOB_ID,
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        _email_poll_tick,
        trigger=IntervalTrigger(minutes=app.config.get("EMAIL_POLL_MINUTES", 5)),
        args=[app],
        id=_EMAIL_POLL_JOB_ID,
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        _favorites_tick,
        trigger=IntervalTrigger(minutes=app.config.get("FAVORITES_TICK_MINUTES", 5)),
        args=[app],
        id=_FAVORITES_TICK_JOB_ID,
        max_instances=1,
        coalesce=True,
    )
    scheduler.start()
    _scheduler = scheduler
