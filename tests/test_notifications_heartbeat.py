"""Tests for notifications.heartbeat: build_heartbeat_lines' per-favorite new-job counts (scalar
COUNT, active/date-window filtering, company/job_source_id matching) and send_heartbeat's
best-effort fan-out to the user's active NotificationChannels."""

from datetime import UTC, datetime, timedelta

import pytest
from flask import Flask

from jae.core.models import FavoriteCompany, Job, NotificationChannel, User
from jae.extensions import db
from jae.notifications import heartbeat, notifier
from jae.notifications.settings import get_or_create_notification_settings

_WEBHOOK = "https://hooks.slack.com/services/T000AAA/B111BBB/abcdefghijklmnopqrstuvwx"


def _make_user(email: str = "a@example.com") -> User:
    user = User(email=email, password_hash="x", display_name="A")
    db.session.add(user)
    db.session.flush()
    return user


def _make_favorite(user_id: int, company: str, job_source_id: int | None = None) -> FavoriteCompany:
    favorite = FavoriteCompany(user_id=user_id, company=company, job_source_id=job_source_id)
    db.session.add(favorite)
    db.session.flush()
    return favorite


def _make_channel(user_id: int, *, is_active: bool = True) -> NotificationChannel:
    encrypted, hint = notifier.encrypt_slack_config(_WEBHOOK)
    channel = NotificationChannel(
        user_id=user_id,
        type="slack",
        config_encrypted=encrypted,
        config_hint=hint,
        is_active=is_active,
    )
    db.session.add(channel)
    db.session.flush()
    return channel


def _make_job(
    dedup_hash: str,
    *,
    company: str = "Acme",
    job_source_id: int | None = None,
    is_active: bool = True,
    discovered_at: datetime | None = None,
) -> Job:
    """A catalog Job -- no user_id, the catalog is global."""
    job = Job(
        dedup_hash=dedup_hash,
        company=company,
        title="Senior Engineer",
        description="Build things.",
        source_key="gh",
        job_source_id=job_source_id,
        is_active=is_active,
    )
    db.session.add(job)
    db.session.flush()
    if discovered_at is not None:
        job.discovered_at = discovered_at
    db.session.flush()
    return job


# ---------------------------------------------------------------------------
# build_heartbeat_lines
# ---------------------------------------------------------------------------


def test_build_heartbeat_lines_no_favorites_returns_empty(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        db.session.commit()

        assert heartbeat.build_heartbeat_lines(user.id) == []


def test_build_heartbeat_lines_zero_new_jobs_says_no_new_roles(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        _make_favorite(user.id, "Acme")
        db.session.commit()

        assert heartbeat.build_heartbeat_lines(user.id) == ["No new roles at Acme"]


def test_build_heartbeat_lines_counts_new_jobs_singular(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        _make_favorite(user.id, "Acme")
        _make_job("h1", company="Acme")
        db.session.commit()

        assert heartbeat.build_heartbeat_lines(user.id) == ["1 new role at Acme"]


def test_build_heartbeat_lines_counts_new_jobs_plural(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        _make_favorite(user.id, "Acme")
        _make_job("h1", company="Acme")
        _make_job("h2", company="Acme")
        _make_job("h3", company="Acme")
        db.session.commit()

        assert heartbeat.build_heartbeat_lines(user.id) == ["3 new roles at Acme"]


def test_build_heartbeat_lines_excludes_inactive_jobs(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        _make_favorite(user.id, "Acme")
        _make_job("h1", company="Acme", is_active=False)
        db.session.commit()

        assert heartbeat.build_heartbeat_lines(user.id) == ["No new roles at Acme"]


def test_build_heartbeat_lines_excludes_jobs_older_than_last_heartbeat(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        _make_favorite(user.id, "Acme")
        ns = get_or_create_notification_settings(user.id)
        ns.last_heartbeat_at = datetime.now(UTC) - timedelta(hours=1)
        db.session.commit()
        # Discovered before the last heartbeat -- must not count.
        _make_job("h1", company="Acme", discovered_at=datetime.now(UTC) - timedelta(hours=2))
        db.session.commit()

        assert heartbeat.build_heartbeat_lines(user.id) == ["No new roles at Acme"]


def test_build_heartbeat_lines_includes_jobs_discovered_after_last_heartbeat(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        _make_favorite(user.id, "Acme")
        ns = get_or_create_notification_settings(user.id)
        ns.last_heartbeat_at = datetime.now(UTC) - timedelta(hours=1)
        db.session.commit()
        _make_job("h1", company="Acme", discovered_at=datetime.now(UTC) - timedelta(minutes=5))
        db.session.commit()

        assert heartbeat.build_heartbeat_lines(user.id) == ["1 new role at Acme"]


def test_build_heartbeat_lines_uses_24h_lookback_when_last_heartbeat_at_is_null(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        _make_favorite(user.id, "Acme")
        db.session.commit()  # never-run notification_settings row does not exist yet
        _make_job("recent", company="Acme", discovered_at=datetime.now(UTC) - timedelta(hours=23))
        _make_job("stale", company="Acme", discovered_at=datetime.now(UTC) - timedelta(hours=25))
        db.session.commit()

        assert heartbeat.build_heartbeat_lines(user.id) == ["1 new role at Acme"]


def test_build_heartbeat_lines_matches_by_job_source_id_even_when_company_differs(
    app: Flask,
) -> None:
    with app.app_context():
        user = _make_user()
        _make_favorite(user.id, "Acme", job_source_id=42)
        # Company on the catalog job doesn't match the favorite's name, but its job_source_id does
        # (e.g. the ATS company name drifted) -- still counted.
        _make_job("h1", company="Acme Corp Renamed", job_source_id=42)
        db.session.commit()

        assert heartbeat.build_heartbeat_lines(user.id) == ["1 new role at Acme"]


def test_build_heartbeat_lines_matches_company_case_insensitively(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        _make_favorite(user.id, "Acme")
        _make_job("h1", company="ACME")
        db.session.commit()

        assert heartbeat.build_heartbeat_lines(user.id) == ["1 new role at Acme"]


def test_build_heartbeat_lines_does_not_double_count_a_job_matching_both_company_and_source(
    app: Flask,
) -> None:
    with app.app_context():
        user = _make_user()
        _make_favorite(user.id, "Acme", job_source_id=7)
        _make_job("h1", company="Acme", job_source_id=7)
        db.session.commit()

        assert heartbeat.build_heartbeat_lines(user.id) == ["1 new role at Acme"]


def test_build_heartbeat_lines_one_line_per_favorite_ordered_by_company(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        _make_favorite(user.id, "Zeta")
        _make_favorite(user.id, "Acme")
        _make_job("h1", company="Zeta")
        db.session.commit()

        assert heartbeat.build_heartbeat_lines(user.id) == [
            "No new roles at Acme",
            "1 new role at Zeta",
        ]


def test_build_heartbeat_lines_does_not_count_another_users_favorite_jobs(app: Flask) -> None:
    """A favorite with no job_source_id only ever matches by company name -- unrelated jobs at a
    same-named company for a DIFFERENT source are still counted (catalog is global, not scoped
    per favorite-owner), but jobs at another company must never leak in."""
    with app.app_context():
        user = _make_user()
        _make_favorite(user.id, "Acme")
        _make_job("h1", company="Globex")
        db.session.commit()

        assert heartbeat.build_heartbeat_lines(user.id) == ["No new roles at Acme"]


# ---------------------------------------------------------------------------
# send_heartbeat
# ---------------------------------------------------------------------------


def test_send_heartbeat_returns_0_with_no_favorites(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent = []
    monkeypatch.setattr(
        notifier, "send_to_channel", lambda c, t: sent.append((c.id, t)) or (True, None)
    )

    with app.app_context():
        user = _make_user()
        _make_channel(user.id)
        db.session.commit()

        assert heartbeat.send_heartbeat(user.id) == 0
    assert sent == []


def test_send_heartbeat_returns_0_with_no_active_channels(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent = []
    monkeypatch.setattr(
        notifier, "send_to_channel", lambda c, t: sent.append((c.id, t)) or (True, None)
    )

    with app.app_context():
        user = _make_user()
        _make_favorite(user.id, "Acme")
        _make_channel(user.id, is_active=False)
        db.session.commit()

        assert heartbeat.send_heartbeat(user.id) == 0
    assert sent == []


def test_send_heartbeat_fans_out_to_active_channels_only(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[tuple[int, str]] = []
    monkeypatch.setattr(
        notifier, "send_to_channel", lambda c, t: sent.append((c.id, t)) or (True, None)
    )

    with app.app_context():
        user = _make_user()
        _make_favorite(user.id, "Acme")
        _make_job("h1", company="Acme")
        active_a = _make_channel(user.id)
        active_b = _make_channel(user.id)
        _make_channel(user.id, is_active=False)
        db.session.commit()

        count = heartbeat.send_heartbeat(user.id)

        assert count == 2
        assert {channel_id for channel_id, _ in sent} == {active_a.id, active_b.id}
        assert all("1 new role at Acme" in text for _, text in sent)
        assert all(text.startswith("JAE daily check:") for _, text in sent)


def test_send_heartbeat_message_includes_every_favorite_line(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[str] = []
    monkeypatch.setattr(notifier, "send_to_channel", lambda c, t: sent.append(t) or (True, None))

    with app.app_context():
        user = _make_user()
        _make_favorite(user.id, "Acme")
        _make_favorite(user.id, "Globex")
        _make_job("h1", company="Acme")
        _make_channel(user.id)
        db.session.commit()

        heartbeat.send_heartbeat(user.id)

        assert len(sent) == 1
        assert "1 new role at Acme" in sent[0]
        assert "No new roles at Globex" in sent[0]


def test_send_heartbeat_swallows_a_send_error_and_returns_0(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Mirrors notify_after_run/_notify: a failure mid-pass must not raise out of send_heartbeat
    -- the scheduler tick that calls it can't die on one bad user."""

    def _boom(channel: NotificationChannel, text: str) -> tuple[bool, str | None]:
        raise RuntimeError("slack blew up")

    monkeypatch.setattr(notifier, "send_to_channel", _boom)

    with app.app_context():
        user = _make_user()
        _make_favorite(user.id, "Acme")
        _make_channel(user.id)
        db.session.commit()

        assert heartbeat.send_heartbeat(user.id) == 0  # must not raise
