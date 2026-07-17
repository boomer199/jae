"""Anthropic API key validation via a zero-token `models.list` call."""

import anthropic


def validate_key(plaintext: str) -> dict[str, object]:
    try:
        client = anthropic.Anthropic(api_key=plaintext, timeout=10.0)
        client.models.list()
    except anthropic.AuthenticationError:
        return {"ok": False, "error": "invalid_key"}
    except anthropic.AnthropicError:
        return {"ok": False, "error": "unreachable"}
    return {"ok": True, "error": None}
