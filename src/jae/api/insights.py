"""Insights API blueprint -- GET /api/insights returns the single read-only analytics payload
(six sections) for the current user over a query-selected time range."""

from typing import Any

from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint

from jae.api.schemas.insights import InsightsQuerySchema, InsightsSchema
from jae.core.security import current_user_id
from jae.extensions import db
from jae.insights import service

blp = Blueprint("Insights", __name__, url_prefix="/api/insights", description="Analytics insights")


@blp.route("")
class Insights(MethodView):
    @blp.doc(operationId="getInsights")
    @blp.arguments(InsightsQuerySchema, location="query")
    @blp.response(200, InsightsSchema)
    @jwt_required()
    def get(self, query_args: dict[str, Any]) -> dict[str, Any]:
        return service.build_insights(
            db.session,  # type: ignore[arg-type]
            current_user_id(),
            query_args["range"],
        )
