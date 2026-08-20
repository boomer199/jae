"""Marshmallow schemas for the admin console: user rows/detail, system stats, source health, and
the admin/active toggle payloads. All response fields are dump-only aggregate views."""

from marshmallow import Schema, fields

from jae.api.schemas.fields import UTCDateTime


class AdminUserSchema(Schema):
    id = fields.Integer(dump_only=True)
    email = fields.String(dump_only=True)
    display_name = fields.String(dump_only=True)
    created_at = UTCDateTime(dump_only=True)
    is_admin = fields.Boolean(dump_only=True)
    is_active = fields.Boolean(dump_only=True)
    email_verified = fields.Boolean(dump_only=True, allow_none=True)
    application_count = fields.Integer(dump_only=True)
    overlay_count = fields.Integer(dump_only=True)
    ai_spend_usd = fields.Float(dump_only=True)


class AdminActivitySchema(Schema):
    last_application_at = UTCDateTime(dump_only=True, allow_none=True)
    last_spend_at = UTCDateTime(dump_only=True, allow_none=True)


class AdminUserDetailSchema(AdminUserSchema):
    activity = fields.Nested(AdminActivitySchema, dump_only=True)


class AdminSetAdminSchema(Schema):
    is_admin = fields.Boolean(required=True)


class AdminSetActiveSchema(Schema):
    is_active = fields.Boolean(required=True)


class AdminImpersonateResultSchema(Schema):
    """Fresh JWTs for the impersonated user — the admin's client swaps these in to act as them."""

    access = fields.String(dump_only=True)
    refresh = fields.String(dump_only=True)


class AdminLastRunSchema(Schema):
    started_at = UTCDateTime(dump_only=True, allow_none=True)
    finished_at = UTCDateTime(dump_only=True, allow_none=True)
    status = fields.String(dump_only=True, allow_none=True)


class AdminStatsSchema(Schema):
    total_users = fields.Integer(dump_only=True)
    active_users = fields.Integer(dump_only=True)
    admin_users = fields.Integer(dump_only=True)
    total_jobs = fields.Integer(dump_only=True)
    active_sources = fields.Integer(dump_only=True)
    total_applications = fields.Integer(dump_only=True)
    total_notifications = fields.Integer(dump_only=True)
    total_ai_spend_usd = fields.Float(dump_only=True)
    last_import_run = fields.Nested(AdminLastRunSchema, dump_only=True)


class AdminSourceSchema(Schema):
    id = fields.Integer(dump_only=True)
    key = fields.String(dump_only=True)
    source_type = fields.String(dump_only=True)
    is_active = fields.Boolean(dump_only=True)
    last_run_at = UTCDateTime(dump_only=True, allow_none=True)
    last_status = fields.String(dump_only=True, allow_none=True)
