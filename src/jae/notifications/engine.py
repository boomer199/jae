"""Notification engine: after a discovery run, matches newly-discovered jobs against the
user's active WatchRules, dedups per (channel, job) via NotificationLog, and sends one digest
per channel per pass -- skipping channels in quiet hours. Best-effort: never raises."""

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import structlog
from sqlalchemy.orm import load_only

from jae.core.models import (
    FavoriteCompany,
    Job,
    JobUserState,
    NotificationChannel,
    NotificationLog,
    WatchRule,
)
from jae.extensions import db
from jae.notifications import location_ai, match, notifier

_log = structlog.get_logger("jae.notifications")

# The catalog is global (~87K rows at prod scale; descriptions alone total ~108MB) -- the 48h-
# window query below must never materialize full Job rows. Column-selects the fields the
# matcher (match.matches/in_scope/location_ok) and the digest (_digest_text) actually touch.
_NOTIFY_COLUMNS = (
    Job.id,
    Job.title,
    Job.description,
    Job.company,
    Job.location,
    Job.apply_url,
    Job.job_source_id,
    Job.location_is_us,
)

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


def _location_ok_for_notify(user_id: int, job: Job, rule: WatchRule) -> bool:
    """Like match.location_ok, but for an ambiguous location on a `location_filter == "us"`
    rule this may spend: a blank/whitespace location is still kept for free (lenient, no
    spend); an already-cached `job.location_is_us` is reused; otherwise it calls
    location_ai.verify_us_location (budget/key-gated) once and caches the result onto the
    job -- so a job matched by several us-only rules in one pass is verified only once, since
    every rule iteration in _notify_after_run's loop shares the same in-memory Job instance.
    A None verdict (no key or no budget) is kept leniently and left uncached so it's retried
    once budget/key are available. Only the notification path calls this -- match.location_ok
    stays pure/free so preview_count() never spends."""
    if rule.location_filter != "us":
        return True  # no filter
    loc = job.location or ""
    if match.is_us_location(loc):
        return True  # positive US signal wins
    if match.is_foreign_location(loc):
        return False  # clearly foreign w/ no US signal -> drop
    if not loc.strip():
        return True  # blank -- lenient, no spend
    if job.location_is_us is not None:
        return job.location_is_us  # already verified earlier this pass (or a prior one)
    verdict = location_ai.verify_us_location(user_id, job)
    if verdict is None:
        return True  # no key / no budget -- lenient, don't cache so it retries later
    job.location_is_us = verdict
    # Persist immediately: this job may end up unsent (dropped here, quiet hours, or already
    # notified on another channel), in which case _notify_after_run's later per-channel
    # commits would never touch it -- the verdict must survive regardless.
    db.session.commit()
    return verdict


def _digest_text(entries: list[tuple[Job, int | None, WatchRule]]) -> str:
    """entries pairs each catalog Job with this user's deterministic score (from job_user_state,
    None if never scored for this user -- the score is per-user, so it can't live on Job) and
    the WatchRule that matched it (a user may have several active rules, so naming which one
    matched disambiguates the digest; a job matched by more than one rule on this channel is
    tagged with the first rule that matched it -- see _notify_after_run's per-channel dedup)."""
    lines = [f"\U0001f3af {len(entries)} new matches:"]
    for job, det_score, rule in entries:
        score = f" ({det_score})" if det_score is not None else ""
        link = f" — {job.apply_url}" if job.apply_url else ""
        lines.append(f"• {job.company} — {job.title}{score} · watch: {rule.name}{link}")
    return "\n".join(lines)


def notify_after_run(user_id: int, run_started_at: datetime) -> int:
    """New jobs = active catalog Jobs (shared globally -- see jobs/overlay.py) discovered within
    _LOOKBACK_HOURS of run_started_at (so a job matched-but-quiet-hours-skipped on an earlier
    pass, which writes no log, is still picked up here). Matches them against this user's active
    WatchRules (scope-checked against the user's favorites), fans out to each matching rule's
    active channels, dedups via NotificationLog (channel_id, catalog job_id), and sends one
    digest per channel (skipped -- no log written, so it retries next pass -- while the channel
    is in quiet hours). Returns how many channels were actually messaged this pass. Never
    raises; rolls back the session on any error so a caller's later commit (e.g. a schedule-row
    stamp) never inherits an invalid transaction."""
    try:
        return _notify_after_run(user_id, run_started_at)
    except Exception:
        db.session.rollback()
        _log.warning("notify_after_run_error", user_id=user_id, exc_info=True)
        return 0


def _notify_after_run(user_id: int, run_started_at: datetime) -> int:
    # Outer-joined to this user's job_user_state for the digest's deterministic score (per-user,
    # so it can't live on the catalog row) -- a job with no overlay row for this user yet (never
    # scored for them) still matches/notifies, just with no score shown.
    rows = (
        db.session.query(Job, JobUserState.deterministic_score)
        .outerjoin(
            JobUserState, (JobUserState.job_id == Job.id) & (JobUserState.user_id == user_id)
        )
        .options(load_only(*_NOTIFY_COLUMNS))
        .filter(
            Job.is_active.is_(True),
            Job.discovered_at >= run_started_at - timedelta(hours=_LOOKBACK_HOURS),
        )
        .order_by(Job.id)
        .all()
    )
    if not rows:
        return 0
    new_jobs = [job for job, _det_score in rows]
    det_score_by_job_id = {job.id: det_score for job, det_score in rows}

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
            if not _location_ok_for_notify(user_id, job, rule):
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
        digest_entries = [(job, det_score_by_job_id.get(job.id), rule) for job, rule in entries]
        ok, error = notifier.send_to_channel(channel, _digest_text(digest_entries))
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
