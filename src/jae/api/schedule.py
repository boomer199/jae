"""Schedule API blueprint — GET/PUT the user's auto-run schedule, lazily created via
budget.get_or_create_schedule; run_times/timezone are validated at the schema layer.
"""

from typing import Any

from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint

from jae import budget
from jae.api.schemas.automation import ScheduleSchema, ScheduleUpdateSchema
from jae.core.models import ScheduleSettings
from jae.core.security import current_user_id
from jae.extensions import db

blp = Blueprint("Schedule", __name__, url_prefix="/api/schedule", description="Auto-run schedule")


def _serialize(row: ScheduleSettings) -> dict[str, Any]:
    return {
        "enabled": row.enabled,
        "run_times": row.run_times,
        "timezone": row.timezone,
        "last_run_at": row.last_run_at,
        "last_status": row.last_status,
    }


@blp.route("")
class Schedule(MethodView):
    @blp.doc(operationId="getSchedule")
    @blp.response(200, ScheduleSchema)
    @jwt_required()
    def get(self) -> dict[str, Any]:
        return _serialize(budget.get_or_create_schedule(current_user_id()))

    @blp.doc(operationId="updateSchedule")
    @blp.arguments(ScheduleUpdateSchema)
    @blp.response(200, ScheduleSchema)
    @jwt_required()
    def put(self, data: dict[str, Any]) -> dict[str, Any]:
        row = budget.get_or_create_schedule(current_user_id())
        if "enabled" in data:
            row.enabled = data["enabled"]
        if "run_times" in data:
            row.run_times = data["run_times"]
        if "timezone" in data:
            row.timezone = data["timezone"]
        db.session.commit()
        return _serialize(row)
