"""Fernet symmetric encryption for at-rest secrets (e.g. the user's Anthropic API key)."""

from cryptography.fernet import Fernet
from flask import current_app


def _fernet() -> Fernet:
    return Fernet(str(current_app.config["ENCRYPTION_KEY"]))


def encrypt(plaintext: str) -> str:
    return _fernet().encrypt(plaintext.encode()).decode()


def decrypt(ciphertext: str) -> str:
    return _fernet().decrypt(ciphertext.encode()).decode()
