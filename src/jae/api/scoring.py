"""Scoring API blueprint — lazily-created profile GET/PUT, free deterministic run, local AI
cost estimate, and the gated AI run + progress poll (422, zero calls, when no key is set).
"""

from typing import Any

from flask import current_app
from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint, abort
from sqlalchemy import nulls_last

from jae.api.schemas.scoring import (
    AiEstimateQuerySchema,
    AiEstimateSchema,
    AiRunProgressSchema,
    AiRunRequestSchema,
    AiRunTokenSchema,
    ApplyPresetSchema,
    DeterministicRunResultSchema,
    PreviewRequestSchema,
    PreviewResultSchema,
    ScoringPresetSchema,
    ScoringProfileSchema,
    ScoringProfileUpdateSchema,
)
from jae.core.models import Job, JobUserState, ScoringDimension, ScoringProfile, UserSettings
from jae.core.security import current_user_id
from jae.extensions import db
from jae.scoring import background, deterministic, estimate, presets
from jae.scoring.profile import get_or_create_default_profile

# Cap on the live-preview pool: recompute the user's top-N currently-scored jobs under the proposed
# weights/gate and return the new top of that pool. Bounded so the preview stays instant.
_PREVIEW_POOL = 800
_PREVIEW_TOP = 10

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


@blp.route("/presets")
class Presets(MethodView):
    @blp.doc(operationId="listScoringPresets")
    @blp.response(200, ScoringPresetSchema(many=True))
    @jwt_required()
    def get(self) -> list[dict[str, str]]:
        return presets.list_presets()


@blp.route("/profile/apply-preset")
class ApplyPreset(MethodView):
    @blp.doc(operationId="applyScoringPreset")
    @blp.arguments(ApplyPresetSchema)
    @blp.response(200, ScoringProfileSchema)
    @jwt_required()
    def post(self, data: dict[str, Any]) -> dict[str, Any]:
        profile = get_or_create_default_profile(current_user_id())
        if data["preset"] not in presets.PRESETS:
            abort(422, message=f"Unknown preset: {data['preset']!r}")
        presets.apply_preset(profile, data["preset"])
        return _serialize_profile(profile)


@blp.route("/preview")
class Preview(MethodView):
    @blp.doc(operationId="previewScoring")
    @blp.arguments(PreviewRequestSchema)
    @blp.response(200, PreviewResultSchema)
    @jwt_required()
    def post(self, data: dict[str, Any]) -> dict[str, Any]:
        """Instant, free live preview: re-rank the user's already-scored jobs under the proposed
        weights + must-have gates (no scorer re-run, no cost). Reflects weight/gate changes only;
        keyword edits need a full 'Re-score now'."""
        uid = current_user_id()
        overrides = {
            d["key"]: {"weight": d["weight"], "required": d["required"], "min_raw": d["min_raw"]}
            for d in data["dimensions"]
        }
        rows = (
            db.session.query(Job.company, Job.title, JobUserState.deterministic_breakdown)
            .join(JobUserState, JobUserState.job_id == Job.id)
            .filter(
                JobUserState.user_id == uid,
                JobUserState.deterministic_breakdown.isnot(None),
            )
            .order_by(nulls_last(JobUserState.deterministic_score.desc()))
            .limit(_PREVIEW_POOL)
            .all()
        )
        scored = [
            {
                "company": company,
                "title": title,
                "score": deterministic.recompute_with_overrides(breakdown, overrides),
            }
            for company, title, breakdown in rows
            if breakdown
        ]
        scored.sort(key=lambda item: item["score"], reverse=True)
        return {"items": scored[:_PREVIEW_TOP], "scored_count": len(scored)}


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
