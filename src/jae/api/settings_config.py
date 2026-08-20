"""Settings-config API blueprint — CRUD for writing samples, role types, stages, and tags.

All rows are user-scoped; `_owned_or_404` enforces per-user ownership on every lookup.
"""

import re
from typing import Any, Protocol

from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint, abort
from sqlalchemy.exc import IntegrityError

from jae.api.schemas.settings import (
    CoverLetterImportSchema,
    RoleTypePatchSchema,
    RoleTypeSchema,
    StageOrderSchema,
    StagePatchSchema,
    StageSchema,
    TagPatchSchema,
    TagSchema,
    WritingSampleSchema,
)
from jae.core.models import (
    Application,
    ApplicationTag,
    FollowUpRule,
    RoleType,
    Stage,
    Tag,
    WritingSample,
)
from jae.core.security import current_user_id
from jae.extensions import db
from jae.pipeline.stages import get_or_create_default_stages

blp = Blueprint("SettingsConfig", __name__, url_prefix="/api/settings", description="Config")


class _OwnedRow(Protocol):
    user_id: int


def _owned_or_404[T: _OwnedRow](model: type[T], row_id: int) -> T:
    row = db.session.get(model, row_id)
    if row is None or row.user_id != current_user_id():
        abort(404, message="Not found.")
    assert row is not None
    return row


def _commit_or_409() -> None:
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        abort(409, message="Already exists.")


# A line that is only dashes (three or more), optionally padded with spaces/tabs — the delimiter
# a user types between pasted cover letters in the first-run setup flow.
_COVER_LETTER_DELIMITER = re.compile(r"(?m)^[ \t]*-{3,}[ \t]*$")


def split_cover_letters(text: str) -> list[str]:
    """Split a pasted blob into individual cover letters on a `---`-only line; trims each chunk
    and drops empties, so leading/trailing/duplicate delimiters never yield blank samples."""
    return [chunk for part in _COVER_LETTER_DELIMITER.split(text) if (chunk := part.strip())]


@blp.route("/writing-samples")
class WritingSamples(MethodView):
    @blp.doc(operationId="listWritingSamples")
    @blp.response(200, WritingSampleSchema(many=True))
    @jwt_required()
    def get(self) -> list[Any]:
        return (
            db.session.query(WritingSample)
            .filter_by(user_id=current_user_id())
            .order_by(WritingSample.id)
            .all()
        )

    @blp.doc(operationId="createWritingSample")
    @blp.arguments(WritingSampleSchema)
    @blp.response(201, WritingSampleSchema)
    @jwt_required()
    def post(self, data: dict[str, Any]) -> WritingSample:
        item = WritingSample(user_id=current_user_id(), **data)
        db.session.add(item)
        _commit_or_409()
        return item


@blp.route("/writing-samples/<int:item_id>")
class WritingSampleItem(MethodView):
    @blp.doc(operationId="updateWritingSample")
    @blp.arguments(WritingSampleSchema)
    @blp.response(200, WritingSampleSchema)
    @jwt_required()
    def put(self, data: dict[str, Any], item_id: int) -> WritingSample:
        item = _owned_or_404(WritingSample, item_id)
        item.kind, item.title, item.body = data["kind"], data["title"], data["body"]
        _commit_or_409()
        return item

    @blp.doc(operationId="deleteWritingSample")
    @blp.response(204)
    @jwt_required()
    def delete(self, item_id: int) -> None:
        db.session.delete(_owned_or_404(WritingSample, item_id))
        _commit_or_409()


@blp.route("/writing-samples/import-cover-letters")
class WritingSamplesCoverLetterImport(MethodView):
    @blp.doc(operationId="importCoverLetters")
    @blp.arguments(CoverLetterImportSchema)
    @blp.response(201, WritingSampleSchema(many=True))
    @jwt_required()
    def post(self, data: dict[str, Any]) -> list[WritingSample]:
        """Bulk-create one cover_letter WritingSample per `---`-separated chunk (setup flow)."""
        user_id = current_user_id()
        created: list[WritingSample] = []
        for index, body in enumerate(split_cover_letters(data["text"]), start=1):
            sample = WritingSample(
                user_id=user_id, kind="cover_letter", title=f"Cover letter {index}", body=body
            )
            db.session.add(sample)
            created.append(sample)
        db.session.commit()
        return created


@blp.route("/role-types")
class RoleTypes(MethodView):
    @blp.doc(operationId="listRoleTypes")
    @blp.response(200, RoleTypeSchema(many=True))
    @jwt_required()
    def get(self) -> list[Any]:
        return (
            db.session.query(RoleType)
            .filter_by(user_id=current_user_id())
            .order_by(RoleType.id)
            .all()
        )

    @blp.doc(operationId="createRoleType")
    @blp.arguments(RoleTypeSchema)
    @blp.response(201, RoleTypeSchema)
    @jwt_required()
    def post(self, data: dict[str, Any]) -> RoleType:
        item = RoleType(user_id=current_user_id(), **data)
        db.session.add(item)
        _commit_or_409()
        return item


@blp.route("/role-types/<int:item_id>")
class RoleTypeItem(MethodView):
    @blp.doc(operationId="updateRoleType")
    @blp.arguments(RoleTypePatchSchema)
    @blp.response(200, RoleTypeSchema)
    @jwt_required()
    def put(self, data: dict[str, Any], item_id: int) -> RoleType:
        item = _owned_or_404(RoleType, item_id)
        if "display_name" in data:
            item.display_name = data["display_name"]
        if "is_active" in data:
            item.is_active = data["is_active"]
        _commit_or_409()
        return item

    @blp.doc(operationId="deleteRoleType")
    @blp.response(204)
    @jwt_required()
    def delete(self, item_id: int) -> None:
        db.session.delete(_owned_or_404(RoleType, item_id))
        _commit_or_409()


@blp.route("/stages")
class Stages(MethodView):
    @blp.doc(operationId="listStages")
    @blp.response(200, StageSchema(many=True))
    @jwt_required()
    def get(self) -> list[Any]:
        return get_or_create_default_stages(current_user_id())

    @blp.doc(operationId="createStage")
    @blp.arguments(StageSchema)
    @blp.response(201, StageSchema)
    @jwt_required()
    def post(self, data: dict[str, Any]) -> Stage:
        count = db.session.query(Stage).filter_by(user_id=current_user_id()).count()
        item = Stage(user_id=current_user_id(), order=count, **data)
        db.session.add(item)
        _commit_or_409()
        return item


@blp.route("/stages/order")
class StageOrder(MethodView):
    @blp.doc(operationId="reorderStages")
    @blp.arguments(StageOrderSchema)
    @blp.response(200, StageSchema(many=True))
    @jwt_required()
    def put(self, data: dict[str, Any]) -> list[Any]:
        for index, stage_id in enumerate(data["ordered_ids"]):
            _owned_or_404(Stage, stage_id).order = index
        _commit_or_409()
        return (
            db.session.query(Stage).filter_by(user_id=current_user_id()).order_by(Stage.order).all()
        )


@blp.route("/stages/<int:item_id>")
class StageItem(MethodView):
    @blp.doc(operationId="updateStage")
    @blp.arguments(StagePatchSchema)
    @blp.response(200, StageSchema)
    @jwt_required()
    def put(self, data: dict[str, Any], item_id: int) -> Stage:
        item = _owned_or_404(Stage, item_id)
        if "display_name" in data:
            item.display_name = data["display_name"]
        _commit_or_409()
        return item

    @blp.doc(operationId="deleteStage")
    @blp.response(204)
    @jwt_required()
    def delete(self, item_id: int) -> None:
        stage = _owned_or_404(Stage, item_id)
        in_use = db.session.query(Application).filter_by(stage_id=item_id).count()
        if in_use:
            abort(409, message=f"Stage in use by {in_use} application(s); move them first.")
        if db.session.query(FollowUpRule).filter_by(trigger_stage_id=item_id).count():
            abort(409, message="Stage in use by a follow-up rule; update or delete it first.")
        db.session.delete(stage)
        _commit_or_409()


@blp.route("/tags")
class Tags(MethodView):
    @blp.doc(operationId="listTags")
    @blp.response(200, TagSchema(many=True))
    @jwt_required()
    def get(self) -> list[Any]:
        return db.session.query(Tag).filter_by(user_id=current_user_id()).order_by(Tag.id).all()

    @blp.doc(operationId="createTag")
    @blp.arguments(TagSchema)
    @blp.response(201, TagSchema)
    @jwt_required()
    def post(self, data: dict[str, Any]) -> Tag:
        item = Tag(user_id=current_user_id(), **data)
        db.session.add(item)
        _commit_or_409()
        return item


@blp.route("/tags/<int:item_id>")
class TagItem(MethodView):
    @blp.doc(operationId="updateTag")
    @blp.arguments(TagPatchSchema)
    @blp.response(200, TagSchema)
    @jwt_required()
    def put(self, data: dict[str, Any], item_id: int) -> Tag:
        item = _owned_or_404(Tag, item_id)
        if "name" in data:
            item.name = data["name"]
        if "color" in data:
            item.color = data["color"]
        _commit_or_409()
        return item

    @blp.doc(operationId="deleteTag")
    @blp.response(204)
    @jwt_required()
    def delete(self, item_id: int) -> None:
        tag = _owned_or_404(Tag, item_id)
        in_use = db.session.query(ApplicationTag).filter_by(tag_id=item_id).count()
        if in_use:
            abort(
                409, message=f"Tag applied to {in_use} application(s); remove it from them first."
            )
        db.session.delete(tag)
        _commit_or_409()
