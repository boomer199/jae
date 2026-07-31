"""Marshmallow schemas for the Phase 7 materials API -- upload/download metadata (filename +
uploaded_at; the DOCX bytes themselves are raw multipart/binary, never modeled by marshmallow)
plus the estimate/run/progress/list schemas for the gated AI generation endpoints (Task 7)."""

from marshmallow import Schema, fields, validate

from jae.api.schemas.fields import UTCDateTime

KIND_CHOICES = ["tailored_resume", "cover_letter", "qa"]
FORMAT_CHOICES = ["pdf", "docx"]


class ResumeDocumentMetaSchema(Schema):
    filename = fields.String(dump_only=True)
    uploaded_at = UTCDateTime(dump_only=True)


class CoverLetterTemplateMetaSchema(Schema):
    uploaded_at = UTCDateTime(dump_only=True)


class MaterialsEstimateQuerySchema(Schema):
    kind = fields.String(required=True, validate=validate.OneOf(KIND_CHOICES))


class MaterialsEstimateSchema(Schema):
    kind = fields.String()
    model = fields.String()
    est_cost_usd = fields.Float()


class MaterialsRunRequestSchema(Schema):
    kind = fields.String(required=True, validate=validate.OneOf(KIND_CHOICES))
    question = fields.String(load_default=None, allow_none=True)


class MaterialsRunTokenSchema(Schema):
    token = fields.String()


class MaterialsRunProgressSchema(Schema):
    status = fields.String()
    stage = fields.String()
    material_id = fields.Integer(allow_none=True)


class PreparedMaterialSchema(Schema):
    id = fields.Integer(dump_only=True)
    application_id = fields.Integer(dump_only=True)
    kind = fields.String(dump_only=True)
    question = fields.String(dump_only=True, allow_none=True)
    content = fields.Raw(dump_only=True)
    model = fields.String(dump_only=True)
    prompt_version = fields.String(dump_only=True)
    status = fields.String(dump_only=True)
    user_edited = fields.Boolean(dump_only=True)
    generated_at = UTCDateTime(dump_only=True)


class MaterialsDownloadQuerySchema(Schema):
    format = fields.String(load_default="pdf", validate=validate.OneOf(FORMAT_CHOICES))
