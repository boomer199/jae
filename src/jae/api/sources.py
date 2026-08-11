"""Sources API blueprint — list global+own JobSources, add/update/delete/toggle own ones.

Global (user_id NULL) rows are visible to everyone but mutable by no one; _owned_or_404
restricts PUT/DELETE to a user's own rows, matching the Phase-1 settings_config pattern.
"""

from typing import Any, Protocol

from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint, abort
from sqlalchemy.exc import IntegrityError

from jae.api.schemas.discovery import SourceActiveSchema, SourceSchema, SourceUpdateSchema
from jae.core.models import ImportRunSource, JobSource
from jae.core.security import current_user_id
from jae.extensions import db
from jae.scraping import registry

blp = Blueprint("Sources", __name__, url_prefix="/api/sources", description="Discovery sources")


class _OwnedRow(Protocol):
    user_id: int | None


def _owned_or_404[T: _OwnedRow](model: type[T], row_id: int) -> T:
    row = db.session.get(model, row_id)
    if row is None or row.user_id != current_user_id():
        abort(404, message="Not found.")
    assert row is not None
    return row


def _latest_stat(source_id: int) -> dict[str, int] | None:
    # Discovery is global now (ImportRun carries no user_id), so per-source stats are global too
    # -- every user sees the same latest yield for a catalog source.
    stat = (
        db.session.query(ImportRunSource)
        .filter(ImportRunSource.job_source_id == source_id)
        .order_by(ImportRunSource.id.desc())
        .first()
    )
    if stat is None:
        return None
    return {
        "fetched": stat.fetched,
        "added": stat.added,
        "duplicates": stat.duplicates,
        "errors": stat.errors,
    }


def _serialize(source: JobSource) -> dict[str, Any]:
    return {
        "id": source.id,
        "key": source.key,
        "source_type": source.source_type,
        "config": source.config,
        "is_active": source.is_active,
        "last_run_at": source.last_run_at,
        "last_status": source.last_status,
        "latest": _latest_stat(source.id),
        "is_global": source.user_id is None,
    }


@blp.route("")
class Sources(MethodView):
    @blp.doc(operationId="listSources")
    @blp.response(200, SourceSchema(many=True))
    @jwt_required()
    def get(self) -> list[dict[str, Any]]:
        uid = current_user_id()
        rows = (
            db.session.query(JobSource)
            .filter((JobSource.user_id.is_(None)) | (JobSource.user_id == uid))
            .order_by(JobSource.source_type, JobSource.key)
            .all()
        )
        return [_serialize(row) for row in rows]

    @blp.doc(operationId="createSource")
    @blp.arguments(SourceSchema)
    @blp.response(201, SourceSchema)
    @jwt_required()
    def post(self, data: dict[str, Any]) -> dict[str, Any]:
        if data["source_type"] not in registry.all_types():
            abort(422, message=f"Unknown source_type: {data['source_type']!r}")
        item = JobSource(user_id=current_user_id(), **data)
        db.session.add(item)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            abort(409, message="Already exists.")
        return _serialize(item)


@blp.route("/<int:source_id>")
class SourceItem(MethodView):
    @blp.doc(operationId="updateSource")
    @blp.arguments(SourceUpdateSchema)
    @blp.response(200, SourceSchema)
    @jwt_required()
    def put(self, data: dict[str, Any], source_id: int) -> dict[str, Any]:
        item = _owned_or_404(JobSource, source_id)
        if "key" in data:
            item.key = data["key"]
        if "config" in data:
            item.config = data["config"]
        db.session.commit()
        return _serialize(item)

    @blp.doc(operationId="deleteSource")
    @blp.response(204)
    @jwt_required()
    def delete(self, source_id: int) -> None:
        db.session.delete(_owned_or_404(JobSource, source_id))
        db.session.commit()


@blp.route("/<int:source_id>/active")
class SourceActive(MethodView):
    @blp.doc(operationId="setSourceActive")
    @blp.arguments(SourceActiveSchema)
    @blp.response(200, SourceSchema)
    @jwt_required()
    def put(self, data: dict[str, Any], source_id: int) -> dict[str, Any]:
        item = _owned_or_404(JobSource, source_id)
        item.is_active = data["is_active"]
        db.session.commit()
        return _serialize(item)
