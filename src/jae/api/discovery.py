"""Discovery API blueprint — trigger a background run and poll its progress/history.

start_run/progress are imported at module scope from jae.scraping.background so tests can
monkeypatch jae.api.discovery.start_run / jae.api.discovery.progress directly.
"""

from typing import Any

from flask import current_app
from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint, abort

from jae.api.schemas.discovery import ImportRunSchema, RunProgressSchema, RunTokenSchema
from jae.core.models import ImportRun, ImportRunSource, JobSource
from jae.core.security import current_user_id
from jae.extensions import db
from jae.scoring import background as scoring_background
from jae.scraping.background import AlreadyRunningError, progress, start_run

blp = Blueprint("Discovery", __name__, url_prefix="/api/discovery", description="Discovery runs")


def _serialize_run(run: ImportRun) -> dict[str, Any]:
    stats = (
        db.session.query(ImportRunSource, JobSource)
        .join(JobSource, ImportRunSource.job_source_id == JobSource.id)
        .filter(ImportRunSource.import_run_id == run.id)
        .all()
    )
    return {
        "id": run.id,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "status": run.status,
        "sources": [
            {
                "job_source_id": stat.job_source_id,
                "key": src.key,
                "source_type": src.source_type,
                "fetched": stat.fetched,
                "added": stat.added,
                "duplicates": stat.duplicates,
                "errors": stat.errors,
            }
            for stat, src in stats
        ],
    }


@blp.route("/run")
class Run(MethodView):
    @blp.doc(operationId="startDiscoveryRun")
    @blp.response(200, RunTokenSchema)
    @jwt_required()
    def post(self) -> dict[str, Any]:
        user_id = current_user_id()
        # Consult the same per-user run guard the scheduler's scheduled batch holds for its
        # whole duration (discovery + budget-gated AI) -- without this, a manual discovery run
        # could race a scheduled batch's own discovery phase (two SQLite writers). This is just
        # a fast-path short-circuit; start_run itself also atomically acquires the guard, which
        # is what actually closes the race between this check and the thread starting.
        with scoring_background._RUNNING_USERS_LOCK:
            if user_id in scoring_background._RUNNING_USERS:
                abort(409, message="A run is already in progress.")
        try:
            token = start_run(current_app._get_current_object(), user_id)  # type: ignore[attr-defined]
        except AlreadyRunningError:
            abort(409, message="A run is already in progress.")
        return {"token": token}


@blp.route("/runs")
class Runs(MethodView):
    @blp.doc(operationId="listDiscoveryRuns")
    @blp.response(200, ImportRunSchema(many=True))
    @jwt_required()
    def get(self) -> list[dict[str, Any]]:
        runs = (
            db.session.query(ImportRun)
            .filter_by(user_id=current_user_id())
            .order_by(ImportRun.started_at.desc())
            .limit(20)
            .all()
        )
        return [_serialize_run(r) for r in runs]


@blp.route("/runs/<string:token>")
class RunProgress(MethodView):
    @blp.doc(operationId="getDiscoveryRunProgress")
    @blp.response(200, RunProgressSchema)
    @jwt_required()
    def get(self, token: str) -> dict[str, Any]:
        state = progress(token)
        if state is None:
            abort(404, message="Unknown run token.")
        assert state is not None
        return state
