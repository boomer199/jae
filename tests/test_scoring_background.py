"""Tests for Task 8 AI-scoring background run: gated key resolution, threaded scoring with
serial DB writes onto the job_user_state overlay, per-job failure isolation, spend audit
(incl. mid-batch crashes), the safety cap, the estimate->run confirmed-count clamp, the atomic
start_run guard, and the money-safety hardening from the Phase 3 whole-branch review (workers
never touch ORM Job instances; an unpriced model refuses to run before any paid call). The
Anthropic SDK seam (ai.make_client / ai.score_content) is patched throughout; no network calls.
"""

import threading
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from flask import Flask

from jae.core import crypto
from jae.core.models import Job, JobUserState, SpendLog, UserSettings
from jae.extensions import db
from jae.jobs.overlay import get_or_create_job_user_state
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


def _add_job(user_id: int, dedup_hash: str, score: int, *, discovered_at: Any = None) -> Job:
    # description embeds dedup_hash so build_user_content(job) is distinct per job -- tests key
    # off that to identify "which job" a worker call was for without touching the Job ORM. The
    # deterministic_score lives on this user's overlay row, never on the catalog Job itself.
    job = Job(
        dedup_hash=dedup_hash,
        company="Acme",
        title="Backend Engineer",
        description=f"Great role {dedup_hash}",
        source_key="greenhouse",
    )
    if discovered_at is not None:
        job.discovered_at = discovered_at
    db.session.add(job)
    db.session.flush()
    state = get_or_create_job_user_state(user_id, job.id)
    state.deterministic_score = score
    return job


def _state(user_id: int, job_id: int) -> JobUserState:
    return db.session.query(JobUserState).filter_by(user_id=user_id, job_id=job_id).one()


def test_run_ai_scoring_raises_without_api_key_and_writes_nothing(app: Flask) -> None:
    with app.app_context():
        user = _make_user("nokey@example.com")
        _add_settings(user.id, with_key=False)
        job = _add_job(user.id, "h1", 90)
        db.session.commit()

        with pytest.raises(background.NoApiKeyError):
            background.run_ai_scoring(user.id)

        assert _state(user.id, job.id).ai_score is None
        assert db.session.query(SpendLog).filter_by(user_id=user.id).count() == 0


def test_run_ai_scoring_persists_scores_and_writes_one_spendlog(
    app: Flask, monkeypatch: Any
) -> None:
    with app.app_context():
        user = _make_user("ok@example.com")
        _add_settings(user.id, with_key=True)
        get_or_create_default_profile(user.id)
        job1 = _add_job(user.id, "h1", 95)
        job2 = _add_job(user.id, "h2", 90)
        db.session.commit()

        monkeypatch.setattr(
            background.ai, "make_client", lambda key, provider="anthropic": object()
        )

        def fake_score_content(
            client: Any, user_content: str, system_prompt: str, model: str
        ) -> tuple[ai.AiResult, tuple[int, int]]:
            return (
                ai.AiResult(score=80, explanation="ok", strengths=["a"], concerns=["b"], flags=[]),
                (100, 20),
            )

        monkeypatch.setattr(background.ai, "score_content", fake_score_content)

        scored = background.run_ai_scoring(user.id)
        assert scored == 2

        for job in (job1, job2):
            state = _state(user.id, job.id)
            assert state.ai_score == 80
            assert state.ai_explanation == "ok"
            assert state.ai_strengths == ["a"]
            assert state.ai_concerns == ["b"]
            assert state.ai_flags == []
            assert state.scored_at is not None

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

        monkeypatch.setattr(
            background.ai, "make_client", lambda key, provider="anthropic": object()
        )

        def fake_score_content(
            client: Any, user_content: str, system_prompt: str, model: str
        ) -> tuple[ai.AiResult, tuple[int, int]]:
            if "h2" in user_content:
                raise RuntimeError("boom")
            return (
                ai.AiResult(score=70, explanation="ok", strengths=[], concerns=[], flags=[]),
                (50, 10),
            )

        monkeypatch.setattr(background.ai, "score_content", fake_score_content)

        scored = background.run_ai_scoring(user.id)
        assert scored == 1

        good_state = _state(user.id, good_id)
        bad_state = _state(user.id, bad_id)
        assert good_state.ai_score == 70
        assert bad_state.ai_score is None
        assert bad_state.ai_flags is not None
        assert bad_state.ai_flags[0].startswith("scoring_error:")
        assert "boom" in bad_state.ai_flags[0]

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

        monkeypatch.setattr(
            background.ai, "make_client", lambda key, provider="anthropic": object()
        )
        monkeypatch.setattr(
            background.ai,
            "score_content",
            lambda client, content, system_prompt, model: (
                ai.AiResult(score=99, explanation="x", strengths=[], concerns=[], flags=[]),
                (10, 5),
            ),
        )

        scored = background.run_ai_scoring(user.id)
        assert scored == 1

        scored_states = (
            db.session.query(JobUserState)
            .filter_by(user_id=user.id)
            .filter(JobUserState.ai_score.isnot(None))
            .all()
        )
        assert len(scored_states) == 1


def test_run_ai_scoring_clamps_to_expected_count_confirmed_at_estimate_time(
    app: Flask, monkeypatch: Any
) -> None:
    """estimate -> run TOCTOU: even if more jobs are eligible *now* than when the user
    confirmed the cost-confirm dialog, the run must never score more than that confirmed
    count -- here 3, with 5 eligible."""
    with app.app_context():
        user = _make_user("toctou@example.com")
        _add_settings(user.id, with_key=True)
        get_or_create_default_profile(user.id)
        for i in range(5):
            _add_job(user.id, f"h{i}", 90 - i)
        db.session.commit()

        monkeypatch.setattr(
            background.ai, "make_client", lambda key, provider="anthropic": object()
        )
        monkeypatch.setattr(
            background.ai,
            "score_content",
            lambda client, content, system_prompt, model: (
                ai.AiResult(score=99, explanation="x", strengths=[], concerns=[], flags=[]),
                (10, 5),
            ),
        )

        scored = background.run_ai_scoring(user.id, expected_count=3)
        assert scored == 3

        scored_states = (
            db.session.query(JobUserState)
            .filter_by(user_id=user.id)
            .filter(JobUserState.ai_score.isnot(None))
            .all()
        )
        assert len(scored_states) == 3


def test_run_ai_scoring_respects_the_default_recency_window(app: Flask, monkeypatch: Any) -> None:
    """The default since_days=7 excludes an eligible-but-stale job from the run entirely --
    not just from the estimate preview."""
    with app.app_context():
        user = _make_user("stale@example.com")
        _add_settings(user.id, with_key=True)
        get_or_create_default_profile(user.id)
        now = datetime.now(UTC)
        recent = _add_job(user.id, "recent", 90, discovered_at=now - timedelta(days=2))
        stale = _add_job(user.id, "stale", 90, discovered_at=now - timedelta(days=30))
        db.session.commit()

        monkeypatch.setattr(
            background.ai, "make_client", lambda key, provider="anthropic": object()
        )
        monkeypatch.setattr(
            background.ai,
            "score_content",
            lambda client, content, system_prompt, model: (
                ai.AiResult(score=88, explanation="ok", strengths=[], concerns=[], flags=[]),
                (10, 5),
            ),
        )

        scored = background.run_ai_scoring(user.id)
        assert scored == 1
        assert _state(user.id, recent.id).ai_score == 88
        assert _state(user.id, stale.id).ai_score is None


def test_run_ai_scoring_since_days_none_scores_the_stale_job_too(
    app: Flask, monkeypatch: Any
) -> None:
    with app.app_context():
        user = _make_user("stale-all@example.com")
        _add_settings(user.id, with_key=True)
        get_or_create_default_profile(user.id)
        now = datetime.now(UTC)
        stale = _add_job(user.id, "stale", 90, discovered_at=now - timedelta(days=30))
        db.session.commit()

        monkeypatch.setattr(
            background.ai, "make_client", lambda key, provider="anthropic": object()
        )
        monkeypatch.setattr(
            background.ai,
            "score_content",
            lambda client, content, system_prompt, model: (
                ai.AiResult(score=88, explanation="ok", strengths=[], concerns=[], flags=[]),
                (10, 5),
            ),
        )

        scored = background.run_ai_scoring(user.id, since_days=None)
        assert scored == 1
        assert _state(user.id, stale.id).ai_score == 88


def test_run_ai_scoring_fails_fast_for_unpriced_model_before_any_paid_call(
    app: Flask, monkeypatch: Any
) -> None:
    """A model with no configured price must never be run against -- refuse before the client
    is even constructed, so there's no way to spend-then-crash on the SpendLog write."""
    with app.app_context():
        user = _make_user("unpriced@example.com")
        _add_settings(user.id, with_key=True)
        profile = get_or_create_default_profile(user.id)
        profile.ai_model = "some-unpriced-model"
        job = _add_job(user.id, "h1", 90)
        db.session.commit()

        make_client_calls: list[str] = []
        monkeypatch.setattr(
            background.ai,
            "make_client",
            lambda key, provider="anthropic": make_client_calls.append(key) or object(),
        )

        with pytest.raises(background.UnknownModelError):
            background.run_ai_scoring(user.id)

        assert make_client_calls == []
        assert db.session.query(SpendLog).filter_by(user_id=user.id).count() == 0
        assert _state(user.id, job.id).ai_score is None


class _CrashingProgress(dict[str, Any]):
    """A progress dict whose `update()` raises after `crash_after` calls, simulating a
    mid-batch failure that happens strictly after some jobs' ai_* fields were already
    committed -- to verify spend for those successful calls still gets recorded."""

    def __init__(self, *, crash_after: int) -> None:
        super().__init__()
        self._calls = 0
        self._crash_after = crash_after

    def update(self, *args: Any, **kwargs: Any) -> None:
        self._calls += 1
        if self._calls > self._crash_after:
            raise RuntimeError("simulated mid-batch crash")
        super().update(*args, **kwargs)


def test_run_ai_scoring_still_records_spend_for_successful_calls_after_a_mid_batch_crash(
    app: Flask, monkeypatch: Any
) -> None:
    with app.app_context():
        user = _make_user("crash@example.com")
        _add_settings(user.id, with_key=True)
        get_or_create_default_profile(user.id)
        _add_job(user.id, "h1", 95)
        _add_job(user.id, "h2", 90)
        job3 = _add_job(user.id, "h3", 85)
        db.session.commit()

        monkeypatch.setattr(
            background.ai, "make_client", lambda key, provider="anthropic": object()
        )
        monkeypatch.setattr(
            background.ai,
            "score_content",
            lambda client, content, system_prompt, model: (
                ai.AiResult(score=88, explanation="ok", strengths=[], concerns=[], flags=[]),
                (40, 8),
            ),
        )

        # update() call #1 is the pre-loop "scoring" stage init; #2 is after job1 (h1, score 95)
        # completes and commits; #3 is after job2 (h2, score 90) completes and commits, and is
        # where we inject the crash -- by then both jobs' ai_score are already durably
        # committed and their usage already tallied into the scored/total_in/total_out
        # accumulators, so the crash happens strictly after real spend occurred.
        progress = _CrashingProgress(crash_after=2)

        with pytest.raises(RuntimeError, match="simulated mid-batch crash"):
            background.run_ai_scoring(user.id, progress=progress)

        logs = db.session.query(SpendLog).filter_by(user_id=user.id).all()
        assert len(logs) == 1
        assert logs[0].job_count == 2
        assert logs[0].input_tokens == 80
        assert logs[0].output_tokens == 16

        scored_states = (
            db.session.query(JobUserState)
            .filter_by(user_id=user.id)
            .filter(JobUserState.ai_score.isnot(None))
            .all()
        )
        assert len(scored_states) == 2
        assert _state(user.id, job3.id).ai_score is None


def test_workers_receive_plain_data_not_orm_jobs_and_scoring_persists_across_many_jobs(
    app: Flask, monkeypatch: Any
) -> None:
    """The threaded pool's call seam (background._call) must be invoked with plain (job_id,
    user_content) data -- never a Job ORM instance, which would be an unsafe cross-thread
    access into the main thread's Session once expire_on_commit expires it. Uses 6 jobs (> the
    4-worker pool) to also exercise multiple scheduling batches."""
    with app.app_context():
        user = _make_user("plaindata@example.com")
        _add_settings(user.id, with_key=True)
        get_or_create_default_profile(user.id)
        jobs = [_add_job(user.id, f"h{i}", 90 - i) for i in range(6)]
        db.session.commit()
        job_ids = {j.id for j in jobs}

        monkeypatch.setattr(
            background.ai, "make_client", lambda key, provider="anthropic": object()
        )

        seen: list[tuple[Any, Any]] = []

        def fake_call(
            client: Any, job_id: Any, user_content: Any, system_prompt: str, model: str
        ) -> Any:
            # A Job ORM instance is not an int or a str -- asserting the concrete plain types
            # is exactly the "no ORM object" guarantee this seam must provide.
            assert isinstance(job_id, int), f"expected plain job id, got {type(job_id)}"
            assert isinstance(user_content, str), (
                f"expected plain content, got {type(user_content)}"
            )
            seen.append((job_id, user_content))
            return (
                job_id,
                ai.AiResult(score=77, explanation="ok", strengths=[], concerns=[], flags=[]),
                (10, 5),
                None,
            )

        monkeypatch.setattr(background, "_call", fake_call)

        scored = background.run_ai_scoring(user.id)
        assert scored == 6
        assert {job_id for job_id, _ in seen} == job_ids

        for job_id in job_ids:
            state = _state(user.id, job_id)
            assert state.ai_score == 77
            assert state.scored_at is not None

        logs = db.session.query(SpendLog).filter_by(user_id=user.id).all()
        assert len(logs) == 1
        assert logs[0].job_count == 6


def test_start_run_guards_against_a_concurrent_run_for_the_same_user(app: Flask) -> None:
    background._RUNNING_USERS.add(999)
    try:
        with pytest.raises(background.AlreadyRunningError):
            background.start_run(app, 999)
    finally:
        background._RUNNING_USERS.discard(999)


def test_start_run_is_atomic_under_concurrent_calls(app: Flask, monkeypatch: Any) -> None:
    """A threading.Lock guards the check-then-add on _RUNNING_USERS so racing POST /ai/run
    calls (Flask's dev server is threaded) can never both start a run for the same user --
    without the lock this check-then-add is a classic TOCTOU race that would double-spend."""
    block = threading.Event()

    def fake_execute(
        app_: Flask, user_id: int, token: str, expected_count: Any, since_days: Any
    ) -> None:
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
        "stage": "scoring",
        "scored": None,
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
