"""Jobs API blueprint — read-only, paginated, user-scoped list of discovered jobs."""

from typing import Any

from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint

from jae.api.schemas.discovery import JobsPageSchema, JobsQuerySchema
from jae.core.models import Job
from jae.core.security import current_user_id
from jae.extensions import db

blp = Blueprint("Jobs", __name__, url_prefix="/api/jobs", description="Discovered jobs")


@blp.route("")
class Jobs(MethodView):
    @blp.doc(operationId="listJobs")
    @blp.arguments(JobsQuerySchema, location="query")
    @blp.response(200, JobsPageSchema)
    @jwt_required()
    def get(self, query_args: dict[str, Any]) -> dict[str, Any]:
        page = query_args["page"]
        per_page = query_args["per_page"]
        query = (
            db.session.query(Job)
            .filter_by(user_id=current_user_id())
            .order_by(Job.discovered_at.desc())
        )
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
                }
                for j in items
            ],
            "page": page,
            "per_page": per_page,
            "total": total,
        }
