"""Background discovery run launcher: one daemon thread per run + an in-process progress
registry. Single-process/single-worker only; Phase 5 graduates this to a real job queue.
"""

import threading
import uuid
from typing import Any

from flask import Flask

from jae.scraping import runner

_RUNS: dict[str, dict[str, Any]] = {}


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


def start_run(app: Flask, user_id: int) -> str:
    """Spawn a daemon thread running the discovery pipeline; return a progress token."""
    token = uuid.uuid4().hex
    _RUNS[token] = {"status": "running", "done": 0, "total": 0, "stage": "starting", "run_id": None}
    thread = threading.Thread(target=_execute, args=(app, user_id, token), daemon=True)
    thread.start()
    return token


def progress(token: str) -> dict[str, Any] | None:
    """Return the live progress dict for *token*, or None if the token is unknown."""
    return _RUNS.get(token)
