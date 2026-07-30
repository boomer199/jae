"""Spend API blueprint — the user's SpendLog audit trail (paid AI-scoring runs) + running
total, and the budget/spend-status dashboard summary; user-scoped and read-only.
"""

from typing import Any

from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint

from jae import budget
from jae.api.schemas.automation import SpendStatusSchema
from jae.api.schemas.scoring import SpendPageSchema
from jae.core.models import SpendLog
from jae.core.security import current_user_id
from jae.extensions import db

blp = Blueprint("Spend", __name__, url_prefix="/api/spend", description="Spend log")


def spend_status_payload(user_id: int) -> dict[str, Any]:
    """The budget/spend-status summary for user_id -- shared by GET /api/spend/status and
    GET /api/dashboard so the two figures can never drift."""
    budget_row = budget.get_or_create_budget(user_id)
    schedule_row = budget.get_or_create_schedule(user_id)
    month_to_date = budget.month_to_date_spend(user_id)
    over_threshold = bool(
        budget_row.monthly_budget_usd > 0
        and (month_to_date / budget_row.monthly_budget_usd) * 100 >= budget_row.alert_threshold_pct
    )
    return {
        "month_to_date_usd": month_to_date,
        "budget_usd": budget_row.monthly_budget_usd,
        "remaining_usd": budget.remaining(user_id),
        "hard_stop": budget_row.hard_stop,
        "alert_threshold_pct": budget_row.alert_threshold_pct,
        "over_threshold": over_threshold,
        "scheduling_enabled": schedule_row.enabled,
        "last_run_at": schedule_row.last_run_at,
        "last_status": schedule_row.last_status,
    }


@blp.route("")
class Spend(MethodView):
    @blp.doc(operationId="listSpend")
    @blp.response(200, SpendPageSchema)
    @jwt_required()
    def get(self) -> dict[str, Any]:
        rows = (
            db.session.query(SpendLog)
            .filter_by(user_id=current_user_id())
            .order_by(SpendLog.created_at.desc())
            .all()
        )
        return {"items": rows, "total_usd": sum(r.cost_usd for r in rows)}


@blp.route("/status")
class SpendStatus(MethodView):
    @blp.doc(operationId="getSpendStatus")
    @blp.response(200, SpendStatusSchema)
    @jwt_required()
    def get(self) -> dict[str, Any]:
        return spend_status_payload(current_user_id())
