"""Jobs API blueprint — read-only, paginated list of active catalog jobs LEFT JOINed to the
current user's job_user_state overlay (a missing overlay row reads as review_status="new" with
null scores), plus a single-job detail view. The list first lazily tops up this user's unscored
overlay rows so ranking/filtering is always current. The list excludes delisted (is_active=False)
jobs by default; ?include_inactive=true opts back in. The detail view is never filtered by
is_active — a delisted job a user already tracked stays reachable — and is not owner-scoped since
the catalog is shared: any authenticated user can look up any job id, merged with their own
overlay (or defaults if they've never scored/triaged it)."""

from typing import Any

from flask import current_app
from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint, abort
from sqlalchemy import false, func, nulls_last, or_
from sqlalchemy.orm import load_only

from jae.api.schemas.discovery import JobDetailSchema, JobsPageSchema, JobsQuerySchema
from jae.core.models import FavoriteCompany, Job, JobSource, JobUserState
from jae.core.security import current_user_id
from jae.extensions import db
from jae.scoring import deterministic_background

blp = Blueprint("Jobs", __name__, url_prefix="/api/jobs", description="Discovered jobs")


def job_detail_payload(job: Job, state: JobUserState | None) -> dict[str, Any]:
    """Merges a catalog job with this user's overlay row (or triage/score defaults when the
    user has no overlay row yet) into the JobDetailSchema shape. Shared with triage.py so
    track/reject responses match this same shape."""
    return {
        "id": job.id,
        "company": job.company,
        "title": job.title,
        "location": job.location,
        "description": job.description,
        "requirements": job.requirements,
        "compensation": job.compensation,
        "apply_url": job.apply_url,
        "source_key": job.source_key,
        "date_posted": job.date_posted,
        "discovered_at": job.discovered_at,
        "review_status": state.review_status if state else "new",
        "deterministic_score": state.deterministic_score if state else None,
        "deterministic_breakdown": state.deterministic_breakdown if state else None,
        "ai_score": state.ai_score if state else None,
        "ai_explanation": state.ai_explanation if state else None,
        "ai_strengths": state.ai_strengths if state else None,
        "ai_concerns": state.ai_concerns if state else None,
        "ai_flags": state.ai_flags if state else None,
        "scored_at": state.scored_at if state else None,
    }


@blp.route("")
class Jobs(MethodView):
    @blp.doc(operationId="listJobs")
    @blp.arguments(JobsQuerySchema, location="query")
    @blp.response(200, JobsPageSchema)
    @jwt_required()
    def get(self, query_args: dict[str, Any]) -> dict[str, Any]:
        uid = current_user_id()
        # Lazy top-up, but OFF the request path: kick deterministic scoring of this user's
        # still-unscored jobs onto a background thread (guarded to one run per user) so a large
        # unscored backlog can't stall the inbox load. Newly-scored jobs surface on the next load;
        # already-scored jobs (the ranked top of the list) are returned immediately below.
        deterministic_background.kick(
            current_app._get_current_object(),  # type: ignore[attr-defined]
            uid,
        )

        page = query_args["page"]
        per_page = query_args["per_page"]
        sort = query_args["sort"]
        q = query_args["q"]
        title = query_args["title"]
        location = query_args["location"]
        company = query_args["company"]
        source_type = query_args["source_type"]
        min_deterministic_score = query_args["min_deterministic_score"]
        min_ai_score = query_args["min_ai_score"]
        posted_after = query_args["posted_after"]
        posted_before = query_args["posted_before"]
        review_status = query_args["review_status"]
        include_inactive = query_args["include_inactive"]
        favorites_only = query_args["favorites_only"]
        # Load only the columns the list response uses — never the fat description/JSON blobs
        # (descriptions total ~108MB); pulling them per page thrashes the RDS cache.
        query = (
            db.session.query(Job, JobUserState)
            .outerjoin(
                JobUserState,
                (JobUserState.job_id == Job.id) & (JobUserState.user_id == uid),
            )
            .options(
                load_only(
                    Job.id,
                    Job.company,
                    Job.title,
                    Job.location,
                    Job.source_key,
                    Job.date_posted,
                    Job.apply_url,
                )
            )
        )
        if not include_inactive:
            query = query.filter(Job.is_active.is_(True))
        if favorites_only:
            favorites = db.session.query(FavoriteCompany).filter_by(user_id=uid).all()
            favorite_companies = {f.company.lower() for f in favorites}
            favorite_source_ids = {
                f.job_source_id for f in favorites if f.job_source_id is not None
            }
            if favorite_companies or favorite_source_ids:
                query = query.filter(
                    or_(
                        func.lower(Job.company).in_(favorite_companies),
                        Job.job_source_id.in_(favorite_source_ids),
                    )
                )
            else:
                # No favorites at all -- an empty `.in_([])` on both sides would already
                # evaluate to "no rows", but guard explicitly rather than rely on that.
                query = query.filter(false())
        if q:
            query = query.filter(or_(Job.company.ilike(f"%{q}%"), Job.title.ilike(f"%{q}%")))
        if title:
            query = query.filter(Job.title.ilike(f"%{title}%"))
        if location:
            query = query.filter(Job.location.ilike(f"%{location}%"))
        if company:
            query = query.filter(Job.company.ilike(f"%{company}%"))
        if source_type:
            query = query.join(JobSource, Job.job_source_id == JobSource.id).filter(
                JobSource.source_type == source_type
            )
        if min_deterministic_score is not None:
            query = query.filter(JobUserState.deterministic_score >= min_deterministic_score)
        if min_ai_score is not None:
            query = query.filter(JobUserState.ai_score >= min_ai_score)
        if posted_after:
            query = query.filter(Job.date_posted >= posted_after)
        if posted_before:
            query = query.filter(Job.date_posted <= posted_before)
        if review_status != "all":
            if review_status == "new":
                query = query.filter(
                    or_(JobUserState.id.is_(None), JobUserState.review_status == "new")
                )
            else:
                query = query.filter(JobUserState.review_status == review_status)
        if sort == "deterministic_score":
            query = query.order_by(
                nulls_last(JobUserState.deterministic_score.desc()),
                Job.discovered_at.desc(),
            )
        elif sort == "ai_score":
            query = query.order_by(
                nulls_last(JobUserState.ai_score.desc()), Job.discovered_at.desc()
            )
        else:
            query = query.order_by(Job.discovered_at.desc())
        # Count the full result set for the header ("N jobs"). order_by(None) drops the ORDER BY
        # from the count subquery so it doesn't also build a temp sort of the whole join — the
        # count is a single scan, not the double-scan the ranked page fetch would otherwise cost.
        total = query.order_by(None).count()
        rows = query.offset((page - 1) * per_page).limit(per_page).all()
        has_more = (page - 1) * per_page + len(rows) < total
        return {
            "items": [
                {
                    "id": job.id,
                    "company": job.company,
                    "title": job.title,
                    "location": job.location,
                    "source_key": job.source_key,
                    "date_posted": job.date_posted,
                    "review_status": state.review_status if state else "new",
                    "apply_url": job.apply_url,
                    "deterministic_score": state.deterministic_score if state else None,
                    "ai_score": state.ai_score if state else None,
                }
                for job, state in rows
            ],
            "page": page,
            "per_page": per_page,
            "total": total,
            "has_more": has_more,
        }


@blp.route("/<int:job_id>")
class JobItem(MethodView):
    @blp.doc(operationId="getJob")
    @blp.response(200, JobDetailSchema)
    @jwt_required()
    def get(self, job_id: int) -> dict[str, Any]:
        job = db.session.get(Job, job_id)
        if job is None:
            abort(404, message="Not found.")
        assert job is not None
        state = (
            db.session.query(JobUserState)
            .filter_by(user_id=current_user_id(), job_id=job_id)
            .one_or_none()
        )
        return job_detail_payload(job, state)
