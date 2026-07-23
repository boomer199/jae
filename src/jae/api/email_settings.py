"""Email intake settings API — GET/PUT the user's EmailIntakeSettings (lazily created via
pipeline.get_or_create_intake); PUT also mints a fresh inbound_token when regenerate_token is
set. The response includes the raw inbound_token — it's the user's own secret."""

import secrets
from typing import Any

from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint

from jae.api.schemas.email import EmailIntakeSettingsSchema, EmailIntakeSettingsUpdateSchema
from jae.core.models import EmailIntakeSettings
from jae.core.security import current_user_id
from jae.email_intake import pipeline
from jae.extensions import db

blp = Blueprint(
    "EmailSettings", __name__, url_prefix="/api/email/settings", description="Email intake settings"
)


def _serialize(row: EmailIntakeSettings) -> dict[str, Any]:
    return {
        "enabled": row.enabled,
        "auto_reject_enabled": row.auto_reject_enabled,
        "reject_confidence": row.reject_confidence,
        "inbound_token": row.inbound_token,
        "inbound_address": row.inbound_token,
    }


@blp.route("")
class EmailSettings(MethodView):
    @blp.doc(operationId="getEmailSettings")
    @blp.response(200, EmailIntakeSettingsSchema)
    @jwt_required()
    def get(self) -> dict[str, Any]:
        return _serialize(pipeline.get_or_create_intake(current_user_id()))

    @blp.doc(operationId="updateEmailSettings")
    @blp.arguments(EmailIntakeSettingsUpdateSchema)
    @blp.response(200, EmailIntakeSettingsSchema)
    @jwt_required()
    def put(self, data: dict[str, Any]) -> dict[str, Any]:
        row = pipeline.get_or_create_intake(current_user_id())
        if "enabled" in data:
            row.enabled = data["enabled"]
        if "auto_reject_enabled" in data:
            row.auto_reject_enabled = data["auto_reject_enabled"]
        if "reject_confidence" in data:
            row.reject_confidence = data["reject_confidence"]
        if data["regenerate_token"]:
            row.inbound_token = secrets.token_urlsafe(32)
        db.session.commit()
        return _serialize(row)
