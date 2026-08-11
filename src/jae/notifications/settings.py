"""Per-user NotificationSettings — live cadence prefs (notify_interval_minutes) that gate the
scheduler's per-user notify tick, plus the opt-in daily watch-heartbeat prefs (heartbeat_enabled/
heartbeat_hour/last_heartbeat_at) that gate the heartbeat tick."""

from jae.core.models import NotificationSettings
from jae.extensions import db


def get_or_create_notification_settings(user_id: int) -> NotificationSettings:
    """Return the user's NotificationSettings row, lazily creating the 30-minute/heartbeat-off
    defaults if missing (all column defaults are ORM-side on NotificationSettings itself).
    Idempotent."""
    row = db.session.query(NotificationSettings).filter_by(user_id=user_id).one_or_none()
    if row is None:
        row = NotificationSettings(user_id=user_id)
        db.session.add(row)
        db.session.commit()
    return row
