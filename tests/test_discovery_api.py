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


def test_sources_write_routes_are_gone(client: FlaskClient) -> None:
    """Sources are a fixed global catalog now -- no user ever adds, edits, deletes, or
    toggles one, so only GET remains on these routes."""
    h = _auth(client)
    post = client.post(
        "/api/sources",
        headers=h,
        json={"key": "mine", "source_type": "greenhouse", "config": {"slug": "mine"}},
    )
    assert post.status_code == 405
    put = client.put("/api/sources/1", headers=h, json={"key": "x"})
    assert put.status_code == 404
    delete = client.delete("/api/sources/1", headers=h)
    assert delete.status_code == 404
    active = client.put("/api/sources/1/active", headers=h, json={"is_active": True})
    assert active.status_code == 404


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


def test_global_source_stats_are_shared(client: FlaskClient, app: Any) -> None:
    """Discovery is global now (ImportRun carries no user_id), so a catalog source's latest yield
    stats are the same for every user -- not per-user."""
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    with app.app_context():
        from jae.core.models import ImportRun, ImportRunSource, JobSource
        from jae.extensions import db

        source = JobSource(
            user_id=None, key="global-src", source_type="greenhouse", config={"slug": "g"}
        )
        db.session.add(source)
        db.session.commit()

        run = ImportRun(status="done")
        db.session.add(run)
        db.session.commit()
        db.session.add(
            ImportRunSource(
                import_run_id=run.id,
                job_source_id=source.id,
                fetched=99,
                added=10,
                duplicates=1,
                errors=0,
            )
        )
        db.session.commit()
        source_id = source.id

    # Both users see the same global stat for the shared catalog source.
    for headers in (ha, hb):
        body = client.get("/api/sources", headers=headers).get_json()
        global_row = next(s for s in body if s["id"] == source_id)
        assert global_row["latest"]["fetched"] == 99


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
    # Two rows match "stripe" + posted_after; with per_page=1 the first page reports more remain.
    assert body["has_more"] is True
    assert body["items"][0]["company"] == "Stripe"
    assert body["items"][0]["title"] == "Data Eng"

    body2 = client.get(
        "/api/jobs?q=stripe&posted_after=2026-01-01&sort=deterministic_score&per_page=1&page=2",
        headers=h,
    ).get_json()
    assert body2["items"][0]["title"] == "SWE"
    assert body2["has_more"] is False  # only two matches, so page 2 is the last


def test_jobs_list_posted_after_garbage_is_422(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.get("/api/jobs?posted_after=garbage", headers=h)
    assert resp.status_code == 422


def test_jobs_list_posted_before_garbage_is_422(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.get("/api/jobs?posted_before=garbage", headers=h)
    assert resp.status_code == 422


def _seed_structured_filter_jobs(app: Any, user_email: str = "a@example.com") -> dict[str, int]:
    """One `base` job that satisfies every structured-filter criterion, plus one `bad_*` job per
    criterion that differs from `base` in exactly that one dimension. Each single-param filter
    test then asserts the corresponding bad_* id is excluded while every other id (incl. base)
    survives -- proving that filter narrows on its own dimension and no other."""
    from jae.core.models import Job, JobSource, User
    from jae.extensions import db
    from jae.jobs.overlay import get_or_create_job_user_state

    ua = db.session.query(User).filter_by(email=user_email).one()
    src_gh = JobSource(user_id=None, key="gh-structured", source_type="greenhouse", config={})
    src_wd = JobSource(user_id=None, key="wd-structured", source_type="workday", config={})
    db.session.add_all([src_gh, src_wd])
    db.session.commit()

    def _mk(hash_suffix: str, **overrides: Any) -> Any:
        fields = {
            "company": "Acme Robotics",
            "title": "Senior Backend Engineer",
            "location": "San Francisco, CA",
            "source_key": "greenhouse",
            "apply_url": "u",
            "date_posted": "2026-03-01",
            "job_source_id": src_gh.id,
        }
        fields.update(overrides)
        return Job(dedup_hash=f"h-struct-{hash_suffix}", **fields)

    base = _mk("base")
    bad_title = _mk("bad-title", title="Product Manager")
    bad_location = _mk("bad-location", location="Berlin, Germany")
    bad_company = _mk("bad-company", company="OtherCo")
    bad_source = _mk("bad-source", source_key="workday", job_source_id=src_wd.id)
    bad_early_date = _mk("bad-early-date", date_posted="2025-01-01")
    bad_late_date = _mk("bad-late-date", date_posted="2026-12-01")
    bad_det_score = _mk("bad-det-score")
    bad_ai_score = _mk("bad-ai-score")
    jobs = [
        base,
        bad_title,
        bad_location,
        bad_company,
        bad_source,
        bad_early_date,
        bad_late_date,
        bad_det_score,
        bad_ai_score,
    ]
    db.session.add_all(jobs)
    db.session.commit()

    get_or_create_job_user_state(ua.id, base.id).deterministic_score = 85
    get_or_create_job_user_state(ua.id, base.id).ai_score = 90
    get_or_create_job_user_state(ua.id, bad_det_score.id).deterministic_score = 10
    get_or_create_job_user_state(ua.id, bad_det_score.id).ai_score = 90
    get_or_create_job_user_state(ua.id, bad_ai_score.id).deterministic_score = 85
    get_or_create_job_user_state(ua.id, bad_ai_score.id).ai_score = 10
    db.session.commit()

    return {j.dedup_hash.removeprefix("h-struct-"): j.id for j in jobs}


def test_jobs_list_title_filter_narrows_to_matching_titles(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    with app.app_context():
        ids = _seed_structured_filter_jobs(app)

    body = client.get("/api/jobs?title=backend", headers=h).get_json()
    got = {j["id"] for j in body["items"]}
    assert ids["bad-title"] not in got
    assert got == {v for k, v in ids.items() if k != "bad-title"}


def test_jobs_list_location_filter_narrows_to_matching_locations(
    client: FlaskClient, app: Any
) -> None:
    h = _auth(client)
    with app.app_context():
        ids = _seed_structured_filter_jobs(app)

    body = client.get("/api/jobs?location=francisco", headers=h).get_json()
    got = {j["id"] for j in body["items"]}
    assert ids["bad-location"] not in got
    assert got == {v for k, v in ids.items() if k != "bad-location"}


def test_jobs_list_company_filter_narrows_without_breaking_q(client: FlaskClient, app: Any) -> None:
    """`company` is a distinct param from `q` (which already OR-matches company/title) --
    adding it must not remove or change `q`'s existing behavior."""
    h = _auth(client)
    with app.app_context():
        ids = _seed_structured_filter_jobs(app)

    body = client.get("/api/jobs?company=acme", headers=h).get_json()
    got = {j["id"] for j in body["items"]}
    assert ids["bad-company"] not in got
    assert got == {v for k, v in ids.items() if k != "bad-company"}

    # q= (company OR title) still works unmodified alongside the new company param.
    q_body = client.get("/api/jobs?q=acme", headers=h).get_json()
    assert {j["id"] for j in q_body["items"]} == got


def test_jobs_list_source_type_filter_joins_job_source(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    with app.app_context():
        ids = _seed_structured_filter_jobs(app)

    body = client.get("/api/jobs?source_type=greenhouse", headers=h).get_json()
    got = {j["id"] for j in body["items"]}
    assert ids["bad-source"] not in got
    assert got == {v for k, v in ids.items() if k != "bad-source"}

    wd_body = client.get("/api/jobs?source_type=workday", headers=h).get_json()
    assert {j["id"] for j in wd_body["items"]} == {ids["bad-source"]}


def test_jobs_list_min_deterministic_score_filter(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    with app.app_context():
        ids = _seed_structured_filter_jobs(app)

    body = client.get("/api/jobs?min_deterministic_score=80", headers=h).get_json()
    got = {j["id"] for j in body["items"]}
    # Excludes the deliberately-low-scored job AND every job with no overlay row at all
    # (null score is not >= 80) -- only base and bad_ai_score carry a qualifying det score.
    assert got == {ids["base"], ids["bad-ai-score"]}


def test_jobs_list_min_ai_score_filter(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    with app.app_context():
        ids = _seed_structured_filter_jobs(app)

    body = client.get("/api/jobs?min_ai_score=80", headers=h).get_json()
    got = {j["id"] for j in body["items"]}
    assert got == {ids["base"], ids["bad-det-score"]}


def test_jobs_list_min_score_out_of_range_is_422(client: FlaskClient) -> None:
    h = _auth(client)
    assert client.get("/api/jobs?min_deterministic_score=101", headers=h).status_code == 422
    assert client.get("/api/jobs?min_deterministic_score=-1", headers=h).status_code == 422
    assert client.get("/api/jobs?min_ai_score=101", headers=h).status_code == 422


def test_jobs_list_posted_before_filter_narrows_to_matching_dates(
    client: FlaskClient, app: Any
) -> None:
    h = _auth(client)
    with app.app_context():
        ids = _seed_structured_filter_jobs(app)

    body = client.get("/api/jobs?posted_before=2026-06-01", headers=h).get_json()
    got = {j["id"] for j in body["items"]}
    assert ids["bad-late-date"] not in got
    assert got == {v for k, v in ids.items() if k != "bad-late-date"}

    combined = client.get(
        "/api/jobs?posted_after=2026-02-01&posted_before=2026-06-01", headers=h
    ).get_json()
    combined_got = {j["id"] for j in combined["items"]}
    assert ids["bad-early-date"] not in combined_got
    assert ids["bad-late-date"] not in combined_got
    assert combined_got == {
        v for k, v in ids.items() if k not in {"bad-early-date", "bad-late-date"}
    }


def test_jobs_list_structured_filters_combine_with_and(client: FlaskClient, app: Any) -> None:
    """Every structured filter applied at once narrows down to exactly the one job that
    satisfies all of them (AND semantics, not OR)."""
    h = _auth(client)
    with app.app_context():
        ids = _seed_structured_filter_jobs(app)

    body = client.get(
        "/api/jobs"
        "?title=backend&location=francisco&company=acme&source_type=greenhouse"
        "&min_deterministic_score=80&min_ai_score=80"
        "&posted_after=2026-02-01&posted_before=2026-04-01",
        headers=h,
    ).get_json()
    assert [j["id"] for j in body["items"]] == [ids["base"]]


def test_jobs_list_favorites_only_matches_by_company_or_source_id(
    client: FlaskClient, app: Any
) -> None:
    """favorites_only=true restricts the catalog to jobs whose (lowercased) company or
    job_source_id is one of the current user's favorites -- an OR across the two, mirroring
    match.in_scope's favorites semantics."""
    h = _auth(client)
    with app.app_context():
        from jae.core.models import FavoriteCompany, Job, JobSource, User
        from jae.extensions import db

        user = db.session.query(User).filter_by(email="a@example.com").one()
        fav_source = JobSource(user_id=None, key="fav-src", source_type="greenhouse", config={})
        other_source = JobSource(user_id=None, key="other-src", source_type="greenhouse", config={})
        db.session.add_all([fav_source, other_source])
        db.session.commit()

        db.session.add(FavoriteCompany(user_id=user.id, company="Acme"))
        db.session.add(
            FavoriteCompany(user_id=user.id, company="By Source Co", job_source_id=fav_source.id)
        )
        db.session.commit()

        by_company = Job(  # matches by lowercased company name, not source
            dedup_hash="fav-1",
            company="ACME",
            title="Backend Engineer",
            source_key="greenhouse",
            job_source_id=other_source.id,
        )
        by_source = Job(  # matches by job_source_id, not company
            dedup_hash="fav-2",
            company="Totally Different Co",
            title="SWE",
            source_key="greenhouse",
            job_source_id=fav_source.id,
        )
        neither = Job(
            dedup_hash="fav-3",
            company="Nobody Cares LLC",
            title="PM",
            source_key="greenhouse",
            job_source_id=other_source.id,
        )
        db.session.add_all([by_company, by_source, neither])
        db.session.commit()
        by_company_id, by_source_id, neither_id = by_company.id, by_source.id, neither.id

    body = client.get("/api/jobs?favorites_only=true", headers=h).get_json()
    got = {j["id"] for j in body["items"]}
    assert got == {by_company_id, by_source_id}
    assert neither_id not in got


def test_jobs_list_favorites_only_with_no_favorites_returns_empty_not_500(
    client: FlaskClient, app: Any
) -> None:
    """With zero favorites, both the company and source-id sets are empty -- an unguarded
    `.in_([])` must still yield zero rows, not error."""
    h = _auth(client)
    with app.app_context():
        from jae.core.models import Job
        from jae.extensions import db

        db.session.add(Job(dedup_hash="nf-1", company="Acme", title="SWE", source_key="greenhouse"))
        db.session.commit()

    resp = client.get("/api/jobs?favorites_only=true", headers=h)
    assert resp.status_code == 200
    assert resp.get_json()["items"] == []


def test_jobs_list_favorites_only_combines_with_title_filter_by_and(
    client: FlaskClient, app: Any
) -> None:
    h = _auth(client)
    with app.app_context():
        from jae.core.models import FavoriteCompany, Job, User
        from jae.extensions import db

        user = db.session.query(User).filter_by(email="a@example.com").one()
        db.session.add(FavoriteCompany(user_id=user.id, company="Acme"))
        db.session.commit()

        matching = Job(
            dedup_hash="fc-1", company="Acme", title="Backend Engineer", source_key="greenhouse"
        )
        wrong_title = Job(
            dedup_hash="fc-2", company="Acme", title="Product Manager", source_key="greenhouse"
        )
        not_favorite = Job(
            dedup_hash="fc-3",
            company="Other Co",
            title="Backend Engineer",
            source_key="greenhouse",
        )
        db.session.add_all([matching, wrong_title, not_favorite])
        db.session.commit()
        matching_id = matching.id

    body = client.get("/api/jobs?favorites_only=true&title=backend", headers=h).get_json()
    assert [j["id"] for j in body["items"]] == [matching_id]


def test_jobs_list_favorites_only_defaults_to_false(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    with app.app_context():
        from jae.core.models import Job
        from jae.extensions import db

        db.session.add(
            Job(dedup_hash="def-1", company="Whatever Co", title="SWE", source_key="greenhouse")
        )
        db.session.commit()

    body = client.get("/api/jobs", headers=h).get_json()
    assert len(body["items"]) == 1


def test_jobs_list_title_filter_treats_injection_payload_as_literal_substring(
    client: FlaskClient, app: Any
) -> None:
    """A hostile `title` value is bound as a parameter, never spliced into SQL text: it must be
    matched (or not) as a literal substring, never executed, and the `job` table must survive
    intact -- proof the ilike filter is parameterized, not string-formatted SQL."""
    h = _auth(client)
    with app.app_context():
        ids = _seed_structured_filter_jobs(app)

    payload = "'; DROP TABLE job;--"
    resp = client.get("/api/jobs", headers=h, query_string={"title": payload})
    assert resp.status_code == 200
    assert resp.get_json()["items"] == []

    # The job table is untouched: a normal follow-up query still sees every seeded row.
    everything = client.get("/api/jobs?include_inactive=true&per_page=100", headers=h).get_json()
    assert len(everything["items"]) == len(ids)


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
