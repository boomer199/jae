"""Email intake settings API — GET/PUT the user's EmailIntakeSettings (lazily created via
pipeline.get_or_create_intake); PUT also mints a fresh inbound_token when regenerate_token is
set and configures the Phase 5d IMAP mailbox (app password write-only, Fernet-encrypted, never
returned). POST /test and /sync drive a one-off connection check and manual poll."""

import secrets
from typing import Any

from flask import current_app
from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint

from jae.api.schemas.email import (
    EmailIntakeSettingsSchema,
    EmailIntakeSettingsUpdateSchema,
    EmailSyncResultSchema,
    EmailTestConnectionResultSchema,
)
from jae.core import crypto
from jae.core.models import EmailIntakeSettings
from jae.core.security import current_user_id
from jae.email_intake import mailbox, pipeline
from jae.extensions import db
from jae.scheduler.jobs import run_email_poll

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
        "imap_host": row.imap_host,
        "imap_port": row.imap_port,
        "imap_username": row.imap_username,
        "imap_folder": row.imap_folder,
        "imap_password_set": row.imap_password_encrypted is not None,
        "imap_last_poll_at": row.imap_last_poll_at,
        "imap_last_status": row.imap_last_status,
        "imap_last_error": row.imap_last_error,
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

        # A new host/username/folder points at a different mailbox -- reset the UID watermark
        # so the next poll re-seeds forward-only instead of applying the old mailbox's
        # watermark to unrelated UIDs.
        reset_watermark = False
        if "imap_host" in data and data["imap_host"] != row.imap_host:
            row.imap_host = data["imap_host"]
            reset_watermark = True
        if "imap_username" in data and data["imap_username"] != row.imap_username:
            row.imap_username = data["imap_username"]
            reset_watermark = True
        if "imap_folder" in data and data["imap_folder"] != row.imap_folder:
            row.imap_folder = data["imap_folder"]
            reset_watermark = True
        if "imap_port" in data:
            row.imap_port = data["imap_port"]
        if "imap_password" in data:
            row.imap_password_encrypted = (
                crypto.encrypt(data["imap_password"]) if data["imap_password"] else None
            )
        if reset_watermark:
            row.imap_last_uid = None
            row.imap_uidvalidity = None

        if data["regenerate_token"]:
            row.inbound_token = secrets.token_urlsafe(32)
        db.session.commit()
        return _serialize(row)


@blp.route("/test")
class EmailSettingsTest(MethodView):
    @blp.doc(operationId="testEmailSettingsConnection")
    @blp.response(200, EmailTestConnectionResultSchema)
    @jwt_required()
    def post(self) -> dict[str, Any]:
        row = pipeline.get_or_create_intake(current_user_id())
        ok, error = mailbox.test_connection(row)
        return {"ok": ok, "error": error}


@blp.route("/sync")
class EmailSettingsSync(MethodView):
    @blp.doc(operationId="syncEmailSettings")
    @blp.response(200, EmailSyncResultSchema)
    @jwt_required()
    def post(self) -> dict[str, Any]:
        user_id = current_user_id()
        ingested = run_email_poll(current_app._get_current_object(), user_id)  # type: ignore[attr-defined]
        return {"ingested": ingested}
