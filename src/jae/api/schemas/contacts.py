"""Marshmallow schemas for the networking contacts API — contact create/update/list/detail (with
nested interactions), the interaction create/update shapes, and the outreach estimate/run/progress
payloads. Detail extends list-item (mirrors ApplicationDetailSchema)."""

from typing import Any

from marshmallow import Schema, ValidationError, fields, validate, validates_schema

from jae.api.schemas.fields import UTCDateTime

RELATIONSHIPS = ["recruiter", "referrer", "employee", "friend", "other"]
CONTACT_STATUSES = ["to_reach_out", "reached_out", "in_conversation", "referred", "closed"]
INTERACTION_KINDS = [
    "note",
    "reached_out",
    "replied",
    "call",
    "meeting",
    "referral_asked",
    "referral_received",
    "reminder",
]
INTERACTION_STATUSES = ["pending", "done", "dismissed"]
OUTREACH_INTENTS = ["warm_intro", "referral_ask"]


class ContactCreateSchema(Schema):
    name = fields.String(required=True, validate=validate.Length(min=1, max=255))
    company = fields.String(load_default="", validate=validate.Length(max=255))
    title = fields.String(load_default="", validate=validate.Length(max=255))
    relationship = fields.String(load_default="other", validate=validate.OneOf(RELATIONSHIPS))
    email = fields.String(load_default="", validate=validate.Length(max=255))
    linkedin_url = fields.String(load_default="", validate=validate.Length(max=512))
    notes = fields.String(load_default="")
    status = fields.String(load_default="to_reach_out", validate=validate.OneOf(CONTACT_STATUSES))
    application_id = fields.Integer(load_default=None, allow_none=True)
    favorite_company_id = fields.Integer(load_default=None, allow_none=True)


class ContactUpdateSchema(Schema):
    name = fields.String(validate=validate.Length(min=1, max=255))
    company = fields.String(validate=validate.Length(max=255))
    title = fields.String(validate=validate.Length(max=255))
    relationship = fields.String(validate=validate.OneOf(RELATIONSHIPS))
    email = fields.String(validate=validate.Length(max=255))
    linkedin_url = fields.String(validate=validate.Length(max=512))
    notes = fields.String()
    status = fields.String(validate=validate.OneOf(CONTACT_STATUSES))
    application_id = fields.Integer(allow_none=True)
    favorite_company_id = fields.Integer(allow_none=True)


class ContactInteractionSchema(Schema):
    id = fields.Integer(dump_only=True)
    contact_id = fields.Integer(dump_only=True)
    kind = fields.String(dump_only=True)
    body = fields.String(dump_only=True)
    due_at = UTCDateTime(dump_only=True, allow_none=True)
    status = fields.String(dump_only=True)
    created_at = UTCDateTime(dump_only=True)


class ContactListItemSchema(Schema):
    id = fields.Integer(dump_only=True)
    name = fields.String(dump_only=True)
    company = fields.String(dump_only=True)
    title = fields.String(dump_only=True)
    relationship = fields.String(dump_only=True)
    status = fields.String(dump_only=True)
    application_id = fields.Integer(dump_only=True, allow_none=True)
    favorite_company_id = fields.Integer(dump_only=True, allow_none=True)
    created_at = UTCDateTime(dump_only=True)
    updated_at = UTCDateTime(dump_only=True)


class ContactDetailSchema(ContactListItemSchema):
    email = fields.String(dump_only=True)
    linkedin_url = fields.String(dump_only=True)
    notes = fields.String(dump_only=True)
    draft_subject = fields.String(dump_only=True)
    draft_body = fields.String(dump_only=True)
    interactions = fields.List(fields.Nested(ContactInteractionSchema), dump_only=True)


class ContactListItemWithDraftSchema(ContactListItemSchema):
    """The create/update response — list-item fields plus the draft, so the client keeps the
    latest draft after an edit without a second GET."""

    email = fields.String(dump_only=True)
    linkedin_url = fields.String(dump_only=True)
    notes = fields.String(dump_only=True)
    draft_subject = fields.String(dump_only=True)
    draft_body = fields.String(dump_only=True)


class ContactQuerySchema(Schema):
    status = fields.String(load_default=None, validate=validate.OneOf(CONTACT_STATUSES))
    company = fields.String(load_default=None)


class ContactInteractionCreateSchema(Schema):
    kind = fields.String(required=True, validate=validate.OneOf(INTERACTION_KINDS))
    body = fields.String(load_default="")
    due_at = UTCDateTime(load_default=None, allow_none=True)

    @validates_schema
    def _reminder_requires_due(self, data: dict[str, Any], **kwargs: Any) -> None:
        if data.get("kind") == "reminder" and data.get("due_at") is None:
            raise ValidationError("A reminder requires a due_at.", field_name="due_at")


class ContactInteractionUpdateSchema(Schema):
    body = fields.String()
    due_at = UTCDateTime(allow_none=True)
    status = fields.String(validate=validate.OneOf(INTERACTION_STATUSES))


class OutreachEstimateSchema(Schema):
    model = fields.String()
    est_cost_usd = fields.Float()


class OutreachRunRequestSchema(Schema):
    intent = fields.String(required=True, validate=validate.OneOf(OUTREACH_INTENTS))
    application_id = fields.Integer(load_default=None, allow_none=True)


class OutreachRunTokenSchema(Schema):
    token = fields.String()


class OutreachRunProgressSchema(Schema):
    status = fields.String()
    stage = fields.String()
    contact_id = fields.Integer(allow_none=True)
