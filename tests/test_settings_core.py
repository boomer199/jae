"""Tests for core settings API — profile, encrypted API key storage, model selection."""

from unittest.mock import patch

from flask.testing import FlaskClient


def _auth(client: FlaskClient, email: str = "a@example.com") -> dict:
    reg = client.post(
        "/api/auth/register",
        json={"email": email, "password": "hunter2length", "display_name": "A"},
    ).get_json()
    return {"Authorization": f"Bearer {reg['access']}"}


def test_profile_get_put(client: FlaskClient) -> None:
    h = _auth(client)
    assert client.get("/api/settings/profile", headers=h).get_json() == {
        "facts": "",
        "resume_text": "",
        "structured_profile": {},
    }
    put = client.put(
        "/api/settings/profile",
        headers=h,
        json={"facts": "US work auth", "resume_text": "Everett ..."},
    )
    assert put.get_json()["facts"] == "US work auth"
    assert client.get("/api/settings/profile", headers=h).get_json()["resume_text"] == "Everett ..."


def test_profile_structured_profile_round_trips_and_is_user_scoped(client: FlaskClient) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    structured = {
        "identity": {"name": "Everett", "university": "State U", "major": ["CS"]},
        "languages": {"expert": ["Python"], "proficient": ["TypeScript"]},
        "locations": {"preferred": ["Remote"], "remote": True},
        "work_style": {"deal_breakers": ["no equity"]},
    }
    put = client.put(
        "/api/settings/profile",
        headers=ha,
        json={"facts": "", "resume_text": "", "structured_profile": structured},
    )
    assert put.get_json()["structured_profile"] == structured

    got = client.get("/api/settings/profile", headers=ha).get_json()
    assert got["structured_profile"] == structured

    got_b = client.get("/api/settings/profile", headers=hb).get_json()
    assert got_b["structured_profile"] == {}


def test_api_key_put_never_returns_plaintext(client: FlaskClient, app) -> None:
    h = _auth(client)
    with patch("jae.api.settings_core.validate_key", return_value={"ok": True, "error": None}):
        put = client.put("/api/settings/api-key", headers=h, json={"key": "sk-ant-abcd1234wxyz"})
    body = put.get_json()
    assert body["configured"] is True
    assert body["last4"] == "wxyz"
    assert "sk-ant-abcd1234wxyz" not in put.get_data(as_text=True)
    assert body["validation"] == {"ok": True, "error": None}

    from jae.core.models import User, UserSettings
    from jae.extensions import db

    with app.app_context():
        uid = db.session.query(User).filter_by(email="a@example.com").one().id
        settings = db.session.query(UserSettings).filter_by(user_id=uid).one()
        assert settings.anthropic_api_key_encrypted != "sk-ant-abcd1234wxyz"


def test_api_key_get_and_delete(client: FlaskClient) -> None:
    h = _auth(client)
    assert client.get("/api/settings/api-key", headers=h).get_json() == {
        "configured": False,
        "last4": None,
        "provider": "anthropic",
    }
    with patch("jae.api.settings_core.validate_key", return_value={"ok": True, "error": None}):
        client.put("/api/settings/api-key", headers=h, json={"key": "sk-ant-abcd1234wxyz"})
    assert client.get("/api/settings/api-key", headers=h).get_json()["configured"] is True
    client.delete("/api/settings/api-key", headers=h)
    assert client.get("/api/settings/api-key", headers=h).get_json()["configured"] is False


def test_models_get_put_and_validation(client: FlaskClient) -> None:
    h = _auth(client)
    got = client.get("/api/settings/models", headers=h).get_json()
    assert got["default_model_scoring"] == "claude-haiku-4-5"
    assert "claude-opus-4-8" in got["choices"]
    ok = client.put(
        "/api/settings/models",
        headers=h,
        json={
            "default_model_scoring": "claude-opus-4-8",
            "default_model_drafting": "claude-sonnet-5",
        },
    )
    assert ok.status_code == 200
    assert ok.get_json()["default_model_scoring"] == "claude-opus-4-8"
    bad = client.put(
        "/api/settings/models",
        headers=h,
        json={"default_model_scoring": "gpt-4", "default_model_drafting": "claude-sonnet-5"},
    )
    assert bad.status_code == 422


def test_settings_require_auth(client: FlaskClient) -> None:
    assert client.get("/api/settings/profile").status_code == 401


def test_user_isolation_on_profile(client: FlaskClient) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    client.put("/api/settings/profile", headers=ha, json={"facts": "A-secret", "resume_text": ""})
    assert client.get("/api/settings/profile", headers=hb).get_json()["facts"] == ""
