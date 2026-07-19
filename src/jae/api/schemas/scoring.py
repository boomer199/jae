"""Marshmallow schemas for the scoring API: profile GET/PUT (incl. nested dimensions),
deterministic-run result, AI estimate, and AI run token/progress.
"""

from marshmallow import Schema, fields, validate


class ScoringDimensionSchema(Schema):
    id = fields.Integer(dump_only=True)
    key = fields.String(dump_only=True)
    weight = fields.Integer(dump_only=True)
    intent_text = fields.String(dump_only=True)
    config = fields.Dict(dump_only=True)
    position = fields.Integer(dump_only=True)


class ScoringProfileSchema(Schema):
    id = fields.Integer(dump_only=True)
    ai_threshold = fields.Integer(dump_only=True)
    ai_model = fields.String(dump_only=True, allow_none=True)
    per_run_cap = fields.Integer(dump_only=True)
    dimensions = fields.List(fields.Nested(ScoringDimensionSchema), dump_only=True)


class ScoringDimensionUpdateSchema(Schema):
    key = fields.String(required=True)
    weight = fields.Integer(validate=validate.Range(min=0, max=100))
    intent_text = fields.String()
    config = fields.Dict()


class ScoringProfileUpdateSchema(Schema):
    ai_threshold = fields.Integer(validate=validate.Range(min=0, max=100))
    ai_model = fields.String(allow_none=True)
    per_run_cap = fields.Integer(validate=validate.Range(min=1))
    dimensions = fields.List(fields.Nested(ScoringDimensionUpdateSchema))


class DeterministicRunResultSchema(Schema):
    scored = fields.Integer()


class AiEstimateSchema(Schema):
    eligible = fields.Integer()
    capped = fields.Integer()
    model = fields.String()
    est_cost_usd = fields.Float()


class AiRunTokenSchema(Schema):
    token = fields.String()


class AiRunProgressSchema(Schema):
    status = fields.String()
    done = fields.Integer()
    total = fields.Integer()
    stage = fields.String()
    scored = fields.Integer(allow_none=True)
