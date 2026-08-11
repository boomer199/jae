"""Per-user NotificationSettings — live cadence prefs (notify_interval_minutes) that gate the
scheduler's per-user notify tick."""

from jae.core.models import NotificationSettings
from jae.extensions import db


def get_or_create_notification_settings(user_id: int) -> NotificationSettings:
    """Return the user's NotificationSettings row, lazily creating the 30-minute default if
    missing. Idempotent."""
    row = db.session.query(NotificationSettings).filter_by(user_id=user_id).one_or_none()
    if row is None:
        row = NotificationSettings(user_id=user_id)
        db.session.add(row)
        db.session.commit()
    return row
