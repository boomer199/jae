"""Jobs API blueprint — read-only, paginated, user-scoped list of discovered jobs."""

from typing import Any

from flask import request
from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint

from jae.api.schemas.discovery import JobsPageSchema
from jae.core.models import Job
from jae.core.security import current_user_id
from jae.extensions import db

blp = Blueprint("Jobs", __name__, url_prefix="/api/jobs", description="Discovered jobs")


@blp.route("")
class Jobs(MethodView):
    @blp.doc(operationId="listJobs")
    @blp.response(200, JobsPageSchema)
    @jwt_required()
    def get(self) -> dict[str, Any]:
        page = max(int(request.args.get("page", 1)), 1)
        per_page = min(max(int(request.args.get("per_page", 25)), 1), 100)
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
