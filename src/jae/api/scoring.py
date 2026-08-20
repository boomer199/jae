"""Scoring API blueprint — lazily-created profile GET/PUT, free deterministic run, local AI
cost estimate, and the gated AI run + progress poll (422, zero calls, when no key is set).
"""

from typing import Any

from flask import current_app
from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint, abort

from jae.api.schemas.scoring import (
    AiEstimateQuerySchema,
    AiEstimateSchema,
    AiRunProgressSchema,
    AiRunRequestSchema,
    AiRunTokenSchema,
    DeterministicRunResultSchema,
    ScoringProfileSchema,
    ScoringProfileUpdateSchema,
)
from jae.core.models import ScoringDimension, ScoringProfile, UserSettings
from jae.core.security import current_user_id
from jae.extensions import db
from jae.scoring import background, deterministic, estimate
from jae.scoring.profile import get_or_create_default_profile

blp = Blueprint("Scoring", __name__, url_prefix="/api/scoring", description="Scoring")


def _serialize_profile(profile: ScoringProfile) -> dict[str, Any]:
    dims = (
        db.session.query(ScoringDimension)
        .filter_by(profile_id=profile.id)
        .order_by(ScoringDimension.position)
        .all()
    )
    return {
        "id": profile.id,
        "ai_threshold": profile.ai_threshold,
        "ai_model": profile.ai_model,
        "per_run_cap": profile.per_run_cap,
        "dimensions": [
            {
                "id": d.id,
                "key": d.key,
                "weight": d.weight,
                "intent_text": d.intent_text,
                "config": d.config,
                "position": d.position,
            }
            for d in dims
        ],
    }


@blp.route("/profile")
class Profile(MethodView):
    @blp.doc(operationId="getScoringProfile")
    @blp.response(200, ScoringProfileSchema)
    @jwt_required()
    def get(self) -> dict[str, Any]:
        profile = get_or_create_default_profile(current_user_id())
        return _serialize_profile(profile)

    @blp.doc(operationId="updateScoringProfile")
    @blp.arguments(ScoringProfileUpdateSchema)
    @blp.response(200, ScoringProfileSchema)
    @jwt_required()
    def put(self, data: dict[str, Any]) -> dict[str, Any]:
        profile = get_or_create_default_profile(current_user_id())
        if "ai_threshold" in data:
            profile.ai_threshold = data["ai_threshold"]
        if "ai_model" in data:
            profile.ai_model = data["ai_model"]
        if "per_run_cap" in data:
            profile.per_run_cap = data["per_run_cap"]
        if "dimensions" in data:
            dims_by_key = {
                d.key: d
                for d in db.session.query(ScoringDimension).filter_by(profile_id=profile.id).all()
            }
            for entry in data["dimensions"]:
                dim = dims_by_key.get(entry["key"])
                if dim is None:
                    abort(422, message=f"Unknown dimension key: {entry['key']!r}")
                assert dim is not None
                if "weight" in entry:
                    dim.weight = entry["weight"]
                if "intent_text" in entry:
                    dim.intent_text = entry["intent_text"]
                if "config" in entry:
                    dim.config = entry["config"]
        db.session.commit()
        return _serialize_profile(profile)


@blp.route("/deterministic/run")
class DeterministicRun(MethodView):
    @blp.doc(operationId="runDeterministicScoring")
    @blp.response(200, DeterministicRunResultSchema)
    @jwt_required()
    def post(self) -> dict[str, Any]:
        # Explicit manual trigger (distinct from the inbox's automatic lazy top-up): a full
        # re-score of the capped active-catalog set, e.g. after the user edits dimension
        # weights and wants every job re-ranked under the new profile, not just new arrivals.
        scored = deterministic.score_user_jobs(current_user_id(), only_unscored=False)
        return {"scored": scored}


@blp.route("/ai/estimate")
class AiEstimate(MethodView):
    @blp.doc(operationId="getAiEstimate")
    @blp.arguments(AiEstimateQuerySchema, location="query")
    @blp.response(200, AiEstimateSchema)
    @jwt_required()
    def get(self, query_args: dict[str, Any]) -> dict[str, Any]:
        uid = current_user_id()
        profile = get_or_create_default_profile(uid)
        # 0 is the "all time" sentinel (see AiEstimateQuerySchema) -> None (no recency cap).
        since_days = query_args["since_days"] or None
        return estimate.estimate_run(uid, profile, since_days=since_days)


@blp.route("/ai/run")
class AiRun(MethodView):
    @blp.doc(operationId="runAiScoring")
    @blp.arguments(AiRunRequestSchema)
    @blp.response(200, AiRunTokenSchema)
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
                since_days=data["since_days"] or None,
            )
        except background.AlreadyRunningError as exc:
            abort(409, message=str(exc))
        return {"token": token}


@blp.route("/ai/run/<string:token>")
class AiRunProgress(MethodView):
    @blp.doc(operationId="getAiRunProgress")
    @blp.response(200, AiRunProgressSchema)
    @jwt_required()
    def get(self, token: str) -> dict[str, Any]:
        state = background.progress(token, user_id=current_user_id())
        if state is None:
            abort(404, message="Unknown run token.")
        assert state is not None
        return state
