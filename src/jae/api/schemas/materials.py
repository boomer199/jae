"""Marshmallow schemas for the Phase 7 materials API -- upload/download metadata (filename +
uploaded_at; the DOCX bytes themselves are raw multipart/binary, never modeled by marshmallow)
plus the estimate/run/progress/list schemas for the gated AI generation endpoints (Task 7)."""

from typing import Any

from marshmallow import Schema, ValidationError, fields, validate, validates_schema

from jae.api.schemas.fields import UTCDateTime

KIND_CHOICES = ["tailored_resume", "cover_letter", "qa"]

# Mirrors materials/letter.py's _QUESTION_EXCERPT_CHARS -- reject an absurdly long question at
# the API boundary rather than silently truncating it deep in the prompt builder.
_QUESTION_MAX_CHARS = 4000


class ResumeDocumentMetaSchema(Schema):
    filename = fields.String(dump_only=True)
    uploaded_at = UTCDateTime(dump_only=True)


class ResumeImportSchema(Schema):
    """Result of extracting plain text from an uploaded résumé file. `stored_docx` is true only
    for .docx uploads (kept verbatim as the base résumé for tailoring); PDFs yield text only."""

    filename = fields.String(dump_only=True)
    text = fields.String(dump_only=True)
    stored_docx = fields.Boolean(dump_only=True)


class MaterialsEstimateQuerySchema(Schema):
    kind = fields.String(required=True, validate=validate.OneOf(KIND_CHOICES))


class MaterialsEstimateSchema(Schema):
    kind = fields.String()
    model = fields.String()
    est_cost_usd = fields.Float()


class MaterialsRunRequestSchema(Schema):
    kind = fields.String(required=True, validate=validate.OneOf(KIND_CHOICES))
    question = fields.String(
        load_default=None, allow_none=True, validate=validate.Length(max=_QUESTION_MAX_CHARS)
    )

    @validates_schema
    def _qa_requires_question(self, data: dict[str, Any], **kwargs: Any) -> None:
        """kind="qa" with a missing/blank question would otherwise fire two paid AI calls to
        draft and grade an answer to nothing -- reject it before any run starts."""
        if data.get("kind") == "qa" and not (data.get("question") or "").strip():
            raise ValidationError("A question is required for kind=qa.", field_name="question")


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


class MaterialsLibraryItemSchema(Schema):
    """Cross-application library row for the Materials hub -- PreparedMaterial metadata only (no
    docx/content blobs) joined with the parent application's Job company/title so the client can
    group the list by application without an N+1 lookup."""

    id = fields.Integer(dump_only=True)
    application_id = fields.Integer(dump_only=True)
    kind = fields.String(dump_only=True)
    status = fields.String(dump_only=True)
    generated_at = UTCDateTime(dump_only=True)
    user_edited = fields.Boolean(dump_only=True)
    question = fields.String(dump_only=True, allow_none=True)
    company = fields.String(dump_only=True)
    title = fields.String(dump_only=True)
