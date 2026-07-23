"""Background discovery run launcher: one daemon thread per run + an in-process progress
registry, holding the shared per-user run guard (scoring.background._RUNNING_USERS) for the
run's whole duration so a manual discovery run can never race a scheduled Tier-A/B tick for the
same user. Single-process/single-worker only; Phase 5 graduates this to a real job queue.
"""

import threading
import uuid
from typing import Any

from flask import Flask

from jae.scoring import background as scoring_background
from jae.scraping import runner

_RUNS: dict[str, dict[str, Any]] = {}


class AlreadyRunningError(Exception):
    """Raised by start_run when the user's run guard is already held -- a scheduled tick or
    another manual run is in progress for this user."""


def _execute(app: Flask, user_id: int, token: str) -> None:
    state = _RUNS[token]
    with app.app_context():
        try:
            run_id = runner.run_discovery(user_id, progress=state)
            state["run_id"] = run_id
            state["status"] = "done"
        except Exception as exc:
            state["status"] = "error"
            state["error"] = str(exc)[:2000]
        finally:
            with scoring_background._RUNNING_USERS_LOCK:
                scoring_background._RUNNING_USERS.discard(user_id)


def start_run(app: Flask, user_id: int) -> str:
    """Spawn a daemon thread running the discovery pipeline; return a progress token. Atomically
    acquires the shared per-user run guard BEFORE spawning the thread (mirroring
    run_favorites_watch/run_scheduled_batch), raising AlreadyRunningError instead of starting
    when it's already held -- this closes the race between a caller's own guard check and the
    thread actually starting."""
    with scoring_background._RUNNING_USERS_LOCK:
        if user_id in scoring_background._RUNNING_USERS:
            raise AlreadyRunningError(user_id)
        scoring_background._RUNNING_USERS.add(user_id)

    token = uuid.uuid4().hex
    _RUNS[token] = {"status": "running", "done": 0, "total": 0, "stage": "starting", "run_id": None}
    thread = threading.Thread(target=_execute, args=(app, user_id, token), daemon=True)
    thread.start()
    return token


def progress(token: str) -> dict[str, Any] | None:
    """Return the live progress dict for *token*, or None if the token is unknown."""
    return _RUNS.get(token)
