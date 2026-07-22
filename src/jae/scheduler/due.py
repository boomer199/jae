"""Pure due-check for the scheduler tick: is `now_utc` inside the tick window of one of
`schedule.run_times` (interpreted in `schedule.timezone`), with a one-hour last-run dedup?"""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import structlog

from jae.core.models import ScheduleSettings

_DEDUP_WINDOW = timedelta(hours=1)


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def is_due(now_utc: datetime, schedule: ScheduleSettings, tick_minutes: int = 5) -> bool:
    if not schedule.enabled:
        return False

    if schedule.last_run_at is not None and now_utc - _aware(schedule.last_run_at) < _DEDUP_WINDOW:
        return False

    try:
        local_now = _aware(now_utc).astimezone(ZoneInfo(schedule.timezone))
    except (ZoneInfoNotFoundError, ValueError, KeyError):
        structlog.get_logger("jae.scheduler").warning(
            "unknown_timezone", user_id=schedule.user_id, timezone=schedule.timezone
        )
        return False

    for entry in schedule.run_times:
        try:
            hour_str, minute_str = entry.split(":")
            hour, minute = int(hour_str), int(minute_str)
        except (ValueError, AttributeError):
            continue
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            continue
        run_at = local_now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        delta_minutes = (local_now - run_at).total_seconds() / 60.0
        if 0 <= delta_minutes < tick_minutes:
            return True
    return False
