"""Marshmallow schemas for the Phase 4b follow-up API: rule CRUD (FollowUpRule) and follow-up
list/manual-add/edit (FollowUp)."""

from marshmallow import Schema, fields, validate

KIND_CHOICES = ["nudge", "thank_you", "check_in", "custom"]
STATUS_CHOICES = ["pending", "done", "dismissed"]


class FollowUpRuleSchema(Schema):
    id = fields.Integer(dump_only=True)
    name = fields.String(required=True, validate=validate.Length(min=1))
    trigger_stage_id = fields.Integer(required=True)
    delay_days = fields.Integer(load_default=0, validate=validate.Range(min=0))
    kind = fields.String(required=True, validate=validate.OneOf(KIND_CHOICES))
    role_type_id = fields.Integer(load_default=None, allow_none=True)
    is_active = fields.Boolean(load_default=True)
    created_at = fields.DateTime(dump_only=True)


class FollowUpRulePatchSchema(Schema):
    name = fields.String(validate=validate.Length(min=1))
    trigger_stage_id = fields.Integer()
    delay_days = fields.Integer(validate=validate.Range(min=0))
    kind = fields.String(validate=validate.OneOf(KIND_CHOICES))
    role_type_id = fields.Integer(allow_none=True)
    is_active = fields.Boolean()


class FollowUpApplicationSummarySchema(Schema):
    company = fields.String(dump_only=True)
    title = fields.String(dump_only=True)


class FollowUpSchema(Schema):
    id = fields.Integer(dump_only=True)
    application_id = fields.Integer(dump_only=True)
    kind = fields.String(dump_only=True)
    title = fields.String(dump_only=True)
    due_at = fields.DateTime(dump_only=True)
    status = fields.String(dump_only=True)
    draft_subject = fields.String(dump_only=True)
    draft_body = fields.String(dump_only=True)
    drafted_at = fields.DateTime(dump_only=True, allow_none=True)
    application = fields.Nested(FollowUpApplicationSummarySchema, dump_only=True)


class FollowUpCreateSchema(Schema):
    title = fields.String(required=True, validate=validate.Length(min=1))
    due_at = fields.DateTime(required=True)
    kind = fields.String(required=True, validate=validate.OneOf(KIND_CHOICES))


class FollowUpPatchSchema(Schema):
    title = fields.String(validate=validate.Length(min=1))
    due_at = fields.DateTime()
    status = fields.String(validate=validate.OneOf(STATUS_CHOICES))
    draft_subject = fields.String()
    draft_body = fields.String()


class FollowUpsQuerySchema(Schema):
    status = fields.String(
        load_default="pending", validate=validate.OneOf([*STATUS_CHOICES, "all"])
    )
    due = fields.Boolean(load_default=False)
