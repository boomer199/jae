"""Budget API blueprint — GET/PUT the user's autonomous-AI monthly spend cap, lazily created
via budget.get_or_create_budget (the $0/hard-stop default means zero scheduled AI spend).
"""

from typing import Any

from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint

from jae import budget
from jae.api.schemas.automation import BudgetSchema, BudgetUpdateSchema
from jae.core.models import BudgetSettings
from jae.core.security import current_user_id
from jae.extensions import db

blp = Blueprint(
    "Budget", __name__, url_prefix="/api/budget", description="Autonomous AI spend budget"
)


def _serialize(row: BudgetSettings) -> dict[str, Any]:
    return {
        "monthly_budget_usd": row.monthly_budget_usd,
        "hard_stop": row.hard_stop,
        "alert_threshold_pct": row.alert_threshold_pct,
        "updated_at": row.updated_at,
    }


@blp.route("")
class Budget(MethodView):
    @blp.doc(operationId="getBudget")
    @blp.response(200, BudgetSchema)
    @jwt_required()
    def get(self) -> dict[str, Any]:
        return _serialize(budget.get_or_create_budget(current_user_id()))

    @blp.doc(operationId="updateBudget")
    @blp.arguments(BudgetUpdateSchema)
    @blp.response(200, BudgetSchema)
    @jwt_required()
    def put(self, data: dict[str, Any]) -> dict[str, Any]:
        row = budget.get_or_create_budget(current_user_id())
        if "monthly_budget_usd" in data:
            row.monthly_budget_usd = data["monthly_budget_usd"]
        if "hard_stop" in data:
            row.hard_stop = data["hard_stop"]
        if "alert_threshold_pct" in data:
            row.alert_threshold_pct = data["alert_threshold_pct"]
        db.session.commit()
        return _serialize(row)
