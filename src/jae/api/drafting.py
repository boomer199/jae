"""Drafting API blueprint — local AI cost estimate, and the gated AI run + progress poll (422,
zero calls, when no key is set). Mirrors api/scoring.py's ai/estimate + ai/run endpoints.
"""

from typing import Any

from flask import current_app
from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint, abort

from jae.api.schemas.followups import (
    DraftEstimateSchema,
    DraftRunProgressSchema,
    DraftRunRequestSchema,
    DraftRunTokenSchema,
)
from jae.core.models import UserSettings
from jae.core.security import current_user_id
from jae.drafting import background, estimate
from jae.extensions import db

blp = Blueprint("Drafting", __name__, url_prefix="/api/followups/draft", description="AI drafting")


@blp.route("/estimate")
class DraftEstimate(MethodView):
    @blp.doc(operationId="getDraftEstimate")
    @blp.response(200, DraftEstimateSchema)
    @jwt_required()
    def get(self) -> dict[str, Any]:
        uid = current_user_id()
        model = estimate.resolve_model(uid)
        return estimate.estimate_run(uid, model)


@blp.route("/run")
class DraftRun(MethodView):
    @blp.doc(operationId="runDrafting")
    @blp.arguments(DraftRunRequestSchema)
    @blp.response(200, DraftRunTokenSchema)
    @jwt_required()
    def post(self, data: dict[str, Any]) -> dict[str, Any]:
        uid = current_user_id()
        settings = db.session.query(UserSettings).filter_by(user_id=uid).one_or_none()
        if settings is None or not settings.anthropic_api_key_encrypted:
            abort(422, message="Add your Anthropic key in Settings.")
        try:
            token = background.start_run(
                current_app._get_current_object(),  # type: ignore[attr-defined]
                uid,
                expected_count=data.get("expected_count"),
            )
        except background.AlreadyRunningError as exc:
            abort(409, message=str(exc))
        return {"token": token}


@blp.route("/run/<string:token>")
class DraftRunProgress(MethodView):
    @blp.doc(operationId="getDraftRunProgress")
    @blp.response(200, DraftRunProgressSchema)
    @jwt_required()
    def get(self, token: str) -> dict[str, Any]:
        state = background.progress(token, user_id=current_user_id())
        if state is None:
            abort(404, message="Unknown run token.")
        assert state is not None
        return state
