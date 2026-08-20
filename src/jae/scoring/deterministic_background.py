"""Non-blocking deterministic scoring: kicks score_user_jobs onto a daemon thread so an inbox
load never stalls behind scoring a large unscored backlog. Guarded to one run per user at a time
(a fresh kick while one is in flight is a no-op); mirrors scoring/background.py's threading model.
Free (no paid calls, no budget gate), so it fires on every inbox load without a cost confirm."""

import threading

import structlog
from flask import Flask

from jae.extensions import db
from jae.scoring import deterministic

_log = structlog.get_logger("jae.scoring.deterministic_bg")

# Guards check-then-add so two concurrent inbox loads for the same user don't both spawn a run.
_RUNNING: set[int] = set()
_LOCK = threading.Lock()


def kick(app: Flask, user_id: int) -> bool:
    """Spawn a daemon thread that deterministic-scores this user's still-unscored catalog jobs
    (bounded by SCORE_BATCH_CAP). No-op (returns False) if a run is already in flight for the
    user; otherwise starts one and returns True. Never blocks the caller.

    Under TESTING the work runs synchronously in-request instead (no thread) so tests stay
    deterministic and don't race a background commit against the test DB/teardown."""
    if app.config.get("TESTING"):
        deterministic.score_user_jobs(user_id, only_unscored=True)
        return True
    with _LOCK:
        if user_id in _RUNNING:
            return False
        _RUNNING.add(user_id)

    def _run() -> None:
        with app.app_context():
            try:
                deterministic.score_user_jobs(user_id, only_unscored=True)
            except Exception:
                db.session.rollback()
                _log.warning("deterministic_bg_error", user_id=user_id, exc_info=True)
            finally:
                _RUNNING.discard(user_id)

    threading.Thread(target=_run, daemon=True).start()
    return True
