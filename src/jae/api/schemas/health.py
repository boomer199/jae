"""Marshmallow schema for the health endpoint's response body."""

from marshmallow import Schema, fields


class HealthSchema(Schema):
    version = fields.String(required=True)
    db_ok = fields.Boolean(required=True)
    migration_head = fields.String(required=True, allow_none=True)
