"""Daily watch heartbeat: even with 0 new matches, once a day send a per-favorite Slack status
line so a stalled/misconfigured watch never fails silently. build_heartbeat_lines counts new
catalog jobs per favorite via a scalar COUNT (never loads full Job rows); send_heartbeat fans the
digest out to the user's active NotificationChannels, best-effort (mirrors email_intake._notify).
"""

from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy import func, or_

from jae.core.models import FavoriteCompany, Job, NotificationChannel
from jae.extensions import db
from jae.notifications import notifier
from jae.notifications.settings import get_or_create_notification_settings

_log = structlog.get_logger("jae.notifications")

_DEFAULT_LOOKBACK = timedelta(hours=24)


def _aware(moment: datetime) -> datetime:
    """Tolerates a naive datetime read back from SQLite (mirrors scheduler._aware)."""
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def _since(user_id: int) -> datetime:
    """The lookback start for "new" jobs: the user's last heartbeat, or 24h ago if this is
    their first one."""
    settings = get_or_create_notification_settings(user_id)
    if settings.last_heartbeat_at is not None:
        return _aware(settings.last_heartbeat_at)
    return datetime.now(UTC) - _DEFAULT_LOOKBACK


def _count_new_for_favorite(favorite: FavoriteCompany, since: datetime) -> int:
    """Scalar COUNT of active catalog jobs discovered since `since` that match this favorite --
    by company name (case-insensitive) or by job_source_id -- never loads full Job rows."""
    company_match = func.lower(Job.company) == favorite.company.strip().lower()
    if favorite.job_source_id is not None:
        scope = or_(company_match, Job.job_source_id == favorite.job_source_id)
    else:
        scope = company_match
    count = (
        db.session.query(func.count(Job.id))
        .filter(Job.is_active.is_(True), Job.discovered_at >= since, scope)
        .scalar()
    )
    return count or 0


def build_heartbeat_lines(user_id: int) -> list[str]:
    """One line per the user's favorites (ordered by company), reporting how many new active
    catalog jobs matched them since the last heartbeat. Empty list (caller skips) if the user
    has no favorites."""
    favorites = (
        db.session.query(FavoriteCompany)
        .filter_by(user_id=user_id)
        .order_by(FavoriteCompany.company)
        .all()
    )
    if not favorites:
        return []
    since = _since(user_id)
    lines = []
    for favorite in favorites:
        count = _count_new_for_favorite(favorite, since)
        if count == 0:
            lines.append(f"No new roles at {favorite.company}")
        else:
            noun = "role" if count == 1 else "roles"
            lines.append(f"{count} new {noun} at {favorite.company}")
    return lines


def send_heartbeat(user_id: int) -> int:
    """Build the per-favorite digest and fan it out to every active NotificationChannel; returns
    how many channels were messaged (0 if the user has no favorites or no active channels).
    Never raises: rolls back and logs on any error, same as notify_after_run/_notify -- a bad
    heartbeat pass must not take down the scheduler tick it runs in."""
    try:
        return _send_heartbeat(user_id)
    except Exception:
        db.session.rollback()
        _log.warning("send_heartbeat_error", user_id=user_id, exc_info=True)
        return 0


def _send_heartbeat(user_id: int) -> int:
    lines = build_heartbeat_lines(user_id)
    if not lines:
        return 0
    channels = (
        db.session.query(NotificationChannel).filter_by(user_id=user_id, is_active=True).all()
    )
    if not channels:
        return 0
    text = "JAE daily check:\n" + "\n".join(f"• {line}" for line in lines)
    for channel in channels:
        notifier.send_to_channel(channel, text)
    return len(channels)
