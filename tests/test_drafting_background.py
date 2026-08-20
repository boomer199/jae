"""Tests for the AI-drafting background run: gated key resolution, threaded drafting with
serial DB writes, per-item failure isolation, the spend audit, the safety cap, the
estimate->run confirmed-count clamp, an unpriced model refusing before any paid call, and the
atomic already-running guard (the Phase-3 scoring hardening lesson). The Anthropic SDK seam
(drafting.ai.draft_one / scoring.ai.make_client) is patched throughout; no network calls.
"""

import threading
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from flask import Flask

from jae.core import crypto
from jae.core.models import Application, FollowUp, Job, SpendLog, Stage, UserSettings
from jae.drafting import ai, background
from jae.extensions import db


def _make_user(email: str) -> Any:
    from jae.core.models import User

    user = User(email=email, password_hash="x", display_name="U")
    db.session.add(user)
    db.session.flush()
    return user


def _add_settings(user_id: int, *, with_key: bool, model: str = "claude-sonnet-5") -> None:
    settings = UserSettings(user_id=user_id, default_model_drafting=model)
    if with_key:
        settings.anthropic_api_key_encrypted = crypto.encrypt("sk-ant-test")
        settings.anthropic_api_key_last4 = "test"
    db.session.add(settings)


def _add_application(user_id: int, dedup_hash: str) -> Application:
    stage = db.session.query(Stage).filter_by(user_id=user_id).one_or_none()
    if stage is None:
        stage = Stage(
            user_id=user_id, key="applied", display_name="Applied", order=0, group_="open"
        )
        db.session.add(stage)
        db.session.flush()
    job = Job(
        dedup_hash=dedup_hash,
        company="Acme",
        title="Backend Engineer",
        description=f"Great role {dedup_hash}",
        source_key="greenhouse",
    )
    db.session.add(job)
    db.session.flush()
    application = Application(user_id=user_id, job_id=job.id, stage_id=stage.id)
    db.session.add(application)
    db.session.flush()
    return application


def _add_followup(user_id: int, application_id: int, dedup_hash: str) -> FollowUp:
    # title embeds dedup_hash so build_user_content is distinct per followup -- tests key off
    # that to identify "which followup" a worker call was for without touching the ORM.
    followup = FollowUp(
        user_id=user_id,
        application_id=application_id,
        kind="nudge",
        title=f"Nudge {dedup_hash}",
        due_at=datetime.now(UTC) - timedelta(days=1),
        status="pending",
    )
    db.session.add(followup)
    return followup


def test_run_drafting_raises_without_api_key_and_writes_nothing(app: Flask) -> None:
    with app.app_context():
        user = _make_user("nokey@example.com")
        _add_settings(user.id, with_key=False)
        application = _add_application(user.id, "h1")
        _add_followup(user.id, application.id, "h1")
        db.session.commit()

        with pytest.raises(background.NoApiKeyError):
            background.run_drafting(user.id)

        followup = db.session.query(FollowUp).filter_by(user_id=user.id).one()
        assert followup.draft_body == ""
        assert db.session.query(SpendLog).filter_by(user_id=user.id).count() == 0


def test_run_drafting_persists_drafts_and_writes_one_spendlog(app: Flask, monkeypatch: Any) -> None:
    with app.app_context():
        user = _make_user("ok@example.com")
        _add_settings(user.id, with_key=True)
        application = _add_application(user.id, "h2")
        _add_followup(user.id, application.id, "f1")
        _add_followup(user.id, application.id, "f2")
        db.session.commit()

        monkeypatch.setattr(
            background.scoring_ai, "make_client", lambda key, provider="anthropic": object()
        )

        def fake_draft_one(
            client: Any, user_content: str, system_prompt: str, model: str
        ) -> tuple[ai.Draft, tuple[int, int]]:
            return ai.Draft(subject="Following up", body="Hi there,"), (120, 30)

        monkeypatch.setattr(background.ai, "draft_one", fake_draft_one)

        drafted = background.run_drafting(user.id)
        assert drafted == 2

        followups = (
            db.session.query(FollowUp).filter_by(user_id=user.id).order_by(FollowUp.id).all()
        )
        for followup in followups:
            assert followup.draft_subject == "Following up"
            assert followup.draft_body == "Hi there,"
            assert followup.drafted_at is not None

        logs = db.session.query(SpendLog).filter_by(user_id=user.id).all()
        assert len(logs) == 1
        assert logs[0].source == "drafting"
        assert logs[0].model == "claude-sonnet-5"
        assert logs[0].input_tokens == 240
        assert logs[0].output_tokens == 60
        assert logs[0].job_count == 2
        assert logs[0].cost_usd > 0


def test_run_drafting_isolates_per_item_failure_and_still_logs_spend(
    app: Flask, monkeypatch: Any
) -> None:
    with app.app_context():
        user = _make_user("mixed@example.com")
        _add_settings(user.id, with_key=True)
        application = _add_application(user.id, "h3")
        good = _add_followup(user.id, application.id, "good")
        bad = _add_followup(user.id, application.id, "bad")
        db.session.commit()
        good_id, bad_id = good.id, bad.id

        monkeypatch.setattr(
            background.scoring_ai, "make_client", lambda key, provider="anthropic": object()
        )

        def fake_draft_one(
            client: Any, user_content: str, system_prompt: str, model: str
        ) -> tuple[ai.Draft, tuple[int, int]]:
            if "bad" in user_content:
                raise RuntimeError("boom")
            return ai.Draft(subject="s", body="b"), (50, 10)

        monkeypatch.setattr(background.ai, "draft_one", fake_draft_one)

        drafted = background.run_drafting(user.id)
        assert drafted == 1

        good_followup = db.session.get(FollowUp, good_id)
        bad_followup = db.session.get(FollowUp, bad_id)
        assert good_followup is not None and good_followup.draft_body == "b"
        assert bad_followup is not None and bad_followup.draft_body == ""

        logs = db.session.query(SpendLog).filter_by(user_id=user.id).all()
        assert len(logs) == 1
        assert logs[0].job_count == 1
        assert logs[0].input_tokens == 50
        assert logs[0].output_tokens == 10


def test_run_drafting_respects_the_per_run_cap(app: Flask, monkeypatch: Any) -> None:
    with app.app_context():
        user = _make_user("cap@example.com")
        _add_settings(user.id, with_key=True)
        application = _add_application(user.id, "h4")
        monkeypatch.setattr(background.estimate, "PER_RUN_CAP", 2)
        for i in range(3):
            _add_followup(user.id, application.id, f"c{i}")
        db.session.commit()

        monkeypatch.setattr(
            background.scoring_ai, "make_client", lambda key, provider="anthropic": object()
        )
        monkeypatch.setattr(
            background.ai,
            "draft_one",
            lambda client, content, system_prompt, model: (
                ai.Draft(subject="s", body="b"),
                (10, 5),
            ),
        )

        drafted = background.run_drafting(user.id)
        assert drafted == 2


def test_run_drafting_clamps_to_expected_count_confirmed_at_estimate_time(
    app: Flask, monkeypatch: Any
) -> None:
    """estimate -> run TOCTOU: even if more follow-ups are eligible *now* than when the user
    confirmed the cost-confirm dialog, the run must never draft more than that confirmed
    count -- here 3, with 5 eligible."""
    with app.app_context():
        user = _make_user("toctou@example.com")
        _add_settings(user.id, with_key=True)
        application = _add_application(user.id, "h5")
        for i in range(5):
            _add_followup(user.id, application.id, f"t{i}")
        db.session.commit()

        monkeypatch.setattr(
            background.scoring_ai, "make_client", lambda key, provider="anthropic": object()
        )
        monkeypatch.setattr(
            background.ai,
            "draft_one",
            lambda client, content, system_prompt, model: (
                ai.Draft(subject="s", body="b"),
                (10, 5),
            ),
        )

        drafted = background.run_drafting(user.id, expected_count=3)
        assert drafted == 3


def test_run_drafting_fails_fast_for_unpriced_model_before_any_paid_call(
    app: Flask, monkeypatch: Any
) -> None:
    """A model with no configured price must never be run against -- refuse before the client
    is even constructed, so there's no way to spend-then-crash on the SpendLog write."""
    with app.app_context():
        user = _make_user("unpriced@example.com")
        _add_settings(user.id, with_key=True, model="some-unpriced-model")
        application = _add_application(user.id, "h6")
        _add_followup(user.id, application.id, "u1")
        db.session.commit()

        make_client_calls: list[str] = []
        monkeypatch.setattr(
            background.scoring_ai,
            "make_client",
            lambda key, provider="anthropic": make_client_calls.append(key) or object(),
        )

        with pytest.raises(background.UnknownModelError):
            background.run_drafting(user.id)

        assert make_client_calls == []
        assert db.session.query(SpendLog).filter_by(user_id=user.id).count() == 0
        followup = db.session.query(FollowUp).filter_by(user_id=user.id).one()
        assert followup.draft_body == ""


def test_start_run_guards_against_a_concurrent_run_for_the_same_user(app: Flask) -> None:
    background._RUNNING_USERS.add(999)
    try:
        with pytest.raises(background.AlreadyRunningError):
            background.start_run(app, 999)
    finally:
        background._RUNNING_USERS.discard(999)


def test_start_run_is_atomic_under_concurrent_calls(app: Flask, monkeypatch: Any) -> None:
    """A threading.Lock guards the check-then-add on _RUNNING_USERS so racing POST
    /draft/run calls (Flask's dev server is threaded) can never both start a run for the same
    user -- without the lock this check-then-add is a classic TOCTOU race that would
    double-spend."""
    block = threading.Event()

    def fake_execute(app_: Flask, user_id: int, token: str, expected_count: Any) -> None:
        block.wait(timeout=5)
        background._RUNNING_USERS.discard(user_id)

    monkeypatch.setattr(background, "_execute", fake_execute)

    user_id = 424242
    background._RUNNING_USERS.discard(user_id)
    results: list[str] = []
    results_lock = threading.Lock()
    barrier = threading.Barrier(20)

    def attempt() -> None:
        barrier.wait()
        try:
            background.start_run(app, user_id)
            outcome = "started"
        except background.AlreadyRunningError:
            outcome = "already_running"
        with results_lock:
            results.append(outcome)

    threads = [threading.Thread(target=attempt) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    block.set()

    try:
        assert results.count("started") == 1
        assert results.count("already_running") == 19
    finally:
        background._RUNNING_USERS.discard(user_id)


def test_progress_returns_none_for_a_token_belonging_to_a_different_user(app: Flask) -> None:
    background._RUNS["tok-owned"] = {
        "status": "running",
        "done": 0,
        "total": 1,
        "stage": "drafting",
        "drafted": None,
        "eligible": None,
        "capped": None,
        "user_id": 111,
    }
    try:
        assert background.progress("tok-owned", user_id=111) is not None
        assert background.progress("tok-owned", user_id=222) is None
        assert background.progress("tok-owned") is not None
    finally:
        del background._RUNS["tok-owned"]
