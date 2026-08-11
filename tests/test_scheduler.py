"""Tests for the shared-catalog scheduler: jobs.run_global_discovery_job (best-effort global
crawl), jobs.run_user_notify (score-into-overlay + notify, best-effort),
jobs.run_user_heartbeat (best-effort daily watch-heartbeat), the four ticks
(_global_discovery_tick, _notify_tick cadence-gating + heartbeat tz/once-a-day gating,
_email_poll_tick, _ghosting_tick) and their shared _tick_lock, and
start_scheduler/init_scheduler (ENABLE_SCHEDULER gate, dev-reloader guard, double-start guard).
No scraping adapters/JobSource rows exist here, so a global discovery run just finalizes an
empty ImportRun; the notify path never makes a paid call.
"""

import sys
import threading
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import Mock

import pytest
from flask import Flask

from jae.core import crypto
from jae.core.models import (
    EmailIntakeSettings,
    Job,
    NotificationChannel,
    NotificationLog,
    NotificationSettings,
    User,
    WatchRule,
)
from jae.extensions import db
from jae.jobs.overlay import get_or_create_job_user_state
from jae.notifications import notifier
from jae.notifications.settings import get_or_create_notification_settings
from jae.scheduler import jobs as jobs_module

# ---------------------------------------------------------------------------
# fixtures / helpers
# ---------------------------------------------------------------------------


def _make_user(email: str) -> User:
    user = User(email=email, password_hash="x", display_name="U")
    db.session.add(user)
    db.session.flush()
    return user


def _make_channel(user_id: int) -> NotificationChannel:
    encrypted, hint = notifier.encrypt_slack_config(
        "https://hooks.slack.com/services/T000AAA/B111BBB/abcdefghijklmnopqrstuvwx"
    )
    channel = NotificationChannel(
        user_id=user_id, type="slack", config_encrypted=encrypted, config_hint=hint
    )
    db.session.add(channel)
    db.session.flush()
    return channel


def _make_rule(user_id: int, channel_ids: list[int], *, is_active: bool = True) -> WatchRule:
    rule = WatchRule(
        user_id=user_id,
        name="watch",
        title_keywords=["engineer"],
        description_keywords=["distributed"],
        scope="all",
        channel_ids=channel_ids,
        is_active=is_active,
    )
    db.session.add(rule)
    db.session.flush()
    return rule


def _make_job(dedup_hash: str, *, title: str = "Senior Engineer") -> Job:
    job = Job(
        dedup_hash=dedup_hash,
        company="Acme",
        title=title,
        description="Build distributed systems.",
        source_key="gh",
        apply_url=f"https://acme.example/{dedup_hash}",
    )
    db.session.add(job)
    db.session.flush()
    return job


# ---------------------------------------------------------------------------
# jobs.run_global_discovery_job -- best-effort global crawl, own app context
# ---------------------------------------------------------------------------


def test_run_global_discovery_job_calls_run_global_discovery(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[bool] = []
    monkeypatch.setattr(jobs_module.runner, "run_global_discovery", lambda: calls.append(True) or 1)

    jobs_module.run_global_discovery_job(app)

    assert calls == [True]


def test_run_global_discovery_job_swallows_errors(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _boom() -> int:
        raise RuntimeError("crawl blew up")

    monkeypatch.setattr(jobs_module.runner, "run_global_discovery", _boom)

    jobs_module.run_global_discovery_job(app)  # must not raise


def test_run_global_discovery_job_finalizes_an_empty_run_with_no_sources(app: Flask) -> None:
    """With no JobSource rows, a real global crawl still finalizes an ImportRun cleanly."""
    from jae.core.models import ImportRun

    jobs_module.run_global_discovery_job(app)

    with app.app_context():
        runs = db.session.query(ImportRun).all()
        assert len(runs) == 1
        assert runs[0].status == "done"


# ---------------------------------------------------------------------------
# jobs.run_user_notify -- score into overlay, then match/notify (best-effort)
# ---------------------------------------------------------------------------


def test_run_user_notify_scores_unscored_jobs_and_notifies(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[tuple[int, str]] = []

    def fake_send(channel: NotificationChannel, text: str) -> tuple[bool, str | None]:
        sent.append((channel.id, text))
        return True, None

    monkeypatch.setattr(notifier, "send_to_channel", fake_send)

    with app.app_context():
        user = _make_user("notify-scores@example.com")
        channel = _make_channel(user.id)
        _make_rule(user.id, [channel.id])
        job = _make_job("h-notify")
        db.session.commit()
        user_id, job_id = user.id, job.id

        jobs_module.run_user_notify(app, user_id)

        # score_user_jobs populated this user's overlay for the new catalog job...
        state = get_or_create_job_user_state(user_id, job_id)
        assert state.deterministic_score is not None
        # ...and notify_after_run matched it and logged one send.
        assert len(sent) == 1
        logs = db.session.query(NotificationLog).filter_by(user_id=user_id).all()
        assert len(logs) == 1


def test_run_user_notify_calls_score_then_notify_in_order(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    order: list[str] = []
    monkeypatch.setattr(
        jobs_module.deterministic,
        "score_user_jobs",
        lambda uid, only_unscored=True: order.append("score") or 0,
    )
    monkeypatch.setattr(
        jobs_module, "notify_after_run", lambda uid, started_at: order.append("notify") or 0
    )

    with app.app_context():
        user = _make_user("notify-order@example.com")
        db.session.commit()
        user_id = user.id

    jobs_module.run_user_notify(app, user_id)

    assert order == ["score", "notify"]


def test_run_user_notify_swallows_a_scoring_error(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _boom(uid: int, only_unscored: bool = True) -> int:
        raise RuntimeError("scoring blew up")

    monkeypatch.setattr(jobs_module.deterministic, "score_user_jobs", _boom)
    notify_spy = Mock()
    monkeypatch.setattr(jobs_module, "notify_after_run", notify_spy)

    with app.app_context():
        user = _make_user("notify-boom@example.com")
        db.session.commit()
        user_id = user.id

    jobs_module.run_user_notify(app, user_id)  # must not raise

    notify_spy.assert_not_called()  # scoring failed before notify


def test_run_user_notify_passes_a_recent_window_start_to_notify_after_run(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        jobs_module.deterministic, "score_user_jobs", lambda uid, only_unscored=True: 0
    )
    notify_spy = Mock()
    monkeypatch.setattr(jobs_module, "notify_after_run", notify_spy)

    with app.app_context():
        user = _make_user("notify-window@example.com")
        db.session.commit()
        user_id = user.id

    before = datetime.now(UTC)
    jobs_module.run_user_notify(app, user_id)
    after = datetime.now(UTC)

    notify_spy.assert_called_once()
    called_user_id, started_at = notify_spy.call_args[0]
    assert called_user_id == user_id
    assert isinstance(started_at, datetime)
    assert before <= started_at <= after


# ---------------------------------------------------------------------------
# scheduler._global_discovery_tick
# ---------------------------------------------------------------------------


def test_global_discovery_tick_runs_the_discovery_job(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    from jae import scheduler as scheduler_module

    calls: list[bool] = []
    monkeypatch.setattr(scheduler_module, "run_global_discovery_job", lambda a: calls.append(True))

    scheduler_module._global_discovery_tick(app)

    assert calls == [True]


def test_global_discovery_tick_waits_for_the_shared_lock_then_runs_instead_of_skipping(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    from jae import scheduler as scheduler_module

    called = threading.Event()
    job_spy = Mock(side_effect=lambda *a, **k: called.set())
    monkeypatch.setattr(scheduler_module, "run_global_discovery_job", job_spy)

    scheduler_module._tick_lock.acquire()
    try:
        thread = threading.Thread(target=scheduler_module._global_discovery_tick, args=(app,))
        thread.start()
        assert called.wait(timeout=0.2) is False
        job_spy.assert_not_called()
    finally:
        scheduler_module._tick_lock.release()

    thread.join(timeout=5)
    assert not thread.is_alive()
    job_spy.assert_called_once()


# ---------------------------------------------------------------------------
# scheduler._users_eligible_for_notify / _notify_tick
# ---------------------------------------------------------------------------


def test_users_eligible_for_notify_requires_both_a_rule_and_a_channel(app: Flask) -> None:
    from jae import scheduler as scheduler_module

    with app.app_context():
        rule_only = _make_user("rule-only@example.com")
        channel_only = _make_user("channel-only@example.com")
        both = _make_user("both@example.com")
        db.session.flush()

        _make_rule(rule_only.id, [])  # no channel -> not eligible
        _make_channel(channel_only.id)  # no rule -> not eligible

        channel = _make_channel(both.id)
        _make_rule(both.id, [channel.id])
        db.session.commit()

        assert scheduler_module._users_eligible_for_notify() == [both.id]


def test_users_eligible_for_notify_ignores_inactive_rules(app: Flask) -> None:
    from jae import scheduler as scheduler_module

    with app.app_context():
        user = _make_user("inactive-rule@example.com")
        db.session.flush()
        channel = _make_channel(user.id)
        _make_rule(user.id, [channel.id], is_active=False)
        db.session.commit()

        assert scheduler_module._users_eligible_for_notify() == []


def test_notify_tick_runs_run_user_notify_for_eligible_users(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    from jae import scheduler as scheduler_module

    with app.app_context():
        user = _make_user("notify-eligible@example.com")
        db.session.flush()
        channel = _make_channel(user.id)
        _make_rule(user.id, [channel.id])
        db.session.commit()
        user_id = user.id

    calls: list[int] = []
    monkeypatch.setattr(scheduler_module, "run_user_notify", lambda a, uid: calls.append(uid))

    scheduler_module._notify_tick(app)

    assert calls == [user_id]


def test_notify_tick_does_nothing_when_no_users_are_eligible(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    from jae import scheduler as scheduler_module

    notify_spy = Mock()
    monkeypatch.setattr(scheduler_module, "run_user_notify", notify_spy)

    scheduler_module._notify_tick(app)

    notify_spy.assert_not_called()


def test_notify_tick_skips_a_user_still_within_their_cadence_window(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A user whose last_notify_at is more recent than their own notify_interval_minutes must be
    skipped even though _users_eligible_for_notify finds them eligible."""
    from jae import scheduler as scheduler_module

    with app.app_context():
        user = _make_user("cadence-recent@example.com")
        db.session.flush()
        channel = _make_channel(user.id)
        _make_rule(user.id, [channel.id])
        ns = get_or_create_notification_settings(user.id)
        ns.notify_interval_minutes = 30
        ns.last_notify_at = datetime.now(UTC) - timedelta(minutes=5)
        db.session.commit()

    notify_spy = Mock()
    monkeypatch.setattr(scheduler_module, "run_user_notify", notify_spy)

    scheduler_module._notify_tick(app)

    notify_spy.assert_not_called()


def test_notify_tick_runs_a_user_past_due_and_stamps_last_notify_at(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    from jae import scheduler as scheduler_module

    with app.app_context():
        user = _make_user("cadence-due@example.com")
        db.session.flush()
        channel = _make_channel(user.id)
        _make_rule(user.id, [channel.id])
        ns = get_or_create_notification_settings(user.id)
        ns.notify_interval_minutes = 15
        ns.last_notify_at = datetime.now(UTC) - timedelta(minutes=20)
        db.session.commit()
        user_id = user.id

    calls: list[int] = []
    monkeypatch.setattr(scheduler_module, "run_user_notify", lambda a, uid: calls.append(uid))

    before = datetime.now(UTC)
    scheduler_module._notify_tick(app)
    after = datetime.now(UTC)

    assert calls == [user_id]
    with app.app_context():
        ns = get_or_create_notification_settings(user_id)
        stamped = ns.last_notify_at
        assert stamped is not None
        stamped_aware = stamped if stamped.tzinfo is not None else stamped.replace(tzinfo=UTC)
        assert before <= stamped_aware <= after


def test_notify_tick_runs_a_user_with_no_prior_last_notify_at(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    """last_notify_at is None (the lazily-created default) -- must be treated as due."""
    from jae import scheduler as scheduler_module

    with app.app_context():
        user = _make_user("cadence-never-run@example.com")
        db.session.flush()
        channel = _make_channel(user.id)
        _make_rule(user.id, [channel.id])
        db.session.commit()
        user_id = user.id

    calls: list[int] = []
    monkeypatch.setattr(scheduler_module, "run_user_notify", lambda a, uid: calls.append(uid))

    scheduler_module._notify_tick(app)

    assert calls == [user_id]


# ---------------------------------------------------------------------------
# scheduler._heartbeat_due -- pure tz/once-a-day gating logic
# ---------------------------------------------------------------------------


def test_heartbeat_due_false_before_the_configured_hour(app: Flask) -> None:
    from jae import scheduler as scheduler_module

    ns = NotificationSettings(heartbeat_hour=9, last_heartbeat_at=None)
    now_utc = datetime(2026, 8, 11, 8, 30, tzinfo=UTC)

    assert scheduler_module._heartbeat_due(ns, "UTC", now_utc) is False


def test_heartbeat_due_true_at_the_configured_hour_when_never_sent(app: Flask) -> None:
    from jae import scheduler as scheduler_module

    ns = NotificationSettings(heartbeat_hour=9, last_heartbeat_at=None)
    now_utc = datetime(2026, 8, 11, 9, 0, tzinfo=UTC)

    assert scheduler_module._heartbeat_due(ns, "UTC", now_utc) is True


def test_heartbeat_due_true_after_the_configured_hour_when_never_sent(app: Flask) -> None:
    from jae import scheduler as scheduler_module

    ns = NotificationSettings(heartbeat_hour=9, last_heartbeat_at=None)
    now_utc = datetime(2026, 8, 11, 20, 0, tzinfo=UTC)

    assert scheduler_module._heartbeat_due(ns, "UTC", now_utc) is True


def test_heartbeat_due_false_when_already_sent_later_the_same_day(app: Flask) -> None:
    from jae import scheduler as scheduler_module

    ns = NotificationSettings(
        heartbeat_hour=9, last_heartbeat_at=datetime(2026, 8, 11, 9, 5, tzinfo=UTC)
    )
    now_utc = datetime(2026, 8, 11, 18, 0, tzinfo=UTC)

    assert scheduler_module._heartbeat_due(ns, "UTC", now_utc) is False


def test_heartbeat_due_true_when_last_sent_was_a_prior_calendar_day(app: Flask) -> None:
    from jae import scheduler as scheduler_module

    ns = NotificationSettings(
        heartbeat_hour=9, last_heartbeat_at=datetime(2026, 8, 10, 9, 5, tzinfo=UTC)
    )
    now_utc = datetime(2026, 8, 11, 9, 0, tzinfo=UTC)

    assert scheduler_module._heartbeat_due(ns, "UTC", now_utc) is True


def test_heartbeat_due_tolerates_a_naive_last_heartbeat_at(app: Flask) -> None:
    """A naive datetime read back from SQLite must be treated as UTC (mirrors _aware elsewhere)."""
    from jae import scheduler as scheduler_module

    ns = NotificationSettings(heartbeat_hour=9, last_heartbeat_at=datetime(2026, 8, 10, 9, 5))
    now_utc = datetime(2026, 8, 11, 9, 0, tzinfo=UTC)

    assert scheduler_module._heartbeat_due(ns, "UTC", now_utc) is True


def test_heartbeat_due_converts_now_and_last_sent_into_the_users_timezone(app: Flask) -> None:
    """heartbeat_hour=8 in America/New_York (EDT, UTC-4 in August): 11:00 UTC is 07:00 NY (not
    yet due), 13:00 UTC is 09:00 NY (due)."""
    from jae import scheduler as scheduler_module

    ns = NotificationSettings(heartbeat_hour=8, last_heartbeat_at=None)

    not_yet = datetime(2026, 8, 11, 11, 0, tzinfo=UTC)
    assert scheduler_module._heartbeat_due(ns, "America/New_York", not_yet) is False

    due = datetime(2026, 8, 11, 13, 0, tzinfo=UTC)
    assert scheduler_module._heartbeat_due(ns, "America/New_York", due) is True


def test_heartbeat_due_falls_back_to_utc_for_an_unknown_timezone(app: Flask) -> None:
    from jae import scheduler as scheduler_module

    ns = NotificationSettings(heartbeat_hour=9, last_heartbeat_at=None)
    now_utc = datetime(2026, 8, 11, 9, 0, tzinfo=UTC)

    assert scheduler_module._heartbeat_due(ns, "Not/AZone", now_utc) is True


# ---------------------------------------------------------------------------
# scheduler._users_eligible_for_heartbeat
# ---------------------------------------------------------------------------


def test_users_eligible_for_heartbeat_requires_enabled_and_a_channel(app: Flask) -> None:
    from jae import scheduler as scheduler_module

    with app.app_context():
        enabled_only = _make_user("heartbeat-enabled-only@example.com")
        channel_only = _make_user("heartbeat-channel-only@example.com")
        both = _make_user("heartbeat-both@example.com")
        db.session.flush()

        get_or_create_notification_settings(enabled_only.id).heartbeat_enabled = True
        _make_channel(channel_only.id)  # heartbeat not enabled -> not eligible
        get_or_create_notification_settings(both.id).heartbeat_enabled = True
        _make_channel(both.id)
        db.session.commit()

        assert scheduler_module._users_eligible_for_heartbeat() == [both.id]


def test_users_eligible_for_heartbeat_empty_when_no_one_has_it_enabled(app: Flask) -> None:
    from jae import scheduler as scheduler_module

    with app.app_context():
        user = _make_user("heartbeat-disabled@example.com")
        db.session.flush()
        _make_channel(user.id)
        db.session.commit()

        assert scheduler_module._users_eligible_for_heartbeat() == []


# ---------------------------------------------------------------------------
# scheduler._notify_tick -- daily watch-heartbeat wiring (run_user_heartbeat + stamping)
# ---------------------------------------------------------------------------


def test_notify_tick_runs_heartbeat_for_a_due_user_and_stamps_last_heartbeat_at(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    from jae import scheduler as scheduler_module

    with app.app_context():
        user = _make_user("heartbeat-due@example.com")
        db.session.flush()
        _make_channel(user.id)
        ns = get_or_create_notification_settings(user.id)
        ns.heartbeat_enabled = True
        ns.heartbeat_hour = 0  # always past due, whatever real time the test runs at
        db.session.commit()
        user_id = user.id

    calls: list[int] = []
    monkeypatch.setattr(scheduler_module, "run_user_heartbeat", lambda a, uid: calls.append(uid))

    before = datetime.now(UTC)
    scheduler_module._notify_tick(app)
    after = datetime.now(UTC)

    assert calls == [user_id]
    with app.app_context():
        ns = get_or_create_notification_settings(user_id)
        stamped = ns.last_heartbeat_at
        assert stamped is not None
        stamped_aware = stamped if stamped.tzinfo is not None else stamped.replace(tzinfo=UTC)
        assert before <= stamped_aware <= after


def test_notify_tick_does_not_run_heartbeat_twice_the_same_day(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    from jae import scheduler as scheduler_module

    with app.app_context():
        user = _make_user("heartbeat-once@example.com")
        db.session.flush()
        _make_channel(user.id)
        ns = get_or_create_notification_settings(user.id)
        ns.heartbeat_enabled = True
        ns.heartbeat_hour = 0
        db.session.commit()

    calls: list[int] = []
    monkeypatch.setattr(scheduler_module, "run_user_heartbeat", lambda a, uid: calls.append(uid))

    scheduler_module._notify_tick(app)  # first tick: fires and stamps
    scheduler_module._notify_tick(app)  # second tick, same day: must not fire again

    assert len(calls) == 1


def test_notify_tick_skips_heartbeat_for_a_user_with_it_disabled(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    from jae import scheduler as scheduler_module

    with app.app_context():
        user = _make_user("heartbeat-off@example.com")
        db.session.flush()
        _make_channel(user.id)
        db.session.commit()  # heartbeat_enabled left at its False default

    heartbeat_spy = Mock()
    monkeypatch.setattr(scheduler_module, "run_user_heartbeat", heartbeat_spy)

    scheduler_module._notify_tick(app)

    heartbeat_spy.assert_not_called()


def test_notify_tick_skips_heartbeat_before_the_configured_hour(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    from jae import scheduler as scheduler_module

    with app.app_context():
        user = _make_user("heartbeat-not-yet@example.com")
        db.session.flush()
        _make_channel(user.id)
        ns = get_or_create_notification_settings(user.id)
        ns.heartbeat_enabled = True
        ns.heartbeat_hour = 18
        db.session.commit()

    monkeypatch.setattr(scheduler_module, "_now", lambda: datetime(2026, 8, 11, 8, 0, tzinfo=UTC))
    heartbeat_spy = Mock()
    monkeypatch.setattr(scheduler_module, "run_user_heartbeat", heartbeat_spy)

    scheduler_module._notify_tick(app)

    heartbeat_spy.assert_not_called()


def test_notify_tick_runs_both_match_notify_and_heartbeat_for_the_same_due_user(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The heartbeat wiring must not break the existing match-notify path when a user is due
    for both in the same tick."""
    from jae import scheduler as scheduler_module

    with app.app_context():
        user = _make_user("heartbeat-and-notify@example.com")
        db.session.flush()
        channel = _make_channel(user.id)
        _make_rule(user.id, [channel.id])
        ns = get_or_create_notification_settings(user.id)
        ns.heartbeat_enabled = True
        ns.heartbeat_hour = 0
        db.session.commit()
        user_id = user.id

    notify_calls: list[int] = []
    heartbeat_calls: list[int] = []
    monkeypatch.setattr(
        scheduler_module, "run_user_notify", lambda a, uid: notify_calls.append(uid)
    )
    monkeypatch.setattr(
        scheduler_module, "run_user_heartbeat", lambda a, uid: heartbeat_calls.append(uid)
    )

    scheduler_module._notify_tick(app)

    assert notify_calls == [user_id]
    assert heartbeat_calls == [user_id]


# ---------------------------------------------------------------------------
# jobs.run_user_heartbeat -- best-effort, own app context
# ---------------------------------------------------------------------------


def test_run_user_heartbeat_calls_send_heartbeat(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[int] = []
    monkeypatch.setattr(jobs_module.heartbeat, "send_heartbeat", lambda uid: calls.append(uid) or 0)

    with app.app_context():
        user = _make_user("run-user-heartbeat@example.com")
        db.session.commit()
        user_id = user.id

    jobs_module.run_user_heartbeat(app, user_id)

    assert calls == [user_id]


def test_run_user_heartbeat_swallows_errors(app: Flask, monkeypatch: pytest.MonkeyPatch) -> None:
    def _boom(uid: int) -> int:
        raise RuntimeError("heartbeat blew up")

    monkeypatch.setattr(jobs_module.heartbeat, "send_heartbeat", _boom)

    with app.app_context():
        user = _make_user("run-user-heartbeat-boom@example.com")
        db.session.commit()
        user_id = user.id

    jobs_module.run_user_heartbeat(app, user_id)  # must not raise


# ---------------------------------------------------------------------------
# shared _tick_lock -- a tick that finds it held BLOCKS and waits its turn rather than skipping.
# ---------------------------------------------------------------------------


def test_notify_tick_waits_for_the_shared_lock_then_runs_instead_of_skipping(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    from jae import scheduler as scheduler_module

    with app.app_context():
        user = _make_user("notify-tick-lock@example.com")
        db.session.flush()
        channel = _make_channel(user.id)
        _make_rule(user.id, [channel.id])
        db.session.commit()

    called = threading.Event()
    notify_spy = Mock(side_effect=lambda *a, **k: called.set())
    monkeypatch.setattr(scheduler_module, "run_user_notify", notify_spy)

    scheduler_module._tick_lock.acquire()
    try:
        thread = threading.Thread(target=scheduler_module._notify_tick, args=(app,))
        thread.start()
        assert called.wait(timeout=0.2) is False
        notify_spy.assert_not_called()
    finally:
        scheduler_module._tick_lock.release()

    thread.join(timeout=5)
    assert not thread.is_alive()
    notify_spy.assert_called_once()


def test_email_poll_tick_waits_for_the_shared_lock_then_runs_instead_of_skipping(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The email-poll tick is the one that was actually starved in production: discovery tended
    to win the race against it every cycle, so imap_last_poll_at froze while the process stayed
    healthy. Proves it now waits for the lock instead of bailing out."""
    from jae import scheduler as scheduler_module

    with app.app_context():
        user = _make_user("email-poll-tick-lock@example.com")
        db.session.add(
            EmailIntakeSettings(
                user_id=user.id,
                inbound_token="tok-email-poll-tick-lock",
                enabled=True,
                imap_username="u@example.com",
                imap_password_encrypted=crypto.encrypt("secret"),
            )
        )
        db.session.commit()

    called = threading.Event()
    poll_spy = Mock(side_effect=lambda *a, **k: called.set())
    monkeypatch.setattr(scheduler_module, "run_email_poll", poll_spy)

    scheduler_module._tick_lock.acquire()
    try:
        thread = threading.Thread(target=scheduler_module._email_poll_tick, args=(app,))
        thread.start()
        assert called.wait(timeout=0.2) is False
        poll_spy.assert_not_called()
    finally:
        scheduler_module._tick_lock.release()

    thread.join(timeout=5)
    assert not thread.is_alive()
    poll_spy.assert_called_once()


# ---------------------------------------------------------------------------
# scheduler.start_scheduler / init_scheduler -- the four-tick BackgroundScheduler construction.
# ---------------------------------------------------------------------------

_EXPECTED_JOB_IDS = {
    "jae-global-discovery-tick",
    "jae-notify-tick",
    "jae-email-poll-tick",
    "jae-ghosting-tick",
}


class _FakeApscheduler:
    def __init__(self) -> None:
        self.started = False
        self.jobs: list[dict[str, Any]] = []

    def add_job(self, func: Any, **kwargs: Any) -> None:
        self.jobs.append({"func": func, **kwargs})

    def start(self) -> None:
        self.started = True


def test_start_scheduler_starts_regardless_of_the_dev_cli_debug_guards(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """start_scheduler must ignore ENABLE_SCHEDULER, _flask_cli_is_serving, and app.debug --
    those are init_scheduler's dev-auto-start guards, not start_scheduler's concern. Simulates
    the least-favorable dev-guard state (disabled, a one-off `db upgrade` CLI subcommand, debug
    on without the reloader main-process marker) -- init_scheduler would bail on every one of
    these, but start_scheduler must still build + start the four jobs."""
    from jae import scheduler as scheduler_module

    monkeypatch.setattr(scheduler_module, "_scheduler", None)
    fake = _FakeApscheduler()
    monkeypatch.setattr(scheduler_module, "BackgroundScheduler", lambda: fake)
    monkeypatch.setenv("FLASK_RUN_FROM_CLI", "true")
    monkeypatch.setattr(sys, "argv", ["flask", "--app", "jae:create_app", "db", "upgrade"])
    monkeypatch.delenv("WERKZEUG_RUN_MAIN", raising=False)

    flask_app = Flask(__name__)
    flask_app.config["ENABLE_SCHEDULER"] = False
    flask_app.debug = True

    scheduler_module.start_scheduler(flask_app)

    assert fake.started is True
    assert len(fake.jobs) == 4
    jobs_by_id = {job["id"]: job for job in fake.jobs}
    assert set(jobs_by_id) == _EXPECTED_JOB_IDS
    for job in fake.jobs:
        assert job["max_instances"] == 1
        assert job["coalesce"] is True
    assert scheduler_module._scheduler is fake


def test_start_scheduler_called_twice_is_a_noop(monkeypatch: pytest.MonkeyPatch) -> None:
    from jae import scheduler as scheduler_module

    monkeypatch.setattr(scheduler_module, "_scheduler", None)
    created: list[_FakeApscheduler] = []

    def _factory() -> _FakeApscheduler:
        fake = _FakeApscheduler()
        created.append(fake)
        return fake

    monkeypatch.setattr(scheduler_module, "BackgroundScheduler", _factory)

    flask_app = Flask(__name__)
    scheduler_module.start_scheduler(flask_app)
    scheduler_module.start_scheduler(flask_app)

    assert len(created) == 1
    assert created[0].started is True


def test_shutdown_scheduler_stops_and_clears_the_module_scheduler(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from jae import scheduler as scheduler_module

    class _FakeShutdown:
        def __init__(self) -> None:
            self.shut_down = False

        def shutdown(self) -> None:
            self.shut_down = True

    fake = _FakeShutdown()
    monkeypatch.setattr(scheduler_module, "_scheduler", fake)

    scheduler_module.shutdown_scheduler()

    assert fake.shut_down is True
    assert scheduler_module._scheduler is None


def test_shutdown_scheduler_is_a_noop_when_nothing_is_running(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from jae import scheduler as scheduler_module

    monkeypatch.setattr(scheduler_module, "_scheduler", None)

    scheduler_module.shutdown_scheduler()  # must not raise

    assert scheduler_module._scheduler is None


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
    assert len(fake.jobs) == 4
    jobs_by_id = {job["id"]: job for job in fake.jobs}
    assert set(jobs_by_id) == _EXPECTED_JOB_IDS
    for job in fake.jobs:
        assert job["max_instances"] == 1
        assert job["coalesce"] is True
    assert scheduler_module._scheduler is fake


def test_init_scheduler_wires_discovery_and_email_poll_intervals_from_config(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The global-discovery and email-poll ticks' IntervalTrigger must be built from config
    GLOBAL_DISCOVERY_MINUTES / EMAIL_POLL_MINUTES, not hardcoded defaults -- use distinct values
    so a wiring bug (swapped or ignored config) can't hide. The notify tick's 15-min base is
    fixed (no config)."""
    from jae import scheduler as scheduler_module

    monkeypatch.setattr(scheduler_module, "_scheduler", None)
    fake = _FakeApscheduler()
    monkeypatch.setattr(scheduler_module, "BackgroundScheduler", lambda: fake)

    flask_app = Flask(__name__)
    flask_app.config["ENABLE_SCHEDULER"] = True
    flask_app.config["GLOBAL_DISCOVERY_MINUTES"] = 90
    flask_app.config["EMAIL_POLL_MINUTES"] = 11
    flask_app.debug = False
    scheduler_module.init_scheduler(flask_app)

    jobs_by_id = {job["id"]: job for job in fake.jobs}
    assert jobs_by_id["jae-global-discovery-tick"]["trigger"].interval == timedelta(minutes=90)
    assert jobs_by_id["jae-email-poll-tick"]["trigger"].interval == timedelta(minutes=11)
    assert jobs_by_id["jae-notify-tick"]["trigger"].interval == timedelta(minutes=15)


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
    """`flask db upgrade` / `openapi-export` / `seed` must never start a live ticking scheduler
    as a side effect of a one-off maintenance command (discovered via `make codegen` actually
    starting one before this guard existed)."""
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
