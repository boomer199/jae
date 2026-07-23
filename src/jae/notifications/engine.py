"""Notification engine: after a discovery run, matches newly-discovered jobs against the
user's active WatchRules, dedups per (channel, job) via NotificationLog, and sends one digest
per channel per pass -- skipping channels in quiet hours. Best-effort: never raises."""

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import structlog

from jae.core.models import FavoriteCompany, Job, NotificationChannel, NotificationLog, WatchRule
from jae.extensions import db
from jae.notifications import match, notifier

_log = structlog.get_logger("jae.notifications")

# How far back a pass looks for "new" jobs, beyond run_started_at itself. A job matched but
# skipped for quiet hours writes no NotificationLog, so without a lookback it is never seen
# again once a later pass's run_started_at moves past it -- the NotificationLog dedup already
# prevents re-pinging anything already sent, so widening this window is safe.
_LOOKBACK_HOURS = 48


def _now() -> datetime:
    """Seam tests patch to make quiet-hours checks deterministic."""
    return datetime.now(UTC)


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def _in_quiet_hours(channel: NotificationChannel) -> bool:
    """True when `_now()`, converted to channel.timezone, falls in [quiet_start, quiet_end).
    A window that wraps past midnight (start > end) is treated as spanning the gap outside
    [end, start). Any malformed/unknown config fails open (never quiet) rather than silently
    dropping notifications."""
    if not channel.quiet_start or not channel.quiet_end:
        return False
    try:
        local_now = _aware(_now()).astimezone(ZoneInfo(channel.timezone))
        start_h, start_m = (int(part) for part in channel.quiet_start.split(":"))
        end_h, end_m = (int(part) for part in channel.quiet_end.split(":"))
    except (ZoneInfoNotFoundError, ValueError, KeyError, AttributeError):
        return False
    start = local_now.replace(hour=start_h, minute=start_m, second=0, microsecond=0)
    end = local_now.replace(hour=end_h, minute=end_m, second=0, microsecond=0)
    if start <= end:
        return start <= local_now < end
    return local_now >= start or local_now < end  # window wraps past midnight


def _digest_text(jobs: list[Job]) -> str:
    lines = [f"\U0001f3af {len(jobs)} new matches:"]
    for job in jobs:
        score = f" ({job.deterministic_score})" if job.deterministic_score is not None else ""
        link = f" — {job.apply_url}" if job.apply_url else ""
        lines.append(f"• {job.company} — {job.title}{score}{link}")
    return "\n".join(lines)


def notify_after_run(user_id: int, run_started_at: datetime) -> int:
    """New jobs = the user's active Jobs discovered within _LOOKBACK_HOURS of run_started_at
    (so a job matched-but-quiet-hours-skipped on an earlier pass, which writes no log, is still
    picked up here). Matches them against active WatchRules (scope-checked against the user's
    favorites), fans out to each matching rule's active channels, dedups via NotificationLog,
    and sends one digest per channel (skipped -- no log written, so it retries next pass --
    while the channel is in quiet hours). Returns how many channels were actually messaged this
    pass. Never raises; rolls back the session on any error so a caller's later commit (e.g. a
    schedule-row stamp) never inherits an invalid transaction."""
    try:
        return _notify_after_run(user_id, run_started_at)
    except Exception:
        db.session.rollback()
        _log.warning("notify_after_run_error", user_id=user_id, exc_info=True)
        return 0


def _notify_after_run(user_id: int, run_started_at: datetime) -> int:
    new_jobs = (
        db.session.query(Job)
        .filter(
            Job.user_id == user_id,
            Job.is_active.is_(True),
            Job.discovered_at >= run_started_at - timedelta(hours=_LOOKBACK_HOURS),
        )
        .order_by(Job.id)
        .all()
    )
    if not new_jobs:
        return 0

    rules = db.session.query(WatchRule).filter_by(user_id=user_id, is_active=True).all()
    if not rules:
        return 0

    channels_by_id = {
        channel.id: channel
        for channel in db.session.query(NotificationChannel)
        .filter_by(user_id=user_id, is_active=True)
        .all()
    }
    if not channels_by_id:
        return 0

    favorites = db.session.query(FavoriteCompany).filter_by(user_id=user_id).all()
    favorite_source_ids = {f.job_source_id for f in favorites if f.job_source_id is not None}
    favorite_companies = {f.company.lower() for f in favorites}

    already_notified = {
        (channel_id, job_id)
        for channel_id, job_id in db.session.query(
            NotificationLog.channel_id, NotificationLog.job_id
        ).filter(NotificationLog.user_id == user_id)
    }

    per_channel: dict[int, list[tuple[Job, WatchRule]]] = defaultdict(list)
    for job in new_jobs:
        for rule in rules:
            if not match.matches(job, rule):
                continue
            if not match.in_scope(job, rule, favorite_source_ids, favorite_companies):
                continue
            if not match.location_ok(job, rule):
                continue
            for channel_id in rule.channel_ids:
                if channel_id not in channels_by_id:
                    continue
                key = (channel_id, job.id)
                if key in already_notified:
                    continue
                already_notified.add(key)  # dedup within this pass too
                per_channel[channel_id].append((job, rule))

    pings_sent = 0
    for channel_id, entries in per_channel.items():
        channel = channels_by_id[channel_id]
        if _in_quiet_hours(channel):
            _log.info("notify_skipped_quiet_hours", user_id=user_id, channel_id=channel_id)
            continue
        ok, error = notifier.send_to_channel(channel, _digest_text([job for job, _ in entries]))
        status = "sent" if ok else "failed"
        for job, rule in entries:
            db.session.add(
                NotificationLog(
                    user_id=user_id,
                    channel_id=channel_id,
                    job_id=job.id,
                    rule_id=rule.id,
                    status=status,
                    error=error,
                )
            )
        db.session.commit()
        pings_sent += 1
    return pings_sent
