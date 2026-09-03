"""Marshmallow schemas for GET /api/dashboard: the aggregate morning-briefing payload -- counts,
pipeline stage stats, top matches, due follow-ups, due contact reminders, and the reused
spend-status budget summary."""

from marshmallow import Schema, fields

from jae.api.schemas.fields import UTCDateTime


class DashboardCountsSchema(Schema):
    new_jobs = fields.Integer()
    active_applications = fields.Integer()
    followups_due = fields.Integer()
    emails_unread = fields.Integer()
    favorites = fields.Integer()
    reminders_due = fields.Integer()


class PipelineStageStatSchema(Schema):
    stage_key = fields.String()
    stage_name = fields.String()
    group = fields.String()
    order = fields.Integer()
    count = fields.Integer()


class TopMatchSchema(Schema):
    job_id = fields.Integer()
    company = fields.String()
    title = fields.String()
    ai_score = fields.Integer(allow_none=True)
    deterministic_score = fields.Integer(allow_none=True)
    location = fields.String()
    apply_url = fields.String(allow_none=True)


class FollowUpDueSchema(Schema):
    followup_id = fields.Integer()
    application_id = fields.Integer()
    company = fields.String()
    title = fields.String()
    due_at = UTCDateTime()
    kind = fields.String()


class ContactReminderDueSchema(Schema):
    interaction_id = fields.Integer()
    contact_id = fields.Integer()
    name = fields.String()
    company = fields.String()
    due_at = UTCDateTime()
    body = fields.String()


class DashboardBudgetSchema(Schema):
    """Mirrors SpendStatusSchema field-for-field -- both are dumped from the same
    spend_status_payload() dict, so GET /api/dashboard's budget always equals
    GET /api/spend/status."""

    month_to_date_usd = fields.Float()
    budget_usd = fields.Float()
    remaining_usd = fields.Float()
    hard_stop = fields.Boolean()
    alert_threshold_pct = fields.Integer()
    over_threshold = fields.Boolean()


class StaleApplicationSchema(Schema):
    application_id = fields.Integer()
    company = fields.String()
    title = fields.String()
    stage_name = fields.String()
    days_in_stage = fields.Integer()


class DashboardSchema(Schema):
    generated_at = UTCDateTime()
    counts = fields.Nested(DashboardCountsSchema)
    pipeline = fields.List(fields.Nested(PipelineStageStatSchema))
    top_matches = fields.List(fields.Nested(TopMatchSchema))
    stale_applications = fields.List(fields.Nested(StaleApplicationSchema))
    followups_due = fields.List(fields.Nested(FollowUpDueSchema))
    reminders_due = fields.List(fields.Nested(ContactReminderDueSchema))
    budget = fields.Nested(DashboardBudgetSchema)
