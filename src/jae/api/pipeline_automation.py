"""Pipeline-automation settings API — GET/PUT the ghosting toggle + idle-day threshold,
lazily created via get_or_create_pipeline_automation_settings."""

from typing import Any

from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint

from jae.api.schemas.pipeline_automation import (
    PipelineAutomationSchema,
    PipelineAutomationUpdateSchema,
)
from jae.core.models import PipelineAutomationSettings
from jae.core.security import current_user_id
from jae.extensions import db
from jae.pipeline.automation_settings import get_or_create_pipeline_automation_settings

blp = Blueprint(
    "PipelineAutomation",
    __name__,
    url_prefix="/api/pipeline-automation",
    description="Per-user pipeline-automation (ghosting) settings",
)


def _serialize(row: PipelineAutomationSettings) -> dict[str, Any]:
    return {"ghosting_enabled": row.ghosting_enabled, "ghosting_days": row.ghosting_days}


@blp.route("")
class PipelineAutomation(MethodView):
    @blp.doc(operationId="getPipelineAutomation")
    @blp.response(200, PipelineAutomationSchema)
    @jwt_required()
    def get(self) -> dict[str, Any]:
        return _serialize(get_or_create_pipeline_automation_settings(current_user_id()))

    @blp.doc(operationId="updatePipelineAutomation")
    @blp.arguments(PipelineAutomationUpdateSchema)
    @blp.response(200, PipelineAutomationSchema)
    @jwt_required()
    def put(self, data: dict[str, Any]) -> dict[str, Any]:
        row = get_or_create_pipeline_automation_settings(current_user_id())
        if "ghosting_enabled" in data:
            row.ghosting_enabled = data["ghosting_enabled"]
        if "ghosting_days" in data:
            row.ghosting_days = data["ghosting_days"]
        db.session.commit()
        return _serialize(row)
