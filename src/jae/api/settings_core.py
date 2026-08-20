"""Settings-core API blueprint — candidate profile, AI provider + encrypted key, and model prefs."""

from typing import Any

from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint, abort

from jae.ai import provider as ai_provider
from jae.ai.client import validate_key
from jae.api.schemas.settings import (
    ApiKeyPutSchema,
    ApiKeyResultSchema,
    ApiKeyStatusSchema,
    ModelsResultSchema,
    ModelsSchema,
    ProfileSchema,
    ValidationSchema,
)
from jae.core import crypto
from jae.core.models import CandidateProfile, UserSettings
from jae.core.security import current_user_id
from jae.extensions import db

blp = Blueprint("SettingsCore", __name__, url_prefix="/api/settings", description="Settings")


def _profile() -> CandidateProfile:
    return db.session.query(CandidateProfile).filter_by(user_id=current_user_id()).one()


def _settings() -> UserSettings:
    return db.session.query(UserSettings).filter_by(user_id=current_user_id()).one()


@blp.route("/profile")
class Profile(MethodView):
    @blp.doc(operationId="getProfile")
    @blp.response(200, ProfileSchema)
    @jwt_required()
    def get(self) -> CandidateProfile:
        return _profile()

    @blp.doc(operationId="putProfile")
    @blp.arguments(ProfileSchema)
    @blp.response(200, ProfileSchema)
    @jwt_required()
    def put(self, data: dict[str, Any]) -> CandidateProfile:
        # Partial update: only overwrite fields the caller actually sent (None = omitted), so the
        # facts editor and the structured-profile editor never clobber each other's slice.
        profile = _profile()
        if data["facts"] is not None:
            profile.facts = data["facts"]
        if data["resume_text"] is not None:
            profile.resume_text = data["resume_text"]
        if data["structured_profile"] is not None:
            profile.structured_profile = data["structured_profile"]
        db.session.commit()
        return profile


@blp.route("/api-key")
class ApiKey(MethodView):
    @blp.doc(operationId="getApiKey")
    @blp.response(200, ApiKeyStatusSchema)
    @jwt_required()
    def get(self) -> dict[str, Any]:
        s = _settings()
        return {
            "configured": bool(s.anthropic_api_key_encrypted),
            "last4": s.anthropic_api_key_last4,
            "provider": s.ai_provider,
        }

    @blp.doc(operationId="putApiKey")
    @blp.arguments(ApiKeyPutSchema)
    @blp.response(200, ApiKeyResultSchema)
    @jwt_required()
    def put(self, data: dict[str, Any]) -> dict[str, Any]:
        s = _settings()
        key = data["key"].strip()
        provider = data.get("provider") or s.ai_provider or ai_provider.ANTHROPIC
        # Switching provider resets the default scoring/drafting models to that provider's defaults
        # so downstream code always resolves a model that is valid for the selected provider.
        if provider != s.ai_provider:
            s.default_model_scoring, s.default_model_drafting = ai_provider.defaults_for(provider)
        s.ai_provider = provider
        s.anthropic_api_key_encrypted = crypto.encrypt(key)
        s.anthropic_api_key_last4 = key[-4:]
        db.session.commit()
        return {
            "configured": True,
            "last4": s.anthropic_api_key_last4,
            "provider": provider,
            "validation": validate_key(key, provider),
        }

    @blp.doc(operationId="deleteApiKey")
    @blp.response(200, ApiKeyStatusSchema)
    @jwt_required()
    def delete(self) -> dict[str, Any]:
        s = _settings()
        s.anthropic_api_key_encrypted = None
        s.anthropic_api_key_last4 = None
        db.session.commit()
        return {"configured": False, "last4": None, "provider": s.ai_provider}


@blp.route("/api-key/validate")
class ApiKeyValidate(MethodView):
    @blp.doc(operationId="validateApiKey")
    @blp.response(200, ValidationSchema)
    @jwt_required()
    def post(self) -> dict[str, Any]:
        s = _settings()
        encrypted = s.anthropic_api_key_encrypted
        if not encrypted:
            abort(400, message="No API key stored.")
        assert encrypted is not None
        return validate_key(crypto.decrypt(encrypted), s.ai_provider)


@blp.route("/models")
class Models(MethodView):
    @blp.doc(operationId="getModels")
    @blp.response(200, ModelsResultSchema)
    @jwt_required()
    def get(self) -> dict[str, Any]:
        s = _settings()
        return {
            "default_model_scoring": s.default_model_scoring,
            "default_model_drafting": s.default_model_drafting,
            "choices": ai_provider.choices_for(s.ai_provider),
            "provider": s.ai_provider,
            "providers": ai_provider.providers_info(),
        }

    @blp.doc(operationId="putModels")
    @blp.arguments(ModelsSchema)
    @blp.response(200, ModelsResultSchema)
    @jwt_required()
    def put(self, data: dict[str, Any]) -> dict[str, Any]:
        s = _settings()
        s.default_model_scoring = data["default_model_scoring"]
        s.default_model_drafting = data["default_model_drafting"]
        db.session.commit()
        return {
            "default_model_scoring": s.default_model_scoring,
            "default_model_drafting": s.default_model_drafting,
            "choices": ai_provider.choices_for(s.ai_provider),
            "provider": s.ai_provider,
            "providers": ai_provider.providers_info(),
        }
