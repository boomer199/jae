"""Tests for multi-provider AI-key settings: provider defaults to anthropic (existing keys keep
working), switching to openai/xai stores the provider + key and resets model defaults, and both
put/validate hit the SELECTED provider. All provider HTTP is mocked — no live paid AI calls."""

from unittest.mock import MagicMock, patch

from flask.testing import FlaskClient


def _auth(client: FlaskClient, email: str = "a@example.com") -> dict:
    reg = client.post(
        "/api/auth/register",
        json={"email": email, "password": "hunter2length", "display_name": "A"},
    ).get_json()
    return {"Authorization": f"Bearer {reg['access']}"}


def test_provider_defaults_to_anthropic_and_existing_key_flow_unchanged(
    client: FlaskClient,
) -> None:
    h = _auth(client)
    assert client.get("/api/settings/api-key", headers=h).get_json()["provider"] == "anthropic"

    with patch("jae.api.settings_core.validate_key", return_value={"ok": True, "error": None}):
        put = client.put(
            "/api/settings/api-key", headers=h, json={"key": "sk-ant-abcd1234wxyz"}
        ).get_json()
    assert put["provider"] == "anthropic"
    assert put["last4"] == "wxyz"

    models = client.get("/api/settings/models", headers=h).get_json()
    assert models["provider"] == "anthropic"
    assert models["default_model_scoring"] == "claude-haiku-4-5"
    assert models["choices"] == [
        "claude-haiku-4-5",
        "claude-sonnet-5",
        "claude-opus-5",
        "claude-fable-5",
    ]


def test_selecting_openai_stores_provider_and_resets_model_defaults(client: FlaskClient) -> None:
    h = _auth(client)
    with patch("jae.api.settings_core.validate_key", return_value={"ok": True, "error": None}):
        put = client.put(
            "/api/settings/api-key",
            headers=h,
            json={"key": "sk-openai-1234", "provider": "openai"},
        ).get_json()
    assert put["provider"] == "openai"
    assert put["last4"] == "1234"

    # Provider persists, and the default models reset to openai's so downstream stays valid.
    assert client.get("/api/settings/api-key", headers=h).get_json()["provider"] == "openai"
    models = client.get("/api/settings/models", headers=h).get_json()
    assert models["provider"] == "openai"
    assert models["default_model_scoring"] == "gpt-5.6-luna"
    assert models["default_model_drafting"] == "gpt-5.6-terra"
    assert models["choices"] == ["gpt-5.6-luna", "gpt-5.6-terra", "gpt-5.6-sol", "gpt-5.1"]
    assert [p["key"] for p in models["providers"]] == [
        "anthropic",
        "openai",
        "xai",
        "google",
        "deepseek",
    ]


def test_put_api_key_validates_against_the_selected_provider(client: FlaskClient) -> None:
    h = _auth(client)
    with patch("jae.ai.provider.httpx.get", return_value=MagicMock(status_code=200)) as get:
        out = client.put(
            "/api/settings/api-key",
            headers=h,
            json={"key": "xai-secret-key", "provider": "xai"},
        ).get_json()
    assert out["provider"] == "xai"
    assert out["validation"] == {"ok": True, "error": None}
    assert "api.x.ai" in get.call_args.args[0]  # validation hit xAI, not Anthropic


def test_validate_endpoint_uses_the_stored_provider(client: FlaskClient) -> None:
    h = _auth(client)
    with patch("jae.ai.provider.httpx.get", return_value=MagicMock(status_code=401)):
        client.put(
            "/api/settings/api-key",
            headers=h,
            json={"key": "openai-xyz-key", "provider": "openai"},
        )
    with patch("jae.ai.provider.httpx.get", return_value=MagicMock(status_code=200)) as get:
        result = client.post("/api/settings/api-key/validate", headers=h).get_json()
    assert result == {"ok": True, "error": None}
    assert "api.openai.com" in get.call_args.args[0]


def test_put_models_accepts_cross_provider_models_and_rejects_unknown(client: FlaskClient) -> None:
    h = _auth(client)
    ok = client.put(
        "/api/settings/models",
        headers=h,
        json={"default_model_scoring": "gpt-5.6-luna", "default_model_drafting": "grok-4"},
    )
    assert ok.status_code == 200
    bad = client.put(
        "/api/settings/models",
        headers=h,
        json={"default_model_scoring": "gpt-4", "default_model_drafting": "grok-3"},
    )
    assert bad.status_code == 422
