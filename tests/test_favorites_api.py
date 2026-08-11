"""Tests for GET /api/favorites/company-search: distinct catalog-company lookup (case-
insensitive, active-only, 20-cap) that backs the favorites page's add-by-search flow."""

from typing import Any

from flask.testing import FlaskClient


def _auth(client: FlaskClient, email: str = "a@example.com") -> dict[str, str]:
    r = client.post(
        "/api/auth/register",
        json={"email": email, "password": "hunter2length", "display_name": "A"},
    ).get_json()
    return {"Authorization": f"Bearer {r['access']}"}


def _seed_catalog(app: Any) -> dict[str, int]:
    """Seeds a small shared catalog: two sources both posting for "Acme" (one active job on
    each, so the representative job_source_id is deterministic via MAX(job_source_id)), one
    company ("Acme Robotics") that only partially matches "acme", one company ("Zenith")
    whose only job is inactive (must be excluded entirely), and one active "Beta" job (kept
    out of "acme" searches). Returns the created JobSource ids by key."""
    from jae.core.models import Job, JobSource
    from jae.extensions import db

    with app.app_context():
        source_1 = JobSource(user_id=None, key="acme-gh", source_type="greenhouse", config={})
        source_2 = JobSource(user_id=None, key="acme-lever", source_type="lever", config={})
        source_3 = JobSource(user_id=None, key="zenith-gh", source_type="greenhouse", config={})
        source_4 = JobSource(user_id=None, key="beta-gh", source_type="greenhouse", config={})
        db.session.add_all([source_1, source_2, source_3, source_4])
        db.session.commit()
        ids = {
            "acme-gh": source_1.id,
            "acme-lever": source_2.id,
            "zenith-gh": source_3.id,
            "beta-gh": source_4.id,
        }
        db.session.add_all(
            [
                Job(
                    dedup_hash="h-acme-1",
                    company="Acme",
                    title="SWE",
                    source_key="greenhouse",
                    job_source_id=source_1.id,
                    is_active=True,
                ),
                Job(
                    dedup_hash="h-acme-2",
                    company="Acme",
                    title="PM",
                    source_key="lever",
                    job_source_id=source_2.id,
                    is_active=True,
                ),
                Job(
                    dedup_hash="h-acme-robotics",
                    company="Acme Robotics",
                    title="Robotics Eng",
                    source_key="greenhouse",
                    job_source_id=source_1.id,
                    is_active=True,
                ),
                Job(
                    dedup_hash="h-zenith-inactive",
                    company="Zenith",
                    title="Designer",
                    source_key="greenhouse",
                    job_source_id=source_3.id,
                    is_active=False,
                ),
                Job(
                    dedup_hash="h-beta",
                    company="Beta",
                    title="Analyst",
                    source_key="greenhouse",
                    job_source_id=source_4.id,
                    is_active=True,
                ),
            ]
        )
        db.session.commit()
        return ids


def test_company_search_returns_distinct_matches_case_insensitive(
    client: FlaskClient, app: Any
) -> None:
    ids = _seed_catalog(app)
    h = _auth(client)
    resp = client.get("/api/favorites/company-search?q=ACME", headers=h)
    assert resp.status_code == 200
    body = resp.get_json()
    companies = [row["company"] for row in body]
    assert companies == ["Acme", "Acme Robotics"]
    acme_row = next(row for row in body if row["company"] == "Acme")
    assert acme_row["job_source_id"] == max(ids["acme-gh"], ids["acme-lever"])


def test_company_search_excludes_inactive_only_company(client: FlaskClient, app: Any) -> None:
    _seed_catalog(app)
    h = _auth(client)
    body = client.get("/api/favorites/company-search?q=zenith", headers=h).get_json()
    assert body == []


def test_company_search_excludes_non_matching_company(client: FlaskClient, app: Any) -> None:
    _seed_catalog(app)
    h = _auth(client)
    body = client.get("/api/favorites/company-search?q=acme", headers=h).get_json()
    assert all(row["company"] != "Beta" for row in body)


def test_company_search_respects_20_cap(client: FlaskClient, app: Any) -> None:
    from jae.core.models import Job
    from jae.extensions import db

    with app.app_context():
        db.session.add_all(
            [
                Job(
                    dedup_hash=f"h-cap-{i}",
                    company=f"Capco {i:02d}",
                    title="Role",
                    source_key="greenhouse",
                    is_active=True,
                )
                for i in range(25)
            ]
        )
        db.session.commit()
    h = _auth(client)
    body = client.get("/api/favorites/company-search?q=Capco", headers=h).get_json()
    assert len(body) == 20
    assert body == sorted(body, key=lambda row: row["company"])


def test_company_search_q_below_min_length_422(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.get("/api/favorites/company-search?q=a", headers=h)
    assert resp.status_code == 422


def test_company_search_missing_q_422(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.get("/api/favorites/company-search", headers=h)
    assert resp.status_code == 422


def test_company_search_requires_auth(client: FlaskClient) -> None:
    resp = client.get("/api/favorites/company-search?q=acme")
    assert resp.status_code == 401


def test_company_search_result_with_null_job_source_id(client: FlaskClient, app: Any) -> None:
    """A catalog job with no job_source_id (e.g. manually seeded) still surfaces its
    company, with job_source_id null rather than erroring."""
    from jae.core.models import Job
    from jae.extensions import db

    with app.app_context():
        db.session.add(
            Job(
                dedup_hash="h-no-source",
                company="Sourceless Inc",
                title="Role",
                source_key="manual",
                job_source_id=None,
                is_active=True,
            )
        )
        db.session.commit()
    h = _auth(client)
    body = client.get("/api/favorites/company-search?q=sourceless", headers=h).get_json()
    assert body == [{"company": "Sourceless Inc", "job_source_id": None}]
