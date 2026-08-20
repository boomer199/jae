"""Marshmallow schemas for the company-request queue: a user submits a company name (+ optional
careers URL); an admin maps it to a source_type/key at approval; list/dump for both sides."""

from marshmallow import Schema, fields, validate

from jae.api.schemas.fields import UTCDateTime


class SourceSuggestionCreateSchema(Schema):
    company_name = fields.String(required=True, validate=validate.Length(min=1))
    careers_url = fields.String(load_default="")


class SourceSuggestionApproveSchema(Schema):
    source_type = fields.String(required=True, validate=validate.Length(min=1))
    key = fields.String(required=True, validate=validate.Length(min=1))
    label = fields.String(load_default="")
    config = fields.Dict(load_default=dict)


class SourceSuggestionRejectSchema(Schema):
    note = fields.String(load_default="")


class SourceSuggestionSchema(Schema):
    id = fields.Integer(dump_only=True)
    user_id = fields.Integer(dump_only=True)
    company_name = fields.String(dump_only=True)
    careers_url = fields.String(dump_only=True, allow_none=True)
    source_type = fields.String(dump_only=True, allow_none=True)
    key = fields.String(dump_only=True, allow_none=True)
    label = fields.String(dump_only=True)
    config = fields.Dict(dump_only=True)
    status = fields.String(dump_only=True)
    note = fields.String(dump_only=True)
    resulting_job_source_id = fields.Integer(dump_only=True, allow_none=True)
    created_at = UTCDateTime(dump_only=True)
    reviewed_at = UTCDateTime(dump_only=True, allow_none=True)
