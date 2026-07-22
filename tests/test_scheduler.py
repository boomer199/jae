"""Tests for the Phase 5a scheduler: due.is_due (pure truth table), jobs.run_scheduled_batch
(discovery + budget-gated AI, run guard, exception-swallowing), and scheduler.init_scheduler
(ENABLE_SCHEDULER gate, dev-reloader guard, double-start guard). The Anthropic SDK seam is
always patched; no scraping adapters/JobSource rows exist in these tests so run_discovery
never makes a network call -- it just finalizes an empty ImportRun and runs the free
deterministic scoring pass over any of the user's unscored jobs.
"""

import sys
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import Mock

import pytest
from flask import Flask

from jae import budget
from jae.core import crypto
from jae.core.models import Job, ScheduleSettings, SpendLog, UserSettings
from jae.extensions import db
from jae.scheduler import due
from jae.scheduler import jobs as jobs_module
from jae.scoring import ai
from jae.scoring import background as scoring_background
from jae.scoring.profile import get_or_create_default_profile

# ---------------------------------------------------------------------------
# due.is_due -- pure, no DB/app needed
# ---------------------------------------------------------------------------


def _schedule(
    *,
    enabled: bool = True,
    run_times: list[str] | None = None,
    timezone: str = "UTC",
    last_run_at: datetime | None = None,
) -> ScheduleSettings:
    return ScheduleSettings(
        user_id=1,
        enabled=enabled,
        run_times=run_times if run_times is not None else ["07:00"],
        timezone=timezone,
        last_run_at=last_run_at,
        last_status=None,
    )


def test_is_due_false_when_disabled() -> None:
    now = datetime(2026, 7, 21, 7, 0, tzinfo=UTC)
    schedule = _schedule(enabled=False)
    assert due.is_due(now, schedule) is False


def test_is_due_true_when_local_time_matches_run_times() -> None:
    # 11:02 UTC on 2026-07-21 is 07:02 America/New_York (EDT, UTC-4).
    now = datetime(2026, 7, 21, 11, 2, tzinfo=UTC)
    schedule = _schedule(run_times=["07:00"], timezone="America/New_York")
    assert due.is_due(now, schedule) is True


def test_is_due_false_when_local_time_does_not_match() -> None:
    now = datetime(2026, 7, 21, 20, 0, tzinfo=UTC)  # 16:00 EDT
    schedule = _schedule(run_times=["07:00"], timezone="America/New_York")
    assert due.is_due(now, schedule) is False


def test_is_due_true_at_the_start_of_the_tick_window() -> None:
    now = datetime(2026, 7, 21, 7, 0, tzinfo=UTC)
    schedule = _schedule(run_times=["07:00"], timezone="UTC")
    assert due.is_due(now, schedule, tick_minutes=5) is True


def test_is_due_false_once_the_tick_window_has_passed() -> None:
    now = datetime(2026, 7, 21, 7, 5, tzinfo=UTC)
    schedule = _schedule(run_times=["07:00"], timezone="UTC")
    assert due.is_due(now, schedule, tick_minutes=5) is False


def test_is_due_false_when_last_run_within_the_last_hour() -> None:
    now = datetime(2026, 7, 21, 7, 2, tzinfo=UTC)
    schedule = _schedule(
        run_times=["07:00"], timezone="UTC", last_run_at=now - timedelta(minutes=10)
    )
    assert due.is_due(now, schedule) is False


def test_is_due_true_when_last_run_over_an_hour_ago() -> None:
    now = datetime(2026, 7, 21, 7, 2, tzinfo=UTC)
    schedule = _schedule(run_times=["07:00"], timezone="UTC", last_run_at=now - timedelta(hours=2))
    assert due.is_due(now, schedule) is True


def test_is_due_tolerates_naive_last_run_at_from_sqlite() -> None:
    now = datetime(2026, 7, 21, 7, 2, tzinfo=UTC)
    naive_last_run = (now - timedelta(minutes=10)).replace(tzinfo=None)
    schedule = _schedule(run_times=["07:00"], timezone="UTC", last_run_at=naive_last_run)
    assert due.is_due(now, schedule) is False


def test_is_due_false_for_unknown_timezone_and_does_not_raise() -> None:
    now = datetime(2026, 7, 21, 7, 0, tzinfo=UTC)
    schedule = _schedule(run_times=["07:00"], timezone="Not/AZone")
    assert due.is_due(now, schedule) is False


def test_is_due_ignores_malformed_run_times_entries() -> None:
    now = datetime(2026, 7, 21, 7, 0, tzinfo=UTC)
    schedule = _schedule(run_times=["not-a-time", "99:99"], timezone="UTC")
    assert due.is_due(now, schedule) is False


# ---------------------------------------------------------------------------
# jobs.run_scheduled_batch
# ---------------------------------------------------------------------------


def _make_user(email: str) -> Any:
    from jae.core.models import User

    user = User(email=email, password_hash="x", display_name="U")
    db.session.add(user)
    db.session.flush()
    return user


def _add_settings(user_id: int, *, with_key: bool) -> None:
    settings = UserSettings(user_id=user_id)
    if with_key:
        settings.anthropic_api_key_encrypted = crypto.encrypt("sk-ant-test")
        settings.anthropic_api_key_last4 = "test"
    db.session.add(settings)


def _add_job(user_id: int, dedup_hash: str, *, score: int | None) -> Job:
    job = Job(
        user_id=user_id,
        dedup_hash=dedup_hash,
        company="Acme",
        title="Backend Engineer",
        description=f"Great role {dedup_hash}",
        source_key="greenhouse",
        deterministic_score=score,
    )
    db.session.add(job)
    return job


def _patch_ai_seam(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(scoring_background.ai, "make_client", lambda key: object())
    monkeypatch.setattr(
        scoring_background.ai,
        "score_content",
        lambda client, content, system_prompt, model: (
            ai.AiResult(score=88, explanation="ok", strengths=[], concerns=[], flags=[]),
            (10, 5),
        ),
    )


def test_run_scheduled_batch_over_budget_hard_stop_skips_ai_but_still_scores_deterministic(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app.app_context():
        user = _make_user("over-budget@example.com")
        job = _add_job(user.id, "h1", score=None)
        db.session.commit()
        user_id, job_id = user.id, job.id

        # Default budget is $0 / hard_stop True -> remaining() is 0 -> AI must be skipped.
        assert budget.remaining(user_id) == 0

        def _fail(*args: Any, **kwargs: Any) -> Any:
            raise AssertionError("no paid call should be made when over budget + hard_stop")

        monkeypatch.setattr(scoring_background.ai, "make_client", _fail)
        monkeypatch.setattr(scoring_background.ai, "score_content", _fail)

        jobs_module.run_scheduled_batch(app, user_id)

        scored_job = db.session.get(Job, job_id)
        assert scored_job is not None
        assert scored_job.deterministic_score is not None

        assert db.session.query(SpendLog).filter_by(user_id=user_id).count() == 0

        schedule_row = budget.get_or_create_schedule(user_id)
        assert schedule_row.last_run_at is not None
        assert schedule_row.last_status == "ok"


def test_run_scheduled_batch_under_budget_caps_ai_run_to_computed_max_jobs(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app.app_context():
        user = _make_user("under-budget@example.com")
        _add_settings(user.id, with_key=True)
        get_or_create_default_profile(user.id)
        for i in range(5):
            _add_job(user.id, f"h{i}", score=90 - i)
        db.session.commit()
        user_id = user.id

        b = budget.get_or_create_budget(user_id)
        b.monthly_budget_usd = 0.5
        b.hard_stop = True
        db.session.commit()

        # Fix the per-job cost estimate so the budget math is exact: $1.00 / 5 capped jobs =
        # $0.20/job: floor($0.50 / $0.20) = 2.
        monkeypatch.setattr(
            jobs_module.estimate,
            "estimate_run",
            lambda uid, profile: {
                "eligible": 5,
                "capped": 5,
                "model": "claude-haiku-4-5",
                "est_cost_usd": 1.0,
            },
        )
        _patch_ai_seam(monkeypatch)

        jobs_module.run_scheduled_batch(app, user_id)

        scored_jobs = (
            db.session.query(Job).filter_by(user_id=user_id).filter(Job.ai_score.isnot(None)).all()
        )
        assert len(scored_jobs) == 2

        logs = db.session.query(SpendLog).filter_by(user_id=user_id).all()
        assert len(logs) == 1
        assert logs[0].job_count == 2

        schedule_row = budget.get_or_create_schedule(user_id)
        assert schedule_row.last_status == "ok"


def test_run_scheduled_batch_skips_ai_when_no_api_key_but_does_not_fail(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app.app_context():
        user = _make_user("no-key@example.com")
        get_or_create_default_profile(user.id)
        job = _add_job(user.id, "h1", score=None)
        db.session.commit()
        user_id, job_id = user.id, job.id

        b = budget.get_or_create_budget(user_id)
        b.monthly_budget_usd = 100.0
        db.session.commit()

        def _fail(*args: Any, **kwargs: Any) -> Any:
            raise AssertionError("no paid call should be made without an API key")

        monkeypatch.setattr(scoring_background.ai, "make_client", _fail)
        monkeypatch.setattr(scoring_background.ai, "score_content", _fail)

        jobs_module.run_scheduled_batch(app, user_id)

        scored_job = db.session.get(Job, job_id)
        assert scored_job is not None
        assert scored_job.deterministic_score is not None
        assert db.session.query(SpendLog).filter_by(user_id=user_id).count() == 0

        schedule_row = budget.get_or_create_schedule(user_id)
        assert schedule_row.last_status == "ok"


def test_run_scheduled_batch_swallows_a_raising_discovery_run(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app.app_context():
        user = _make_user("boom@example.com")
        db.session.commit()
        user_id = user.id

        def _boom(uid: int, *, progress: Any = None) -> int:
            raise RuntimeError("discovery blew up")

        monkeypatch.setattr(jobs_module, "run_discovery", _boom)

        jobs_module.run_scheduled_batch(app, user_id)  # must not raise

        schedule_row = budget.get_or_create_schedule(user_id)
        assert schedule_row.last_run_at is not None
        assert schedule_row.last_status == "error"


def test_run_scheduled_batch_skips_entirely_when_a_run_is_already_in_progress(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app.app_context():
        user = _make_user("collision@example.com")
        db.session.commit()
        user_id = user.id

        discovery_spy = Mock()
        monkeypatch.setattr(jobs_module, "run_discovery", discovery_spy)
        ai_spy = Mock()
        monkeypatch.setattr(jobs_module, "_run_budget_gated_ai", ai_spy)

        # Simulate a manual run (or another tick) already holding the guard for this user.
        scoring_background._RUNNING_USERS.add(user_id)
        try:
            jobs_module.run_scheduled_batch(app, user_id)
            # The batch must skip entirely -- no discovery, no AI -- AND must leave the
            # pre-existing guard entry it did not add untouched.
            discovery_spy.assert_not_called()
            ai_spy.assert_not_called()
            assert user_id in scoring_background._RUNNING_USERS
        finally:
            scoring_background._RUNNING_USERS.discard(user_id)


def test_run_scheduled_batch_holds_the_guard_for_the_whole_batch_including_discovery(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The guard must be held BEFORE discovery starts (discovery is minutes of I/O) and for
    the entire batch, not just added partway through by the AI step -- otherwise a manual run
    can slip in and race a scheduled batch's discovery phase."""
    with app.app_context():
        user = _make_user("holds-guard@example.com")
        db.session.commit()
        user_id = user.id

        seen: dict[str, bool] = {}

        def _spy_discovery(uid: int, *, progress: Any = None) -> int:
            seen["present_during_discovery"] = uid in scoring_background._RUNNING_USERS
            return 0

        monkeypatch.setattr(jobs_module, "run_discovery", _spy_discovery)
        monkeypatch.setattr(jobs_module, "_run_budget_gated_ai", lambda uid: None)

        jobs_module.run_scheduled_batch(app, user_id)

        assert seen["present_during_discovery"] is True
        assert user_id not in scoring_background._RUNNING_USERS


def test_run_budget_gated_ai_does_not_touch_the_running_users_guard(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    """_run_budget_gated_ai must not add/discard the guard itself -- run_scheduled_batch is
    the sole owner of the guard entry for the batch's duration."""
    with app.app_context():
        user = _make_user("no-guard-touch@example.com")
        _add_settings(user.id, with_key=True)
        get_or_create_default_profile(user.id)
        db.session.commit()
        user_id = user.id

        b = budget.get_or_create_budget(user_id)
        b.monthly_budget_usd = 100.0
        db.session.commit()

        monkeypatch.setattr(
            jobs_module.estimate,
            "estimate_run",
            lambda uid, profile: {
                "eligible": 0,
                "capped": 0,
                "model": "claude-haiku-4-5",
                "est_cost_usd": 0.0,
            },
        )
        _patch_ai_seam(monkeypatch)

        assert user_id not in scoring_background._RUNNING_USERS
        jobs_module._run_budget_gated_ai(user_id)
        assert user_id not in scoring_background._RUNNING_USERS


def test_run_scheduled_batch_rolls_back_a_failed_transaction_before_the_final_commit(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A DB-level failure inside the batch (not just a plain Python exception -- one that
    actually leaves the SQLAlchemy Session's transaction invalid, e.g. a flush-time
    IntegrityError) must be rolled back in the except handler; otherwise the finally block's
    own commit() (stamping last_run_at) raises PendingRollbackError, which would escape
    run_scheduled_batch and abort _tick's remaining users."""
    from jae.core.models import User as _User

    with app.app_context():
        user = _make_user("rollback@example.com")
        db.session.commit()
        user_id = user.id

        def _boom(uid: int, *, progress: Any = None) -> int:
            # Duplicate email -> a flush-time IntegrityError, which (unlike a bare
            # `raise RuntimeError(...)`) actually leaves the Session's transaction invalid --
            # any further use without an explicit rollback() raises PendingRollbackError.
            db.session.add(
                _User(email="rollback@example.com", password_hash="x", display_name="dup")
            )
            db.session.flush()
            return 0

        monkeypatch.setattr(jobs_module, "run_discovery", _boom)

        jobs_module.run_scheduled_batch(app, user_id)  # must not raise

        schedule_row = budget.get_or_create_schedule(user_id)
        assert schedule_row.last_run_at is not None
        assert schedule_row.last_status == "error"


# ---------------------------------------------------------------------------
# jobs._run_budget_gated_ai -- hard_stop semantics
# ---------------------------------------------------------------------------


def _capture_max_jobs(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    captured: dict[str, Any] = {}

    def _fake_run_ai_scoring(uid: int, *, max_jobs: int | None = None, **kwargs: Any) -> int:
        captured["max_jobs"] = max_jobs
        return 0

    monkeypatch.setattr(scoring_background, "run_ai_scoring", _fake_run_ai_scoring)
    return captured


def test_run_budget_gated_ai_hard_stop_false_allows_soft_overshoot_up_to_per_run_cap(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app.app_context():
        user = _make_user("soft-overshoot@example.com")
        db.session.commit()
        profile = get_or_create_default_profile(user.id)
        user_id = user.id

        b = budget.get_or_create_budget(user_id)
        b.monthly_budget_usd = 0.001  # tiny remaining -- less than one job's cost
        b.hard_stop = False
        db.session.commit()

        monkeypatch.setattr(
            jobs_module.estimate,
            "estimate_run",
            lambda uid, profile: {
                "eligible": 5,
                "capped": 5,
                "model": "claude-haiku-4-5",
                "est_cost_usd": 1.0,
            },
        )
        captured = _capture_max_jobs(monkeypatch)

        jobs_module._run_budget_gated_ai(user_id)

        assert captured["max_jobs"] == profile.per_run_cap


def test_run_budget_gated_ai_hard_stop_true_blocks_when_remaining_is_less_than_one_job(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app.app_context():
        user = _make_user("hard-stop-tiny@example.com")
        db.session.commit()
        get_or_create_default_profile(user.id)
        user_id = user.id

        b = budget.get_or_create_budget(user_id)
        b.monthly_budget_usd = 0.001  # same tiny remaining as the soft-overshoot test above
        b.hard_stop = True
        db.session.commit()

        monkeypatch.setattr(
            jobs_module.estimate,
            "estimate_run",
            lambda uid, profile: {
                "eligible": 5,
                "capped": 5,
                "model": "claude-haiku-4-5",
                "est_cost_usd": 1.0,
            },
        )
        captured = _capture_max_jobs(monkeypatch)

        jobs_module._run_budget_gated_ai(user_id)

        assert captured["max_jobs"] == 0


def test_run_budget_gated_ai_zero_per_job_cost_scores_nothing_not_per_run_cap(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    """capped == 0 (nothing eligible/priced) must yield max_jobs == 0, not a fallback to
    per_run_cap -- there is nothing to price, so scoring 0 is correct and closes a TOCTOU on
    the eligible set."""
    with app.app_context():
        user = _make_user("zero-cost@example.com")
        db.session.commit()
        get_or_create_default_profile(user.id)
        user_id = user.id

        b = budget.get_or_create_budget(user_id)
        b.monthly_budget_usd = 5.0
        b.hard_stop = True
        db.session.commit()

        monkeypatch.setattr(
            jobs_module.estimate,
            "estimate_run",
            lambda uid, profile: {
                "eligible": 0,
                "capped": 0,
                "model": "claude-haiku-4-5",
                "est_cost_usd": 0.0,
            },
        )
        captured = _capture_max_jobs(monkeypatch)

        jobs_module._run_budget_gated_ai(user_id)

        assert captured["max_jobs"] == 0


# ---------------------------------------------------------------------------
# scheduler.init_scheduler
# ---------------------------------------------------------------------------


class _FakeApscheduler:
    def __init__(self) -> None:
        self.started = False
        self.jobs: list[dict[str, Any]] = []

    def add_job(self, func: Any, **kwargs: Any) -> None:
        self.jobs.append({"func": func, **kwargs})

    def start(self) -> None:
        self.started = True


def test_init_scheduler_noop_when_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    from jae import scheduler as scheduler_module

    monkeypatch.setattr(scheduler_module, "_scheduler", None)

    def _must_not_be_called() -> Any:
        raise AssertionError("BackgroundScheduler should not be constructed")

    monkeypatch.setattr(scheduler_module, "BackgroundScheduler", _must_not_be_called)

    flask_app = Flask(__name__)
    flask_app.config["ENABLE_SCHEDULER"] = False
    scheduler_module.init_scheduler(flask_app)

    assert scheduler_module._scheduler is None


def test_init_scheduler_starts_when_enabled_and_not_debug(monkeypatch: pytest.MonkeyPatch) -> None:
    from jae import scheduler as scheduler_module

    monkeypatch.setattr(scheduler_module, "_scheduler", None)
    fake = _FakeApscheduler()
    monkeypatch.setattr(scheduler_module, "BackgroundScheduler", lambda: fake)

    flask_app = Flask(__name__)
    flask_app.config["ENABLE_SCHEDULER"] = True
    flask_app.debug = False
    scheduler_module.init_scheduler(flask_app)

    assert fake.started is True
    assert len(fake.jobs) == 1
    job = fake.jobs[0]
    assert job["id"] == "jae-scheduler-tick"
    assert job["max_instances"] == 1
    assert job["coalesce"] is True
    assert scheduler_module._scheduler is fake


def test_init_scheduler_skips_in_debug_without_reloader_main_process(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from jae import scheduler as scheduler_module

    monkeypatch.setattr(scheduler_module, "_scheduler", None)
    monkeypatch.delenv("WERKZEUG_RUN_MAIN", raising=False)

    def _must_not_be_called() -> Any:
        raise AssertionError("BackgroundScheduler should not be constructed")

    monkeypatch.setattr(scheduler_module, "BackgroundScheduler", _must_not_be_called)

    flask_app = Flask(__name__)
    flask_app.config["ENABLE_SCHEDULER"] = True
    flask_app.debug = True
    scheduler_module.init_scheduler(flask_app)

    assert scheduler_module._scheduler is None


def test_init_scheduler_starts_in_debug_when_reloader_main_process(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from jae import scheduler as scheduler_module

    monkeypatch.setattr(scheduler_module, "_scheduler", None)
    monkeypatch.setenv("WERKZEUG_RUN_MAIN", "true")
    fake = _FakeApscheduler()
    monkeypatch.setattr(scheduler_module, "BackgroundScheduler", lambda: fake)

    flask_app = Flask(__name__)
    flask_app.config["ENABLE_SCHEDULER"] = True
    flask_app.debug = True
    scheduler_module.init_scheduler(flask_app)

    assert fake.started is True


def test_init_scheduler_skips_a_non_run_flask_cli_subcommand(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`flask db upgrade` / `openapi-export` / `seed` must never start a live ticking
    scheduler as a side effect of a one-off maintenance command (discovered via `make
    codegen` actually starting one before this guard existed)."""
    from jae import scheduler as scheduler_module

    monkeypatch.setattr(scheduler_module, "_scheduler", None)
    monkeypatch.setenv("FLASK_RUN_FROM_CLI", "true")
    monkeypatch.setattr(sys, "argv", ["flask", "--app", "jae:create_app", "db", "upgrade"])

    def _must_not_be_called() -> Any:
        raise AssertionError("BackgroundScheduler should not be constructed")

    monkeypatch.setattr(scheduler_module, "BackgroundScheduler", _must_not_be_called)

    flask_app = Flask(__name__)
    flask_app.config["ENABLE_SCHEDULER"] = True
    flask_app.debug = False
    scheduler_module.init_scheduler(flask_app)

    assert scheduler_module._scheduler is None


def test_init_scheduler_starts_for_the_flask_cli_run_subcommand(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from jae import scheduler as scheduler_module

    monkeypatch.setattr(scheduler_module, "_scheduler", None)
    monkeypatch.setenv("FLASK_RUN_FROM_CLI", "true")
    monkeypatch.setattr(sys, "argv", ["flask", "--app", "jae:create_app", "run", "--port", "5001"])
    fake = _FakeApscheduler()
    monkeypatch.setattr(scheduler_module, "BackgroundScheduler", lambda: fake)

    flask_app = Flask(__name__)
    flask_app.config["ENABLE_SCHEDULER"] = True
    flask_app.debug = False
    scheduler_module.init_scheduler(flask_app)

    assert fake.started is True


def test_init_scheduler_guards_against_double_start(monkeypatch: pytest.MonkeyPatch) -> None:
    from jae import scheduler as scheduler_module

    monkeypatch.setattr(scheduler_module, "_scheduler", None)
    created: list[_FakeApscheduler] = []

    def _factory() -> _FakeApscheduler:
        fake = _FakeApscheduler()
        created.append(fake)
        return fake

    monkeypatch.setattr(scheduler_module, "BackgroundScheduler", _factory)

    flask_app = Flask(__name__)
    flask_app.config["ENABLE_SCHEDULER"] = True
    flask_app.debug = False
    scheduler_module.init_scheduler(flask_app)
    scheduler_module.init_scheduler(flask_app)

    assert len(created) == 1


def test_create_app_under_test_config_does_not_start_a_scheduler(app: Flask) -> None:
    """CRITICAL: the scheduler must never run under pytest -- no background threads, no real
    timers. The `app` fixture already ran create_app() with ENABLE_SCHEDULER False."""
    from jae import scheduler as scheduler_module

    assert app.config["ENABLE_SCHEDULER"] is False
    assert scheduler_module._scheduler is None
