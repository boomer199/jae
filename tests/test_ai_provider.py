"""Tests for the multi-provider AI abstraction: provider registry, make_client routing
(Anthropic SDK vs OpenAI-compatible client), the structured /chat/completions call, and
provider-scoped key validation. All provider HTTP is mocked — no live paid AI calls."""

import dataclasses
import json
from unittest.mock import MagicMock, patch

import httpx

from jae.ai import client as ai_client
from jae.ai import provider
from jae.scoring import ai as scoring_ai


@dataclasses.dataclass
class _Row:
    index: int
    text: str


@dataclasses.dataclass
class _Out:
    score: int
    tags: list[str]
    rows: list[_Row]


def test_provider_registry_defaults_and_fallback() -> None:
    assert provider.PROVIDER_CHOICES == ["anthropic", "openai", "xai", "google", "deepseek"]
    assert provider.spec_for("anthropic").default_scoring == "claude-haiku-4-5"
    assert "claude-opus-5" in provider.spec_for("anthropic").models
    assert provider.defaults_for("openai") == ("gpt-5.6-luna", "gpt-5.6-terra")
    assert provider.cheap_model_for("xai") == "grok-4-fast"
    assert provider.cheap_model_for("google") == "gemini-2.5-flash-lite"
    assert provider.cheap_model_for("deepseek") == "deepseek-chat"
    assert "gpt-5.6-sol" in provider.ALL_MODEL_CHOICES and "grok-4" in provider.ALL_MODEL_CHOICES
    # OpenAI's GPT-5 family needs max_completion_tokens; other compat providers keep max_tokens.
    assert provider.spec_for("openai").token_param == "max_completion_tokens"
    assert provider.spec_for("deepseek").token_param == "max_tokens"
    # An unknown provider falls back to anthropic rather than raising.
    assert provider.spec_for("nonsense").key == "anthropic"


def test_make_client_routes_anthropic_to_the_sdk() -> None:
    with patch("jae.scoring.ai.anthropic.Anthropic") as ctor:
        scoring_ai.make_client("sk-ant-x")  # provider defaults to anthropic
    ctor.assert_called_once_with(api_key="sk-ant-x")


def test_make_client_routes_openai_and_xai_to_compat_client() -> None:
    openai_client = scoring_ai.make_client("sk-openai-x", "openai")
    xai_client = scoring_ai.make_client("xai-key-x", "xai")
    assert isinstance(openai_client, provider.OpenAICompatClient)
    assert isinstance(xai_client, provider.OpenAICompatClient)
    assert openai_client._base_url == "https://api.openai.com/v1"
    assert xai_client._base_url == "https://api.x.ai/v1"


def test_openai_structured_call_parses_output_and_returns_usage() -> None:
    client = provider.make_client("openai", "sk-openai-x")
    content = json.dumps({"score": 88, "tags": ["a", "b"], "rows": [{"index": 2, "text": "hi"}]})
    body = {
        "choices": [{"message": {"content": content}}],
        "usage": {"prompt_tokens": 120, "completion_tokens": 30},
    }
    resp = MagicMock()
    resp.json.return_value = body
    resp.raise_for_status.return_value = None

    with (
        patch("jae.ai.provider.httpx.post", return_value=resp) as post,
        client.messages.stream(
            model="gpt-4o",
            max_tokens=100,
            system="trusted system prompt",
            messages=[{"role": "user", "content": "untrusted posting"}],
            output_format=_Out,
        ) as stream,
    ):
        message = stream.get_final_message()

    parsed = message.parsed_output
    assert isinstance(parsed, _Out)
    assert parsed.score == 88
    assert parsed.tags == ["a", "b"]
    assert parsed.rows == [_Row(index=2, text="hi")]  # nested dataclass coerced
    assert (message.usage.input_tokens, message.usage.output_tokens) == (120, 30)

    # Request shape: system folded into messages, json_schema structured output, right endpoint.
    assert post.call_args.args[0] == "https://api.openai.com/v1/chat/completions"
    sent = post.call_args.kwargs["json"]
    assert sent["model"] == "gpt-4o"
    assert sent["max_completion_tokens"] == 100  # OpenAI uses max_completion_tokens, not max_tokens
    assert "max_tokens" not in sent
    assert sent["messages"][0] == {"role": "system", "content": "trusted system prompt"}
    assert sent["messages"][1] == {"role": "user", "content": "untrusted posting"}
    schema = sent["response_format"]["json_schema"]["schema"]
    assert sent["response_format"]["type"] == "json_schema"
    assert schema["properties"]["score"]["type"] == "integer"
    assert schema["properties"]["rows"]["items"]["properties"]["text"]["type"] == "string"
    assert post.call_args.kwargs["headers"]["Authorization"] == "Bearer sk-openai-x"


def test_validate_key_openai_ok_hits_openai_models() -> None:
    with patch("jae.ai.provider.httpx.get", return_value=MagicMock(status_code=200)) as get:
        result = provider.validate_key("openai", "sk-openai-good")
    assert result == {"ok": True, "error": None}
    assert get.call_args.args[0] == "https://api.openai.com/v1/models"
    assert get.call_args.kwargs["headers"]["Authorization"] == "Bearer sk-openai-good"


def test_validate_key_xai_invalid_on_401() -> None:
    with patch("jae.ai.provider.httpx.get", return_value=MagicMock(status_code=401)) as get:
        result = provider.validate_key("xai", "bad")
    assert result == {"ok": False, "error": "invalid_key"}
    assert get.call_args.args[0] == "https://api.x.ai/v1/models"


def test_validate_key_unreachable_on_http_error() -> None:
    with patch("jae.ai.provider.httpx.get", side_effect=httpx.ConnectError("boom")):
        assert provider.validate_key("openai", "x") == {"ok": False, "error": "unreachable"}


def test_ai_client_validate_key_delegates_to_provider_for_openai() -> None:
    with patch("jae.ai.provider.httpx.get", return_value=MagicMock(status_code=200)) as get:
        result = ai_client.validate_key("sk-openai", "openai")
    assert result == {"ok": True, "error": None}
    assert "api.openai.com" in get.call_args.args[0]
