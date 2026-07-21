"""Triage API blueprint — Track creates an Application at the first open stage (idempotent,
including under a racing duplicate insert); Reject flips Job.review_status. Both 404 on
another user's job."""

from typing import Protocol

from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint, abort
from sqlalchemy.exc import IntegrityError

from jae.api.schemas.discovery import JobDetailSchema
from jae.api.schemas.pipeline import ApplicationSchema
from jae.core.models import Application, Job, StageTransition
from jae.core.security import current_user_id
from jae.extensions import db
from jae.pipeline.stages import first_open_stage

blp = Blueprint("Triage", __name__, url_prefix="/api/jobs", description="Job triage: track/reject")


class _OwnedRow(Protocol):
    user_id: int


def _owned_or_404[T: _OwnedRow](model: type[T], row_id: int) -> T:
    row = db.session.get(model, row_id)
    if row is None or row.user_id != current_user_id():
        abort(404, message="Not found.")
    assert row is not None
    return row


@blp.route("/<int:job_id>/track")
class TrackJob(MethodView):
    @blp.doc(operationId="trackJob")
    @blp.response(200, ApplicationSchema)
    @jwt_required()
    def post(self, job_id: int) -> Application:
        job = _owned_or_404(Job, job_id)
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
        job.review_status = "tracked"
        db.session.commit()
        return application


@blp.route("/<int:job_id>/reject")
class RejectJob(MethodView):
    @blp.doc(operationId="rejectJob")
    @blp.response(200, JobDetailSchema)
    @jwt_required()
    def post(self, job_id: int) -> Job:
        job = _owned_or_404(Job, job_id)
        job.review_status = "rejected"
        db.session.commit()
        return job
