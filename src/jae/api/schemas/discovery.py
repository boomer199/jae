"""Marshmallow schemas for the discovery API: sources, runs/progress, the jobs list (incl.
score fields), and the single-job detail view."""

import re

from marshmallow import Schema, ValidationError, fields, validate

from jae.api.schemas.fields import UTCDateTime


class SourceLatestSchema(Schema):
    fetched = fields.Integer()
    added = fields.Integer()
    duplicates = fields.Integer()
    errors = fields.Integer()


class SourceSchema(Schema):
    id = fields.Integer(dump_only=True)
    key = fields.String(required=True)
    source_type = fields.String(required=True)
    config = fields.Dict(load_default=dict)
    is_active = fields.Boolean(dump_only=True)
    last_run_at = UTCDateTime(dump_only=True, allow_none=True)
    last_status = fields.String(dump_only=True, allow_none=True)
    latest = fields.Nested(SourceLatestSchema, dump_only=True, allow_none=True)
    is_global = fields.Boolean(dump_only=True)


class RunTokenSchema(Schema):
    token = fields.String()


class RunProgressSchema(Schema):
    status = fields.String()
    done = fields.Integer()
    total = fields.Integer()
    stage = fields.String()
    run_id = fields.Integer(allow_none=True)


class ImportRunSourceStatSchema(Schema):
    job_source_id = fields.Integer()
    key = fields.String()
    source_type = fields.String()
    fetched = fields.Integer()
    added = fields.Integer()
    duplicates = fields.Integer()
    errors = fields.Integer()


class ImportRunSchema(Schema):
    id = fields.Integer()
    started_at = UTCDateTime()
    finished_at = UTCDateTime(allow_none=True)
    status = fields.String()
    sources = fields.List(fields.Nested(ImportRunSourceStatSchema))


class JobListItemSchema(Schema):
    id = fields.Integer()
    company = fields.String()
    title = fields.String()
    location = fields.String()
    source_key = fields.String()
    date_posted = fields.String(allow_none=True)
    review_status = fields.String()
    apply_url = fields.String(allow_none=True)
    deterministic_score = fields.Integer(allow_none=True)
    ai_score = fields.Integer(allow_none=True)


class JobsPageSchema(Schema):
    items = fields.List(fields.Nested(JobListItemSchema))
    page = fields.Integer()
    per_page = fields.Integer()
    # `has_more` replaces an exact `total`: computing the count meant a second full scan of the
    # ~82k-active-row job⟕user-state join per request (the dominant cost of the inbox load). We
    # instead over-fetch one row and report whether another page exists, which the infinite
    # scroll is all it needs.
    has_more = fields.Boolean()


def _looks_like_date(value: str) -> None:
    """Empty is fine (no filter); anything else must look like YYYY-MM-DD."""
    if value and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValidationError("Date must look like YYYY-MM-DD.")


class JobsQuerySchema(Schema):
    page = fields.Integer(load_default=1, validate=validate.Range(min=1))
    per_page = fields.Integer(load_default=25, validate=validate.Range(min=1, max=100))
    sort = fields.String(
        load_default="recent",
        validate=validate.OneOf(["recent", "deterministic_score", "ai_score"]),
    )
    q = fields.String(load_default="")
    title = fields.String(load_default="")
    location = fields.String(load_default="")
    company = fields.String(load_default="")
    source_type = fields.String(load_default="")
    min_deterministic_score = fields.Integer(
        load_default=None, allow_none=True, validate=validate.Range(min=0, max=100)
    )
    min_ai_score = fields.Integer(
        load_default=None, allow_none=True, validate=validate.Range(min=0, max=100)
    )
    # Both filter on Job.date_posted (a free-text String column normalized to YYYY-MM-DD by the
    # scrapers) rather than discovered_at: posted_after predates this feature and its semantics
    # -- "posted on/after this date", not "discovered on/after this date" -- are load-bearing for
    # existing callers, so posted_before is kept symmetric with it on the same column.
    posted_after = fields.String(load_default="", validate=_looks_like_date)
    posted_before = fields.String(load_default="", validate=_looks_like_date)
    review_status = fields.String(
        load_default="new", validate=validate.OneOf(["new", "tracked", "rejected", "all"])
    )
    include_inactive = fields.Boolean(load_default=False)
    favorites_only = fields.Boolean(load_default=False)


class JobDetailSchema(Schema):
    id = fields.Integer()
    company = fields.String()
    title = fields.String()
    location = fields.String()
    description = fields.String()
    requirements = fields.Dict()
    compensation = fields.String()
    apply_url = fields.String()
    source_key = fields.String()
    date_posted = fields.String(allow_none=True)
    discovered_at = UTCDateTime()
    review_status = fields.String()
    deterministic_score = fields.Integer(allow_none=True)
    deterministic_breakdown = fields.Dict(allow_none=True)
    ai_score = fields.Integer(allow_none=True)
    ai_explanation = fields.String(allow_none=True)
    ai_strengths = fields.List(fields.String(), allow_none=True)
    ai_concerns = fields.List(fields.String(), allow_none=True)
    ai_flags = fields.List(fields.String(), allow_none=True)
    scored_at = UTCDateTime(allow_none=True)
