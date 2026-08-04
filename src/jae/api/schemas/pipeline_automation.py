"""Marshmallow schemas for the pipeline-automation settings API (ghosting toggle + threshold)."""

from marshmallow import Schema, fields, validate


class PipelineAutomationSchema(Schema):
    ghosting_enabled = fields.Boolean(dump_only=True)
    ghosting_days = fields.Integer(dump_only=True)


class PipelineAutomationUpdateSchema(Schema):
    ghosting_enabled = fields.Boolean()
    ghosting_days = fields.Integer(validate=validate.Range(min=1))
