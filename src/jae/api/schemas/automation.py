"""Marshmallow schemas for the Phase 5a automation API: budget GET/PUT and the spend-status
dashboard summary.
"""

from marshmallow import Schema, fields, validate

from jae.api.schemas.fields import UTCDateTime


class BudgetSchema(Schema):
    monthly_budget_usd = fields.Float()
    hard_stop = fields.Boolean()
    alert_threshold_pct = fields.Integer()
    updated_at = UTCDateTime(dump_only=True)


class BudgetUpdateSchema(Schema):
    monthly_budget_usd = fields.Float(validate=validate.Range(min=0))
    hard_stop = fields.Boolean()
    alert_threshold_pct = fields.Integer(validate=validate.Range(min=1, max=100))


class SpendStatusSchema(Schema):
    month_to_date_usd = fields.Float()
    budget_usd = fields.Float()
    remaining_usd = fields.Float()
    hard_stop = fields.Boolean()
    alert_threshold_pct = fields.Integer()
    over_threshold = fields.Boolean()
    scheduling_enabled = fields.Boolean()
    last_run_at = UTCDateTime(allow_none=True)
    last_status = fields.String(allow_none=True)
