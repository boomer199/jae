"""Tests for the outreach background runner — happy path persists the draft + one SpendLog, the
no-key path raises before any call, an unpriced model fails fast, and the single-flight guard."""

from typing import Any

from flask import Flask

from jae.core import crypto
from jae.core.models import Contact, SpendLog, UserSettings
from jae.extensions import db
from jae.outreach import ai, background


def _make_user(email: str = "ok@example.com") -> int:
    from jae.core.models import User

    user = User(email=email, password_hash="x", display_name="U")
    db.session.add(user)
    db.session.flush()
    return user.id


def _add_settings(user_id: int, *, with_key: bool, model: str = "claude-sonnet-5") -> None:
    settings = UserSettings(user_id=user_id, default_model_drafting=model)
    if with_key:
        settings.anthropic_api_key_encrypted = crypto.encrypt("sk-ant-test")
        settings.anthropic_api_key_last4 = "test"
    db.session.add(settings)


def _add_contact(user_id: int, name: str = "Dana") -> Contact:
    contact = Contact(user_id=user_id, name=name, company="Acme", relationship="recruiter")
    db.session.add(contact)
    db.session.flush()
    return contact


def _patch_ai(monkeypatch: Any) -> None:
    monkeypatch.setattr(
        background.scoring_ai, "make_client", lambda key, provider="anthropic": object()
    )

    def fake_draft_one(
        client: Any, user_content: str, system_prompt: str, model: str
    ) -> tuple[ai.Draft, tuple[int, int]]:
        return ai.Draft(subject="Quick hello", body="Hi Dana, ..."), (150, 40)

    monkeypatch.setattr(background.ai, "draft_one", fake_draft_one)


def test_run_outreach_persists_draft_and_one_spendlog(app: Flask, monkeypatch: Any) -> None:
    with app.app_context():
        uid = _make_user()
        _add_settings(uid, with_key=True)
        contact = _add_contact(uid)
        db.session.commit()
        _patch_ai(monkeypatch)

        returned = background.run_outreach(uid, contact.id, "warm_intro")
        assert returned == contact.id

        reloaded = db.session.get(Contact, contact.id)
        assert reloaded is not None
        assert reloaded.draft_subject == "Quick hello"
        assert reloaded.draft_body == "Hi Dana, ..."

        logs = db.session.query(SpendLog).filter_by(user_id=uid).all()
        assert len(logs) == 1
        assert logs[0].source == "outreach"
        assert logs[0].model == "claude-sonnet-5"
        assert logs[0].input_tokens == 150
        assert logs[0].output_tokens == 40
        assert logs[0].cost_usd > 0


def test_run_outreach_without_key_raises_and_writes_nothing(app: Flask, monkeypatch: Any) -> None:
    with app.app_context():
        uid = _make_user("nokey@example.com")
        _add_settings(uid, with_key=False)
        contact = _add_contact(uid)
        db.session.commit()

        called: list[str] = []
        monkeypatch.setattr(
            background.scoring_ai,
            "make_client",
            lambda key, provider="anthropic": called.append(key) or object(),
        )
        import pytest

        with pytest.raises(background.NoApiKeyError):
            background.run_outreach(uid, contact.id, "warm_intro")
        assert called == []
        assert db.session.query(SpendLog).filter_by(user_id=uid).count() == 0


def test_run_outreach_unpriced_model_fails_fast(app: Flask, monkeypatch: Any) -> None:
    with app.app_context():
        uid = _make_user("badmodel@example.com")
        _add_settings(uid, with_key=True, model="totally-made-up-model")
        contact = _add_contact(uid)
        db.session.commit()

        called: list[str] = []
        monkeypatch.setattr(
            background.scoring_ai,
            "make_client",
            lambda key, provider="anthropic": called.append(key) or object(),
        )
        import pytest

        with pytest.raises(background.UnknownModelError):
            background.run_outreach(uid, contact.id, "warm_intro")
        assert called == []


def test_start_run_single_flight(app: Flask, monkeypatch: Any) -> None:
    with app.app_context():
        uid = _make_user("sf@example.com")
        _add_settings(uid, with_key=True)
        contact = _add_contact(uid)
        db.session.commit()
        contact_id = contact.id

    background._RUNNING_USERS.add(uid)
    try:
        import pytest

        with pytest.raises(background.AlreadyRunningError):
            background.start_run(app, uid, contact_id, "warm_intro")
    finally:
        background._RUNNING_USERS.discard(uid)
