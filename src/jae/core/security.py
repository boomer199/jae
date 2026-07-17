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
