"""Signed, expiring tokens (itsdangerous, SECRET_KEY-derived) for email-verify and password-reset
links. Each purpose uses its own salt so a token minted for one flow can never be replayed on the
other; both carry only the user id and are validated by signature + max_age on read."""

from flask import current_app
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

_VERIFY_SALT = "email-verify"
_RESET_SALT = "password-reset"


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(str(current_app.config["SECRET_KEY"]))


def _dumps(user_id: int, salt: str) -> str:
    return _serializer().dumps(user_id, salt=salt)


def _loads(token: str, salt: str, max_age: int) -> int | None:
    try:
        return int(_serializer().loads(token, salt=salt, max_age=max_age))
    except (BadSignature, SignatureExpired, ValueError, TypeError):
        return None


def generate_email_verify_token(user_id: int) -> str:
    return _dumps(user_id, _VERIFY_SALT)


def verify_email_verify_token(token: str) -> int | None:
    """Return the user id if the token is a valid, unexpired verify token, else None."""
    max_age = int(current_app.config["EMAIL_VERIFY_MAX_AGE"])
    return _loads(token, _VERIFY_SALT, max_age)


def generate_password_reset_token(user_id: int) -> str:
    return _dumps(user_id, _RESET_SALT)


def verify_password_reset_token(token: str) -> int | None:
    """Return the user id if the token is a valid, unexpired reset token, else None."""
    max_age = int(current_app.config["PASSWORD_RESET_MAX_AGE"])
    return _loads(token, _RESET_SALT, max_age)
