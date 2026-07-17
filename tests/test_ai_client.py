"""Tests for Anthropic API key validation (models.list zero-cost check)."""

from unittest.mock import MagicMock, patch

import anthropic


def test_validate_key_ok() -> None:
    from jae.ai import client

    fake = MagicMock()
    fake.models.list.return_value = MagicMock()
    with patch("jae.ai.client.anthropic.Anthropic", return_value=fake) as ctor:
        result = client.validate_key("sk-ant-good")
    assert result == {"ok": True, "error": None}
    ctor.assert_called_once()
    fake.models.list.assert_called_once()


def test_validate_key_invalid() -> None:
    from jae.ai import client

    fake = MagicMock()
    fake.models.list.side_effect = anthropic.AuthenticationError(
        message="bad key", response=MagicMock(status_code=401), body=None
    )
    with patch("jae.ai.client.anthropic.Anthropic", return_value=fake):
        result = client.validate_key("sk-ant-bad")
    assert result == {"ok": False, "error": "invalid_key"}


def test_validate_key_unreachable() -> None:
    from jae.ai import client

    fake = MagicMock()
    fake.models.list.side_effect = anthropic.APIConnectionError(request=MagicMock())
    with patch("jae.ai.client.anthropic.Anthropic", return_value=fake):
        result = client.validate_key("sk-ant-x")
    assert result == {"ok": False, "error": "unreachable"}
