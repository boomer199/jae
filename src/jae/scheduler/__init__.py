"""In-process APScheduler wiring: `start_scheduler` starts the BackgroundScheduler with four
ticks (global-discovery crawl, per-user match/notify + daily watch-heartbeat, IMAP email-poll,
ghosting-staleness sweep); `init_scheduler` (dev) and `flask run-scheduler` (prod) are its
callers."""

import os
import sys
import threading
from datetime import UTC, datetime, timedelta, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import structlog
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger
from flask import Flask

from jae.core.models import (
    EmailIntakeSettings,
    NotificationChannel,
    NotificationSettings,
    PipelineAutomationSettings,
    UserSettings,
    WatchRule,
)
from jae.extensions import db
from jae.notifications.settings import get_or_create_notification_settings
from jae.scheduler.jobs import (
    run_email_poll,
    run_ghosting_sweep,
    run_global_discovery_job,
    run_user_heartbeat,
    run_user_notify,
)

_GLOBAL_DISCOVERY_JOB_ID = "jae-global-discovery-tick"

# The notify tick fires at a fixed 15-min base granularity; the actual per-user cadence is the
# live NotificationSettings.notify_interval_minutes (a discrete {15..120} value), checked in
# _notify_tick against last_notify_at.
_NOTIFY_TICK_MINUTES = 15
_NOTIFY_JOB_ID = "jae-notify-tick"

_EMAIL_POLL_JOB_ID = "jae-email-poll-tick"

_GHOSTING_TICK_JOB_ID = "jae-ghosting-tick"

# Module-level so init_scheduler can guard against starting a second one (e.g. a repeated
# create_app() call in the same process, or the Werkzeug reloader's parent process).
_scheduler: BackgroundScheduler | None = None

# _global_discovery_tick, _notify_tick, _email_poll_tick, and _ghosting_tick are four independent
# APScheduler jobs -- each one's own max_instances=1 only stops it from overlapping ITSELF, not
# the other jobs. All four share one SQLite writer, so all four acquire this lock (blocking)
# before doing any work: a tick that finds the lock held simply waits its turn rather than
# skipping the run, so every tick still executes every cycle -- they just serialize instead of
# running concurrently. max_instances=1 + coalesce=True on each job (see start_scheduler) means a
# tick can't queue up multiple pending instances of itself while it waits, so the wait can't pile
# up either.
_tick_lock = threading.Lock()


def _aware(moment: datetime) -> datetime:
    """Tolerates a naive datetime read back from SQLite (mirrors budget._aware)."""
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def _now() -> datetime:
    """Seam tests patch to make cadence/heartbeat due-checks deterministic (mirrors
    notifications.engine._now)."""
    return datetime.now(UTC)


def _global_discovery_tick(app: Flask) -> None:
    with _tick_lock:
        structlog.get_logger("jae.scheduler").info("global_discovery_tick_running")
        # Own app context is pushed inside run_global_discovery_job -- one global crawl over the
        # whole shared catalog, no user in scope.
        run_global_discovery_job(app)


def _users_eligible_for_notify() -> list[int]:
    """Users worth a match/notify pass: at least one active WatchRule AND at least one active
    NotificationChannel -- without both, nothing could ever be sent, so there's no reason to
    score/match for them on the notify tick."""
    rule_user_ids = {
        user_id
        for (user_id,) in db.session.query(WatchRule.user_id)
        .filter_by(is_active=True)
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


def _users_eligible_for_heartbeat() -> list[int]:
    """Users worth a daily watch-heartbeat pass: heartbeat_enabled AND at least one active
    NotificationChannel -- without a channel, a heartbeat has nowhere to send."""
    heartbeat_user_ids = {
        user_id
        for (user_id,) in db.session.query(NotificationSettings.user_id)
        .filter_by(heartbeat_enabled=True)
        .distinct()
        .all()
    }
    if not heartbeat_user_ids:
        return []
    channel_user_ids = {
        user_id
        for (user_id,) in db.session.query(NotificationChannel.user_id)
        .filter_by(is_active=True)
        .distinct()
        .all()
    }
    return sorted(heartbeat_user_ids & channel_user_ids)


def _user_timezone(user_id: int) -> str:
    """The user's UserSettings.timezone, or UTC if they have no settings row (mirrors
    api/dashboard.py's same fallback)."""
    settings = db.session.query(UserSettings).filter_by(user_id=user_id).one_or_none()
    return settings.timezone if settings is not None else "UTC"


def _heartbeat_due(ns: NotificationSettings, tz_name: str, now_utc: datetime) -> bool:
    """True once per calendar day, no earlier than heartbeat_hour, both in the user's own
    timezone: `now_utc` converted to tz_name must have reached heartbeat_hour, AND
    last_heartbeat_at (converted to the same tz) must fall on an earlier calendar day than
    `now_utc` there (or never have run at all) -- so a user can't be double-pinged in one day."""
    try:
        tz: tzinfo = ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, ValueError, KeyError):
        tz = UTC
    local_now = now_utc.astimezone(tz)
    if local_now.hour < ns.heartbeat_hour:
        return False
    if ns.last_heartbeat_at is None:
        return True
    local_last = _aware(ns.last_heartbeat_at).astimezone(tz)
    return local_last.date() < local_now.date()


def _notify_tick(app: Flask) -> None:
    with _tick_lock:
        log = structlog.get_logger("jae.scheduler")
        with app.app_context():
            now = _now()
            due_user_ids = []
            for user_id in _users_eligible_for_notify():
                ns = get_or_create_notification_settings(user_id)
                if ns.last_notify_at is None or now - _aware(ns.last_notify_at) >= timedelta(
                    minutes=ns.notify_interval_minutes
                ):
                    due_user_ids.append(user_id)
            due_heartbeat_user_ids = []
            for user_id in _users_eligible_for_heartbeat():
                ns = get_or_create_notification_settings(user_id)
                if _heartbeat_due(ns, _user_timezone(user_id), now):
                    due_heartbeat_user_ids.append(user_id)
        # Sequentially, each in its own app context (run_user_notify pushes one) -- one SQLite
        # writer at a time, never two notify passes racing each other.
        for user_id in due_user_ids:
            log.info("notify_tick_running_user", user_id=user_id)
            run_user_notify(app, user_id)
            with app.app_context():
                ns = get_or_create_notification_settings(user_id)
                ns.last_notify_at = _now()
                db.session.commit()
        # Same pattern for the daily watch-heartbeat, sequentially after the match/notify pass so
        # the two never race each other on the shared SQLite writer either.
        for user_id in due_heartbeat_user_ids:
            log.info("heartbeat_tick_running_user", user_id=user_id)
            run_user_heartbeat(app, user_id)
            with app.app_context():
                ns = get_or_create_notification_settings(user_id)
                ns.last_heartbeat_at = _now()
                db.session.commit()


def _email_poll_tick(app: Flask) -> None:
    with _tick_lock:
        log = structlog.get_logger("jae.scheduler")
        with app.app_context():
            user_ids = [
                row.user_id
                for row in db.session.query(EmailIntakeSettings).filter_by(enabled=True).all()
                if row.imap_username and row.imap_password_encrypted
            ]
        # Sequentially, same reasoning as the other ticks: one SQLite writer at a time
        # (run_email_poll also pushes its own app context per user).
        for user_id in user_ids:
            log.info("email_poll_tick_running_user", user_id=user_id)
            run_email_poll(app, user_id)


def _ghosting_tick(app: Flask) -> None:
    with _tick_lock:
        log = structlog.get_logger("jae.scheduler")
        with app.app_context():
            user_ids = [
                row.user_id
                for row in db.session.query(PipelineAutomationSettings)
                .filter_by(ghosting_enabled=True)
                .all()
            ]
        for user_id in user_ids:
            log.info("ghosting_tick_running_user", user_id=user_id)
            run_ghosting_sweep(app, user_id)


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


def start_scheduler(app: Flask) -> None:
    """Build the BackgroundScheduler, register the four ticks, and start it -- no web/CLI/debug
    guards; callers (`init_scheduler` for dev, the `flask run-scheduler` CLI command for the
    single dedicated prod process) decide when that's appropriate. Only guards against a double
    start (e.g. a repeated `create_app()` call, or `init_scheduler` racing `run-scheduler`)."""
    global _scheduler
    if _scheduler is not None:
        return

    scheduler = BackgroundScheduler()
    scheduler.add_job(
        _global_discovery_tick,
        trigger=IntervalTrigger(minutes=app.config.get("GLOBAL_DISCOVERY_MINUTES", 60)),
        args=[app],
        id=_GLOBAL_DISCOVERY_JOB_ID,
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        _notify_tick,
        trigger=IntervalTrigger(minutes=_NOTIFY_TICK_MINUTES),
        args=[app],
        id=_NOTIFY_JOB_ID,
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
        _ghosting_tick,
        trigger=IntervalTrigger(minutes=app.config.get("GHOSTING_TICK_MINUTES", 360)),
        args=[app],
        id=_GHOSTING_TICK_JOB_ID,
        max_instances=1,
        coalesce=True,
    )
    scheduler.start()
    _scheduler = scheduler


def shutdown_scheduler() -> None:
    """Cleanly stop the module-level scheduler if one is running, and clear it so a later
    `start_scheduler` can start a fresh one. Used by the `run-scheduler` CLI's SIGTERM/SIGINT
    handler for a graceful systemd stop."""
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown()
        _scheduler = None


def init_scheduler(app: Flask) -> None:
    """Auto-start the scheduler for dev (`make dev` / `flask run`), but only when
    `app.config["ENABLE_SCHEDULER"]` is true (false in the test config and in prod web workers,
    which run gunicorn with `ENABLE_SCHEDULER=0`), we're not inside a one-off Flask CLI command
    other than `run` (see `_flask_cli_is_serving`), and, under the Werkzeug debug reloader, only
    in the reloader's main process (`WERKZEUG_RUN_MAIN`) so the parent+child reloader processes
    don't each start their own scheduler. Delegates the actual construction to
    `start_scheduler`, which also guards against a double start."""
    if not app.config.get("ENABLE_SCHEDULER"):
        return
    if not _flask_cli_is_serving():
        return
    if app.debug and os.environ.get("WERKZEUG_RUN_MAIN") != "true":
        return
    start_scheduler(app)
