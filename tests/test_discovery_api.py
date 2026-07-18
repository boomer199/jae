"""Tests for the discovery API: sources list/create, run trigger + progress, jobs list."""

from typing import Any
from unittest.mock import patch

from flask.testing import FlaskClient


def _auth(client: FlaskClient, email: str = "a@example.com") -> dict[str, str]:
    r = client.post(
        "/api/auth/register",
        json={"email": email, "password": "hunter2length", "display_name": "A"},
    ).get_json()
    return {"Authorization": f"Bearer {r['access']}"}


def test_sources_list_includes_seeded_global(client: FlaskClient, app: Any) -> None:
    with app.app_context():
        from jae.scraping.seed_sources import seed_global_sources

        seed_global_sources()
    h = _auth(client)
    body = client.get("/api/sources", headers=h).get_json()
    assert len(body) > 20
    assert any(s["is_global"] for s in body)


def test_add_source_validates_type(client: FlaskClient) -> None:
    h = _auth(client)
    ok = client.post(
        "/api/sources",
        headers=h,
        json={"key": "mine", "source_type": "greenhouse", "config": {"slug": "mine"}},
    )
    assert ok.status_code == 201
    bad = client.post(
        "/api/sources", headers=h, json={"key": "x", "source_type": "not_a_type", "config": {}}
    )
    assert bad.status_code == 422


def test_run_returns_token_and_progress(client: FlaskClient) -> None:
    h = _auth(client)
    with (
        patch("jae.api.discovery.start_run", return_value="tok123") as sr,
        patch(
            "jae.api.discovery.progress",
            return_value={"status": "done", "done": 1, "total": 1, "stage": "done", "run_id": 5},
        ),
    ):
        run = client.post("/api/discovery/run", headers=h)
        assert run.status_code == 200 and run.get_json()["token"] == "tok123"
        sr.assert_called_once()
        prog = client.get("/api/discovery/runs/tok123", headers=h)
        assert prog.get_json()["status"] == "done"


def test_run_progress_unknown_token_404(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.get("/api/discovery/runs/does-not-exist", headers=h)
    assert resp.status_code == 404


def test_jobs_list_user_scoped(client: FlaskClient, app: Any) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    with app.app_context():
        from jae.core.models import Job, User
        from jae.extensions import db

        ua = db.session.query(User).filter_by(email="a@example.com").one()
        db.session.add(
            Job(
                user_id=ua.id,
                dedup_hash="h",
                company="Acme",
                title="SWE Intern",
                location="SF",
                source_key="greenhouse",
                apply_url="u",
                review_status="new",
            )
        )
        db.session.commit()
    assert len(client.get("/api/jobs", headers=ha).get_json()["items"]) == 1
    assert client.get("/api/jobs", headers=hb).get_json()["items"] == []
