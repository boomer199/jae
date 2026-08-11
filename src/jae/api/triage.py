"""Triage API blueprint — Track creates an Application at the first open stage (idempotent,
including under a racing duplicate insert) and marks this user's overlay row tracked; Reject
marks the overlay rejected. Jobs are shared catalog rows (no owner), so both act on any valid
job id, scoped by user only through the job_user_state overlay they write."""

from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint, abort
from sqlalchemy.exc import IntegrityError

from jae.api.jobs import job_detail_payload
from jae.api.schemas.discovery import JobDetailSchema
from jae.api.schemas.pipeline import ApplicationSchema
from jae.core.models import Application, Job, StageTransition
from jae.core.security import current_user_id
from jae.extensions import db
from jae.jobs.overlay import get_or_create_job_user_state
from jae.pipeline.stages import first_open_stage

blp = Blueprint("Triage", __name__, url_prefix="/api/jobs", description="Job triage: track/reject")


def _job_or_404(job_id: int) -> Job:
    job = db.session.get(Job, job_id)
    if job is None:
        abort(404, message="Not found.")
    assert job is not None
    return job


@blp.route("/<int:job_id>/track")
class TrackJob(MethodView):
    @blp.doc(operationId="trackJob")
    @blp.response(200, ApplicationSchema)
    @jwt_required()
    def post(self, job_id: int) -> Application:
        job = _job_or_404(job_id)
        uid = current_user_id()
        existing = db.session.query(Application).filter_by(user_id=uid, job_id=job.id).one_or_none()
        if existing is not None:
            return existing

        stage = first_open_stage(uid)
        application = Application(user_id=uid, job_id=job.id, stage_id=stage.id)
        db.session.add(application)
        try:
            db.session.flush()
        except IntegrityError:
            # Another request won the race and inserted this (user_id, job_id) first.
            db.session.rollback()
            return db.session.query(Application).filter_by(user_id=uid, job_id=job.id).one()

        db.session.add(
            StageTransition(application_id=application.id, from_stage_id=None, to_stage_id=stage.id)
        )
        state = get_or_create_job_user_state(uid, job.id)
        state.review_status = "tracked"
        db.session.commit()
        return application


@blp.route("/<int:job_id>/reject")
class RejectJob(MethodView):
    @blp.doc(operationId="rejectJob")
    @blp.response(200, JobDetailSchema)
    @jwt_required()
    def post(self, job_id: int) -> dict[str, object]:
        job = _job_or_404(job_id)
        state = get_or_create_job_user_state(current_user_id(), job.id)
        state.review_status = "rejected"
        db.session.commit()
        return job_detail_payload(job, state)
