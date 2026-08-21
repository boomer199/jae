"""Multi-provider AI abstraction: maps a user's ai_provider (anthropic | openai | xai) + key +
model to a client exposing the SAME messages.stream(...)->parsed_output surface every scoring/
drafting/materials call site already uses, so non-Anthropic providers route through those call
sites unchanged. Anthropic keeps the official SDK (constructed in scoring.ai.make_client); OpenAI
and xAI use their OpenAI-compatible /chat/completions REST API via httpx with json_schema output.
"""

from __future__ import annotations

import dataclasses
import json
import types
import typing
from dataclasses import dataclass
from typing import Any

import httpx

if typing.TYPE_CHECKING:
    import anthropic

ANTHROPIC = "anthropic"
OPENAI = "openai"
XAI = "xai"
GOOGLE = "google"
DEEPSEEK = "deepseek"


@dataclass(frozen=True)
class ProviderSpec:
    """Static per-provider metadata: display label, the OpenAI-compatible REST base (empty for
    Anthropic, which uses its own SDK), the selectable model ids, the provider-appropriate
    default scoring/drafting/cheap models, and the completion-token parameter name (OpenAI's
    GPT-5 family rejects `max_tokens` and requires `max_completion_tokens`)."""

    key: str
    label: str
    base_url: str
    models: tuple[str, ...]
    default_scoring: str
    default_drafting: str
    cheap_model: str
    token_param: str = "max_tokens"


# Model ids and prices (see scoring.defaults.MODEL_PRICES) are the providers' current public
# offerings; these are BYO-key, so the running cost is the user's. Defaults lean cheap for
# scoring, mid for drafting, matching the Anthropic haiku/sonnet split. OpenAI/xAI/Google/DeepSeek
# all speak the OpenAI chat/completions dialect and share OpenAICompatClient.
PROVIDERS: dict[str, ProviderSpec] = {
    ANTHROPIC: ProviderSpec(
        key=ANTHROPIC,
        label="Anthropic (Claude)",
        base_url="",
        models=("claude-haiku-4-5", "claude-sonnet-5", "claude-opus-5", "claude-fable-5"),
        default_scoring="claude-haiku-4-5",
        default_drafting="claude-sonnet-5",
        cheap_model="claude-haiku-4-5",
    ),
    OPENAI: ProviderSpec(
        key=OPENAI,
        label="OpenAI",
        base_url="https://api.openai.com/v1",
        models=("gpt-5.6-luna", "gpt-5.6-terra", "gpt-5.6-sol", "gpt-5.1"),
        default_scoring="gpt-5.6-luna",
        default_drafting="gpt-5.6-terra",
        cheap_model="gpt-5.6-luna",
        token_param="max_completion_tokens",
    ),
    XAI: ProviderSpec(
        key=XAI,
        label="xAI (Grok)",
        base_url="https://api.x.ai/v1",
        models=("grok-4-fast", "grok-4", "grok-3"),
        default_scoring="grok-4-fast",
        default_drafting="grok-4",
        cheap_model="grok-4-fast",
    ),
    GOOGLE: ProviderSpec(
        key=GOOGLE,
        label="Google (Gemini)",
        base_url="https://generativelanguage.googleapis.com/v1beta/openai",
        models=("gemini-2.5-flash-lite", "gemini-2.5-flash", "gemini-2.5-pro"),
        default_scoring="gemini-2.5-flash",
        default_drafting="gemini-2.5-pro",
        cheap_model="gemini-2.5-flash-lite",
    ),
    DEEPSEEK: ProviderSpec(
        key=DEEPSEEK,
        label="DeepSeek",
        base_url="https://api.deepseek.com",
        models=("deepseek-chat", "deepseek-reasoner"),
        default_scoring="deepseek-chat",
        default_drafting="deepseek-reasoner",
        cheap_model="deepseek-chat",
    ),
}

PROVIDER_CHOICES: list[str] = list(PROVIDERS.keys())
# Union of every provider's models — the static validation set for the /models endpoint, kept
# permissive so any provider's model is accepted while an outright-unknown id (e.g. "gpt-4") 422s.
ALL_MODEL_CHOICES: list[str] = [m for spec in PROVIDERS.values() for m in spec.models]

_HTTP_TIMEOUT = 120.0
_VALIDATE_TIMEOUT = 10.0


def spec_for(provider: str) -> ProviderSpec:
    return PROVIDERS.get(provider) or PROVIDERS[ANTHROPIC]


def cheap_model_for(provider: str) -> str:
    return spec_for(provider).cheap_model


def choices_for(provider: str) -> list[str]:
    """The selectable model ids for a provider — what the /models endpoint returns as `choices`."""
    return list(spec_for(provider).models)


def defaults_for(provider: str) -> tuple[str, str]:
    """(default_scoring, default_drafting) for a provider — used to reset a user's model prefs to
    valid values when they switch provider."""
    spec = spec_for(provider)
    return spec.default_scoring, spec.default_drafting


def providers_info() -> list[dict[str, object]]:
    """Provider menu for the settings UI: key/label/models per provider so the provider <select>
    and per-provider model dropdowns can be built (and switched) without extra round trips."""
    return [{"key": s.key, "label": s.label, "models": list(s.models)} for s in PROVIDERS.values()]


def _json_type(tp: Any) -> dict[str, Any]:
    """Map a dataclass field annotation to a JSON-schema fragment. Handles the scalar types,
    list[str] / list[<dataclass>], and nested dataclasses the structured output_format classes
    use (AiResult, Draft, Classification, LocationVerdict, RephraseOutput, MapOutput, ...)."""
    if dataclasses.is_dataclass(tp):
        return _dataclass_schema(tp)
    origin = typing.get_origin(tp)
    if origin in (list, typing.List):  # noqa: UP006 - typing.List guard for older annotations
        (item_tp,) = typing.get_args(tp) or (str,)
        return {"type": "array", "items": _json_type(item_tp)}
    if origin in (typing.Union, types.UnionType):
        # Optional[T] / T | None → schema of the non-None arm; providers get a plain type.
        args = [a for a in typing.get_args(tp) if a is not type(None)]
        return _json_type(args[0]) if args else {"type": "string"}
    return {
        int: {"type": "integer"},
        float: {"type": "number"},
        bool: {"type": "boolean"},
        str: {"type": "string"},
    }.get(tp, {"type": "string"})


def _dataclass_schema(cls: Any) -> dict[str, Any]:
    hints = typing.get_type_hints(cls)
    props = {f.name: _json_type(hints.get(f.name, str)) for f in dataclasses.fields(cls)}
    return {
        "type": "object",
        "properties": props,
        "required": list(props.keys()),
        "additionalProperties": False,
    }


def _coerce(tp: Any, value: Any) -> Any:
    """Build a typed value (nested dataclass instances, typed lists) from parsed JSON, so callers
    reading `.parsed_output` get the same shape the Anthropic SDK's output_format would return."""
    if dataclasses.is_dataclass(tp):
        return _coerce_dataclass(tp, value if isinstance(value, dict) else {})
    origin = typing.get_origin(tp)
    if origin in (list, typing.List):  # noqa: UP006
        (item_tp,) = typing.get_args(tp) or (str,)
        return [_coerce(item_tp, v) for v in (value or [])]
    if origin in (typing.Union, types.UnionType):
        args = [a for a in typing.get_args(tp) if a is not type(None)]
        return _coerce(args[0], value) if (args and value is not None) else value
    if tp is bool:
        return bool(value)
    if tp is int:
        return int(value) if value not in (None, "") else 0
    if tp is float:
        return float(value) if value not in (None, "") else 0.0
    if tp is str:
        return "" if value is None else str(value)
    return value


def _coerce_dataclass(cls: Any, data: dict[str, Any]) -> Any:
    hints = typing.get_type_hints(cls)
    kwargs = {
        f.name: _coerce(hints.get(f.name, str), data.get(f.name)) for f in dataclasses.fields(cls)
    }
    return cls(**kwargs)


class _Usage:
    """Minimal usage stand-in exposing .input_tokens / .output_tokens like the Anthropic SDK."""

    def __init__(self, input_tokens: int, output_tokens: int) -> None:
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens


class _FinalMessage:
    def __init__(self, parsed_output: Any, usage: _Usage) -> None:
        self.parsed_output = parsed_output
        self.usage = usage


class _StreamContext:
    """Mimics the Anthropic SDK's streaming context manager: the HTTP call runs in
    get_final_message() so failures surface inside the caller's `with` block, exactly as the SDK
    behaves — the call sites already isolate per-item failures around this."""

    def __init__(
        self, client: OpenAICompatClient, request: dict[str, Any], output_format: Any
    ) -> None:
        self._client = client
        self._request = request
        self._output_format = output_format

    def __enter__(self) -> _StreamContext:
        return self

    def __exit__(self, *_exc: Any) -> typing.Literal[False]:
        return False

    def get_final_message(self) -> _FinalMessage:
        return self._client._complete(self._request, self._output_format)


class _Messages:
    def __init__(self, client: OpenAICompatClient) -> None:
        self._client = client

    def stream(
        self,
        *,
        model: str,
        max_tokens: int,
        system: str,
        messages: list[dict[str, Any]],
        output_format: Any = None,
        thinking: Any = None,  # noqa: ARG002 - accepted for surface parity; ignored (OpenAI/xAI)
        **_ignored: Any,
    ) -> _StreamContext:
        chat_messages = [{"role": "system", "content": system}, *messages]
        request: dict[str, Any] = {
            "model": model,
            # OpenAI's GPT-5 family rejects `max_tokens`; the spec supplies the right key name.
            self._client._token_param: max_tokens,
            "messages": chat_messages,
        }
        if output_format is not None:
            request["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": output_format.__name__,
                    "schema": _dataclass_schema(output_format),
                    "strict": True,
                },
            }
        return _StreamContext(self._client, request, output_format)


class _Models:
    def __init__(self, client: OpenAICompatClient) -> None:
        self._client = client

    def list(self) -> Any:
        """Zero-cost reachability/auth check (mirrors anthropic client.models.list())."""
        resp = self._client._get("/models", timeout=_VALIDATE_TIMEOUT)
        resp.raise_for_status()
        return resp.json()


class OpenAICompatClient:
    """An OpenAI-compatible (OpenAI, xAI/Grok) client that quacks like the parts of the Anthropic
    SDK the JAE call sites touch — `.messages.stream(...)` and `.models.list()` — so those call
    sites need no per-provider branching. One structured /chat/completions call per request."""

    def __init__(self, api_key: str, base_url: str, token_param: str = "max_tokens") -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._token_param = token_param
        self.messages = _Messages(self)
        self.models = _Models(self)

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"}

    def _get(self, path: str, *, timeout: float) -> httpx.Response:
        return httpx.get(f"{self._base_url}{path}", headers=self._headers(), timeout=timeout)

    def _complete(self, request: dict[str, Any], output_format: Any) -> _FinalMessage:
        resp = httpx.post(
            f"{self._base_url}/chat/completions",
            headers=self._headers(),
            json=request,
            timeout=_HTTP_TIMEOUT,
        )
        resp.raise_for_status()
        body = resp.json()
        content = body["choices"][0]["message"]["content"]
        usage = body.get("usage") or {}
        tokens = _Usage(
            input_tokens=int(usage.get("prompt_tokens", 0)),
            output_tokens=int(usage.get("completion_tokens", 0)),
        )
        parsed = None
        if output_format is not None and content:
            parsed = _coerce_dataclass(output_format, json.loads(content))
        return _FinalMessage(parsed, tokens)


# Any AI client the call sites accept: the Anthropic SDK (anthropic provider) or the
# OpenAI-compatible client (openai/xai). Both expose messages.stream(...)->parsed_output.
AIClient = typing.Union["anthropic.Anthropic", OpenAICompatClient]


def make_client(provider: str, api_key: str) -> OpenAICompatClient:
    """Build the OpenAI-compatible client for a non-Anthropic provider. Anthropic never reaches
    here — scoring.ai.make_client keeps its official-SDK path (unchanged) for that provider."""
    spec = spec_for(provider)
    if not spec.base_url:
        raise ValueError(f"{provider!r} has no OpenAI-compatible endpoint; use the Anthropic SDK.")
    return OpenAICompatClient(api_key, spec.base_url, spec.token_param)


def validate_key(provider: str, plaintext: str) -> dict[str, object]:
    """Validate a key against the SELECTED provider's REST API with a zero-cost GET /models.
    Returns the same {ok, error} shape as the Anthropic validator in ai.client."""
    spec = spec_for(provider)
    try:
        resp = httpx.get(
            f"{spec.base_url}/models",
            headers={"Authorization": f"Bearer {plaintext}"},
            timeout=_VALIDATE_TIMEOUT,
        )
    except httpx.HTTPError:
        return {"ok": False, "error": "unreachable"}
    if resp.status_code in (401, 403):
        return {"ok": False, "error": "invalid_key"}
    if resp.status_code >= 400:
        return {"ok": False, "error": "unreachable"}
    return {"ok": True, "error": None}
