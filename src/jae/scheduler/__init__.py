"""In-process APScheduler wiring: started once from `create_app` (never under pytest/CLI),
a single 5-minute tick that runs each due, enabled user's scheduled batch sequentially.
"""

import os
import sys
from datetime import UTC, datetime

import structlog
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger
from flask import Flask

from jae.core.models import ScheduleSettings
from jae.extensions import db
from jae.scheduler.due import is_due
from jae.scheduler.jobs import run_scheduled_batch

_TICK_MINUTES = 5
_TICK_JOB_ID = "jae-scheduler-tick"

# Module-level so init_scheduler can guard against starting a second one (e.g. a repeated
# create_app() call in the same process, or the Werkzeug reloader's parent process).
_scheduler: BackgroundScheduler | None = None


def _tick(app: Flask) -> None:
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
    scheduler.start()
    _scheduler = scheduler
