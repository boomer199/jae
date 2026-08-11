"""Tests for scraping.background.start_run -- the manual discovery run guard: start_run must
atomically acquire scoring.background._RUNNING_USERS for the run's duration so a manual global
discovery run can never race the scheduler's own discovery/notify ticks for the same user."""

import threading
import time
from typing import Any

import pytest
from flask import Flask

from jae.core.models import User
from jae.extensions import db
from jae.scoring import background as scoring_background
from jae.scraping import background


def _make_user(email: str) -> User:
    user = User(email=email, password_hash="x", display_name="U")
    db.session.add(user)
    db.session.commit()
    return user


def _wait_for_completion(token: str, *, timeout_s: float = 2.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        state = background.progress(token)
        if state is not None and state.get("status") in ("done", "error"):
            return state
        time.sleep(0.01)
    raise AssertionError("run did not finish in time")


def test_start_run_holds_the_guard_for_the_runs_duration_and_releases_it_when_done(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app.app_context():
        user_id = _make_user("guard-hold@example.com").id

    seen: dict[str, bool] = {}
    proceed = threading.Event()  # holds the thread open so the guard-release race is deterministic

    def _fake_run_global_discovery(*, progress: Any = None) -> int:
        seen["present_during_run"] = user_id in scoring_background._RUNNING_USERS
        proceed.wait(timeout=2.0)
        return 1

    monkeypatch.setattr(background.runner, "run_global_discovery", _fake_run_global_discovery)

    token = background.start_run(app, user_id)
    # Held synchronously, before the daemon thread has necessarily even run -- start_run
    # acquires the guard itself, not the thread body.
    assert user_id in scoring_background._RUNNING_USERS

    proceed.set()
    _wait_for_completion(token)

    assert seen.get("present_during_run") is True
    assert user_id not in scoring_background._RUNNING_USERS


def test_start_run_raises_when_the_guard_is_already_held(app: Flask) -> None:
    """IMPORTANT: without this, a manual discovery run could start concurrently with a
    scheduled Tier-A/B tick for the same user -- two SQLite writers, and both call
    notify_after_run -- a duplicate Slack digest."""
    with app.app_context():
        user_id = _make_user("guard-collision@example.com").id

    scoring_background._RUNNING_USERS.add(user_id)
    try:
        with pytest.raises(background.AlreadyRunningError):
            background.start_run(app, user_id)
    finally:
        scoring_background._RUNNING_USERS.discard(user_id)


def test_start_run_releases_the_guard_even_when_the_run_errors(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app.app_context():
        user_id = _make_user("guard-error@example.com").id

    def _boom(*, progress: Any = None) -> int:
        raise RuntimeError("discovery blew up")

    monkeypatch.setattr(background.runner, "run_global_discovery", _boom)

    token = background.start_run(app, user_id)
    state = _wait_for_completion(token)

    assert state["status"] == "error"
    assert user_id not in scoring_background._RUNNING_USERS
