"""Follow-up rules API blueprint — CRUD on the user's FollowUpRule rows; GET lazily seeds the
2 DEFAULT_RULES. trigger_stage_id/role_type_id must belong to the user (422 otherwise)."""

from typing import Any, Protocol

from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint, abort

from jae.api.schemas.followups import FollowUpRulePatchSchema, FollowUpRuleSchema
from jae.core.models import FollowUpRule, RoleType, Stage
from jae.core.security import current_user_id
from jae.extensions import db
from jae.followups.rules import get_or_create_default_rules

blp = Blueprint(
    "FollowUpRules", __name__, url_prefix="/api/followup-rules", description="Follow-up rules"
)

_RULE_FIELDS = ("name", "trigger_stage_id", "delay_days", "kind", "role_type_id", "is_active")


class _OwnedRow(Protocol):
    user_id: int


def _owned_or_404[T: _OwnedRow](model: type[T], row_id: int) -> T:
    row = db.session.get(model, row_id)
    if row is None or row.user_id != current_user_id():
        abort(404, message="Not found.")
    assert row is not None
    return row


def _validate_trigger_stage(stage_id: int) -> None:
    stage = db.session.get(Stage, stage_id)
    if stage is None or stage.user_id != current_user_id():
        abort(422, message="Unknown trigger_stage_id.")


def _validate_role_type(role_type_id: int | None) -> None:
    if role_type_id is None:
        return
    role = db.session.get(RoleType, role_type_id)
    if role is None or role.user_id != current_user_id():
        abort(422, message="Unknown role_type_id.")


@blp.route("")
class FollowUpRules(MethodView):
    @blp.doc(operationId="listFollowUpRules")
    @blp.response(200, FollowUpRuleSchema(many=True))
    @jwt_required()
    def get(self) -> list[FollowUpRule]:
        return get_or_create_default_rules(current_user_id())

    @blp.doc(operationId="createFollowUpRule")
    @blp.arguments(FollowUpRuleSchema)
    @blp.response(201, FollowUpRuleSchema)
    @jwt_required()
    def post(self, data: dict[str, Any]) -> FollowUpRule:
        _validate_trigger_stage(data["trigger_stage_id"])
        _validate_role_type(data.get("role_type_id"))
        item = FollowUpRule(user_id=current_user_id(), **data)
        db.session.add(item)
        db.session.commit()
        return item


@blp.route("/<int:rule_id>")
class FollowUpRuleItem(MethodView):
    @blp.doc(operationId="updateFollowUpRule")
    @blp.arguments(FollowUpRulePatchSchema)
    @blp.response(200, FollowUpRuleSchema)
    @jwt_required()
    def put(self, data: dict[str, Any], rule_id: int) -> FollowUpRule:
        item = _owned_or_404(FollowUpRule, rule_id)
        if "trigger_stage_id" in data:
            _validate_trigger_stage(data["trigger_stage_id"])
        if "role_type_id" in data:
            _validate_role_type(data["role_type_id"])
        for field in _RULE_FIELDS:
            if field in data:
                setattr(item, field, data[field])
        db.session.commit()
        return item

    @blp.doc(operationId="deleteFollowUpRule")
    @blp.response(204)
    @jwt_required()
    def delete(self, rule_id: int) -> None:
        db.session.delete(_owned_or_404(FollowUpRule, rule_id))
        db.session.commit()
