"""Tests for the drafting API: estimate (no Anthropic call), run (422 no key, zero calls), and
run/<token> progress (user-scoped).
"""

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


def _user_id(app: Any, email: str) -> int:
    with app.app_context():
        from jae.core.models import User
        from jae.extensions import db

        return db.session.query(User).filter_by(email=email).one().id


def _add_due_followup(app: Any, user_id: int, dedup_hash: str) -> int:
    with app.app_context():
        from jae.core.models import Application, FollowUp, Job, Stage
        from jae.extensions import db

        stage = db.session.query(Stage).filter_by(user_id=user_id).one_or_none()
        if stage is None:
            stage = Stage(
                user_id=user_id, key="applied", display_name="Applied", order=0, group_="open"
            )
            db.session.add(stage)
            db.session.flush()
        job = Job(
            user_id=user_id,
            dedup_hash=dedup_hash,
            company="Acme",
            title="Backend Engineer",
            description="Build things.",
            source_key="greenhouse",
        )
        db.session.add(job)
        db.session.flush()
        application = Application(user_id=user_id, job_id=job.id, stage_id=stage.id)
        db.session.add(application)
        db.session.flush()
        followup = FollowUp(
            user_id=user_id,
            application_id=application.id,
            kind="nudge",
            title="Nudge",
            due_at=datetime.now(UTC) - timedelta(days=1),
            status="pending",
        )
        db.session.add(followup)
        db.session.commit()
        return followup.id


def test_draft_estimate_no_anthropic_call(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    uid = _user_id(app, "a@example.com")
    _add_due_followup(app, uid, "e1")

    with patch("jae.scoring.ai.anthropic.Anthropic") as mock_client:
        resp = client.get("/api/followups/draft/estimate", headers=h)
        mock_client.assert_not_called()

    assert resp.status_code == 200
    body = resp.get_json()
    assert body["eligible"] == 1
    assert body["capped"] == 1
    assert body["model"] == "claude-sonnet-5"
    assert body["est_cost_usd"] > 0.0


def test_draft_estimate_zero_when_nothing_due(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.get("/api/followups/draft/estimate", headers=h)
    assert resp.status_code == 200
    body = resp.get_json()
    assert body == {
        "eligible": 0,
        "capped": 0,
        "model": "claude-sonnet-5",
        "est_cost_usd": 0.0,
    }


def test_draft_run_returns_422_when_no_key(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.post("/api/followups/draft/run", headers=h)
    assert resp.status_code == 422


def test_draft_run_makes_zero_calls_when_no_key(client: FlaskClient) -> None:
    h = _auth(client)
    with patch("jae.drafting.background.start_run") as sr:
        resp = client.post("/api/followups/draft/run", headers=h)
        assert resp.status_code == 422
        sr.assert_not_called()


def test_draft_run_happy_path_returns_token(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.put(
        "/api/settings/api-key",
        headers=h,
        json={"key": "sk-ant-faketestkeyfaketestkey"},
    )
    assert resp.status_code == 200

    with patch("jae.api.drafting.background.start_run", return_value="tok-draft-1") as sr:
        run = client.post("/api/followups/draft/run", headers=h)
        assert run.status_code == 200
        assert run.get_json()["token"] == "tok-draft-1"
        sr.assert_called_once()

    with patch(
        "jae.api.drafting.background.progress",
        return_value={"status": "done", "done": 1, "total": 1, "stage": "done", "drafted": 1},
    ):
        prog = client.get("/api/followups/draft/run/tok-draft-1", headers=h)
        assert prog.status_code == 200
        assert prog.get_json()["status"] == "done"


def test_draft_run_passes_expected_count_through_to_start_run(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.put(
        "/api/settings/api-key",
        headers=h,
        json={"key": "sk-ant-faketestkeyfaketestkey"},
    )
    assert resp.status_code == 200

    with patch("jae.api.drafting.background.start_run", return_value="tok-draft-2") as sr:
        run = client.post("/api/followups/draft/run", headers=h, json={"expected_count": 3})
        assert run.status_code == 200
        sr.assert_called_once()
        _, kwargs = sr.call_args
        assert kwargs["expected_count"] == 3


def test_draft_run_progress_unknown_token_404(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.get("/api/followups/draft/run/does-not-exist", headers=h)
    assert resp.status_code == 404


def test_draft_run_progress_token_is_scoped_to_the_requesting_user(
    client: FlaskClient, app: Any
) -> None:
    ha = _auth(client, "owner@example.com")
    hb = _auth(client, "intruder@example.com")
    uid_a = _user_id(app, "owner@example.com")

    from jae.drafting import background as drafting_background

    drafting_background._RUNS["tok-scoped"] = {
        "status": "running",
        "done": 0,
        "total": 1,
        "stage": "drafting",
        "drafted": None,
        "eligible": None,
        "capped": None,
        "user_id": uid_a,
    }
    try:
        own = client.get("/api/followups/draft/run/tok-scoped", headers=ha)
        assert own.status_code == 200

        other = client.get("/api/followups/draft/run/tok-scoped", headers=hb)
        assert other.status_code == 404
    finally:
        drafting_background._RUNS.pop("tok-scoped", None)
