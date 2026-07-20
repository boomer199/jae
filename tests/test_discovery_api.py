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


def test_global_source_stats_are_per_user(client: FlaskClient, app: Any) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    with app.app_context():
        from jae.core.models import ImportRun, ImportRunSource, JobSource, User
        from jae.extensions import db

        ua = db.session.query(User).filter_by(email="a@example.com").one()
        ub = db.session.query(User).filter_by(email="b@example.com").one()

        source = JobSource(
            user_id=None, key="global-src", source_type="greenhouse", config={"slug": "g"}
        )
        db.session.add(source)
        db.session.commit()

        run_a = ImportRun(user_id=ua.id, status="done")
        db.session.add(run_a)
        db.session.commit()
        db.session.add(
            ImportRunSource(
                import_run_id=run_a.id,
                job_source_id=source.id,
                fetched=99,
                added=10,
                duplicates=1,
                errors=0,
            )
        )
        db.session.commit()
        source_id = source.id
        ub_id = ub.id

    body_b = client.get("/api/sources", headers=hb).get_json()
    global_b = next(s for s in body_b if s["id"] == source_id)
    assert global_b["latest"] is None

    with app.app_context():
        from jae.core.models import ImportRun, ImportRunSource
        from jae.extensions import db

        run_b = ImportRun(user_id=ub_id, status="done")
        db.session.add(run_b)
        db.session.commit()
        db.session.add(
            ImportRunSource(
                import_run_id=run_b.id,
                job_source_id=source_id,
                fetched=7,
                added=2,
                duplicates=0,
                errors=0,
            )
        )
        db.session.commit()

    body_b2 = client.get("/api/sources", headers=hb).get_json()
    global_b2 = next(s for s in body_b2 if s["id"] == source_id)
    assert global_b2["latest"]["fetched"] == 7

    body_a = client.get("/api/sources", headers=ha).get_json()
    global_a = next(s for s in body_a if s["id"] == source_id)
    assert global_a["latest"]["fetched"] == 99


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


def test_jobs_list_includes_score_fields(client: FlaskClient, app: Any) -> None:
    ha = _auth(client, "a@example.com")
    with app.app_context():
        from jae.core.models import Job, User
        from jae.extensions import db

        ua = db.session.query(User).filter_by(email="a@example.com").one()
        db.session.add(
            Job(
                user_id=ua.id,
                dedup_hash="h-scored",
                company="Acme",
                title="SWE",
                location="SF",
                source_key="greenhouse",
                apply_url="u",
                review_status="new",
                deterministic_score=77,
                ai_score=88,
            )
        )
        db.session.commit()

    item = client.get("/api/jobs", headers=ha).get_json()["items"][0]
    assert item["deterministic_score"] == 77
    assert item["ai_score"] == 88


def test_job_detail_returns_breakdown_and_ai_fields(client: FlaskClient, app: Any) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    with app.app_context():
        from jae.core.models import Job, User
        from jae.extensions import db

        ua = db.session.query(User).filter_by(email="a@example.com").one()
        job = Job(
            user_id=ua.id,
            dedup_hash="h-detail",
            company="Acme",
            title="SWE",
            location="SF",
            description="Build stuff.",
            source_key="greenhouse",
            apply_url="u",
            review_status="new",
            deterministic_score=77,
            deterministic_breakdown={"role_match": {"raw": 90, "weight": 20}},
            ai_score=88,
            ai_explanation="Great fit.",
            ai_strengths=["skills"],
            ai_concerns=["location"],
            ai_flags=[],
        )
        db.session.add(job)
        db.session.commit()
        job_id = job.id

    detail = client.get(f"/api/jobs/{job_id}", headers=ha).get_json()
    assert detail["description"] == "Build stuff."
    assert detail["deterministic_breakdown"] == {"role_match": {"raw": 90, "weight": 20}}
    assert detail["ai_score"] == 88
    assert detail["ai_explanation"] == "Great fit."
    assert detail["ai_strengths"] == ["skills"]
    assert detail["ai_concerns"] == ["location"]
    assert detail["ai_flags"] == []

    assert client.get(f"/api/jobs/{job_id}", headers=hb).status_code == 404


def test_jobs_list_sort(client: FlaskClient, app: Any) -> None:
    ha = _auth(client, "a@example.com")
    with app.app_context():
        from datetime import UTC, datetime

        from jae.core.models import Job, User
        from jae.extensions import db

        ua = db.session.query(User).filter_by(email="a@example.com").one()
        high_det = Job(
            user_id=ua.id,
            dedup_hash="h-high-det",
            company="HighDet",
            title="SWE",
            location="SF",
            source_key="greenhouse",
            apply_url="u",
            review_status="new",
            deterministic_score=90,
            ai_score=None,
            discovered_at=datetime(2026, 1, 1, tzinfo=UTC),
        )
        low_det_ai = Job(
            user_id=ua.id,
            dedup_hash="h-low-det-ai",
            company="LowDetAI",
            title="SWE",
            location="SF",
            source_key="greenhouse",
            apply_url="u",
            review_status="new",
            deterministic_score=40,
            ai_score=77,
            discovered_at=datetime(2026, 1, 2, tzinfo=UTC),
        )
        unscored = Job(
            user_id=ua.id,
            dedup_hash="h-unscored",
            company="Unscored",
            title="SWE",
            location="SF",
            source_key="greenhouse",
            apply_url="u",
            review_status="new",
            deterministic_score=None,
            ai_score=None,
            discovered_at=datetime(2026, 1, 3, tzinfo=UTC),
        )
        db.session.add_all([high_det, low_det_ai, unscored])
        db.session.commit()

    by_det = client.get("/api/jobs?sort=deterministic_score", headers=ha).get_json()["items"]
    assert [j["company"] for j in by_det] == ["HighDet", "LowDetAI", "Unscored"]

    by_ai = client.get("/api/jobs?sort=ai_score", headers=ha).get_json()["items"]
    assert by_ai[0]["company"] == "LowDetAI"
    assert {j["company"] for j in by_ai[1:]} == {"HighDet", "Unscored"}
    # Secondary tiebreak among null ai_score rows: discovered_at desc.
    assert [j["company"] for j in by_ai] == ["LowDetAI", "Unscored", "HighDet"]

    by_recent = client.get("/api/jobs?sort=recent", headers=ha).get_json()["items"]
    assert [j["company"] for j in by_recent] == ["Unscored", "LowDetAI", "HighDet"]

    default_sort = client.get("/api/jobs", headers=ha).get_json()["items"]
    assert [j["company"] for j in default_sort] == ["Unscored", "LowDetAI", "HighDet"]

    assert client.get("/api/jobs?sort=bogus", headers=ha).status_code == 422


def test_jobs_bad_page_is_422_not_500(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    with app.app_context():
        from jae.core.models import Job, User
        from jae.extensions import db

        ua = db.session.query(User).filter_by(email="a@example.com").one()
        for i in range(7):
            db.session.add(
                Job(
                    user_id=ua.id,
                    dedup_hash=f"h{i}",
                    company="Acme",
                    title=f"SWE {i}",
                    location="SF",
                    source_key="greenhouse",
                    apply_url="u",
                    review_status="new",
                )
            )
        db.session.commit()

    assert client.get("/api/jobs?page=abc", headers=h).status_code == 422
    assert client.get("/api/jobs?per_page=999", headers=h).status_code == 422

    ok = client.get("/api/jobs?page=2&per_page=5", headers=h)
    assert ok.status_code == 200
    body = ok.get_json()
    assert body["page"] == 2
    assert body["per_page"] == 5
    assert len(body["items"]) == 2
