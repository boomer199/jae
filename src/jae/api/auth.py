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
    PasswordResetConfirmSchema,
    PasswordResetRequestSchema,
    RegisterSchema,
    StatusSchema,
    TokenPairSchema,
    VerifyEmailQuerySchema,
    VerifyEmailResultSchema,
)
from jae.core.account import delete_user
from jae.core.models import CandidateProfile, User, UserSettings
from jae.core.security import current_user_id, hash_password, verify_password
from jae.core.tokens import (
    generate_email_verify_token,
    generate_password_reset_token,
    verify_email_verify_token,
    verify_password_reset_token,
)
from jae.extensions import db
from jae.mail.messages import send_password_reset_email, send_verification_email

blp = Blueprint("Auth", __name__, url_prefix="/api/auth", description="Authentication")


def _tokens(user: User) -> dict[str, Any]:
    identity = str(user.id)
    return {
        "access": create_access_token(identity=identity),
        "refresh": create_refresh_token(identity=identity),
        "user": user,
    }


def seed_new_user(
    email: str, password_hash: str, display_name: str, email_verified: bool = False
) -> User:
    """Create a User with its default settings + profile rows (added to the session, not
    committed). Shared by password registration and Google find-or-create so both signup paths
    provision an identical account shape."""
    user = User(
        email=email,
        password_hash=password_hash,
        display_name=display_name,
        email_verified=email_verified,
    )
    db.session.add(user)
    db.session.flush()
    db.session.add(UserSettings(user_id=user.id))
    db.session.add(CandidateProfile(user_id=user.id))
    return user


@blp.route("/register")
class Register(MethodView):
    @blp.doc(operationId="register")
    @blp.arguments(RegisterSchema)
    @blp.response(201, TokenPairSchema)
    def post(self, data: dict[str, Any]) -> dict[str, Any]:
        email = data["email"].strip().lower()
        if db.session.query(User).filter_by(email=email).first():
            abort(409, message="Email already registered.")
        user = seed_new_user(
            email=email,
            password_hash=hash_password(data["password"]),
            display_name=data["display_name"],
        )
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            abort(409, message="Email already registered.")
        # Best-effort verify email; a mail failure never blocks a successful registration.
        send_verification_email(user.email, generate_email_verify_token(user.id))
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


@blp.route("/verify-email")
class VerifyEmail(MethodView):
    @blp.doc(operationId="verifyEmail")
    @blp.arguments(VerifyEmailQuerySchema, location="query")
    @blp.response(200, VerifyEmailResultSchema)
    def get(self, args: dict[str, Any]) -> dict[str, Any]:
        return self._consume(args["token"])

    @blp.doc(operationId="verifyEmailPost")
    @blp.arguments(VerifyEmailQuerySchema, location="query")
    @blp.response(200, VerifyEmailResultSchema)
    def post(self, args: dict[str, Any]) -> dict[str, Any]:
        return self._consume(args["token"])

    def _consume(self, token: str) -> dict[str, Any]:
        user_id = verify_email_verify_token(token)
        if user_id is None:
            abort(400, message="Invalid or expired verification link.")
        user = db.session.get(User, user_id)
        if user is None:
            abort(400, message="Invalid or expired verification link.")
        assert user is not None
        user.email_verified = True
        db.session.commit()
        return {"email_verified": True}


@blp.route("/resend-verification")
class ResendVerification(MethodView):
    @blp.doc(operationId="resendVerification")
    @blp.response(200, StatusSchema)
    @jwt_required()
    def post(self) -> dict[str, Any]:
        """Re-send the email-verification link to the signed-in user. Always 200 (also when the
        address is already verified, so the response can't be used to probe state). Verification is
        non-blocking, so a mail failure is swallowed rather than surfaced."""
        user = db.session.get(User, current_user_id())
        if user is not None and not user.email_verified:
            send_verification_email(user.email, generate_email_verify_token(user.id))
        return {"status": "ok"}


@blp.route("/password-reset/request")
class PasswordResetRequest(MethodView):
    @blp.doc(operationId="passwordResetRequest")
    @blp.arguments(PasswordResetRequestSchema)
    @blp.response(200, StatusSchema)
    def post(self, data: dict[str, Any]) -> dict[str, Any]:
        # Enumeration-safe: always 200 with the same body, whether or not the email exists.
        email = data["email"].strip().lower()
        user = db.session.query(User).filter_by(email=email).first()
        if user is not None:
            send_password_reset_email(user.email, generate_password_reset_token(user.id))
        return {"status": "ok"}


@blp.route("/password-reset/confirm")
class PasswordResetConfirm(MethodView):
    @blp.doc(operationId="passwordResetConfirm")
    @blp.arguments(PasswordResetConfirmSchema)
    @blp.response(200, StatusSchema)
    def post(self, data: dict[str, Any]) -> dict[str, Any]:
        user_id = verify_password_reset_token(data["token"])
        if user_id is None:
            abort(400, message="Invalid or expired reset link.")
        user = db.session.get(User, user_id)
        if user is None:
            abort(400, message="Invalid or expired reset link.")
        assert user is not None
        user.password_hash = hash_password(data["new_password"])
        db.session.commit()
        return {"status": "ok"}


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

    @blp.doc(operationId="deleteAccount")
    @blp.response(204)
    @jwt_required()
    def delete(self) -> None:
        """Permanently delete the current user's account and every row they own."""
        delete_user(current_user_id())
