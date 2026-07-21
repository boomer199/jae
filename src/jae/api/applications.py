"""Applications API blueprint — board list, detail (notes/transitions/full job), stage moves,
tag add/remove, and notes; all ownership-checked (`_owned_or_404`) like sources.py/jobs.py."""

from datetime import UTC, datetime
from typing import Any, Protocol

import structlog
from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint, abort
from sqlalchemy.exc import IntegrityError

from jae.api.schemas.pipeline import (
    ApplicationDetailSchema,
    ApplicationListItemSchema,
    ApplicationNoteSchema,
    ApplicationTagAddSchema,
    NoteCreateSchema,
    StageMoveSchema,
)
from jae.api.schemas.settings import TagSchema
from jae.core.models import Application, ApplicationTag, Job, Note, Stage, StageTransition, Tag
from jae.core.security import current_user_id
from jae.extensions import db
from jae.followups.rules import apply_rules_on_stage_entry

blp = Blueprint(
    "Applications", __name__, url_prefix="/api/applications", description="Pipeline applications"
)

_logger = structlog.get_logger("jae.followups")


class _OwnedRow(Protocol):
    user_id: int


def _owned_or_404[T: _OwnedRow](model: type[T], row_id: int) -> T:
    row = db.session.get(model, row_id)
    if row is None or row.user_id != current_user_id():
        abort(404, message="Not found.")
    assert row is not None
    return row


def _commit_or_ignore_duplicate() -> None:
    """Commit, or on a racing duplicate insert (unique/PK constraint), roll back and treat
    it as already-added — mirrors `settings_config._commit_or_409` but returns success
    instead of 409, since the desired end state (the row exists) was already reached."""
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()


def _days_since(moment: datetime) -> int:
    """Days between `moment` and now, tolerating naive datetimes read back from SQLite."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return (datetime.now(UTC) - moment).days


def _application_tags(application_id: int) -> list[Tag]:
    return (
        db.session.query(Tag)
        .join(ApplicationTag, ApplicationTag.tag_id == Tag.id)
        .filter(ApplicationTag.application_id == application_id)
        .order_by(Tag.id)
        .all()
    )


def _list_item(application: Application) -> dict[str, Any]:
    return {
        "id": application.id,
        "stage": db.session.get(Stage, application.stage_id),
        "days_in_stage": _days_since(application.stage_entered_at),
        "tags": _application_tags(application.id),
        "job": db.session.get(Job, application.job_id),
    }


def _detail(application: Application) -> dict[str, Any]:
    item = _list_item(application)
    notes = (
        db.session.query(Note)
        .filter_by(application_id=application.id)
        .order_by(Note.id.desc())
        .all()
    )
    transitions = (
        db.session.query(StageTransition)
        .filter_by(application_id=application.id)
        .order_by(StageTransition.id)
        .all()
    )
    item["notes"] = notes
    item["transitions"] = transitions
    return item


@blp.route("")
class Applications(MethodView):
    @blp.doc(operationId="listApplications")
    @blp.response(200, ApplicationListItemSchema(many=True))
    @jwt_required()
    def get(self) -> list[dict[str, Any]]:
        rows = (
            db.session.query(Application)
            .filter_by(user_id=current_user_id())
            .order_by(Application.id)
            .all()
        )
        return [_list_item(row) for row in rows]


@blp.route("/<int:application_id>")
class ApplicationItem(MethodView):
    @blp.doc(operationId="getApplication")
    @blp.response(200, ApplicationDetailSchema)
    @jwt_required()
    def get(self, application_id: int) -> dict[str, Any]:
        return _detail(_owned_or_404(Application, application_id))


@blp.route("/<int:application_id>/stage")
class ApplicationStage(MethodView):
    @blp.doc(operationId="moveApplicationStage")
    @blp.arguments(StageMoveSchema)
    @blp.response(200, ApplicationDetailSchema)
    @jwt_required()
    def patch(self, data: dict[str, Any], application_id: int) -> dict[str, Any]:
        application = _owned_or_404(Application, application_id)
        stage = db.session.get(Stage, data["stage_id"])
        if stage is None or stage.user_id != current_user_id():
            abort(422, message="Unknown stage_id.")
        assert stage is not None

        old_stage_id = application.stage_id
        application.stage_id = stage.id
        application.stage_entered_at = datetime.now(UTC)
        db.session.add(
            StageTransition(
                application_id=application.id,
                from_stage_id=old_stage_id,
                to_stage_id=stage.id,
                note=data["note"],
            )
        )
        db.session.commit()

        try:
            apply_rules_on_stage_entry(application, stage.id)
        except Exception:
            db.session.rollback()
            _logger.exception(
                "follow-up rule engine failed on stage entry",
                application_id=application.id,
                stage_id=stage.id,
            )

        return _detail(application)


@blp.route("/<int:application_id>/tags")
class ApplicationTags(MethodView):
    @blp.doc(operationId="addApplicationTag")
    @blp.arguments(ApplicationTagAddSchema)
    @blp.response(200, TagSchema(many=True))
    @jwt_required()
    def post(self, data: dict[str, Any], application_id: int) -> list[Tag]:
        application = _owned_or_404(Application, application_id)
        tag = _owned_or_404(Tag, data["tag_id"])
        link = db.session.get(ApplicationTag, (application.id, tag.id))
        if link is None:
            db.session.add(ApplicationTag(application_id=application.id, tag_id=tag.id))
            _commit_or_ignore_duplicate()
        return _application_tags(application.id)


@blp.route("/<int:application_id>/tags/<int:tag_id>")
class ApplicationTagItem(MethodView):
    @blp.doc(operationId="removeApplicationTag")
    @blp.response(204)
    @jwt_required()
    def delete(self, application_id: int, tag_id: int) -> None:
        application = _owned_or_404(Application, application_id)
        link = db.session.get(ApplicationTag, (application.id, tag_id))
        if link is not None:
            db.session.delete(link)
            db.session.commit()


@blp.route("/<int:application_id>/notes")
class ApplicationNotes(MethodView):
    @blp.doc(operationId="addApplicationNote")
    @blp.arguments(NoteCreateSchema)
    @blp.response(201, ApplicationNoteSchema)
    @jwt_required()
    def post(self, data: dict[str, Any], application_id: int) -> Note:
        application = _owned_or_404(Application, application_id)
        note = Note(application_id=application.id, body=data["body"])
        db.session.add(note)
        db.session.commit()
        return note
