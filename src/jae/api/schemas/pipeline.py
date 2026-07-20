"""Marshmallow schemas for the Phase 4a pipeline API: read-only stages and the Application
representation returned by triage (track) and the applications API."""

from marshmallow import Schema, fields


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
    created_at = fields.DateTime(dump_only=True)
    updated_at = fields.DateTime(dump_only=True)
    stage_entered_at = fields.DateTime(dump_only=True)
