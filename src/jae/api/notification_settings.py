"""Per-user notification-settings API: GET/PUT the discrete notify cadence
(notify_interval_minutes), the urgent-email Slack toggle (notify_urgent_emails), and the daily
watch-heartbeat opt-in (heartbeat_enabled/heartbeat_hour)."""

from typing import Any

from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint

from jae.api.schemas.notifications import (
    NotificationSettingsSchema,
    NotificationSettingsUpdateSchema,
)
from jae.core.models import NotificationSettings
from jae.core.security import current_user_id
from jae.extensions import db
from jae.notifications.settings import get_or_create_notification_settings

blp = Blueprint(
    "NotificationSettings",
    __name__,
    url_prefix="/api/notification-settings",
    description="Per-user notification cadence settings",
)


def _serialize(row: NotificationSettings) -> dict[str, Any]:
    return {
        "notify_interval_minutes": row.notify_interval_minutes,
        "notify_urgent_emails": row.notify_urgent_emails,
        "heartbeat_enabled": row.heartbeat_enabled,
        "heartbeat_hour": row.heartbeat_hour,
    }


@blp.route("")
class NotificationSettingsItem(MethodView):
    @blp.doc(operationId="getNotificationSettings")
    @blp.response(200, NotificationSettingsSchema)
    @jwt_required()
    def get(self) -> dict[str, Any]:
        return _serialize(get_or_create_notification_settings(current_user_id()))

    @blp.doc(operationId="updateNotificationSettings")
    @blp.arguments(NotificationSettingsUpdateSchema)
    @blp.response(200, NotificationSettingsSchema)
    @jwt_required()
    def put(self, data: dict[str, Any]) -> dict[str, Any]:
        row = get_or_create_notification_settings(current_user_id())
        if "notify_interval_minutes" in data:
            row.notify_interval_minutes = data["notify_interval_minutes"]
        if "notify_urgent_emails" in data:
            row.notify_urgent_emails = data["notify_urgent_emails"]
        if "heartbeat_enabled" in data:
            row.heartbeat_enabled = data["heartbeat_enabled"]
        if "heartbeat_hour" in data:
            row.heartbeat_hour = data["heartbeat_hour"]
        db.session.commit()
        return _serialize(row)
