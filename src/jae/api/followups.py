"""Follow-ups API blueprint — list across the user's applications (status/due filters), manual
add on an application, single-item get, partial edit (drafts + done/dismiss), and delete."""

from datetime import UTC, datetime
from typing import Any, Protocol

from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint, abort

from jae.api.schemas.followups import (
    FollowUpCreateSchema,
    FollowUpPatchSchema,
    FollowUpSchema,
    FollowUpsQuerySchema,
)
from jae.core.models import Application, FollowUp, Job
from jae.core.security import current_user_id
from jae.extensions import db

blp = Blueprint("FollowUps", __name__, url_prefix="/api", description="Follow-ups")

_PATCH_FIELDS = ("title", "due_at", "draft_subject", "draft_body")


class _OwnedRow(Protocol):
    user_id: int


def _owned_or_404[T: _OwnedRow](model: type[T], row_id: int) -> T:
    row = db.session.get(model, row_id)
    if row is None or row.user_id != current_user_id():
        abort(404, message="Not found.")
    assert row is not None
    return row


def _aware(moment: datetime) -> datetime:
    """Tolerates naive datetimes read back from SQLite (mirrors applications.py's _days_since)."""
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def _follow_up_item(follow_up: FollowUp) -> dict[str, Any]:
    application = db.session.get(Application, follow_up.application_id)
    job = db.session.get(Job, application.job_id) if application is not None else None
    return {
        "id": follow_up.id,
        "application_id": follow_up.application_id,
        "kind": follow_up.kind,
        "title": follow_up.title,
        "due_at": follow_up.due_at,
        "status": follow_up.status,
        "draft_subject": follow_up.draft_subject,
        "draft_body": follow_up.draft_body,
        "drafted_at": follow_up.drafted_at,
        "application": {
            "company": job.company if job is not None else "",
            "title": job.title if job is not None else "",
        },
    }


@blp.route("/followups")
class FollowUps(MethodView):
    @blp.doc(operationId="listFollowUps")
    @blp.arguments(FollowUpsQuerySchema, location="query")
    @blp.response(200, FollowUpSchema(many=True))
    @jwt_required()
    def get(self, query_args: dict[str, Any]) -> list[dict[str, Any]]:
        status = query_args["status"]
        query = db.session.query(FollowUp).filter_by(user_id=current_user_id())
        if status != "all":
            query = query.filter(FollowUp.status == status)
        rows = query.all()
        if query_args["due"]:
            now = datetime.now(UTC)
            rows = [row for row in rows if _aware(row.due_at) <= now]
        rows.sort(key=lambda row: _aware(row.due_at))
        return [_follow_up_item(row) for row in rows]


@blp.route("/followups/<int:followup_id>")
class FollowUpItem(MethodView):
    @blp.doc(operationId="getFollowUp")
    @blp.response(200, FollowUpSchema)
    @jwt_required()
    def get(self, followup_id: int) -> dict[str, Any]:
        return _follow_up_item(_owned_or_404(FollowUp, followup_id))

    @blp.doc(operationId="updateFollowUp")
    @blp.arguments(FollowUpPatchSchema)
    @blp.response(200, FollowUpSchema)
    @jwt_required()
    def patch(self, data: dict[str, Any], followup_id: int) -> dict[str, Any]:
        item = _owned_or_404(FollowUp, followup_id)
        for field in _PATCH_FIELDS:
            if field in data:
                setattr(item, field, data[field])
        if "status" in data:
            item.status = data["status"]
            if data["status"] == "done":
                item.completed_at = datetime.now(UTC)
        db.session.commit()
        return _follow_up_item(item)

    @blp.doc(operationId="deleteFollowUp")
    @blp.response(204)
    @jwt_required()
    def delete(self, followup_id: int) -> None:
        db.session.delete(_owned_or_404(FollowUp, followup_id))
        db.session.commit()


@blp.route("/applications/<int:application_id>/followups")
class ApplicationFollowUps(MethodView):
    @blp.doc(operationId="createFollowUp")
    @blp.arguments(FollowUpCreateSchema)
    @blp.response(201, FollowUpSchema)
    @jwt_required()
    def post(self, data: dict[str, Any], application_id: int) -> dict[str, Any]:
        application = _owned_or_404(Application, application_id)
        item = FollowUp(
            user_id=current_user_id(),
            application_id=application.id,
            rule_id=None,
            kind=data["kind"],
            title=data["title"],
            due_at=data["due_at"],
            status="pending",
        )
        db.session.add(item)
        db.session.commit()
        return _follow_up_item(item)
