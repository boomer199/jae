"""Materials API blueprint -- upload/download the user's base résumé and cover-letter
template DOCX (one row each, upload replaces); the first file-upload/download endpoints
in the codebase, establishing the multipart-in / binary-out pattern."""

import zipfile
from io import BytesIO

import docx
from flask import Response, request, send_file
from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint, abort

from jae.api.schemas.materials import CoverLetterTemplateMetaSchema, ResumeDocumentMetaSchema
from jae.core.models import CoverLetterTemplate, ResumeDocument
from jae.core.security import current_user_id
from jae.extensions import db

blp = Blueprint(
    "Materials",
    __name__,
    url_prefix="/api/materials",
    description="Base résumé + cover-letter-template files",
)

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_UPLOAD_MESSAGE = "Upload a .docx so we can keep your formatting identical"

# flask-smorest/marshmallow can't model a binary body, so upload/download operations are
# documented manually via these raw OpenAPI fragments passed to `@blp.doc(...)`.
_UPLOAD_REQUEST_BODY = {
    "content": {
        "multipart/form-data": {
            "schema": {
                "type": "object",
                "properties": {"file": {"type": "string", "format": "binary"}},
                "required": ["file"],
            }
        }
    }
}
_DOWNLOAD_RESPONSES = {
    200: {
        "description": "The DOCX file.",
        "content": {DOCX_MIME: {"schema": {"type": "string", "format": "binary"}}},
    }
}


# A résumé DOCX is well under this; the cap guards against a decompression bomb (a tiny zip whose
# entries expand to gigabytes) OOMing the box before python-docx even finishes parsing.
_MAX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024


def _is_docx(data: bytes) -> bool:
    """A real .docx is a ZIP (PK magic bytes) containing word/document.xml. Reject decompression
    bombs by summing the central-directory uncompressed sizes (O(1) memory) before parsing."""
    if not data.startswith(b"PK\x03\x04"):
        return False
    try:
        with zipfile.ZipFile(BytesIO(data)) as zf:
            if "word/document.xml" not in zf.namelist():
                return False
            if sum(info.file_size for info in zf.infolist()) > _MAX_UNCOMPRESSED_BYTES:
                return False
        docx.Document(BytesIO(data))
    except Exception:
        return False
    return True


def _safe_filename(name: str, default: str) -> str:
    """Strip control/CR/LF chars (which break the Content-Disposition header) and cap to 255 to
    fit the DB column; fall back to `default` if nothing usable remains."""
    cleaned = "".join(c for c in name if c.isprintable()).strip()[:255]
    return cleaned or default


def _read_docx_upload(*, default_filename: str) -> tuple[bytes, str]:
    file = request.files.get("file")
    if file is None:
        abort(422, message="No file uploaded.")
    assert file is not None
    data = file.read()
    if not _is_docx(data):
        abort(422, message=_UPLOAD_MESSAGE)
    return data, _safe_filename(file.filename or default_filename, default_filename)


@blp.route("/resume")
class Resume(MethodView):
    @blp.doc(operationId="getResume")
    @blp.response(200, ResumeDocumentMetaSchema)
    @jwt_required()
    def get(self) -> ResumeDocument:
        row = db.session.query(ResumeDocument).filter_by(user_id=current_user_id()).one_or_none()
        if row is None:
            abort(404, message="No résumé uploaded yet.")
        assert row is not None
        return row

    @blp.doc(operationId="uploadResume", requestBody=_UPLOAD_REQUEST_BODY)
    @blp.response(200, ResumeDocumentMetaSchema)
    @jwt_required()
    def post(self) -> ResumeDocument:
        data, filename = _read_docx_upload(default_filename="resume.docx")
        user_id = current_user_id()
        existing = db.session.query(ResumeDocument).filter_by(user_id=user_id).one_or_none()
        if existing is not None:
            db.session.delete(existing)
            db.session.flush()
        row = ResumeDocument(user_id=user_id, filename=filename, docx=data)
        db.session.add(row)
        db.session.commit()
        return row


@blp.route("/resume/download")
class ResumeDownload(MethodView):
    @blp.doc(operationId="downloadResume", responses=_DOWNLOAD_RESPONSES)
    @jwt_required()
    def get(self) -> Response:
        row = db.session.query(ResumeDocument).filter_by(user_id=current_user_id()).one_or_none()
        if row is None:
            abort(404, message="No résumé uploaded yet.")
        assert row is not None
        return send_file(
            BytesIO(row.docx), mimetype=DOCX_MIME, as_attachment=True, download_name=row.filename
        )


@blp.route("/cover-letter-template")
class CoverLetterTemplateItem(MethodView):
    @blp.doc(operationId="getCoverLetterTemplate")
    @blp.response(200, CoverLetterTemplateMetaSchema)
    @jwt_required()
    def get(self) -> CoverLetterTemplate:
        row = (
            db.session.query(CoverLetterTemplate).filter_by(user_id=current_user_id()).one_or_none()
        )
        if row is None:
            abort(404, message="No cover-letter template uploaded yet.")
        assert row is not None
        return row

    @blp.doc(operationId="uploadCoverLetterTemplate", requestBody=_UPLOAD_REQUEST_BODY)
    @blp.response(200, CoverLetterTemplateMetaSchema)
    @jwt_required()
    def post(self) -> CoverLetterTemplate:
        data, _filename = _read_docx_upload(default_filename="cover-letter-template.docx")
        user_id = current_user_id()
        existing = db.session.query(CoverLetterTemplate).filter_by(user_id=user_id).one_or_none()
        if existing is not None:
            db.session.delete(existing)
            db.session.flush()
        row = CoverLetterTemplate(user_id=user_id, docx=data)
        db.session.add(row)
        db.session.commit()
        return row


@blp.route("/cover-letter-template/download")
class CoverLetterTemplateDownload(MethodView):
    @blp.doc(operationId="downloadCoverLetterTemplate", responses=_DOWNLOAD_RESPONSES)
    @jwt_required()
    def get(self) -> Response:
        row = (
            db.session.query(CoverLetterTemplate).filter_by(user_id=current_user_id()).one_or_none()
        )
        if row is None:
            abort(404, message="No cover-letter template uploaded yet.")
        assert row is not None
        return send_file(
            BytesIO(row.docx),
            mimetype=DOCX_MIME,
            as_attachment=True,
            download_name="cover-letter-template.docx",
        )
