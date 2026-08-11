"""Favorites API blueprint — star/unstar companies; job_source_id (when given) must be a
global or the user's own JobSource (422 otherwise); (user, company) is unique (409 on dup).
company-search returns distinct catalog companies (case-insensitive) for the picker."""

from typing import Any, Protocol

from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint, abort
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from jae.api.schemas.notifications import (
    CompanySearchQuerySchema,
    CompanySearchResultSchema,
    FavoriteCompanySchema,
)
from jae.core.models import FavoriteCompany, Job, JobSource
from jae.core.security import current_user_id
from jae.extensions import db

COMPANY_SEARCH_LIMIT = 20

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


@blp.route("/company-search")
class FavoriteCompanySearch(MethodView):
    @blp.doc(operationId="searchFavoriteCompanies")
    @blp.arguments(CompanySearchQuerySchema, location="query")
    @blp.response(200, CompanySearchResultSchema(many=True))
    @jwt_required()
    def get(self, query_args: dict[str, Any]) -> list[dict[str, Any]]:
        # Catalog-wide, no user scoping -- jobs are global. Column-select only company +
        # job_source_id (mirrors api/jobs.py's discipline); never load full Job rows. `q` is
        # matched with a plain ILIKE (portable, per api/jobs.py's own q-search) -- literal
        # `%`/`_` in `q` act as SQL wildcards rather than being escaped, same as jobs search.
        q = query_args["q"]
        rows = (
            db.session.query(Job.company, func.max(Job.job_source_id).label("job_source_id"))
            .filter(Job.is_active.is_(True), Job.company.ilike(f"%{q}%"))
            .group_by(Job.company)
            .order_by(Job.company)
            .limit(COMPANY_SEARCH_LIMIT)
            .all()
        )
        return [
            {"company": company, "job_source_id": job_source_id} for company, job_source_id in rows
        ]


@blp.route("/<int:favorite_id>")
class FavoriteItem(MethodView):
    @blp.doc(operationId="deleteFavorite")
    @blp.response(204)
    @jwt_required()
    def delete(self, favorite_id: int) -> None:
        db.session.delete(_owned_or_404(FavoriteCompany, favorite_id))
        db.session.commit()
