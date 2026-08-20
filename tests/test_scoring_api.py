"""Tests for the scoring API: profile GET/PUT, deterministic run, AI estimate/run/progress."""

from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import patch

from flask.testing import FlaskClient


def _auth(client: FlaskClient, email: str = "a@example.com") -> dict[str, str]:
    r = client.post(
        "/api/auth/register",
        json={"email": email, "password": "hunter2length", "display_name": "A"},
    ).get_json()
    return {"Authorization": f"Bearer {r['access']}"}


def _add_job(
    app: Any, user_id: int, *, title: str, dedup_hash: str, discovered_at: Any = None
) -> int:
    """A catalog job. `user_id` is accepted for call-site symmetry with the old per-user Job
    but is otherwise unused now — the catalog row itself carries no owner. `discovered_at`, when
    given, overrides the default (now) so tests can place a job inside/outside the recency
    window the AI-scoring estimate/run apply."""
    from jae.core.models import Job
    from jae.extensions import db

    with app.app_context():
        job = Job(
            dedup_hash=dedup_hash,
            company="Acme",
            title=title,
            location="Remote",
            description="Build things.",
            source_key="greenhouse",
            apply_url="https://example.com/apply",
        )
        if discovered_at is not None:
            job.discovered_at = discovered_at
        db.session.add(job)
        db.session.commit()
        job_id = job.id
    return job_id


def _user_id(app: Any, email: str) -> int:
    with app.app_context():
        from jae.core.models import User
        from jae.extensions import db

        return db.session.query(User).filter_by(email=email).one().id


def test_get_profile_lazily_creates_with_nine_dimensions(client: FlaskClient) -> None:
    h = _auth(client)
    body = client.get("/api/scoring/profile", headers=h).get_json()
    assert body["ai_threshold"] == 70
    assert body["per_run_cap"] == 200
    assert len(body["dimensions"]) == 9
    keys = {d["key"] for d in body["dimensions"]}
    assert keys == {
        "role_match",
        "seniority_fit",
        "skills_match",
        "location",
        "comp",
        "company_fit",
        "recency",
        "source_quality",
        "application_friction",
    }


def test_put_profile_persists_weight_intent_and_threshold(client: FlaskClient) -> None:
    h = _auth(client)
    client.get("/api/scoring/profile", headers=h)  # lazily create first
    resp = client.put(
        "/api/scoring/profile",
        headers=h,
        json={
            "ai_threshold": 80,
            "dimensions": [
                {"key": "role_match", "weight": 40, "intent_text": "care about titles"},
            ],
        },
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["ai_threshold"] == 80
    dim = next(d for d in body["dimensions"] if d["key"] == "role_match")
    assert dim["weight"] == 40
    assert dim["intent_text"] == "care about titles"

    # persisted across a fresh GET
    body2 = client.get("/api/scoring/profile", headers=h).get_json()
    dim2 = next(d for d in body2["dimensions"] if d["key"] == "role_match")
    assert dim2["weight"] == 40
    assert dim2["intent_text"] == "care about titles"


def test_put_profile_rejects_an_unpriced_ai_model_with_422(client: FlaskClient) -> None:
    h = _auth(client)
    client.get("/api/scoring/profile", headers=h)  # lazily create first
    resp = client.put(
        "/api/scoring/profile",
        headers=h,
        json={"ai_model": "gpt-not-a-claude-model"},
    )
    assert resp.status_code == 422


def test_put_profile_accepts_a_valid_ai_model(client: FlaskClient) -> None:
    h = _auth(client)
    client.get("/api/scoring/profile", headers=h)
    resp = client.put(
        "/api/scoring/profile",
        headers=h,
        json={"ai_model": "claude-sonnet-5"},
    )
    assert resp.status_code == 200
    assert resp.get_json()["ai_model"] == "claude-sonnet-5"


def test_deterministic_run_scores_jobs(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    uid = _user_id(app, "a@example.com")
    _add_job(app, uid, title="Backend Engineer", dedup_hash="d1")
    _add_job(app, uid, title="Frontend Engineer", dedup_hash="d2")

    resp = client.post("/api/scoring/deterministic/run", headers=h)
    assert resp.status_code == 200
    assert resp.get_json()["scored"] == 2

    with app.app_context():
        from jae.core.models import Job, JobUserState
        from jae.extensions import db

        jobs = db.session.query(Job).all()
        states = {s.job_id: s for s in db.session.query(JobUserState).filter_by(user_id=uid).all()}
        assert len(states) == 2
        for job in jobs:
            state = states[job.id]
            assert state.deterministic_score is not None
            assert state.deterministic_breakdown


def test_deterministic_run_is_a_full_rescore_not_just_unscored(
    client: FlaskClient, app: Any
) -> None:
    """The manual endpoint intends a full re-score (e.g. after editing profile weights) --
    unlike score_user_jobs's only_unscored=True default, a second call must re-visit jobs that
    already carry a deterministic_score, not report 0 scored."""
    h = _auth(client)
    uid = _user_id(app, "a@example.com")
    _add_job(app, uid, title="Backend Engineer", dedup_hash="d3")

    first = client.post("/api/scoring/deterministic/run", headers=h)
    assert first.get_json()["scored"] == 1

    second = client.post("/api/scoring/deterministic/run", headers=h)
    assert second.get_json()["scored"] == 1


def test_ai_estimate_no_anthropic_call(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    uid = _user_id(app, "a@example.com")
    _add_job(app, uid, title="Backend Engineer", dedup_hash="e1")

    with patch("jae.scoring.ai.anthropic.Anthropic") as mock_client:
        resp = client.get("/api/scoring/ai/estimate", headers=h)
        mock_client.assert_not_called()

    assert resp.status_code == 200
    body = resp.get_json()
    assert body["eligible"] == 0  # score is not yet computed -> deterministic_score is None
    assert body["capped"] == 0
    assert body["model"] == "claude-haiku-4-5"
    assert body["est_cost_usd"] == 0.0


def test_ai_estimate_counts_eligible_jobs(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    uid = _user_id(app, "a@example.com")
    job_id = _add_job(app, uid, title="Backend Engineer", dedup_hash="e2")
    with app.app_context():
        from jae.extensions import db
        from jae.jobs.overlay import get_or_create_job_user_state

        state = get_or_create_job_user_state(uid, job_id)
        state.deterministic_score = 90
        db.session.commit()

    resp = client.get("/api/scoring/ai/estimate", headers=h)
    body = resp.get_json()
    assert body["eligible"] == 1
    assert body["capped"] == 1
    assert body["est_cost_usd"] > 0.0


def test_ai_estimate_default_since_days_excludes_a_stale_eligible_job(
    client: FlaskClient, app: Any
) -> None:
    h = _auth(client)
    uid = _user_id(app, "a@example.com")
    now = datetime.now(UTC)
    recent_id = _add_job(
        app, uid, title="Recent", dedup_hash="e-recent", discovered_at=now - timedelta(days=2)
    )
    stale_id = _add_job(
        app, uid, title="Stale", dedup_hash="e-stale", discovered_at=now - timedelta(days=30)
    )
    with app.app_context():
        from jae.extensions import db
        from jae.jobs.overlay import get_or_create_job_user_state

        for job_id in (recent_id, stale_id):
            get_or_create_job_user_state(uid, job_id).deterministic_score = 90
        db.session.commit()

    resp = client.get("/api/scoring/ai/estimate", headers=h)
    assert resp.status_code == 200
    assert resp.get_json()["eligible"] == 1  # only the 2-day-old job clears the 7-day default


def test_ai_estimate_since_days_widens_the_window(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    uid = _user_id(app, "a@example.com")
    now = datetime.now(UTC)
    job_id = _add_job(
        app, uid, title="Stale", dedup_hash="e-stale2", discovered_at=now - timedelta(days=30)
    )
    with app.app_context():
        from jae.extensions import db
        from jae.jobs.overlay import get_or_create_job_user_state

        get_or_create_job_user_state(uid, job_id).deterministic_score = 90
        db.session.commit()

    narrow = client.get("/api/scoring/ai/estimate", headers=h).get_json()
    assert narrow["eligible"] == 0

    wide = client.get("/api/scoring/ai/estimate?since_days=90", headers=h).get_json()
    assert wide["eligible"] == 1

    all_time = client.get("/api/scoring/ai/estimate?since_days=0", headers=h).get_json()
    assert all_time["eligible"] == 1


def test_ai_estimate_since_days_rejects_out_of_range_values(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.get("/api/scoring/ai/estimate?since_days=366", headers=h)
    assert resp.status_code == 422

    resp_negative = client.get("/api/scoring/ai/estimate?since_days=-1", headers=h)
    assert resp_negative.status_code == 422


def test_ai_run_returns_422_when_no_key(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.post("/api/scoring/ai/run", headers=h)
    assert resp.status_code == 422


def test_ai_run_happy_path_returns_token(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.put(
        "/api/settings/api-key",
        headers=h,
        json={"key": "sk-ant-faketestkeyfaketestkey"},
    )
    assert resp.status_code == 200

    with patch("jae.api.scoring.background.start_run", return_value="tok-ai-1") as sr:
        run = client.post("/api/scoring/ai/run", headers=h)
        assert run.status_code == 200
        assert run.get_json()["token"] == "tok-ai-1"
        sr.assert_called_once()

    with patch(
        "jae.api.scoring.background.progress",
        return_value={"status": "done", "done": 1, "total": 1, "stage": "done", "scored": 1},
    ):
        prog = client.get("/api/scoring/ai/run/tok-ai-1", headers=h)
        assert prog.status_code == 200
        assert prog.get_json()["status"] == "done"


def test_ai_run_progress_unknown_token_404(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.get("/api/scoring/ai/run/does-not-exist", headers=h)
    assert resp.status_code == 404


def test_ai_run_passes_expected_count_through_to_start_run(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.put(
        "/api/settings/api-key",
        headers=h,
        json={"key": "sk-ant-faketestkeyfaketestkey"},
    )
    assert resp.status_code == 200

    with patch("jae.api.scoring.background.start_run", return_value="tok-ai-2") as sr:
        run = client.post("/api/scoring/ai/run", headers=h, json={"expected_count": 3})
        assert run.status_code == 200
        assert run.get_json()["token"] == "tok-ai-2"
        sr.assert_called_once()
        _, kwargs = sr.call_args
        assert kwargs["expected_count"] == 3
        assert kwargs["since_days"] == 7  # default when omitted


def test_ai_run_defaults_since_days_to_seven(client: FlaskClient) -> None:
    h = _auth(client)
    client.put(
        "/api/settings/api-key",
        headers=h,
        json={"key": "sk-ant-faketestkeyfaketestkey"},
    )
    with patch("jae.api.scoring.background.start_run", return_value="tok-ai-3") as sr:
        run = client.post("/api/scoring/ai/run", headers=h, json={})
        assert run.status_code == 200
        _, kwargs = sr.call_args
        assert kwargs["since_days"] == 7


def test_ai_run_passes_since_days_through_and_zero_means_all_time(client: FlaskClient) -> None:
    h = _auth(client)
    client.put(
        "/api/settings/api-key",
        headers=h,
        json={"key": "sk-ant-faketestkeyfaketestkey"},
    )
    with patch("jae.api.scoring.background.start_run", return_value="tok-ai-4") as sr:
        run = client.post("/api/scoring/ai/run", headers=h, json={"since_days": 30})
        assert run.status_code == 200
        assert sr.call_args.kwargs["since_days"] == 30

    with patch("jae.api.scoring.background.start_run", return_value="tok-ai-5") as sr:
        run = client.post("/api/scoring/ai/run", headers=h, json={"since_days": 0})
        assert run.status_code == 200
        assert sr.call_args.kwargs["since_days"] is None


def test_ai_run_since_days_rejects_out_of_range_values(client: FlaskClient) -> None:
    h = _auth(client)
    client.put(
        "/api/settings/api-key",
        headers=h,
        json={"key": "sk-ant-faketestkeyfaketestkey"},
    )
    resp = client.post("/api/scoring/ai/run", headers=h, json={"since_days": 400})
    assert resp.status_code == 422


def test_ai_run_progress_token_is_scoped_to_the_requesting_user(
    client: FlaskClient, app: Any
) -> None:
    ha = _auth(client, "owner@example.com")
    hb = _auth(client, "intruder@example.com")
    uid_a = _user_id(app, "owner@example.com")

    from jae.scoring import background as scoring_background

    scoring_background._RUNS["tok-scoped"] = {
        "status": "running",
        "done": 0,
        "total": 1,
        "stage": "scoring",
        "scored": None,
        "eligible": None,
        "capped": None,
        "user_id": uid_a,
    }
    try:
        own = client.get("/api/scoring/ai/run/tok-scoped", headers=ha)
        assert own.status_code == 200

        other = client.get("/api/scoring/ai/run/tok-scoped", headers=hb)
        assert other.status_code == 404
    finally:
        scoring_background._RUNS.pop("tok-scoped", None)


def test_profile_is_user_scoped(client: FlaskClient, app: Any) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")

    body_a = client.get("/api/scoring/profile", headers=ha).get_json()
    client.put(
        "/api/scoring/profile",
        headers=ha,
        json={
            "ai_threshold": 99,
            "dimensions": [{"key": "role_match", "weight": 5}],
        },
    )

    body_b = client.get("/api/scoring/profile", headers=hb).get_json()
    assert body_a["id"] != body_b["id"]
    assert body_b["ai_threshold"] == 70
    dim_b = next(d for d in body_b["dimensions"] if d["key"] == "role_match")
    assert dim_b["weight"] != 5


def test_spend_returns_user_rows_and_total(client: FlaskClient, app: Any) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    ua = _user_id(app, "a@example.com")
    ub = _user_id(app, "b@example.com")

    with app.app_context():
        from jae.core.models import SpendLog
        from jae.extensions import db

        db.session.add(
            SpendLog(
                user_id=ua,
                source="ai_scoring",
                model="claude-haiku-4-5",
                input_tokens=1000,
                output_tokens=200,
                cost_usd=0.05,
                job_count=3,
            )
        )
        db.session.add(
            SpendLog(
                user_id=ua,
                source="ai_scoring",
                model="claude-haiku-4-5",
                input_tokens=500,
                output_tokens=100,
                cost_usd=0.02,
                job_count=1,
            )
        )
        db.session.add(
            SpendLog(
                user_id=ub,
                source="ai_scoring",
                model="claude-haiku-4-5",
                input_tokens=999,
                output_tokens=999,
                cost_usd=9.99,
                job_count=9,
            )
        )
        db.session.commit()

    body_a = client.get("/api/spend", headers=ha).get_json()
    assert len(body_a["items"]) == 2
    assert round(body_a["total_usd"], 2) == 0.07

    body_b = client.get("/api/spend", headers=hb).get_json()
    assert len(body_b["items"]) == 1
    assert round(body_b["total_usd"], 2) == 9.99


def test_registry_populated_at_app_boot(app: Any) -> None:
    from jae.scoring import registry

    with app.app_context():
        assert set(registry.all_keys()) == {
            "role_match",
            "seniority_fit",
            "skills_match",
            "location",
            "comp",
            "company_fit",
            "recency",
            "source_quality",
            "application_friction",
        }
