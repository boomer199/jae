"""Materials API blueprint -- upload/download the user's base résumé and cover-letter
template DOCX (one row each, upload replaces), the gated AI generation estimate/run/progress
endpoints, and the per-application prepared-materials list + download (Task 7); the first
file-upload/download endpoints in the codebase, establishing the multipart-in / binary-out
pattern."""

import zipfile
from io import BytesIO
from typing import Any, Protocol

import docx
from flask import Response, current_app, request, send_file
from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint, abort

from jae.api.schemas.materials import (
    CoverLetterTemplateMetaSchema,
    MaterialsDownloadQuerySchema,
    MaterialsEstimateQuerySchema,
    MaterialsEstimateSchema,
    MaterialsRunProgressSchema,
    MaterialsRunRequestSchema,
    MaterialsRunTokenSchema,
    PreparedMaterialSchema,
    ResumeDocumentMetaSchema,
)
from jae.core.models import (
    Application,
    CoverLetterTemplate,
    PreparedMaterial,
    ResumeDocument,
    UserSettings,
)
from jae.core.security import current_user_id
from jae.extensions import db
from jae.materials import background as materials_background
from jae.materials import estimate as materials_estimate

blp = Blueprint(
    "Materials",
    __name__,
    url_prefix="/api/materials",
    description="Base résumé + cover-letter-template files, AI generation estimate/run",
)

# A separate Blueprint (same file, mirrors jobs.py/triage.py and settings_core.py/
# settings_config.py sharing a URL namespace across two blueprint objects) for the
# application-scoped run + list endpoints, which live under /api/applications rather than
# /api/materials.
applications_blp = Blueprint(
    "ApplicationMaterials",
    __name__,
    url_prefix="/api/applications",
    description="Per-application prepared materials",
)

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
PDF_MIME = "application/pdf"
_UPLOAD_MESSAGE = "Upload a .docx so we can keep your formatting identical"


class _OwnedRow(Protocol):
    user_id: int


def _owned_or_404[T: _OwnedRow](model: type[T], row_id: int) -> T:
    row = db.session.get(model, row_id)
    if row is None or row.user_id != current_user_id():
        abort(404, message="Not found.")
    assert row is not None
    return row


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


_MATERIAL_DOWNLOAD_RESPONSES = {
    200: {
        "description": "The rendered material (PDF or DOCX, per ?format=).",
        "content": {
            PDF_MIME: {"schema": {"type": "string", "format": "binary"}},
            DOCX_MIME: {"schema": {"type": "string", "format": "binary"}},
        },
    }
}


@blp.route("/estimate")
class MaterialsEstimate(MethodView):
    @blp.doc(operationId="getMaterialsEstimate")
    @blp.arguments(MaterialsEstimateQuerySchema, location="query")
    @blp.response(200, MaterialsEstimateSchema)
    @jwt_required()
    def get(self, query_args: dict[str, Any]) -> dict[str, Any]:
        return materials_estimate.estimate_material(current_user_id(), query_args["kind"])


@blp.route("/run/<string:token>")
class MaterialsRunProgress(MethodView):
    @blp.doc(operationId="getMaterialsRunProgress")
    @blp.response(200, MaterialsRunProgressSchema)
    @jwt_required()
    def get(self, token: str) -> dict[str, Any]:
        state = materials_background.progress(token, user_id=current_user_id())
        if state is None:
            abort(404, message="Unknown run token.")
        assert state is not None
        return state


@blp.route("/<int:material_id>/download")
class MaterialDownload(MethodView):
    @blp.doc(operationId="downloadMaterial", responses=_MATERIAL_DOWNLOAD_RESPONSES)
    @blp.arguments(MaterialsDownloadQuerySchema, location="query")
    @jwt_required()
    def get(self, query_args: dict[str, Any], material_id: int) -> Response:
        material = _owned_or_404(PreparedMaterial, material_id)
        fmt = query_args["format"]
        data = material.pdf if fmt == "pdf" else material.docx
        if data is None:
            abort(404, message=f"No {fmt} rendered for this material.")
        assert data is not None
        mimetype = PDF_MIME if fmt == "pdf" else DOCX_MIME
        return send_file(
            BytesIO(data),
            mimetype=mimetype,
            as_attachment=True,
            download_name=f"{material.kind}-{material.id}.{fmt}",
        )


@applications_blp.route("/<int:application_id>/materials/run")
class ApplicationMaterialsRun(MethodView):
    @applications_blp.doc(operationId="runMaterials")
    @applications_blp.arguments(MaterialsRunRequestSchema)
    @applications_blp.response(202, MaterialsRunTokenSchema)
    @jwt_required()
    def post(self, data: dict[str, Any], application_id: int) -> dict[str, Any]:
        uid = current_user_id()
        _owned_or_404(Application, application_id)
        kind = data["kind"]

        settings = db.session.query(UserSettings).filter_by(user_id=uid).one_or_none()
        if settings is None or not settings.anthropic_api_key_encrypted:
            abort(422, message="Add your Anthropic key in Settings.")
        if kind == "tailored_resume":
            has_resume = db.session.query(ResumeDocument).filter_by(user_id=uid).count() > 0
            if not has_resume:
                abort(422, message="Upload a base résumé first.")

        try:
            token = materials_background.start_run(
                current_app._get_current_object(),  # type: ignore[attr-defined]
                uid,
                application_id,
                kind,
                question=data.get("question"),
            )
        except materials_background.AlreadyRunningError as exc:
            abort(409, message=str(exc))
        return {"token": token}


@applications_blp.route("/<int:application_id>/materials")
class ApplicationMaterialsList(MethodView):
    @applications_blp.doc(operationId="listApplicationMaterials")
    @applications_blp.response(200, PreparedMaterialSchema(many=True))
    @jwt_required()
    def get(self, application_id: int) -> list[PreparedMaterial]:
        application = _owned_or_404(Application, application_id)
        return (
            db.session.query(PreparedMaterial)
            .filter_by(user_id=current_user_id(), application_id=application.id)
            .order_by(PreparedMaterial.generated_at.desc(), PreparedMaterial.id.desc())
            .all()
        )
