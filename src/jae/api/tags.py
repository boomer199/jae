"""Tags API blueprint — list/create the user's free-form tags, used by the pipeline board and
application detail. Reuses TagSchema; full tag CRUD also lives under /api/settings/tags."""

from typing import Any

from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint, abort
from sqlalchemy.exc import IntegrityError

from jae.api.schemas.settings import TagSchema
from jae.core.models import Tag
from jae.core.security import current_user_id
from jae.extensions import db

blp = Blueprint("Tags", __name__, url_prefix="/api/tags", description="Pipeline tags")


@blp.route("")
class Tags(MethodView):
    @blp.doc(operationId="listPipelineTags")
    @blp.response(200, TagSchema(many=True))
    @jwt_required()
    def get(self) -> list[Any]:
        return db.session.query(Tag).filter_by(user_id=current_user_id()).order_by(Tag.id).all()

    @blp.doc(operationId="createPipelineTag")
    @blp.arguments(TagSchema)
    @blp.response(201, TagSchema)
    @jwt_required()
    def post(self, data: dict[str, Any]) -> Tag:
        item = Tag(user_id=current_user_id(), **data)
        db.session.add(item)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            abort(409, message="Already exists.")
        return item
