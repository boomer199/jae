"""Marshmallow schemas for the Phase 4b follow-up API: rule CRUD (FollowUpRule), follow-up
list/manual-add/edit (FollowUp), and gated AI-drafting estimate/run/progress."""

from marshmallow import Schema, fields, validate

from jae.api.schemas.fields import UTCDateTime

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
    created_at = UTCDateTime(dump_only=True)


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
    due_at = UTCDateTime(dump_only=True)
    status = fields.String(dump_only=True)
    draft_subject = fields.String(dump_only=True)
    draft_body = fields.String(dump_only=True)
    drafted_at = UTCDateTime(dump_only=True, allow_none=True)
    application = fields.Nested(FollowUpApplicationSummarySchema, dump_only=True)


class FollowUpCreateSchema(Schema):
    title = fields.String(required=True, validate=validate.Length(min=1))
    due_at = UTCDateTime(required=True)
    kind = fields.String(required=True, validate=validate.OneOf(KIND_CHOICES))


class FollowUpPatchSchema(Schema):
    title = fields.String(validate=validate.Length(min=1))
    due_at = UTCDateTime()
    status = fields.String(validate=validate.OneOf(STATUS_CHOICES))
    draft_subject = fields.String()
    draft_body = fields.String()


class FollowUpsQuerySchema(Schema):
    status = fields.String(
        load_default="pending", validate=validate.OneOf([*STATUS_CHOICES, "all"])
    )
    due = fields.Boolean(load_default=False)


class DraftEstimateSchema(Schema):
    eligible = fields.Integer()
    capped = fields.Integer()
    model = fields.String()
    est_cost_usd = fields.Float()


class DraftRunRequestSchema(Schema):
    """Body for POST /followups/draft/run. `expected_count` is the confirmed follow-up count
    the user saw in the cost-confirm dialog (the estimate's `capped`); when given, the run is
    clamped to at most this many follow-ups so a growing eligible set between estimate and run
    can never silently draft more than the user confirmed."""

    expected_count = fields.Integer(
        load_default=None, allow_none=True, validate=validate.Range(min=0)
    )


class DraftRunTokenSchema(Schema):
    token = fields.String()


class DraftRunProgressSchema(Schema):
    status = fields.String()
    done = fields.Integer()
    total = fields.Integer()
    stage = fields.String()
    drafted = fields.Integer(allow_none=True)
    eligible = fields.Integer(allow_none=True)
    capped = fields.Integer(allow_none=True)
