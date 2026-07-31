"""Marshmallow schemas for the Phase 7 materials API -- metadata only (filename +
uploaded_at); the DOCX bytes themselves are uploaded/downloaded as raw multipart/binary,
never modeled by marshmallow."""

from marshmallow import Schema, fields

from jae.api.schemas.fields import UTCDateTime


class ResumeDocumentMetaSchema(Schema):
    filename = fields.String(dump_only=True)
    uploaded_at = UTCDateTime(dump_only=True)


class CoverLetterTemplateMetaSchema(Schema):
    uploaded_at = UTCDateTime(dump_only=True)
