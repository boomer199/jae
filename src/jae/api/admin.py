"""Admin console API blueprint — owner-only account management and system metrics. Every route is
JWT-authed and admin-gated (403 otherwise); reads use scalar aggregates, never full-object loads.
The pending source-suggestion queue is reused from the SourceSuggestions blueprint, not rebuilt."""

from typing import Any

import structlog
from flask.views import MethodView
from flask_jwt_extended import create_access_token, create_refresh_token, jwt_required
from flask_smorest import Blueprint, abort
from sqlalchemy import func, select

from jae.api.schemas.admin import (
    AdminImpersonateResultSchema,
    AdminSetActiveSchema,
    AdminSetAdminSchema,
    AdminSourceSchema,
    AdminStatsSchema,
    AdminUserDetailSchema,
    AdminUserSchema,
)
from jae.core.account import delete_user
from jae.core.models import (
    Application,
    ImportRun,
    Job,
    JobSource,
    JobUserState,
    NotificationLog,
    SpendLog,
    User,
)
from jae.core.security import current_user_id, current_user_is_admin
from jae.extensions import db

blp = Blueprint("Admin", __name__, url_prefix="/api/admin", description="Admin console")

_log = structlog.get_logger("jae.admin")


def _admin_or_403() -> None:
    if not current_user_is_admin():
        abort(403, message="Admin only.")


def _user_or_404(user_id: int) -> User:
    row = db.session.get(User, user_id)
    if row is None:
        abort(404, message="Not found.")
    assert row is not None
    return row


def _serialize_user(user: User, apps: int, overlays: int, spend: float) -> dict[str, Any]:
    return {
        "id": user.id,
        "email": user.email,
        "display_name": user.display_name,
        "created_at": user.created_at,
        "is_admin": user.is_admin,
        "is_active": user.is_active,
        # email_verified lands on another branch; expose it forward-compatibly when present.
        "email_verified": getattr(user, "email_verified", None),
        "application_count": apps,
        "overlay_count": overlays,
        "ai_spend_usd": spend,
    }


@blp.route("/users")
class AdminUsers(MethodView):
    @blp.doc(operationId="adminListUsers")
    @blp.response(200, AdminUserSchema(many=True))
    @jwt_required()
    def get(self) -> list[dict[str, Any]]:
        _admin_or_403()
        # Three grouped aggregate queries (not per-user loops) keyed back onto the user rows.
        app_counts: dict[int, int] = {
            uid: count
            for uid, count in db.session.execute(
                select(Application.user_id, func.count(Application.id)).group_by(
                    Application.user_id
                )
            ).all()
        }
        overlay_counts: dict[int, int] = {
            uid: count
            for uid, count in db.session.execute(
                select(JobUserState.user_id, func.count(JobUserState.id)).group_by(
                    JobUserState.user_id
                )
            ).all()
        }
        spend_sums: dict[int, float] = {
            uid: total
            for uid, total in db.session.execute(
                select(SpendLog.user_id, func.coalesce(func.sum(SpendLog.cost_usd), 0.0)).group_by(
                    SpendLog.user_id
                )
            ).all()
        }
        users = db.session.query(User).order_by(User.id).all()
        return [
            _serialize_user(
                u,
                int(app_counts.get(u.id, 0)),
                int(overlay_counts.get(u.id, 0)),
                float(spend_sums.get(u.id, 0.0)),
            )
            for u in users
        ]


@blp.route("/users/<int:user_id>")
class AdminUserDetail(MethodView):
    @blp.doc(operationId="adminGetUser")
    @blp.response(200, AdminUserDetailSchema)
    @jwt_required()
    def get(self, user_id: int) -> dict[str, Any]:
        _admin_or_403()
        user = _user_or_404(user_id)
        apps = int(
            db.session.scalar(
                select(func.count(Application.id)).where(Application.user_id == user_id)
            )
            or 0
        )
        overlays = int(
            db.session.scalar(
                select(func.count(JobUserState.id)).where(JobUserState.user_id == user_id)
            )
            or 0
        )
        spend = float(
            db.session.scalar(
                select(func.coalesce(func.sum(SpendLog.cost_usd), 0.0)).where(
                    SpendLog.user_id == user_id
                )
            )
            or 0.0
        )
        last_app = db.session.scalar(
            select(func.max(Application.created_at)).where(Application.user_id == user_id)
        )
        last_spend = db.session.scalar(
            select(func.max(SpendLog.created_at)).where(SpendLog.user_id == user_id)
        )
        payload = _serialize_user(user, apps, overlays, spend)
        payload["activity"] = {"last_application_at": last_app, "last_spend_at": last_spend}
        return payload

    @blp.doc(operationId="adminDeleteUser")
    @blp.response(204)
    @jwt_required()
    def delete(self, user_id: int) -> None:
        """Permanently delete a user and all their data (admin-only, logged). Can't delete
        yourself here (use Settings) or the last remaining admin."""
        _admin_or_403()
        target = _user_or_404(user_id)
        if target.id == current_user_id():
            abort(409, message="Delete your own account from Settings, not the admin console.")
        if target.is_admin:
            admin_count = int(
                db.session.scalar(select(func.count(User.id)).where(User.is_admin.is_(True))) or 0
            )
            if admin_count <= 1:
                abort(409, message="Cannot delete the last remaining admin.")
        _log.warning(
            "admin_delete_user",
            actor_id=current_user_id(),
            target_id=target.id,
            target_email=target.email,
        )
        delete_user(target.id)


@blp.route("/users/<int:user_id>/admin")
class AdminSetAdmin(MethodView):
    @blp.doc(operationId="adminSetUserAdmin")
    @blp.arguments(AdminSetAdminSchema)
    @blp.response(200, AdminUserSchema)
    @jwt_required()
    def post(self, data: dict[str, Any], user_id: int) -> dict[str, Any]:
        _admin_or_403()
        user = _user_or_404(user_id)
        # Never let the last admin be demoted -- that would lock everyone out of this console.
        if user.is_admin and not data["is_admin"]:
            admin_count = int(
                db.session.scalar(select(func.count(User.id)).where(User.is_admin.is_(True))) or 0
            )
            if admin_count <= 1:
                abort(409, message="Cannot remove the last remaining admin.")
        user.is_admin = data["is_admin"]
        db.session.commit()
        return _serialize_user(user, 0, 0, 0.0)


@blp.route("/users/<int:user_id>/active")
class AdminSetActive(MethodView):
    @blp.doc(operationId="adminSetUserActive")
    @blp.arguments(AdminSetActiveSchema)
    @blp.response(200, AdminUserSchema)
    @jwt_required()
    def post(self, data: dict[str, Any], user_id: int) -> dict[str, Any]:
        _admin_or_403()
        user = _user_or_404(user_id)
        # Disabling yourself would immediately refuse your own next login -- block the foot-gun.
        if not data["is_active"] and user.id == current_user_id():
            abort(409, message="Cannot disable your own account.")
        user.is_active = data["is_active"]
        db.session.commit()
        return _serialize_user(user, 0, 0, 0.0)


@blp.route("/stats")
class AdminStats(MethodView):
    @blp.doc(operationId="adminGetStats")
    @blp.response(200, AdminStatsSchema)
    @jwt_required()
    def get(self) -> dict[str, Any]:
        _admin_or_403()
        last_run = db.session.query(ImportRun).order_by(ImportRun.id.desc()).first()
        return {
            "total_users": db.session.scalar(select(func.count(User.id))) or 0,
            "active_users": db.session.scalar(
                select(func.count(User.id)).where(User.is_active.is_(True))
            )
            or 0,
            "admin_users": db.session.scalar(
                select(func.count(User.id)).where(User.is_admin.is_(True))
            )
            or 0,
            "total_jobs": db.session.scalar(select(func.count(Job.id))) or 0,
            "active_sources": db.session.scalar(
                select(func.count(JobSource.id)).where(JobSource.is_active.is_(True))
            )
            or 0,
            "total_applications": db.session.scalar(select(func.count(Application.id))) or 0,
            "total_notifications": db.session.scalar(
                select(func.count(NotificationLog.id)).where(NotificationLog.status == "sent")
            )
            or 0,
            "total_ai_spend_usd": float(
                db.session.scalar(select(func.coalesce(func.sum(SpendLog.cost_usd), 0.0))) or 0.0
            ),
            "last_import_run": {
                "started_at": last_run.started_at if last_run else None,
                "finished_at": last_run.finished_at if last_run else None,
                "status": last_run.status if last_run else None,
            },
        }


@blp.route("/sources")
class AdminSources(MethodView):
    @blp.doc(operationId="adminListSources")
    @blp.response(200, AdminSourceSchema(many=True))
    @jwt_required()
    def get(self) -> list[JobSource]:
        _admin_or_403()
        return db.session.query(JobSource).order_by(JobSource.source_type, JobSource.key).all()


@blp.route("/sources/<int:source_id>/active")
class AdminSetSourceActive(MethodView):
    @blp.doc(operationId="adminSetSourceActive")
    @blp.arguments(AdminSetActiveSchema)
    @blp.response(200, AdminSourceSchema)
    @jwt_required()
    def post(self, data: dict[str, Any], source_id: int) -> JobSource:
        _admin_or_403()
        source = db.session.get(JobSource, source_id)
        if source is None:
            abort(404, message="Not found.")
        assert source is not None
        source.is_active = data["is_active"]
        db.session.commit()
        return source


@blp.route("/users/<int:user_id>/impersonate")
class AdminImpersonate(MethodView):
    @blp.doc(operationId="adminImpersonateUser")
    @blp.response(200, AdminImpersonateResultSchema)
    @jwt_required()
    def post(self, user_id: int) -> dict[str, str]:
        """Mint fresh access+refresh JWTs for `user_id` so an admin can act as that user. The
        admin's own client keeps its real tokens aside and swaps these in ("view as"), restoring
        its own on exit. Admin-gated and logged (actor -> target)."""
        _admin_or_403()
        target = _user_or_404(user_id)
        _log.warning(
            "admin_impersonate",
            actor_id=current_user_id(),
            target_id=target.id,
            target_email=target.email,
        )
        identity = str(target.id)
        return {
            "access": create_access_token(identity=identity),
            "refresh": create_refresh_token(identity=identity),
        }
