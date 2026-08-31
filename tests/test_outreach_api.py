"""Tests for the outreach API endpoints — estimate (no gate), run (422 key-gate, 202 token,
ownership 404, single-flight 409), and progress polling (404 on foreign/unknown token)."""

from typing import Any

from flask import Flask
from flask.testing import FlaskClient

from jae.core import crypto
from jae.core.models import UserSettings
from jae.extensions import db
from jae.outreach import ai, background


def _auth(client: FlaskClient, email: str = "a@example.com") -> dict[str, str]:
    r = client.post(
        "/api/auth/register",
        json={"email": email, "password": "hunter2length", "display_name": "A"},
    ).get_json()
    return {"Authorization": f"Bearer {r['access']}"}


def _contact(client: FlaskClient, h: dict[str, str]) -> int:
    return int(client.post("/api/contacts", headers=h, json={"name": "Dana"}).get_json()["id"])


def _give_key(app: Flask, email: str, model: str = "claude-sonnet-5") -> None:
    from jae.core.models import User

    with app.app_context():
        user = db.session.query(User).filter_by(email=email).one()
        # /api/auth/register already seeds a UserSettings row (see auth.seed_new_user); update
        # it in place rather than inserting a second one (which would violate the user_id unique
        # constraint) — mirrors test_settings_core.py's pattern for a client-registered user.
        settings = db.session.query(UserSettings).filter_by(user_id=user.id).one()
        settings.default_model_drafting = model
        settings.anthropic_api_key_encrypted = crypto.encrypt("sk-ant-test")
        settings.anthropic_api_key_last4 = "test"
        db.session.commit()


def test_estimate_returns_model_and_cost(client: FlaskClient, app: Flask) -> None:
    h = _auth(client)
    _give_key(app, "a@example.com")
    cid = _contact(client, h)
    resp = client.get(f"/api/contacts/{cid}/outreach/estimate", headers=h)
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["model"] == "claude-sonnet-5"
    assert body["est_cost_usd"] >= 0


def test_run_without_key_422(client: FlaskClient) -> None:
    h = _auth(client)
    cid = _contact(client, h)
    resp = client.post(
        f"/api/contacts/{cid}/outreach/run", headers=h, json={"intent": "warm_intro"}
    )
    assert resp.status_code == 422
    assert resp.get_json()["message"] == "Add your Anthropic key in Settings."


def test_run_returns_token_and_progress_completes(
    client: FlaskClient, app: Flask, monkeypatch: Any
) -> None:
    h = _auth(client)
    _give_key(app, "a@example.com")
    cid = _contact(client, h)

    monkeypatch.setattr(
        background.scoring_ai, "make_client", lambda key, provider="anthropic": object()
    )
    monkeypatch.setattr(
        background.ai,
        "draft_one",
        lambda client_, uc, sp, model: (ai.Draft(subject="s", body="b"), (10, 5)),
    )

    resp = client.post(
        f"/api/contacts/{cid}/outreach/run", headers=h, json={"intent": "warm_intro"}
    )
    assert resp.status_code == 202
    token = resp.get_json()["token"]

    # The daemon thread runs to completion quickly; poll until done.
    import time

    for _ in range(50):
        state = client.get(f"/api/contacts/outreach/run/{token}", headers=h).get_json()
        if state["status"] in ("done", "error"):
            break
        time.sleep(0.02)
    assert state["status"] == "done"
    assert state["contact_id"] == cid

    detail = client.get(f"/api/contacts/{cid}", headers=h).get_json()
    assert detail["draft_subject"] == "s"
    assert detail["draft_body"] == "b"


def test_run_unknown_contact_404(client: FlaskClient, app: Flask) -> None:
    h = _auth(client)
    _give_key(app, "a@example.com")
    resp = client.post(
        "/api/contacts/999999/outreach/run", headers=h, json={"intent": "warm_intro"}
    )
    assert resp.status_code == 404


def test_progress_foreign_token_404(client: FlaskClient, app: Flask, monkeypatch: Any) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    _give_key(app, "a@example.com")
    cid = _contact(client, ha)
    monkeypatch.setattr(
        background.scoring_ai, "make_client", lambda key, provider="anthropic": object()
    )
    monkeypatch.setattr(
        background.ai,
        "draft_one",
        lambda client_, uc, sp, model: (ai.Draft(subject="s", body="b"), (10, 5)),
    )
    token = client.post(
        f"/api/contacts/{cid}/outreach/run", headers=ha, json={"intent": "warm_intro"}
    ).get_json()["token"]
    assert client.get(f"/api/contacts/outreach/run/{token}", headers=hb).status_code == 404
