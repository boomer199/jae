"""Source-suggestions API blueprint — users submit a source suggestion for the global catalog;
an admin reviews (pending/approve/reject); approval promotes it to a global JobSource picked up
by the next hourly crawl."""

from datetime import UTC, datetime
from typing import Any

from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint, abort

from jae.api.schemas.source_suggestions import (
    SourceSuggestionCreateSchema,
    SourceSuggestionRejectSchema,
    SourceSuggestionSchema,
)
from jae.core.models import JobSource, SourceSuggestion
from jae.core.security import current_user_id, current_user_is_admin
from jae.extensions import db
from jae.scraping import registry

blp = Blueprint(
    "SourceSuggestions",
    __name__,
    url_prefix="/api/source-suggestions",
    description="Moderated source-suggestion queue",
)


def _admin_or_403() -> None:
    if not current_user_is_admin():
        abort(403, message="Admin only.")


def _suggestion_or_404(suggestion_id: int) -> SourceSuggestion:
    row = db.session.get(SourceSuggestion, suggestion_id)
    if row is None:
        abort(404, message="Not found.")
    assert row is not None
    return row


@blp.route("")
class SourceSuggestions(MethodView):
    @blp.doc(operationId="listMySourceSuggestions")
    @blp.response(200, SourceSuggestionSchema(many=True))
    @jwt_required()
    def get(self) -> list[SourceSuggestion]:
        return (
            db.session.query(SourceSuggestion)
            .filter_by(user_id=current_user_id())
            .order_by(SourceSuggestion.created_at.desc())
            .all()
        )

    @blp.doc(operationId="createSourceSuggestion")
    @blp.arguments(SourceSuggestionCreateSchema)
    @blp.response(201, SourceSuggestionSchema)
    @jwt_required()
    def post(self, data: dict[str, Any]) -> SourceSuggestion:
        if data["source_type"] not in registry.all_types():
            abort(422, message=f"Unknown source_type: {data['source_type']!r}")

        existing_global = (
            db.session.query(JobSource)
            .filter_by(user_id=None, key=data["key"], source_type=data["source_type"])
            .first()
        )
        if existing_global is not None:
            abort(409, message="That source is already in the catalog.")

        existing_pending = (
            db.session.query(SourceSuggestion)
            .filter_by(
                user_id=current_user_id(),
                key=data["key"],
                source_type=data["source_type"],
                status="pending",
            )
            .first()
        )
        if existing_pending is not None:
            abort(409, message="You already have a pending suggestion for that source.")

        item = SourceSuggestion(
            user_id=current_user_id(),
            source_type=data["source_type"],
            key=data["key"],
            label=data["label"],
            config=data["config"],
            status="pending",
        )
        db.session.add(item)
        db.session.commit()
        return item


@blp.route("/pending")
class SourceSuggestionsPending(MethodView):
    @blp.doc(operationId="listPendingSourceSuggestions")
    @blp.response(200, SourceSuggestionSchema(many=True))
    @jwt_required()
    def get(self) -> list[SourceSuggestion]:
        _admin_or_403()
        return (
            db.session.query(SourceSuggestion)
            .filter_by(status="pending")
            .order_by(SourceSuggestion.created_at.desc())
            .all()
        )


@blp.route("/<int:suggestion_id>/approve")
class SourceSuggestionApprove(MethodView):
    @blp.doc(operationId="approveSourceSuggestion")
    @blp.response(200, SourceSuggestionSchema)
    @jwt_required()
    def post(self, suggestion_id: int) -> SourceSuggestion:
        _admin_or_403()
        item = _suggestion_or_404(suggestion_id)
        if item.status != "pending":
            abort(409, message="Suggestion is not pending.")

        existing_global = (
            db.session.query(JobSource)
            .filter_by(user_id=None, key=item.key, source_type=item.source_type)
            .first()
        )
        if existing_global is not None:
            abort(409, message="That source is already in the catalog.")

        source = JobSource(
            user_id=None,
            key=item.key,
            source_type=item.source_type,
            config=item.config,
            is_active=True,
        )
        db.session.add(source)
        db.session.flush()
        item.status = "approved"
        item.resulting_job_source_id = source.id
        item.reviewed_at = datetime.now(UTC)
        db.session.commit()
        return item


@blp.route("/<int:suggestion_id>/reject")
class SourceSuggestionReject(MethodView):
    @blp.doc(operationId="rejectSourceSuggestion")
    @blp.arguments(SourceSuggestionRejectSchema)
    @blp.response(200, SourceSuggestionSchema)
    @jwt_required()
    def post(self, data: dict[str, Any], suggestion_id: int) -> SourceSuggestion:
        _admin_or_403()
        item = _suggestion_or_404(suggestion_id)
        if item.status != "pending":
            abort(409, message="Suggestion is not pending.")
        item.status = "rejected"
        item.note = data["note"]
        item.reviewed_at = datetime.now(UTC)
        db.session.commit()
        return item
