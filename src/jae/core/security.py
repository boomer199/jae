"""Password hashing (argon2) and JWT-identity helpers used across the API."""

from flask_jwt_extended import get_jwt_identity
from passlib.context import CryptContext

_pwd = CryptContext(schemes=["argon2"], deprecated="auto")


def hash_password(password: str) -> str:
    return _pwd.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    return _pwd.verify(password, hashed)


def current_user_id() -> int:
    return int(get_jwt_identity())


def current_user_is_admin() -> bool:
    """True if the JWT-authenticated caller has User.is_admin set."""
    from jae.core.models import User
    from jae.extensions import db

    user = db.session.get(User, current_user_id())
    return user is not None and user.is_admin
