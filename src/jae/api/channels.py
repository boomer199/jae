"""Notification-channels API blueprint — Slack webhook create/update/delete + a test-ping;
the webhook is Fernet-encrypted at rest and never returned (only the masked config_hint)."""

from typing import Any, Protocol

from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint, abort

from jae.api.schemas.notifications import (
    NotificationChannelCreateSchema,
    NotificationChannelSchema,
    NotificationChannelUpdateSchema,
    TestPingResultSchema,
)
from jae.core.models import NotificationChannel
from jae.core.security import current_user_id
from jae.extensions import db
from jae.notifications import notifier

blp = Blueprint(
    "Channels", __name__, url_prefix="/api/channels", description="Notification channels"
)


class _OwnedRow(Protocol):
    user_id: int


def _owned_or_404[T: _OwnedRow](model: type[T], row_id: int) -> T:
    row = db.session.get(model, row_id)
    if row is None or row.user_id != current_user_id():
        abort(404, message="Not found.")
    assert row is not None
    return row


@blp.route("")
class Channels(MethodView):
    @blp.doc(operationId="listChannels")
    @blp.response(200, NotificationChannelSchema(many=True))
    @jwt_required()
    def get(self) -> list[NotificationChannel]:
        return (
            db.session.query(NotificationChannel)
            .filter_by(user_id=current_user_id())
            .order_by(NotificationChannel.created_at)
            .all()
        )

    @blp.doc(operationId="createChannel")
    @blp.arguments(NotificationChannelCreateSchema)
    @blp.response(201, NotificationChannelSchema)
    @jwt_required()
    def post(self, data: dict[str, Any]) -> NotificationChannel:
        encrypted, hint = notifier.encrypt_slack_config(data["webhook_url"])
        item = NotificationChannel(
            user_id=current_user_id(),
            type=data["type"],
            config_encrypted=encrypted,
            config_hint=hint,
            quiet_start=data["quiet_start"],
            quiet_end=data["quiet_end"],
            timezone=data["timezone"],
        )
        db.session.add(item)
        db.session.commit()
        return item


@blp.route("/<int:channel_id>")
class ChannelItem(MethodView):
    @blp.doc(operationId="updateChannel")
    @blp.arguments(NotificationChannelUpdateSchema)
    @blp.response(200, NotificationChannelSchema)
    @jwt_required()
    def put(self, data: dict[str, Any], channel_id: int) -> NotificationChannel:
        item = _owned_or_404(NotificationChannel, channel_id)
        if "webhook_url" in data:
            encrypted, hint = notifier.encrypt_slack_config(data["webhook_url"])
            item.config_encrypted = encrypted
            item.config_hint = hint
        if "is_active" in data:
            item.is_active = data["is_active"]
        if "quiet_start" in data:
            item.quiet_start = data["quiet_start"]
        if "quiet_end" in data:
            item.quiet_end = data["quiet_end"]
        if "timezone" in data:
            item.timezone = data["timezone"]
        db.session.commit()
        return item

    @blp.doc(operationId="deleteChannel")
    @blp.response(204)
    @jwt_required()
    def delete(self, channel_id: int) -> None:
        db.session.delete(_owned_or_404(NotificationChannel, channel_id))
        db.session.commit()


@blp.route("/<int:channel_id>/test")
class ChannelTest(MethodView):
    @blp.doc(operationId="testChannel")
    @blp.response(200, TestPingResultSchema)
    @jwt_required()
    def post(self, channel_id: int) -> dict[str, Any]:
        item = _owned_or_404(NotificationChannel, channel_id)
        ok, error = notifier.test_ping(item)
        return {"ok": ok, "error": error}
