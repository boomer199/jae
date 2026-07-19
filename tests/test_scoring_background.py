"""Tests for Task 8 AI-scoring background run: gated key resolution, threaded scoring with
serial DB writes, per-job failure isolation, summed SpendLog, and the safety cap — the
Anthropic SDK seam (ai.make_client / ai.score_one) is patched throughout; no network calls.
"""

from typing import Any

import pytest
from flask import Flask

from jae.core import crypto
from jae.core.models import Job, SpendLog, UserSettings
from jae.extensions import db
from jae.scoring import ai, background
from jae.scoring.profile import get_or_create_default_profile


def _make_user(email: str) -> Any:
    from jae.core.models import User

    user = User(email=email, password_hash="x", display_name="U")
    db.session.add(user)
    db.session.flush()
    return user


def _add_settings(user_id: int, *, with_key: bool) -> None:
    settings = UserSettings(user_id=user_id)
    if with_key:
        settings.anthropic_api_key_encrypted = crypto.encrypt("sk-ant-test")
        settings.anthropic_api_key_last4 = "test"
    db.session.add(settings)


def _add_job(user_id: int, dedup_hash: str, score: int) -> Job:
    job = Job(
        user_id=user_id,
        dedup_hash=dedup_hash,
        company="Acme",
        title="Backend Engineer",
        description="Great role",
        source_key="greenhouse",
        deterministic_score=score,
    )
    db.session.add(job)
    return job


def test_run_ai_scoring_raises_without_api_key_and_writes_nothing(app: Flask) -> None:
    with app.app_context():
        user = _make_user("nokey@example.com")
        _add_settings(user.id, with_key=False)
        _add_job(user.id, "h1", 90)
        db.session.commit()

        with pytest.raises(background.NoApiKeyError):
            background.run_ai_scoring(user.id)

        job = db.session.query(Job).filter_by(user_id=user.id).one()
        assert job.ai_score is None
        assert db.session.query(SpendLog).filter_by(user_id=user.id).count() == 0


def test_run_ai_scoring_persists_scores_and_writes_one_spendlog(
    app: Flask, monkeypatch: Any
) -> None:
    with app.app_context():
        user = _make_user("ok@example.com")
        _add_settings(user.id, with_key=True)
        get_or_create_default_profile(user.id)
        _add_job(user.id, "h1", 95)
        _add_job(user.id, "h2", 90)
        db.session.commit()

        monkeypatch.setattr(background.ai, "make_client", lambda key: object())

        def fake_score_one(
            client: Any, job: Job, system_prompt: str, model: str
        ) -> tuple[ai.AiResult, tuple[int, int]]:
            return (
                ai.AiResult(score=80, explanation="ok", strengths=["a"], concerns=["b"], flags=[]),
                (100, 20),
            )

        monkeypatch.setattr(background.ai, "score_one", fake_score_one)

        scored = background.run_ai_scoring(user.id)
        assert scored == 2

        jobs = db.session.query(Job).filter_by(user_id=user.id).order_by(Job.dedup_hash).all()
        for job in jobs:
            assert job.ai_score == 80
            assert job.ai_explanation == "ok"
            assert job.ai_strengths == ["a"]
            assert job.ai_concerns == ["b"]
            assert job.ai_flags == []
            assert job.scored_at is not None

        logs = db.session.query(SpendLog).filter_by(user_id=user.id).all()
        assert len(logs) == 1
        assert logs[0].source == "ai_scoring"
        assert logs[0].model == "claude-haiku-4-5"
        assert logs[0].input_tokens == 200
        assert logs[0].output_tokens == 40
        assert logs[0].job_count == 2
        assert logs[0].cost_usd > 0


def test_run_ai_scoring_isolates_per_job_failure_and_still_logs_spend(
    app: Flask, monkeypatch: Any
) -> None:
    with app.app_context():
        user = _make_user("mixed@example.com")
        _add_settings(user.id, with_key=True)
        get_or_create_default_profile(user.id)
        good = _add_job(user.id, "h1", 95)
        bad = _add_job(user.id, "h2", 90)
        db.session.commit()
        good_id, bad_id = good.id, bad.id

        monkeypatch.setattr(background.ai, "make_client", lambda key: object())

        def fake_score_one(
            client: Any, job: Job, system_prompt: str, model: str
        ) -> tuple[ai.AiResult, tuple[int, int]]:
            if job.id == bad_id:
                raise RuntimeError("boom")
            return (
                ai.AiResult(score=70, explanation="ok", strengths=[], concerns=[], flags=[]),
                (50, 10),
            )

        monkeypatch.setattr(background.ai, "score_one", fake_score_one)

        scored = background.run_ai_scoring(user.id)
        assert scored == 1

        good_job = db.session.get(Job, good_id)
        bad_job = db.session.get(Job, bad_id)
        assert good_job is not None and good_job.ai_score == 70
        assert bad_job is not None and bad_job.ai_score is None
        assert bad_job.ai_flags is not None
        assert bad_job.ai_flags[0].startswith("scoring_error:")
        assert "boom" in bad_job.ai_flags[0]

        logs = db.session.query(SpendLog).filter_by(user_id=user.id).all()
        assert len(logs) == 1
        assert logs[0].job_count == 1
        assert logs[0].input_tokens == 50
        assert logs[0].output_tokens == 10


def test_run_ai_scoring_respects_the_safety_cap(app: Flask, monkeypatch: Any) -> None:
    with app.app_context():
        user = _make_user("cap@example.com")
        _add_settings(user.id, with_key=True)
        profile = get_or_create_default_profile(user.id)
        profile.per_run_cap = 1
        for i in range(3):
            _add_job(user.id, f"h{i}", 90 - i)
        db.session.commit()

        monkeypatch.setattr(background.ai, "make_client", lambda key: object())
        monkeypatch.setattr(
            background.ai,
            "score_one",
            lambda client, job, system_prompt, model: (
                ai.AiResult(score=99, explanation="x", strengths=[], concerns=[], flags=[]),
                (10, 5),
            ),
        )

        scored = background.run_ai_scoring(user.id)
        assert scored == 1

        scored_jobs = (
            db.session.query(Job).filter_by(user_id=user.id).filter(Job.ai_score.isnot(None)).all()
        )
        assert len(scored_jobs) == 1


def test_start_run_guards_against_a_concurrent_run_for_the_same_user(app: Flask) -> None:
    background._RUNNING_USERS.add(999)
    try:
        with pytest.raises(background.AlreadyRunningError):
            background.start_run(app, 999)
    finally:
        background._RUNNING_USERS.discard(999)
