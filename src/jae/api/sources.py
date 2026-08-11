"""Sources API blueprint — read-only list of the global JobSource catalog.

Sources are now a fixed global catalog seeded at deploy time (always user_id=NULL); no user
ever adds, edits, deletes, or toggles a source, so this blueprint exposes GET only.
"""

from typing import Any

from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint

from jae.api.schemas.discovery import SourceSchema
from jae.core.models import ImportRunSource, JobSource
from jae.extensions import db

blp = Blueprint("Sources", __name__, url_prefix="/api/sources", description="Discovery sources")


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
        rows = (
            db.session.query(JobSource)
            .filter(JobSource.user_id.is_(None))
            .order_by(JobSource.source_type, JobSource.key)
            .all()
        )
        return [_serialize(row) for row in rows]
