"""Marshmallow schemas for the Phase 5c email API: token-authed inbound ingestion, the user's
email inbox (list/detail/apply-dismiss-undo), and intake settings (token + toggles)."""

from marshmallow import Schema, fields, validate

STATUS_CHOICES = ["new", "classified", "actioned", "dismissed"]
ACTION_CHOICES = ["apply", "dismiss", "undo"]


class EmailInboundSchema(Schema):
    """token is NOT required=True -- an absent token must 404 (via _resolve_user_id finding no
    match) rather than 422, so a probing request can't distinguish "no token" from "bad token".
    """

    token = fields.String(load_default="")
    from_ = fields.String(required=True, data_key="from", validate=validate.Length(min=1))
    # 998 mirrors RFC 5322's max header-line length (and EmailMessage.subject's column width);
    # 256_000 is a generous cap for a plain-text body well under MAX_CONTENT_LENGTH.
    subject = fields.String(load_default="", validate=validate.Length(max=998))
    body = fields.String(load_default="", validate=validate.Length(max=256_000))
    received_at = fields.DateTime(load_default=None, allow_none=True)


class EmailInboundResultSchema(Schema):
    id = fields.Integer(dump_only=True)
    status = fields.String(dump_only=True)


class EmailApplicationSummarySchema(Schema):
    company = fields.String(dump_only=True)
    title = fields.String(dump_only=True)


class EmailClassificationSchema(Schema):
    type = fields.String(dump_only=True)
    importance = fields.String(dump_only=True)
    confidence = fields.Float(dump_only=True)
    summary = fields.String(dump_only=True)


class EmailSummarySchema(Schema):
    id = fields.Integer(dump_only=True)
    from_addr = fields.String(dump_only=True)
    subject = fields.String(dump_only=True)
    received_at = fields.DateTime(dump_only=True)
    status = fields.String(dump_only=True)
    classification = fields.Nested(EmailClassificationSchema, dump_only=True, allow_none=True)
    matched_application_id = fields.Integer(dump_only=True, allow_none=True)
    matched_application = fields.Nested(
        EmailApplicationSummarySchema, dump_only=True, allow_none=True
    )
    proposed_action = fields.Dict(dump_only=True, allow_none=True)
    auto_applied = fields.Boolean(dump_only=True)


class EmailDetailSchema(EmailSummarySchema):
    body_text = fields.String(dump_only=True)


class EmailsQuerySchema(Schema):
    status = fields.String(load_default="all", validate=validate.OneOf([*STATUS_CHOICES, "all"]))


class EmailActionSchema(Schema):
    action = fields.String(required=True, validate=validate.OneOf(ACTION_CHOICES))


class EmailIntakeSettingsSchema(Schema):
    enabled = fields.Boolean(dump_only=True)
    auto_reject_enabled = fields.Boolean(dump_only=True)
    reject_confidence = fields.Float(dump_only=True)
    inbound_token = fields.String(dump_only=True)
    inbound_address = fields.String(dump_only=True)


class EmailIntakeSettingsUpdateSchema(Schema):
    enabled = fields.Boolean()
    auto_reject_enabled = fields.Boolean()
    reject_confidence = fields.Float(validate=validate.Range(min=0.0, max=1.0))
    regenerate_token = fields.Boolean(load_default=False)
