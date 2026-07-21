"""Stages API blueprint — read-only view of the user's lazily-seeded pipeline stages, used by
the triage/pipeline board. Full stage CRUD lives under /api/settings/stages."""

from typing import Any

from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint

from jae.api.schemas.pipeline import PipelineStageSchema
from jae.core.security import current_user_id
from jae.pipeline.stages import get_or_create_default_stages

blp = Blueprint("Stages", __name__, url_prefix="/api/stages", description="Pipeline stages")


@blp.route("")
class Stages(MethodView):
    @blp.doc(operationId="listPipelineStages")
    @blp.response(200, PipelineStageSchema(many=True))
    @jwt_required()
    def get(self) -> list[Any]:
        return get_or_create_default_stages(current_user_id())
