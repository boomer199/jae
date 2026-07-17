"""Tests for Fernet encryption/decryption of secrets at rest."""

from flask import Flask


def test_encrypt_decrypt_roundtrip(app: Flask) -> None:
    from jae.core import crypto

    with app.app_context():
        ciphertext = crypto.encrypt("sk-ant-secret-123")
        assert ciphertext != "sk-ant-secret-123"
        assert crypto.decrypt(ciphertext) == "sk-ant-secret-123"
