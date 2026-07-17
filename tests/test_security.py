"""Tests for argon2 password hashing and verification."""

from jae.core import security


def test_hash_and_verify_password() -> None:
    hashed = security.hash_password("hunter2length")
    assert hashed != "hunter2length"
    assert security.verify_password("hunter2length", hashed) is True
    assert security.verify_password("wrong", hashed) is False
