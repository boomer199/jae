"""API key validation against the SELECTED provider: Anthropic via a zero-token models.list
call; OpenAI/xAI via a zero-cost GET /models on their REST API (jae.ai.provider)."""

import anthropic

from jae.ai import provider as ai_provider


def validate_key(plaintext: str, provider: str = ai_provider.ANTHROPIC) -> dict[str, object]:
    if provider != ai_provider.ANTHROPIC:
        return ai_provider.validate_key(provider, plaintext)
    try:
        client = anthropic.Anthropic(api_key=plaintext, timeout=10.0)
        client.models.list()
    except anthropic.AuthenticationError:
        return {"ok": False, "error": "invalid_key"}
    except anthropic.AnthropicError:
        return {"ok": False, "error": "unreachable"}
    return {"ok": True, "error": None}
