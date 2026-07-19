"""Spend API blueprint — the user's SpendLog audit trail (paid AI-scoring runs) + running
total, user-scoped and read-only.
"""

from typing import Any

from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint

from jae.api.schemas.scoring import SpendPageSchema
from jae.core.models import SpendLog
from jae.core.security import current_user_id
from jae.extensions import db

blp = Blueprint("Spend", __name__, url_prefix="/api/spend", description="Spend log")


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
