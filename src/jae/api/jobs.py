"""Jobs API blueprint — read-only, paginated, user-scoped list of discovered jobs (incl.
score fields) plus a single-job detail view (breakdown + AI fields), 404 on another user's job.
The list excludes delisted (is_active=False) jobs by default; ?include_inactive=true opts
back in. The detail view is never filtered by is_active — a delisted job a user already
tracked stays reachable."""

from typing import Any, Protocol

from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint, abort
from sqlalchemy import nulls_last, or_
from sqlalchemy.orm import load_only

from jae.api.schemas.discovery import JobDetailSchema, JobsPageSchema, JobsQuerySchema
from jae.core.models import Job
from jae.core.security import current_user_id
from jae.extensions import db

blp = Blueprint("Jobs", __name__, url_prefix="/api/jobs", description="Discovered jobs")


class _OwnedRow(Protocol):
    user_id: int


def _owned_or_404[T: _OwnedRow](model: type[T], row_id: int) -> T:
    row = db.session.get(model, row_id)
    if row is None or row.user_id != current_user_id():
        abort(404, message="Not found.")
    assert row is not None
    return row


@blp.route("")
class Jobs(MethodView):
    @blp.doc(operationId="listJobs")
    @blp.arguments(JobsQuerySchema, location="query")
    @blp.response(200, JobsPageSchema)
    @jwt_required()
    def get(self, query_args: dict[str, Any]) -> dict[str, Any]:
        page = query_args["page"]
        per_page = query_args["per_page"]
        sort = query_args["sort"]
        q = query_args["q"]
        posted_after = query_args["posted_after"]
        review_status = query_args["review_status"]
        include_inactive = query_args["include_inactive"]
        # Load only the columns the list response uses — never the fat description/JSON blobs
        # (descriptions total ~108MB); pulling them per page thrashes the RDS cache.
        query = (
            db.session.query(Job)
            .filter_by(user_id=current_user_id())
            .options(
                load_only(
                    Job.id,
                    Job.company,
                    Job.title,
                    Job.location,
                    Job.source_key,
                    Job.date_posted,
                    Job.review_status,
                    Job.apply_url,
                    Job.deterministic_score,
                    Job.ai_score,
                )
            )
        )
        if not include_inactive:
            query = query.filter(Job.is_active.is_(True))
        if q:
            query = query.filter(or_(Job.company.ilike(f"%{q}%"), Job.title.ilike(f"%{q}%")))
        if posted_after:
            query = query.filter(Job.date_posted >= posted_after)
        if review_status != "all":
            query = query.filter(Job.review_status == review_status)
        if sort == "deterministic_score":
            query = query.order_by(
                nulls_last(Job.deterministic_score.desc()),
                Job.discovered_at.desc(),
            )
        elif sort == "ai_score":
            query = query.order_by(nulls_last(Job.ai_score.desc()), Job.discovered_at.desc())
        else:
            query = query.order_by(Job.discovered_at.desc())
        total = query.count()
        items = query.offset((page - 1) * per_page).limit(per_page).all()
        return {
            "items": [
                {
                    "id": j.id,
                    "company": j.company,
                    "title": j.title,
                    "location": j.location,
                    "source_key": j.source_key,
                    "date_posted": j.date_posted,
                    "review_status": j.review_status,
                    "apply_url": j.apply_url,
                    "deterministic_score": j.deterministic_score,
                    "ai_score": j.ai_score,
                }
                for j in items
            ],
            "page": page,
            "per_page": per_page,
            "total": total,
        }


@blp.route("/<int:job_id>")
class JobItem(MethodView):
    @blp.doc(operationId="getJob")
    @blp.response(200, JobDetailSchema)
    @jwt_required()
    def get(self, job_id: int) -> Job:
        return _owned_or_404(Job, job_id)
