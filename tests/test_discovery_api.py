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


def test_run_returns_409_when_a_run_is_already_in_progress_for_the_user(
    client: FlaskClient, app: Any
) -> None:
    """A scheduled batch (or another manual run) already holding the per-user guard must
    block a manual discovery start rather than racing it -- two SQLite writers for the same
    user at once."""
    h = _auth(client, "collision@example.com")
    with app.app_context():
        from jae.core.models import User
        from jae.extensions import db
        from jae.scoring import background as scoring_background

        user_id = db.session.query(User).filter_by(email="collision@example.com").one().id

    from jae.scoring import background as scoring_background

    scoring_background._RUNNING_USERS.add(user_id)
    try:
        with patch("jae.api.discovery.start_run") as sr:
            resp = client.post("/api/discovery/run", headers=h)
            assert resp.status_code == 409
            sr.assert_not_called()
    finally:
        scoring_background._RUNNING_USERS.discard(user_id)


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


def test_jobs_list_visible_to_any_user_but_review_status_is_per_user_overlay(
    client: FlaskClient, app: Any
) -> None:
    """`job` is a shared catalog: the same job shows up in every user's inbox. review_status
    is per-user (job_user_state overlay) -- tracking it for one user must not affect another
    user's view of that same job."""
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    with app.app_context():
        from jae.core.models import Job
        from jae.extensions import db

        job = Job(
            dedup_hash="h",
            company="Acme",
            title="SWE Intern",
            location="SF",
            source_key="greenhouse",
            apply_url="u",
        )
        db.session.add(job)
        db.session.commit()
        job_id = job.id

    items_a = client.get("/api/jobs", headers=ha).get_json()["items"]
    items_b = client.get("/api/jobs", headers=hb).get_json()["items"]
    assert [j["id"] for j in items_a] == [job_id]
    assert [j["id"] for j in items_b] == [job_id]

    client.post(f"/api/jobs/{job_id}/track", headers=ha)

    # Tracked for a -- drops out of a's default "new" filter but is untouched (still "new")
    # for b, who has no overlay row on this job at all.
    assert client.get("/api/jobs", headers=ha).get_json()["items"] == []
    assert [j["id"] for j in client.get("/api/jobs", headers=hb).get_json()["items"]] == [job_id]


def test_jobs_list_excludes_inactive_by_default_and_include_inactive_flag_includes_them(
    client: FlaskClient, app: Any
) -> None:
    h = _auth(client)
    with app.app_context():
        from jae.core.models import Job
        from jae.extensions import db

        db.session.add_all(
            [
                Job(
                    dedup_hash="h-active",
                    company="Acme",
                    title="Active Role",
                    location="SF",
                    source_key="greenhouse",
                    apply_url="u",
                    is_active=True,
                ),
                Job(
                    dedup_hash="h-inactive",
                    company="Acme",
                    title="Stale Role",
                    location="SF",
                    source_key="greenhouse",
                    apply_url="u",
                    is_active=False,
                ),
            ]
        )
        db.session.commit()

    default_body = client.get("/api/jobs", headers=h).get_json()
    assert [j["title"] for j in default_body["items"]] == ["Active Role"]

    all_body = client.get("/api/jobs?include_inactive=true", headers=h).get_json()
    assert {j["title"] for j in all_body["items"]} == {"Active Role", "Stale Role"}


def test_jobs_list_includes_score_fields(client: FlaskClient, app: Any) -> None:
    ha = _auth(client, "a@example.com")
    with app.app_context():
        from jae.core.models import Job, User
        from jae.extensions import db
        from jae.jobs.overlay import get_or_create_job_user_state

        ua = db.session.query(User).filter_by(email="a@example.com").one()
        job = Job(
            dedup_hash="h-scored",
            company="Acme",
            title="SWE",
            location="SF",
            source_key="greenhouse",
            apply_url="u",
        )
        db.session.add(job)
        db.session.commit()
        state = get_or_create_job_user_state(ua.id, job.id)
        state.deterministic_score = 77
        state.ai_score = 88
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
        from jae.jobs.overlay import get_or_create_job_user_state

        ua = db.session.query(User).filter_by(email="a@example.com").one()
        job = Job(
            dedup_hash="h-detail",
            company="Acme",
            title="SWE",
            location="SF",
            description="Build stuff.",
            source_key="greenhouse",
            apply_url="u",
        )
        db.session.add(job)
        db.session.commit()
        state = get_or_create_job_user_state(ua.id, job.id)
        state.deterministic_score = 77
        state.deterministic_breakdown = {"role_match": {"raw": 90, "weight": 20}}
        state.ai_score = 88
        state.ai_explanation = "Great fit."
        state.ai_strengths = ["skills"]
        state.ai_concerns = ["location"]
        state.ai_flags = []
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

    # The catalog is shared: a second user can still look up the same job id, but sees their
    # own (empty) overlay -- default review_status/null scores, not a 404.
    detail_b = client.get(f"/api/jobs/{job_id}", headers=hb).get_json()
    assert detail_b["review_status"] == "new"
    assert detail_b["deterministic_score"] is None
    assert detail_b["ai_score"] is None
    assert detail_b["description"] == "Build stuff."


def test_jobs_list_sort(client: FlaskClient, app: Any) -> None:
    """`sort=deterministic_score`/`ai_score` order by this user's overlay, nulls last. "Unscored"
    is left delisted (is_active=False) and queried with include_inactive=true so its
    deterministic_score genuinely stays NULL -- an *active* job would instead get picked up
    and scored for real by the list endpoint's own lazy top-up (score_user_jobs) before ranking,
    making a predictable null-vs-scored ordering impossible to assert on a live job."""
    ha = _auth(client, "a@example.com")
    with app.app_context():
        from datetime import UTC, datetime

        from jae.core.models import Job, User
        from jae.extensions import db
        from jae.jobs.overlay import get_or_create_job_user_state

        ua = db.session.query(User).filter_by(email="a@example.com").one()
        high_det = Job(
            dedup_hash="h-high-det",
            company="HighDet",
            title="SWE",
            location="SF",
            source_key="greenhouse",
            apply_url="u",
            discovered_at=datetime(2026, 1, 1, tzinfo=UTC),
        )
        low_det_ai = Job(
            dedup_hash="h-low-det-ai",
            company="LowDetAI",
            title="SWE",
            location="SF",
            source_key="greenhouse",
            apply_url="u",
            discovered_at=datetime(2026, 1, 2, tzinfo=UTC),
        )
        unscored = Job(
            dedup_hash="h-unscored",
            company="Unscored",
            title="SWE",
            location="SF",
            source_key="greenhouse",
            apply_url="u",
            discovered_at=datetime(2026, 1, 3, tzinfo=UTC),
            is_active=False,
        )
        db.session.add_all([high_det, low_det_ai, unscored])
        db.session.commit()
        get_or_create_job_user_state(ua.id, high_det.id).deterministic_score = 90
        state_low = get_or_create_job_user_state(ua.id, low_det_ai.id)
        state_low.deterministic_score = 40
        state_low.ai_score = 77
        db.session.commit()

    by_det = client.get(
        "/api/jobs?sort=deterministic_score&include_inactive=true", headers=ha
    ).get_json()["items"]
    assert [j["company"] for j in by_det] == ["HighDet", "LowDetAI", "Unscored"]

    by_ai = client.get("/api/jobs?sort=ai_score&include_inactive=true", headers=ha).get_json()[
        "items"
    ]
    assert by_ai[0]["company"] == "LowDetAI"
    assert {j["company"] for j in by_ai[1:]} == {"HighDet", "Unscored"}
    # Secondary tiebreak among null ai_score rows: discovered_at desc.
    assert [j["company"] for j in by_ai] == ["LowDetAI", "Unscored", "HighDet"]

    by_recent = client.get("/api/jobs?sort=recent&include_inactive=true", headers=ha).get_json()[
        "items"
    ]
    assert [j["company"] for j in by_recent] == ["Unscored", "LowDetAI", "HighDet"]

    default_sort = client.get("/api/jobs?include_inactive=true", headers=ha).get_json()["items"]
    assert [j["company"] for j in default_sort] == ["Unscored", "LowDetAI", "HighDet"]

    assert client.get("/api/jobs?sort=bogus", headers=ha).status_code == 422


def test_jobs_list_search_q_matches_company_or_title_case_insensitive(
    client: FlaskClient, app: Any
) -> None:
    h = _auth(client)
    with app.app_context():
        from jae.core.models import Job
        from jae.extensions import db

        db.session.add_all(
            [
                Job(
                    dedup_hash="h-stripe-co",
                    company="Stripe",
                    title="Backend Engineer",
                    location="Remote",
                    source_key="greenhouse",
                    apply_url="u",
                ),
                Job(
                    dedup_hash="h-stripe-title",
                    company="Acme",
                    title="Stripe Integrations Engineer",
                    location="Remote",
                    source_key="greenhouse",
                    apply_url="u",
                ),
                Job(
                    dedup_hash="h-other",
                    company="OtherCo",
                    title="SWE",
                    location="Remote",
                    source_key="greenhouse",
                    apply_url="u",
                ),
            ]
        )
        db.session.commit()

    body = client.get("/api/jobs?q=stripe", headers=h).get_json()
    companies = {j["company"] for j in body["items"]}
    assert companies == {"Stripe", "Acme"}
    assert len(body["items"]) == 2


def test_jobs_list_posted_after_excludes_null_and_older(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    with app.app_context():
        from jae.core.models import Job
        from jae.extensions import db

        db.session.add_all(
            [
                Job(
                    dedup_hash="h-new",
                    company="New",
                    title="SWE",
                    location="Remote",
                    source_key="greenhouse",
                    apply_url="u",
                    date_posted="2026-02-01",
                ),
                Job(
                    dedup_hash="h-boundary",
                    company="Boundary",
                    title="SWE",
                    location="Remote",
                    source_key="greenhouse",
                    apply_url="u",
                    date_posted="2026-01-01",
                ),
                Job(
                    dedup_hash="h-old",
                    company="Old",
                    title="SWE",
                    location="Remote",
                    source_key="greenhouse",
                    apply_url="u",
                    date_posted="2025-12-01",
                ),
                Job(
                    dedup_hash="h-null",
                    company="Undated",
                    title="SWE",
                    location="Remote",
                    source_key="greenhouse",
                    apply_url="u",
                    date_posted=None,
                ),
            ]
        )
        db.session.commit()

    body = client.get("/api/jobs?posted_after=2026-01-01", headers=h).get_json()
    companies = {j["company"] for j in body["items"]}
    assert companies == {"New", "Boundary"}


def test_jobs_list_search_and_date_filter_combine_with_sort_and_pagination(
    client: FlaskClient, app: Any
) -> None:
    h = _auth(client)
    with app.app_context():
        from jae.core.models import Job, User
        from jae.extensions import db
        from jae.jobs.overlay import get_or_create_job_user_state

        ua = db.session.query(User).filter_by(email="a@example.com").one()
        match_1 = Job(
            dedup_hash="h-match-1",
            company="Stripe",
            title="SWE",
            location="Remote",
            source_key="greenhouse",
            apply_url="u",
            date_posted="2026-02-01",
        )
        match_2 = Job(
            dedup_hash="h-match-2",
            company="Stripe",
            title="Data Eng",
            location="Remote",
            source_key="greenhouse",
            apply_url="u",
            date_posted="2026-03-01",
        )
        old_date = Job(
            dedup_hash="h-old-date",
            company="Stripe",
            title="Old Role",
            location="Remote",
            source_key="greenhouse",
            apply_url="u",
            date_posted="2025-01-01",
        )
        nomatch = Job(
            dedup_hash="h-nomatch",
            company="OtherCo",
            title="SWE",
            location="Remote",
            source_key="greenhouse",
            apply_url="u",
            date_posted="2026-02-01",
        )
        db.session.add_all([match_1, match_2, old_date, nomatch])
        db.session.commit()
        get_or_create_job_user_state(ua.id, match_1.id).deterministic_score = 50
        get_or_create_job_user_state(ua.id, match_2.id).deterministic_score = 90
        get_or_create_job_user_state(ua.id, old_date.id).deterministic_score = 99
        get_or_create_job_user_state(ua.id, nomatch.id).deterministic_score = 100
        db.session.commit()

    body = client.get(
        "/api/jobs?q=stripe&posted_after=2026-01-01&sort=deterministic_score&per_page=1&page=1",
        headers=h,
    ).get_json()
    assert body["total"] == 2
    assert body["items"][0]["company"] == "Stripe"
    assert body["items"][0]["title"] == "Data Eng"

    body2 = client.get(
        "/api/jobs?q=stripe&posted_after=2026-01-01&sort=deterministic_score&per_page=1&page=2",
        headers=h,
    ).get_json()
    assert body2["items"][0]["title"] == "SWE"


def test_jobs_list_posted_after_garbage_is_422(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.get("/api/jobs?posted_after=garbage", headers=h)
    assert resp.status_code == 422


def test_jobs_bad_page_is_422_not_500(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    with app.app_context():
        from jae.core.models import Job
        from jae.extensions import db

        for i in range(7):
            db.session.add(
                Job(
                    dedup_hash=f"h{i}",
                    company="Acme",
                    title=f"SWE {i}",
                    location="SF",
                    source_key="greenhouse",
                    apply_url="u",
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
