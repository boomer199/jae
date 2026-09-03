"""Dashboard API blueprint -- the single-request "morning briefing" aggregate backing
GET /api/dashboard: counts, per-stage pipeline stats, top matches, due follow-ups, due contact
reminders, and the reused spend-status budget summary. new_jobs/top_matches read the shared
catalog LEFT JOINed to this user's job_user_state overlay (missing overlay row = "new"/null
scores)."""

from datetime import UTC, datetime, timedelta
from typing import Any

from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint
from sqlalchemy import func, or_, select

from jae.api.emails import unread_email_count
from jae.api.schemas.dashboard import DashboardSchema
from jae.api.spend import spend_status_payload
from jae.core.models import (
    Application,
    Contact,
    ContactInteraction,
    FavoriteCompany,
    FollowUp,
    Job,
    JobUserState,
    Stage,
    StageTransition,
)
from jae.core.security import current_user_id
from jae.extensions import db
from jae.pipeline.stages import get_or_create_default_stages

blp = Blueprint("Dashboard", __name__, url_prefix="/api/dashboard", description="Dashboard")

# High-fit shortlist / stale-application windows.
_RECENT_JOB_DAYS = 14
_STALE_STAGE_DAYS = 7


def _aware(moment: datetime) -> datetime:
    """Tolerates naive datetimes read back from SQLite (mirrors followups.py's _aware)."""
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def _pipeline_stats(user_id: int) -> list[dict[str, Any]]:
    get_or_create_default_stages(user_id)
    rows = (
        db.session.query(Stage, func.count(Application.id))
        .outerjoin(
            Application,
            (Application.stage_id == Stage.id) & (Application.user_id == user_id),
        )
        .filter(Stage.user_id == user_id)
        .group_by(Stage.id)
        .order_by(Stage.order)
        .all()
    )
    return [
        {
            "stage_key": stage.key,
            "stage_name": stage.display_name,
            "group": stage.group_,
            "order": stage.order,
            "count": count,
        }
        for stage, count in rows
    ]


def _is_new() -> Any:
    """Filter expression for "new/unreviewed": a job whose overlay row for the already-joined
    user is missing entirely, or exists with review_status still "new"."""
    return or_(JobUserState.id.is_(None), JobUserState.review_status == "new")


def _top_matches(user_id: int) -> list[dict[str, Any]]:
    # A high-fit shortlist: still-new (untracked) jobs discovered in the last _RECENT_JOB_DAYS,
    # ranked by score — recent enough to be worth reviewing, and never one already tracked.
    since = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=_RECENT_JOB_DAYS)
    rows = (
        db.session.query(Job, JobUserState)
        .outerjoin(
            JobUserState,
            (JobUserState.job_id == Job.id) & (JobUserState.user_id == user_id),
        )
        .filter(
            _is_new(),
            Job.is_active.is_(True),
            Job.discovered_at >= since,
        )
        .order_by(
            JobUserState.ai_score.is_(None),
            JobUserState.ai_score.desc(),
            JobUserState.deterministic_score.is_(None),
            JobUserState.deterministic_score.desc(),
        )
        .limit(6)
        .all()
    )
    return [
        {
            "job_id": job.id,
            "company": job.company,
            "title": job.title,
            "ai_score": state.ai_score if state else None,
            "deterministic_score": state.deterministic_score if state else None,
            "location": job.location,
            "apply_url": job.apply_url,
        }
        for job, state in rows
    ]


def _due_follow_up_rows(user_id: int) -> list[tuple[FollowUp, Job]]:
    """Pending follow-ups joined to their application's job, filtered to due-now and sorted by
    due_at in Python -- SQLite strips tzinfo on write, so comparing an aware boundary against
    it in SQL is unreliable (mirrors budget.month_to_date_spend's same workaround)."""
    rows = (
        db.session.query(FollowUp, Job)
        .join(Application, FollowUp.application_id == Application.id)
        .join(Job, Application.job_id == Job.id)
        .filter(FollowUp.user_id == user_id, FollowUp.status == "pending")
        .all()
    )
    now = datetime.now(UTC)
    due = [(follow_up, job) for follow_up, job in rows if _aware(follow_up.due_at) <= now]
    due.sort(key=lambda pair: _aware(pair[0].due_at))
    return due


def _due_contact_reminder_rows(user_id: int) -> list[tuple[ContactInteraction, Contact]]:
    """Pending contact reminders joined to their contact, filtered to due-now and sorted by
    due_at in Python (SQLite strips tzinfo -- mirrors _due_follow_up_rows)."""
    rows = (
        db.session.query(ContactInteraction, Contact)
        .join(Contact, ContactInteraction.contact_id == Contact.id)
        .filter(
            ContactInteraction.user_id == user_id,
            ContactInteraction.kind == "reminder",
            ContactInteraction.status == "pending",
        )
        .all()
    )
    now = datetime.now(UTC)
    due = [
        (interaction, contact)
        for interaction, contact in rows
        if interaction.due_at is not None and _aware(interaction.due_at) <= now
    ]
    due.sort(key=lambda pair: _aware(pair[0].due_at))
    return due


def _stale_applications(user_id: int) -> list[dict[str, Any]]:
    """Open-stage applications sitting untouched for >= _STALE_STAGE_DAYS, most-stale first (top 5)
    — the 'needs attention' nudge. 'Untouched' = days since the app entered its current stage (the
    latest StageTransition into it, else the application's own creation time)."""
    rows = (
        db.session.query(Application, Job, Stage)
        .join(Job, Application.job_id == Job.id)
        .join(Stage, Application.stage_id == Stage.id)
        .filter(Application.user_id == user_id, Stage.group_ != "closed")
        .all()
    )
    now = datetime.now(UTC)
    out: list[dict[str, Any]] = []
    for app, job, stage in rows:
        entered = (
            db.session.scalar(
                select(func.max(StageTransition.created_at)).where(
                    StageTransition.application_id == app.id,
                    StageTransition.to_stage_id == stage.id,
                )
            )
            or app.created_at
        )
        days = (now - _aware(entered)).days
        if days >= _STALE_STAGE_DAYS:
            out.append(
                {
                    "application_id": app.id,
                    "company": job.company,
                    "title": job.title,
                    "stage_name": stage.display_name,
                    "days_in_stage": days,
                }
            )
    out.sort(key=lambda item: -item["days_in_stage"])
    return out[:5]


@blp.route("")
class Dashboard(MethodView):
    @blp.doc(operationId="getDashboard")
    @blp.response(200, DashboardSchema)
    @jwt_required()
    def get(self) -> dict[str, Any]:
        uid = current_user_id()
        due_rows = _due_follow_up_rows(uid)
        reminder_rows = _due_contact_reminder_rows(uid)
        new_jobs = (
            db.session.query(Job)
            .outerjoin(
                JobUserState,
                (JobUserState.job_id == Job.id) & (JobUserState.user_id == uid),
            )
            .filter(_is_new(), Job.is_active.is_(True))
            .count()
        )
        active_applications = (
            db.session.query(Application)
            .join(Stage, Application.stage_id == Stage.id)
            .filter(Application.user_id == uid, Stage.group_ != "closed")
            .count()
        )
        favorites = db.session.query(FavoriteCompany).filter_by(user_id=uid).count()

        return {
            "generated_at": datetime.now(UTC),
            "counts": {
                "new_jobs": new_jobs,
                "active_applications": active_applications,
                "followups_due": len(due_rows),
                "emails_unread": unread_email_count(uid),
                "favorites": favorites,
                "reminders_due": len(reminder_rows),
            },
            "pipeline": _pipeline_stats(uid),
            "top_matches": _top_matches(uid),
            "stale_applications": _stale_applications(uid),
            "followups_due": [
                {
                    "followup_id": follow_up.id,
                    "application_id": follow_up.application_id,
                    "company": job.company,
                    "title": job.title,
                    "due_at": follow_up.due_at,
                    "kind": follow_up.kind,
                }
                for follow_up, job in due_rows[:6]
            ],
            "reminders_due": [
                {
                    "interaction_id": interaction.id,
                    "contact_id": contact.id,
                    "name": contact.name,
                    "company": contact.company,
                    "due_at": interaction.due_at,
                    "body": interaction.body,
                }
                for interaction, contact in reminder_rows[:6]
            ],
            "budget": spend_status_payload(uid),
        }
