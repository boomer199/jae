"""Marshmallow response schema for GET /api/insights -- a dump-only nested view of the six
insights sections produced by jae.insights.service.build_insights."""

from marshmallow import Schema, fields, validate


class _FunnelStageSchema(Schema):
    key = fields.String()
    name = fields.String()
    reached_count = fields.Integer()
    conversion_from_prev_pct = fields.Float(allow_none=True)


class _OutcomesSchema(Schema):
    denominator = fields.Integer()
    response_rate = fields.Float(allow_none=True)
    interview_rate = fields.Float(allow_none=True)
    offer_rate = fields.Float(allow_none=True)
    rejection_rate = fields.Float(allow_none=True)
    acceptance_rate = fields.Float(allow_none=True)


class _FunnelSchema(Schema):
    total_applications = fields.Integer()
    stages = fields.List(fields.Nested(_FunnelStageSchema))
    outcomes = fields.Nested(_OutcomesSchema)
    velocity = fields.Raw()
    stuck = fields.List(fields.Raw())


class _ActivitySchema(Schema):
    weeks = fields.List(fields.String())
    discovered = fields.List(fields.Integer())
    tracked = fields.List(fields.Integer())
    advanced = fields.List(fields.Integer())
    responses = fields.List(fields.Integer())


class _ScoringSchema(Schema):
    ai_distribution = fields.List(fields.Raw())
    deterministic_distribution = fields.List(fields.Raw())
    threshold = fields.Integer()
    scored_count = fields.Integer()
    above_threshold_count = fields.Integer()
    discovery_funnel = fields.Raw()
    calibration = fields.List(fields.Raw())


class _CompaniesSchema(Schema):
    top = fields.List(fields.Raw())
    favorites_total = fields.Integer()
    favorites_converted = fields.Integer()
    by_role = fields.List(fields.Raw())


class _SpendSchema(Schema):
    weeks = fields.List(fields.String())
    by_source_series = fields.Raw()
    total_usd = fields.Float()
    by_source = fields.List(fields.Raw())
    by_model = fields.List(fields.Raw())
    mtd_usd = fields.Float()
    budget_usd = fields.Float()
    efficiency = fields.Raw()
    materials = fields.Raw()


class InsightsSchema(Schema):
    range = fields.String()
    funnel = fields.Nested(_FunnelSchema)
    activity = fields.Nested(_ActivitySchema)
    scoring = fields.Nested(_ScoringSchema)
    sources = fields.List(fields.Raw())
    companies = fields.Nested(_CompaniesSchema)
    spend = fields.Nested(_SpendSchema)


class InsightsQuerySchema(Schema):
    range = fields.String(
        load_default="90d", validate=validate.OneOf(["30d", "90d", "12mo", "all"])
    )
