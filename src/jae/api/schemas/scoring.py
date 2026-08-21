"""Marshmallow schemas for the scoring + spend APIs: profile GET/PUT (incl. nested
dimensions), deterministic-run result, AI estimate/run/progress, and the SpendLog page.
"""

from marshmallow import Schema, fields, validate

from jae.ai.provider import ALL_MODEL_CHOICES
from jae.api.schemas.fields import UTCDateTime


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
    ai_model = fields.String(allow_none=True, validate=validate.OneOf(ALL_MODEL_CHOICES))
    per_run_cap = fields.Integer(validate=validate.Range(min=1))
    dimensions = fields.List(fields.Nested(ScoringDimensionUpdateSchema))


class DeterministicRunResultSchema(Schema):
    scored = fields.Integer()


class ScoringPresetSchema(Schema):
    key = fields.String()
    label = fields.String()
    description = fields.String()


class ApplyPresetSchema(Schema):
    preset = fields.String(required=True)


class PreviewDimensionSchema(Schema):
    """One dimension's live-preview override: its weight and must-have gate. Config/keyword edits
    aren't previewable (they change the raw scores), so they're intentionally absent here."""

    key = fields.String(required=True)
    weight = fields.Integer(load_default=0, validate=validate.Range(min=0, max=100))
    required = fields.Boolean(load_default=False)
    min_raw = fields.Integer(load_default=50, validate=validate.Range(min=0, max=100))


class PreviewRequestSchema(Schema):
    dimensions = fields.List(fields.Nested(PreviewDimensionSchema), load_default=list)


class PreviewItemSchema(Schema):
    company = fields.String()
    title = fields.String()
    score = fields.Integer()


class PreviewResultSchema(Schema):
    items = fields.List(fields.Nested(PreviewItemSchema))
    scored_count = fields.Integer()


class AiEstimateSchema(Schema):
    eligible = fields.Integer()
    capped = fields.Integer()
    model = fields.String()
    est_cost_usd = fields.Float()


def _since_days_field() -> fields.Integer:
    """Shared by the estimate (query) and run (body) endpoints so the preview and the actual
    run always validate the recency window the same way. 0 is the "all time" sentinel (no
    recency cap, score every eligible job) -- kept as a plain int rather than allow_none so it
    round-trips through a query string, where an explicit null can't be expressed."""
    return fields.Integer(load_default=7, validate=validate.Range(min=0, max=365))


class AiEstimateQuerySchema(Schema):
    """Query args for GET /ai/estimate. `since_days` mirrors AiRunRequestSchema's field so the
    cost preview reflects the exact recency window the confirmed run will use."""

    since_days = _since_days_field()


class AiRunRequestSchema(Schema):
    """Body for POST /ai/run. `expected_count` is the confirmed job count the user saw in the
    cost-confirm dialog (the estimate's `capped`); when given, the run is clamped to at most
    this many jobs so a growing eligible set between estimate and run can never silently score
    more than the user confirmed. `since_days` caps how far back (by Job.discovered_at) a job
    may have been discovered to be eligible; default 7, 0 means no cap (score all eligible)."""

    expected_count = fields.Integer(
        load_default=None, allow_none=True, validate=validate.Range(min=0)
    )
    since_days = _since_days_field()


class AiRunTokenSchema(Schema):
    token = fields.String()


class AiRunProgressSchema(Schema):
    status = fields.String()
    done = fields.Integer()
    total = fields.Integer()
    stage = fields.String()
    scored = fields.Integer(allow_none=True)
    eligible = fields.Integer(allow_none=True)
    capped = fields.Integer(allow_none=True)


class SpendLogSchema(Schema):
    id = fields.Integer()
    source = fields.String()
    model = fields.String()
    input_tokens = fields.Integer()
    output_tokens = fields.Integer()
    cost_usd = fields.Float()
    job_count = fields.Integer()
    created_at = UTCDateTime()


class SpendPageSchema(Schema):
    items = fields.List(fields.Nested(SpendLogSchema))
    total_usd = fields.Float()
