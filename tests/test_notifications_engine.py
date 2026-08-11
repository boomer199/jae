"""Tests for notifications.engine.notify_after_run (dedup digest, quiet hours, failure
handling) and the scoped run_discovery(source_ids=...) + post-run notify hook."""

from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import Mock

import pytest
from flask import Flask

from jae import budget as budget_module
from jae.core import crypto
from jae.core.models import (
    FavoriteCompany,
    Job,
    JobSource,
    NotificationChannel,
    NotificationLog,
    SpendLog,
    User,
    UserSettings,
    WatchRule,
)
from jae.extensions import db
from jae.jobs.overlay import get_or_create_job_user_state
from jae.notifications import engine, notifier

_WEBHOOK = "https://hooks.slack.com/services/T000AAA/B111BBB/abcdefghijklmnopqrstuvwx"


def _make_user(email: str = "a@example.com") -> User:
    user = User(email=email, password_hash="x", display_name="A")
    db.session.add(user)
    db.session.flush()
    return user


def _make_channel(
    user_id: int, *, quiet_start: str | None = None, quiet_end: str | None = None
) -> NotificationChannel:
    encrypted, hint = notifier.encrypt_slack_config(_WEBHOOK)
    channel = NotificationChannel(
        user_id=user_id,
        type="slack",
        config_encrypted=encrypted,
        config_hint=hint,
        quiet_start=quiet_start,
        quiet_end=quiet_end,
    )
    db.session.add(channel)
    db.session.flush()
    return channel


def _make_rule(
    user_id: int,
    channel_ids: list[int],
    *,
    scope: str = "all",
    title_keywords: list[str] | None = None,
    description_keywords: list[str] | None = None,
    is_active: bool = True,
    location_filter: str | None = None,
) -> WatchRule:
    rule = WatchRule(
        user_id=user_id,
        name="rust roles",
        title_keywords=title_keywords if title_keywords is not None else ["rust"],
        description_keywords=description_keywords
        if description_keywords is not None
        else ["distributed"],
        scope=scope,
        channel_ids=channel_ids,
        is_active=is_active,
        location_filter=location_filter,
    )
    db.session.add(rule)
    db.session.flush()
    return rule


def _make_job(
    user_id: int,
    *,
    title: str = "Senior Rust Engineer",
    description: str = "Build distributed systems in Rust.",
    company: str = "Acme",
    job_source_id: int | None = None,
    deterministic_score: int | None = None,
    apply_url: str = "https://acme.example/apply",
    location: str = "",
) -> Job:
    """A catalog Job (shared globally); deterministic_score, if given, is per-user and so is
    written onto this user's job_user_state overlay row rather than the Job itself."""
    job = Job(
        dedup_hash=f"h-{title}-{company}-{job_source_id}",
        company=company,
        title=title,
        description=description,
        source_key="gh",
        job_source_id=job_source_id,
        apply_url=apply_url,
        location=location,
    )
    db.session.add(job)
    db.session.flush()
    if deterministic_score is not None:
        get_or_create_job_user_state(user_id, job.id).deterministic_score = deterministic_score
    return job


def _run_started_before_now() -> datetime:
    return datetime.now(UTC) - timedelta(seconds=5)


def _add_settings_with_key(user_id: int) -> None:
    settings = UserSettings(user_id=user_id)
    settings.anthropic_api_key_encrypted = crypto.encrypt("sk-ant-test")
    settings.anthropic_api_key_last4 = "test"
    db.session.add(settings)


# ---------------------------------------------------------------------------
# notify_after_run
# ---------------------------------------------------------------------------


def test_notify_after_run_pings_matching_favorites_rule_and_writes_one_log(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app.app_context():
        user = _make_user()
        channel = _make_channel(user.id)
        db.session.add(FavoriteCompany(user_id=user.id, company="Acme"))
        _make_rule(user.id, [channel.id], scope="favorites")
        job = _make_job(user.id, company="Acme")
        db.session.commit()

        sent: list[tuple[int, str]] = []

        def fake_send(ch: NotificationChannel, text: str) -> tuple[bool, str | None]:
            sent.append((ch.id, text))
            return True, None

        monkeypatch.setattr(notifier, "send_to_channel", fake_send)

        pings = engine.notify_after_run(user.id, _run_started_before_now())

        assert pings == 1
        assert len(sent) == 1
        logs = db.session.query(NotificationLog).filter_by(user_id=user.id).all()
        assert len(logs) == 1
        assert logs[0].channel_id == channel.id
        assert logs[0].job_id == job.id
        assert logs[0].status == "sent"
        assert logs[0].error is None


def test_notify_after_run_second_call_sends_nothing_dedup(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app.app_context():
        user = _make_user()
        channel = _make_channel(user.id)
        _make_rule(user.id, [channel.id], scope="all")
        _make_job(user.id)
        db.session.commit()

        send_spy = Mock(return_value=(True, None))
        monkeypatch.setattr(notifier, "send_to_channel", send_spy)

        run_started_at = _run_started_before_now()
        first = engine.notify_after_run(user.id, run_started_at)
        second = engine.notify_after_run(user.id, run_started_at)

        assert first == 1
        assert second == 0
        send_spy.assert_called_once()
        assert db.session.query(NotificationLog).filter_by(user_id=user.id).count() == 1


def test_notify_after_run_out_of_scope_job_does_not_ping(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app.app_context():
        user = _make_user()
        channel = _make_channel(user.id)
        db.session.add(FavoriteCompany(user_id=user.id, company="Acme"))
        _make_rule(user.id, [channel.id], scope="favorites")
        _make_job(user.id, company="Some Other Co")  # not a favorite
        db.session.commit()

        send_spy = Mock()
        monkeypatch.setattr(notifier, "send_to_channel", send_spy)

        pings = engine.notify_after_run(user.id, _run_started_before_now())

        assert pings == 0
        send_spy.assert_not_called()
        assert db.session.query(NotificationLog).count() == 0


def test_notify_after_run_non_matching_keywords_does_not_ping(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app.app_context():
        user = _make_user()
        channel = _make_channel(user.id)
        _make_rule(user.id, [channel.id], title_keywords=["python"], scope="all")
        _make_job(user.id, title="Senior Rust Engineer")  # title doesn't contain "python"
        db.session.commit()

        send_spy = Mock()
        monkeypatch.setattr(notifier, "send_to_channel", send_spy)

        pings = engine.notify_after_run(user.id, _run_started_before_now())

        assert pings == 0
        send_spy.assert_not_called()
        assert db.session.query(NotificationLog).count() == 0


def test_notify_after_run_quiet_hours_skips_send_and_writes_no_log(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app.app_context():
        user = _make_user()
        channel = _make_channel(user.id, quiet_start="22:00", quiet_end="23:59")
        _make_rule(user.id, [channel.id], scope="all")
        _make_job(user.id)
        db.session.commit()

        monkeypatch.setattr(engine, "_now", lambda: datetime(2026, 7, 22, 22, 30, tzinfo=UTC))
        send_spy = Mock()
        monkeypatch.setattr(notifier, "send_to_channel", send_spy)

        pings = engine.notify_after_run(user.id, _run_started_before_now())

        assert pings == 0
        send_spy.assert_not_called()
        assert db.session.query(NotificationLog).count() == 0


def test_notify_after_run_outside_quiet_hours_sends_normally(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app.app_context():
        user = _make_user()
        channel = _make_channel(user.id, quiet_start="22:00", quiet_end="23:59")
        _make_rule(user.id, [channel.id], scope="all")
        _make_job(user.id)
        db.session.commit()

        monkeypatch.setattr(engine, "_now", lambda: datetime(2026, 7, 22, 9, 0, tzinfo=UTC))
        send_spy = Mock(return_value=(True, None))
        monkeypatch.setattr(notifier, "send_to_channel", send_spy)

        pings = engine.notify_after_run(user.id, _run_started_before_now())

        assert pings == 1
        send_spy.assert_called_once()


def test_notify_after_run_send_failure_writes_failed_log_and_does_not_raise(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app.app_context():
        user = _make_user()
        channel = _make_channel(user.id)
        _make_rule(user.id, [channel.id], scope="all")
        job = _make_job(user.id)
        db.session.commit()

        monkeypatch.setattr(
            notifier, "send_to_channel", lambda ch, text: (False, "slack webhook down")
        )

        pings = engine.notify_after_run(user.id, _run_started_before_now())  # must not raise

        assert pings == 1  # a send was attempted, even though it failed
        log = db.session.query(NotificationLog).filter_by(user_id=user.id).one()
        assert log.status == "failed"
        assert log.error == "slack webhook down"
        assert log.job_id == job.id


def test_notify_after_run_rolls_back_a_failed_transaction_so_a_later_commit_does_not_raise(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    """IMPORTANT: a DB-level failure mid-pass (a flush-time IntegrityError, not just a plain
    Python exception) must be rolled back in notify_after_run's except handler -- otherwise the
    Session's transaction stays invalid and a later, unrelated commit() raises
    PendingRollbackError instead of succeeding (e.g. run_scheduled_batch's own schedule-row
    stamp, called right after notify_after_run)."""
    with app.app_context():
        user = _make_user()
        channel = _make_channel(user.id)
        _make_rule(user.id, [channel.id], scope="all")
        _make_job(user.id)
        db.session.commit()

        def boom(ch: NotificationChannel, text: str) -> tuple[bool, str | None]:
            # A duplicate email is a *DB-level* error (flush-time IntegrityError) -- unlike a
            # bare `raise RuntimeError(...)`, it actually leaves the Session's transaction
            # invalid once it surfaces during notify_after_run's own NotificationLog commit().
            db.session.add(User(email=user.email, password_hash="x", display_name="dup"))
            return True, None

        monkeypatch.setattr(notifier, "send_to_channel", boom)

        pings = engine.notify_after_run(user.id, _run_started_before_now())  # must not raise
        assert pings == 0  # the pass errored out before completing

        # A later, unrelated commit must succeed -- proving the session's transaction was
        # rolled back, not left invalid.
        db.session.add(FavoriteCompany(user_id=user.id, company="Later Co"))
        db.session.commit()
        assert db.session.query(FavoriteCompany).filter_by(company="Later Co").count() == 1


def test_notify_after_run_digest_text_omits_link_when_apply_url_is_empty(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app.app_context():
        user = _make_user()
        channel = _make_channel(user.id)
        _make_rule(user.id, [channel.id], scope="all")
        _make_job(user.id, title="No Link Rust Role", company="Acme", apply_url="")
        db.session.commit()

        captured: dict[str, str] = {}

        def fake_send(ch: NotificationChannel, text: str) -> tuple[bool, str | None]:
            captured["text"] = text
            return True, None

        monkeypatch.setattr(notifier, "send_to_channel", fake_send)

        engine.notify_after_run(user.id, _run_started_before_now())

        text = captured["text"]
        assert "None" not in text
        assert text.rstrip().endswith("No Link Rust Role")


def test_notify_after_run_never_raises_when_notifier_blows_up(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app.app_context():
        user = _make_user()
        channel = _make_channel(user.id)
        _make_rule(user.id, [channel.id], scope="all")
        _make_job(user.id)
        db.session.commit()

        def boom(ch: NotificationChannel, text: str) -> tuple[bool, str | None]:
            raise RuntimeError("network exploded")

        monkeypatch.setattr(notifier, "send_to_channel", boom)

        pings = engine.notify_after_run(user.id, _run_started_before_now())  # must not raise

        assert pings == 0


def test_notify_after_run_digest_text_lists_matched_jobs_and_score(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app.app_context():
        user = _make_user()
        channel = _make_channel(user.id)
        _make_rule(user.id, [channel.id], scope="all")
        _make_job(
            user.id,
            title="Rust Engineer A",
            company="Acme",
            deterministic_score=77,
            apply_url="https://acme.example/a",
        )
        _make_job(
            user.id,
            title="Rust Engineer B",
            company="Beta Co",
            apply_url="https://beta.example/b",
        )
        db.session.commit()

        captured: dict[str, str] = {}

        def fake_send(ch: NotificationChannel, text: str) -> tuple[bool, str | None]:
            captured["text"] = text
            return True, None

        monkeypatch.setattr(notifier, "send_to_channel", fake_send)

        engine.notify_after_run(user.id, _run_started_before_now())

        text = captured["text"]
        assert "2 new matches" in text
        assert "Acme" in text and "Rust Engineer A" in text and "77" in text
        assert "https://acme.example/a" in text
        assert "Beta Co" in text and "Rust Engineer B" in text
        assert "https://beta.example/b" in text


def test_notify_after_run_us_only_rule_drops_foreign_job_but_pings_us_job(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app.app_context():
        user = _make_user()
        channel = _make_channel(user.id)
        _make_rule(user.id, [channel.id], scope="all", location_filter="us")
        foreign_job = _make_job(
            user.id, title="Rust Engineer London", company="Acme UK", location="London, UK"
        )
        us_job = _make_job(
            user.id, title="Rust Engineer Austin", company="Acme US", location="Austin, TX"
        )
        db.session.commit()

        sent: list[str] = []

        def fake_send(ch: NotificationChannel, text: str) -> tuple[bool, str | None]:
            sent.append(text)
            return True, None

        monkeypatch.setattr(notifier, "send_to_channel", fake_send)

        pings = engine.notify_after_run(user.id, _run_started_before_now())

        assert pings == 1
        assert len(sent) == 1
        assert "Rust Engineer Austin" in sent[0]
        assert "Rust Engineer London" not in sent[0]
        logs = db.session.query(NotificationLog).filter_by(user_id=user.id).all()
        assert [log.job_id for log in logs] == [us_job.id]
        assert foreign_job.id not in [log.job_id for log in logs]


def test_notify_after_run_clear_us_and_foreign_jobs_never_call_ai(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app.app_context():
        user = _make_user()
        channel = _make_channel(user.id)
        _make_rule(user.id, [channel.id], scope="all", location_filter="us")
        _make_job(user.id, title="Rust Engineer Austin", company="Acme US", location="Austin, TX")
        _make_job(user.id, title="Rust Engineer London", company="Acme UK", location="London, UK")
        db.session.commit()

        verify_spy = Mock(return_value=True)
        monkeypatch.setattr(engine.location_ai, "verify_us_location", verify_spy)
        send_spy = Mock(return_value=(True, None))
        monkeypatch.setattr(notifier, "send_to_channel", send_spy)

        pings = engine.notify_after_run(user.id, _run_started_before_now())

        assert pings == 1
        send_spy.assert_called_once()
        verify_spy.assert_not_called()


def test_notify_after_run_ambiguous_us_only_job_verified_and_dropped_when_ai_says_non_us(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app.app_context():
        user = _make_user()
        channel = _make_channel(user.id)
        _make_rule(user.id, [channel.id], scope="all", location_filter="us")
        job = _make_job(user.id, title="Rust Engineer Hybrid", location="Hybrid")
        db.session.commit()

        verify_spy = Mock(return_value=False)
        monkeypatch.setattr(engine.location_ai, "verify_us_location", verify_spy)
        send_spy = Mock(return_value=(True, None))
        monkeypatch.setattr(notifier, "send_to_channel", send_spy)

        pings = engine.notify_after_run(user.id, _run_started_before_now())

        assert pings == 0
        send_spy.assert_not_called()
        verify_spy.assert_called_once()
        db.session.refresh(job)
        assert job.location_is_us is False


def test_notify_after_run_ambiguous_us_only_job_verified_and_kept_when_ai_says_us(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app.app_context():
        user = _make_user()
        channel = _make_channel(user.id)
        _make_rule(user.id, [channel.id], scope="all", location_filter="us")
        job = _make_job(user.id, title="Rust Engineer Hybrid", location="Hybrid")
        db.session.commit()

        verify_spy = Mock(return_value=True)
        monkeypatch.setattr(engine.location_ai, "verify_us_location", verify_spy)
        send_spy = Mock(return_value=(True, None))
        monkeypatch.setattr(notifier, "send_to_channel", send_spy)

        pings = engine.notify_after_run(user.id, _run_started_before_now())

        assert pings == 1
        send_spy.assert_called_once()
        verify_spy.assert_called_once()
        db.session.refresh(job)
        assert job.location_is_us is True


def test_notify_after_run_ambiguous_job_matched_by_two_us_rules_verifies_only_once(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A job matched by two different us-only watch rules in the same pass must trigger only
    one AI verification -- the second rule's check must hit the freshly-cached
    job.location_is_us instead of calling the AI again."""
    with app.app_context():
        user = _make_user()
        channel = _make_channel(user.id)
        _make_rule(
            user.id, [channel.id], scope="all", location_filter="us", title_keywords=["rust"]
        )
        _make_rule(
            user.id,
            [channel.id],
            scope="all",
            location_filter="us",
            title_keywords=["engineer"],
        )
        _make_job(user.id, title="Rust Engineer Hybrid", location="Hybrid")
        db.session.commit()

        verify_spy = Mock(return_value=True)
        monkeypatch.setattr(engine.location_ai, "verify_us_location", verify_spy)
        send_spy = Mock(return_value=(True, None))
        monkeypatch.setattr(notifier, "send_to_channel", send_spy)

        pings = engine.notify_after_run(user.id, _run_started_before_now())

        assert pings == 1
        verify_spy.assert_called_once()


def test_notify_after_run_second_pass_uses_cached_verdict_and_makes_no_new_ai_call(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app.app_context():
        user = _make_user()
        channel = _make_channel(user.id)
        _make_rule(user.id, [channel.id], scope="all", location_filter="us")
        _make_job(user.id, title="Rust Engineer Hybrid", location="Hybrid")
        db.session.commit()

        verify_spy = Mock(return_value=True)
        monkeypatch.setattr(engine.location_ai, "verify_us_location", verify_spy)
        send_spy = Mock(return_value=(True, None))
        monkeypatch.setattr(notifier, "send_to_channel", send_spy)

        run_started_at = _run_started_before_now()
        first = engine.notify_after_run(user.id, run_started_at)
        second = engine.notify_after_run(user.id, run_started_at)

        assert first == 1
        assert second == 0  # dedup -- already notified
        verify_spy.assert_called_once()  # cache hit on pass 2, no new AI call


def test_notify_after_run_ambiguous_job_kept_leniently_with_zero_budget_and_no_spendlog(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app.app_context():
        user = _make_user()
        _add_settings_with_key(user.id)
        channel = _make_channel(user.id)
        _make_rule(user.id, [channel.id], scope="all", location_filter="us")
        job = _make_job(user.id, title="Rust Engineer Hybrid", location="Hybrid")
        db.session.commit()

        monkeypatch.setattr(budget_module, "remaining", lambda user_id: 0.0)
        send_spy = Mock(return_value=(True, None))
        monkeypatch.setattr(notifier, "send_to_channel", send_spy)

        pings = engine.notify_after_run(user.id, _run_started_before_now())

        assert pings == 1
        send_spy.assert_called_once()
        db.session.refresh(job)
        assert job.location_is_us is None  # not cached -- retryable once budget returns
        assert db.session.query(SpendLog).filter_by(user_id=user.id).count() == 0


def test_notify_after_run_inactive_rule_does_not_ping(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app.app_context():
        user = _make_user()
        channel = _make_channel(user.id)
        _make_rule(user.id, [channel.id], scope="all", is_active=False)
        _make_job(user.id)
        db.session.commit()

        send_spy = Mock()
        monkeypatch.setattr(notifier, "send_to_channel", send_spy)

        pings = engine.notify_after_run(user.id, _run_started_before_now())

        assert pings == 0
        send_spy.assert_not_called()


def test_notify_after_run_inactive_channel_does_not_ping(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app.app_context():
        user = _make_user()
        channel = _make_channel(user.id)
        channel.is_active = False
        _make_rule(user.id, [channel.id], scope="all")
        _make_job(user.id)
        db.session.commit()

        send_spy = Mock()
        monkeypatch.setattr(notifier, "send_to_channel", send_spy)

        pings = engine.notify_after_run(user.id, _run_started_before_now())

        assert pings == 0
        send_spy.assert_not_called()


def test_notify_after_run_job_older_than_the_lookback_window_does_not_ping(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Jobs discovered further back than _LOOKBACK_HOURS are not "new" for this pass -- the
    lookback exists only so a quiet-hours-skipped job (no log written) survives to a later
    pass, not to resurrect arbitrarily old jobs."""
    with app.app_context():
        user = _make_user()
        channel = _make_channel(user.id)
        _make_rule(user.id, [channel.id], scope="all")
        job = _make_job(user.id)
        job.discovered_at = datetime.now(UTC) - timedelta(hours=engine._LOOKBACK_HOURS + 1)
        db.session.commit()

        send_spy = Mock()
        monkeypatch.setattr(notifier, "send_to_channel", send_spy)

        future_run_start = datetime.now(UTC) + timedelta(hours=1)
        pings = engine.notify_after_run(user.id, future_run_start)

        assert pings == 0
        send_spy.assert_not_called()


def test_notify_after_run_quiet_hours_skipped_job_is_retried_on_a_later_pass_within_lookback(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CRITICAL: a job matched on pass 1 but skipped for quiet hours writes no NotificationLog,
    so it must still be visible to a later pass even though that pass's run_started_at has
    moved past the job's discovered_at -- otherwise it is silently dropped forever."""
    with app.app_context():
        user = _make_user()
        channel = _make_channel(user.id, quiet_start="22:00", quiet_end="23:59")
        _make_rule(user.id, [channel.id], scope="all")
        job = _make_job(user.id)
        db.session.commit()

        send_spy = Mock(return_value=(True, None))
        monkeypatch.setattr(notifier, "send_to_channel", send_spy)

        # Pass 1: in quiet hours -- matched, but skipped, no log written.
        monkeypatch.setattr(engine, "_now", lambda: datetime(2026, 7, 22, 22, 30, tzinfo=UTC))
        pings1 = engine.notify_after_run(user.id, _run_started_before_now())
        assert pings1 == 0
        send_spy.assert_not_called()
        assert db.session.query(NotificationLog).count() == 0

        # Pass 2: outside quiet hours, but run_started_at has moved to *after* the job's
        # discovered_at -- the old discovered_at >= run_started_at filter would find nothing.
        monkeypatch.setattr(engine, "_now", lambda: datetime(2026, 7, 22, 9, 0, tzinfo=UTC))
        pass2_run_started_at = datetime.now(UTC) + timedelta(hours=1)
        pings2 = engine.notify_after_run(user.id, pass2_run_started_at)

        assert pings2 == 1
        send_spy.assert_called_once()
        logs = db.session.query(NotificationLog).filter_by(user_id=user.id).all()
        assert len(logs) == 1
        assert logs[0].job_id == job.id


# ---------------------------------------------------------------------------
# scoped discovery: run_discovery(source_ids=...)
# ---------------------------------------------------------------------------


def test_run_discovery_source_ids_scopes_fetch_to_selected_sources(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    from jae.scraping import runner
    from jae.scraping.base import RawJobData, SourceAdapter

    fetched_keys: list[str] = []

    class FakeAdapter(SourceAdapter):
        source_type = "greenhouse"

        def fetch(self, source: Any, opts: Any) -> list[RawJobData]:
            fetched_keys.append(source.key)
            return []

        def health_check(self, source: Any) -> bool:
            return True

    monkeypatch.setattr(runner, "get_adapter", lambda st: FakeAdapter())

    with app.app_context():
        user = _make_user()
        db.session.flush()
        source_a = JobSource(key="a", source_type="greenhouse", config={})
        source_b = JobSource(key="b", source_type="greenhouse", config={})
        db.session.add_all([source_a, source_b])
        db.session.commit()

        runner.run_discovery(user.id, source_ids=[source_a.id])

        assert fetched_keys == ["a"]


def test_run_discovery_source_ids_none_fetches_all_sources(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    from jae.scraping import runner
    from jae.scraping.base import RawJobData, SourceAdapter

    fetched_keys: list[str] = []

    class FakeAdapter(SourceAdapter):
        source_type = "greenhouse"

        def fetch(self, source: Any, opts: Any) -> list[RawJobData]:
            fetched_keys.append(source.key)
            return []

        def health_check(self, source: Any) -> bool:
            return True

    monkeypatch.setattr(runner, "get_adapter", lambda st: FakeAdapter())

    with app.app_context():
        user = _make_user()
        db.session.flush()
        db.session.add_all(
            [
                JobSource(key="a", source_type="greenhouse", config={}),
                JobSource(key="b", source_type="greenhouse", config={}),
            ]
        )
        db.session.commit()

        runner.run_discovery(user.id)

        assert sorted(fetched_keys) == ["a", "b"]


# ---------------------------------------------------------------------------
# post-run notify hook wired into run_discovery
# ---------------------------------------------------------------------------


def test_run_discovery_calls_notify_after_run_for_newly_discovered_jobs(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    from jae.scraping import runner
    from jae.scraping.base import RawJobData, SourceAdapter

    class FakeAdapter(SourceAdapter):
        source_type = "greenhouse"

        def fetch(self, source: Any, opts: Any) -> list[RawJobData]:
            return [
                RawJobData(
                    company="Acme",
                    title="Senior Rust Engineer",
                    location="Remote",
                    apply_url="https://acme/1",
                    source_key="greenhouse",
                    description="Build distributed systems in Rust.",
                )
            ]

        def health_check(self, source: Any) -> bool:
            return True

    monkeypatch.setattr(runner, "get_adapter", lambda st: FakeAdapter())
    monkeypatch.setattr("jae.scraping.enrich.get_text", lambda *a, **k: "")

    sent: list[tuple[int, str]] = []

    def fake_send(ch: NotificationChannel, text: str) -> tuple[bool, str | None]:
        sent.append((ch.id, text))
        return True, None

    monkeypatch.setattr(notifier, "send_to_channel", fake_send)

    with app.app_context():
        user = _make_user()
        db.session.flush()
        channel = _make_channel(user.id)
        _make_rule(user.id, [channel.id], scope="all")
        db.session.add(JobSource(key="acme", source_type="greenhouse", config={"slug": "acme"}))
        db.session.commit()

        runner.run_discovery(user.id)

        assert len(sent) == 1
        assert db.session.query(NotificationLog).filter_by(user_id=user.id).count() == 1
