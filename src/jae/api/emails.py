"""Emails API blueprint — the user's inbox of ingested EmailMessages: list (status filter),
detail (+ body), and the triage action (apply the proposed stage move, dismiss, or undo a
guardrail auto-close)."""

from datetime import UTC, datetime
from typing import Any, Protocol

from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint, abort

from jae.api.schemas.email import (
    EmailActionSchema,
    EmailDetailSchema,
    EmailsQuerySchema,
    EmailSummarySchema,
    EmailUnreadCountSchema,
)
from jae.core.models import Application, EmailMessage, Job, Stage, StageTransition
from jae.core.security import current_user_id
from jae.email_intake import pipeline
from jae.extensions import db

blp = Blueprint("Emails", __name__, url_prefix="/api/emails", description="Email inbox")


class _OwnedRow(Protocol):
    user_id: int


def _owned_or_404[T: _OwnedRow](model: type[T], row_id: int) -> T:
    row = db.session.get(model, row_id)
    if row is None or row.user_id != current_user_id():
        abort(404, message="Not found.")
    assert row is not None
    return row


def unread_email_count(user_id: int) -> int:
    """Count of emails still needing the user's action -- status new or classified.
    Shared by GET /api/emails/unread-count and GET /api/dashboard so the two never drift."""
    return (
        db.session.query(EmailMessage)
        .filter(EmailMessage.user_id == user_id, EmailMessage.status.in_(("new", "classified")))
        .count()
    )


def urgent_email_count(user_id: int) -> int:
    """Count of unread emails that need the user to act -- classified with a proposed action.
    proposed_action is set exactly when the intake guardrail flagged an interview/offer/
    request-info or a high-importance email, so this is the crisp 'requires action' set.
    Scalar predicate only (no JSON introspection) -- portable across SQLite/Postgres."""
    return (
        db.session.query(EmailMessage)
        .filter(
            EmailMessage.user_id == user_id,
            EmailMessage.status == "classified",
            EmailMessage.proposed_action.isnot(None),
        )
        .count()
    )


def _matched_application_summary(email: EmailMessage) -> dict[str, str] | None:
    if email.matched_application_id is None:
        return None
    application = db.session.get(Application, email.matched_application_id)
    if application is None:
        return None
    job = db.session.get(Job, application.job_id)
    if job is None:
        return None
    return {"company": job.company, "title": job.title}


def _serialize(email: EmailMessage, *, detail: bool = False) -> dict[str, Any]:
    item: dict[str, Any] = {
        "id": email.id,
        "from_addr": email.from_addr,
        "subject": email.subject,
        "received_at": email.received_at,
        "status": email.status,
        "classification": email.classification,
        "matched_application_id": email.matched_application_id,
        "matched_application": _matched_application_summary(email),
        "proposed_action": email.proposed_action,
        "auto_applied": email.auto_applied,
    }
    if detail:
        item["body_text"] = email.body_text
    return item


def _apply_proposed_action(email: EmailMessage) -> None:
    """Execute email.proposed_action: a move_stage proposal records a StageTransition on the
    matched application; a review proposal (or any other kind) has nothing further to do.
    Either way the email lands status=actioned."""
    proposed = email.proposed_action
    if not proposed:
        abort(422, message="No proposed action to apply.")
    assert proposed is not None

    if proposed.get("kind") == "move_stage":
        target_stage_id = proposed.get("target_stage_id")
        application = (
            db.session.get(Application, email.matched_application_id)
            if email.matched_application_id is not None
            else None
        )
        # Defense-in-depth: the matcher only ever matches within the email's own user_id, but
        # guard against ever moving another user's application even if that invariant were
        # somehow violated (e.g. by a future bug or direct data manipulation).
        if application is None or target_stage_id is None or application.user_id != email.user_id:
            abort(422, message="No matched application or target stage to apply.")
        assert application is not None
        stage = db.session.get(Stage, target_stage_id)
        if stage is None or stage.user_id != email.user_id:
            abort(422, message="Unknown target stage.")
        assert stage is not None

        old_stage_id = application.stage_id
        application.stage_id = stage.id
        application.stage_entered_at = datetime.now(UTC)
        db.session.add(
            StageTransition(
                application_id=application.id,
                from_stage_id=old_stage_id,
                to_stage_id=stage.id,
                note="Applied from email",
            )
        )

    email.status = "actioned"


@blp.route("")
class Emails(MethodView):
    @blp.doc(operationId="listEmails")
    @blp.arguments(EmailsQuerySchema, location="query")
    @blp.response(200, EmailSummarySchema(many=True))
    @jwt_required()
    def get(self, query_args: dict[str, Any]) -> list[dict[str, Any]]:
        query = db.session.query(EmailMessage).filter_by(user_id=current_user_id())
        if query_args["status"] != "all":
            query = query.filter(EmailMessage.status == query_args["status"])
        rows = query.order_by(EmailMessage.received_at.desc(), EmailMessage.id.desc()).all()
        return [_serialize(row) for row in rows]


@blp.route("/unread-count")
class EmailsUnreadCount(MethodView):
    """Count of emails still needing the user's action -- status new or classified, i.e. the
    untriaged rows in the /emails inbox. Backs the nav badge."""

    @blp.doc(operationId="getEmailsUnreadCount")
    @blp.response(200, EmailUnreadCountSchema)
    @jwt_required()
    def get(self) -> dict[str, Any]:
        user_id = current_user_id()
        return {"count": unread_email_count(user_id), "urgent": urgent_email_count(user_id)}


@blp.route("/<int:email_id>")
class EmailItem(MethodView):
    @blp.doc(operationId="getEmail")
    @blp.response(200, EmailDetailSchema)
    @jwt_required()
    def get(self, email_id: int) -> dict[str, Any]:
        return _serialize(_owned_or_404(EmailMessage, email_id), detail=True)

    @blp.doc(operationId="updateEmail")
    @blp.arguments(EmailActionSchema)
    @blp.response(200, EmailDetailSchema)
    @jwt_required()
    def patch(self, data: dict[str, Any], email_id: int) -> dict[str, Any]:
        email = _owned_or_404(EmailMessage, email_id)
        action = data["action"]
        if action == "dismiss":
            email.status = "dismissed"
        elif action == "undo":
            if not email.auto_applied:
                abort(422, message="Email was not auto-applied.")
            pipeline.undo_auto_apply(email)
        elif action == "apply":
            _apply_proposed_action(email)
        db.session.commit()
        return _serialize(email, detail=True)
