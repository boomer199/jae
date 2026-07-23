"""Marshmallow schemas for the Phase 4a pipeline API: read-only stages, the Application
representation returned by triage (track), and the applications board/detail/mutation shapes."""

from marshmallow import Schema, fields, validate

from jae.api.schemas.discovery import JobDetailSchema
from jae.api.schemas.fields import UTCDateTime
from jae.api.schemas.settings import TagSchema


class PipelineStageSchema(Schema):
    id = fields.Integer(dump_only=True)
    key = fields.String(dump_only=True)
    display_name = fields.String(dump_only=True)
    order = fields.Integer(dump_only=True)
    group = fields.String(attribute="group_", dump_only=True)
    closed_reason = fields.String(dump_only=True, allow_none=True)


class ApplicationSchema(Schema):
    id = fields.Integer(dump_only=True)
    job_id = fields.Integer(dump_only=True)
    stage_id = fields.Integer(dump_only=True)
    created_at = UTCDateTime(dump_only=True)
    updated_at = UTCDateTime(dump_only=True)
    stage_entered_at = UTCDateTime(dump_only=True)


class JobSummarySchema(Schema):
    id = fields.Integer(dump_only=True)
    company = fields.String(dump_only=True)
    title = fields.String(dump_only=True)
    location = fields.String(dump_only=True)
    deterministic_score = fields.Integer(dump_only=True, allow_none=True)
    ai_score = fields.Integer(dump_only=True, allow_none=True)


class ApplicationListItemSchema(Schema):
    id = fields.Integer(dump_only=True)
    stage = fields.Nested(PipelineStageSchema, dump_only=True)
    days_in_stage = fields.Integer(dump_only=True)
    tags = fields.List(fields.Nested(TagSchema), dump_only=True)
    job = fields.Nested(JobSummarySchema, dump_only=True)


class ApplicationNoteSchema(Schema):
    id = fields.Integer(dump_only=True)
    body = fields.String(dump_only=True)
    created_at = UTCDateTime(dump_only=True)


class ApplicationTransitionSchema(Schema):
    from_stage_id = fields.Integer(data_key="from", dump_only=True, allow_none=True)
    to_stage_id = fields.Integer(data_key="to", dump_only=True)
    note = fields.String(dump_only=True)
    created_at = UTCDateTime(dump_only=True)


class ApplicationDetailSchema(ApplicationListItemSchema):
    notes = fields.List(fields.Nested(ApplicationNoteSchema), dump_only=True)
    transitions = fields.List(fields.Nested(ApplicationTransitionSchema), dump_only=True)
    job = fields.Nested(JobDetailSchema, dump_only=True)


class StageMoveSchema(Schema):
    stage_id = fields.Integer(required=True)
    note = fields.String(load_default="")


class ApplicationTagAddSchema(Schema):
    tag_id = fields.Integer(required=True)


class NoteCreateSchema(Schema):
    body = fields.String(required=True, validate=validate.Length(min=1))
