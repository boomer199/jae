"""Watch-rules API blueprint — keyword-watch CRUD (WORD-1/WORD-2 keyword lists, scope,
channel fan-out) plus a preview count of currently-matching active jobs (match.preview_count)."""

from typing import Any, Protocol

from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint, abort

from jae.api.schemas.notifications import (
    WatchRulePatchSchema,
    WatchRulePreviewSchema,
    WatchRuleSchema,
)
from jae.core.models import NotificationChannel, NotificationLog, WatchRule
from jae.core.security import current_user_id
from jae.extensions import db
from jae.notifications.match import preview_count

blp = Blueprint("WatchRules", __name__, url_prefix="/api/watch-rules", description="Watch rules")

_RULE_FIELDS = (
    "name",
    "title_keywords",
    "description_keywords",
    "scope",
    "channel_ids",
    "is_active",
    "location_filter",
    "advanced_conditions",
)


class _OwnedRow(Protocol):
    user_id: int


def _owned_or_404[T: _OwnedRow](model: type[T], row_id: int) -> T:
    row = db.session.get(model, row_id)
    if row is None or row.user_id != current_user_id():
        abort(404, message="Not found.")
    assert row is not None
    return row


def _validate_channel_ids(channel_ids: list[int]) -> None:
    uid = current_user_id()
    for channel_id in channel_ids:
        channel = db.session.get(NotificationChannel, channel_id)
        if channel is None or channel.user_id != uid:
            abort(422, message=f"Unknown channel_id: {channel_id!r}")


@blp.route("")
class WatchRules(MethodView):
    @blp.doc(operationId="listWatchRules")
    @blp.response(200, WatchRuleSchema(many=True))
    @jwt_required()
    def get(self) -> list[WatchRule]:
        return (
            db.session.query(WatchRule)
            .filter_by(user_id=current_user_id())
            .order_by(WatchRule.created_at)
            .all()
        )

    @blp.doc(operationId="createWatchRule")
    @blp.arguments(WatchRuleSchema)
    @blp.response(201, WatchRuleSchema)
    @jwt_required()
    def post(self, data: dict[str, Any]) -> WatchRule:
        _validate_channel_ids(data["channel_ids"])
        item = WatchRule(user_id=current_user_id(), **data)
        db.session.add(item)
        db.session.commit()
        return item


@blp.route("/<int:rule_id>")
class WatchRuleItem(MethodView):
    @blp.doc(operationId="updateWatchRule")
    @blp.arguments(WatchRulePatchSchema)
    @blp.response(200, WatchRuleSchema)
    @jwt_required()
    def put(self, data: dict[str, Any], rule_id: int) -> WatchRule:
        item = _owned_or_404(WatchRule, rule_id)
        if "channel_ids" in data:
            _validate_channel_ids(data["channel_ids"])
        for field in _RULE_FIELDS:
            if field in data:
                setattr(item, field, data[field])
        db.session.commit()
        return item

    @blp.doc(operationId="deleteWatchRule")
    @blp.response(204)
    @jwt_required()
    def delete(self, rule_id: int) -> None:
        rule = _owned_or_404(WatchRule, rule_id)
        # Null out referencing logs first -- Postgres enforces the NotificationLog.rule_id FK
        # (SQLite doesn't), so deleting a rule with logs still pointing at it 500s on prod.
        # The log rows themselves are kept (they're the notification history), just detached.
        db.session.query(NotificationLog).filter_by(rule_id=rule_id).update(
            {"rule_id": None}, synchronize_session=False
        )
        db.session.delete(rule)
        db.session.commit()


@blp.route("/<int:rule_id>/preview")
class WatchRulePreview(MethodView):
    @blp.doc(operationId="getWatchRulePreview")
    @blp.response(200, WatchRulePreviewSchema)
    @jwt_required()
    def get(self, rule_id: int) -> dict[str, Any]:
        item = _owned_or_404(WatchRule, rule_id)
        return {"count": preview_count(current_user_id(), item)}
