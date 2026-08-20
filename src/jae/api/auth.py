"""Auth API blueprint — register/login/refresh/me endpoints issuing JWTs.

Registration seeds a user's default settings and profile; pipeline stages are seeded lazily
(get_or_create_default_stages) on first use, matching the scoring-profile pattern.
"""

from typing import Any

from flask.views import MethodView
from flask_jwt_extended import create_access_token, create_refresh_token, jwt_required
from flask_smorest import Blueprint, abort
from sqlalchemy.exc import IntegrityError

from jae.api.schemas.auth import (
    AccessSchema,
    LoginSchema,
    MeSchema,
    RegisterSchema,
    TokenPairSchema,
)
from jae.core.models import CandidateProfile, User, UserSettings
from jae.core.security import current_user_id, hash_password, verify_password
from jae.extensions import db

blp = Blueprint("Auth", __name__, url_prefix="/api/auth", description="Authentication")


def _tokens(user: User) -> dict[str, Any]:
    identity = str(user.id)
    return {
        "access": create_access_token(identity=identity),
        "refresh": create_refresh_token(identity=identity),
        "user": user,
    }


@blp.route("/register")
class Register(MethodView):
    @blp.doc(operationId="register")
    @blp.arguments(RegisterSchema)
    @blp.response(201, TokenPairSchema)
    def post(self, data: dict[str, Any]) -> dict[str, Any]:
        email = data["email"].strip().lower()
        if db.session.query(User).filter_by(email=email).first():
            abort(409, message="Email already registered.")
        user = User(
            email=email,
            password_hash=hash_password(data["password"]),
            display_name=data["display_name"],
        )
        db.session.add(user)
        db.session.flush()
        db.session.add(UserSettings(user_id=user.id))
        db.session.add(CandidateProfile(user_id=user.id))
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            abort(409, message="Email already registered.")
        return _tokens(user)


@blp.route("/login")
class Login(MethodView):
    @blp.doc(operationId="login")
    @blp.arguments(LoginSchema)
    @blp.response(200, TokenPairSchema)
    def post(self, data: dict[str, Any]) -> dict[str, Any]:
        email = data["email"].strip().lower()
        user = db.session.query(User).filter_by(email=email).first()
        if user is None or not verify_password(data["password"], user.password_hash):
            abort(401, message="Invalid email or password.")
        assert user is not None
        if not user.is_active:
            abort(403, message="This account has been disabled.")
        return _tokens(user)


@blp.route("/refresh")
class Refresh(MethodView):
    @blp.doc(operationId="refresh")
    @blp.response(200, AccessSchema)
    @jwt_required(refresh=True)
    def post(self) -> dict[str, Any]:
        from flask_jwt_extended import get_jwt_identity

        return {"access": create_access_token(identity=get_jwt_identity())}


@blp.route("/me")
class Me(MethodView):
    @blp.doc(operationId="getMe")
    @blp.response(200, MeSchema)
    @jwt_required()
    def get(self) -> dict[str, Any]:
        from jae.core.models import RoleType

        uid = current_user_id()
        user = db.session.get(User, uid)
        if user is None:
            abort(404, message="User not found.")
        assert user is not None
        settings = db.session.query(UserSettings).filter_by(user_id=uid).first()
        role_count = db.session.query(RoleType).filter_by(user_id=uid).count()
        return {
            "user": user,
            "setup": {
                "has_api_key": bool(settings and settings.anthropic_api_key_encrypted),
                "role_type_count": role_count,
                "is_admin": user.is_admin,
            },
        }
