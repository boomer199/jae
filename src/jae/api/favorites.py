"""Favorites API blueprint — star/unstar companies; job_source_id (when given) must be a
global or the user's own JobSource (422 otherwise); (user, company) is unique (409 on dup)."""

from typing import Any, Protocol

from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint, abort
from sqlalchemy.exc import IntegrityError

from jae.api.schemas.notifications import FavoriteCompanySchema
from jae.core.models import FavoriteCompany, JobSource
from jae.core.security import current_user_id
from jae.extensions import db

blp = Blueprint(
    "Favorites", __name__, url_prefix="/api/favorites", description="Favorite companies"
)


class _OwnedRow(Protocol):
    user_id: int


def _owned_or_404[T: _OwnedRow](model: type[T], row_id: int) -> T:
    row = db.session.get(model, row_id)
    if row is None or row.user_id != current_user_id():
        abort(404, message="Not found.")
    assert row is not None
    return row


def _validate_job_source(job_source_id: int | None) -> None:
    if job_source_id is None:
        return
    source = db.session.get(JobSource, job_source_id)
    if source is None or (source.user_id is not None and source.user_id != current_user_id()):
        abort(422, message="Unknown job_source_id.")


@blp.route("")
class Favorites(MethodView):
    @blp.doc(operationId="listFavorites")
    @blp.response(200, FavoriteCompanySchema(many=True))
    @jwt_required()
    def get(self) -> list[FavoriteCompany]:
        return (
            db.session.query(FavoriteCompany)
            .filter_by(user_id=current_user_id())
            .order_by(FavoriteCompany.company)
            .all()
        )

    @blp.doc(operationId="addFavorite")
    @blp.arguments(FavoriteCompanySchema)
    @blp.response(201, FavoriteCompanySchema)
    @jwt_required()
    def post(self, data: dict[str, Any]) -> FavoriteCompany:
        _validate_job_source(data.get("job_source_id"))
        item = FavoriteCompany(user_id=current_user_id(), **data)
        db.session.add(item)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            abort(409, message="Already favorited.")
        return item


@blp.route("/<int:favorite_id>")
class FavoriteItem(MethodView):
    @blp.doc(operationId="deleteFavorite")
    @blp.response(204)
    @jwt_required()
    def delete(self, favorite_id: int) -> None:
        db.session.delete(_owned_or_404(FavoriteCompany, favorite_id))
        db.session.commit()
