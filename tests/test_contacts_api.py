"""Tests for the contacts CRUD API (GET/POST/GET one/PATCH/DELETE /api/contacts), including
ownership 404s, vocab validation (422), the nested-interactions detail response, and the
cross-tenant application_id/favorite_company_id anchor validation (422)."""

from typing import Any

from flask.testing import FlaskClient


def _auth(client: FlaskClient, email: str = "a@example.com") -> dict[str, str]:
    r = client.post(
        "/api/auth/register",
        json={"email": email, "password": "hunter2length", "display_name": "A"},
    ).get_json()
    return {"Authorization": f"Bearer {r['access']}"}


def _make_job(app: Any, dedup_hash: str = "h1") -> int:
    from jae.core.models import Job
    from jae.extensions import db

    with app.app_context():
        job = Job(dedup_hash=dedup_hash, company="Acme", title="Engineer", source_key="greenhouse")
        db.session.add(job)
        db.session.commit()
        return job.id


def _track(client: FlaskClient, headers: dict[str, str], job_id: int) -> int:
    return int(client.post(f"/api/jobs/{job_id}/track", headers=headers).get_json()["id"])


def _create(client: FlaskClient, h: dict[str, str], **overrides: Any) -> dict[str, Any]:
    body = {"name": "Dana Recruiter", "company": "Acme", "relationship": "recruiter"}
    body.update(overrides)
    resp = client.post("/api/contacts", headers=h, json=body)
    assert resp.status_code == 201, resp.get_json()
    return resp.get_json()


def test_create_contact_applies_defaults(client: FlaskClient) -> None:
    h = _auth(client)
    body = _create(client, h)
    assert body["name"] == "Dana Recruiter"
    assert body["company"] == "Acme"
    assert body["relationship"] == "recruiter"
    assert body["status"] == "to_reach_out"
    assert body["email"] == ""
    assert body["draft_subject"] == ""


def test_list_contacts_is_user_scoped(client: FlaskClient) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    _create(client, ha, name="Mine")
    assert client.get("/api/contacts", headers=hb).get_json() == []
    mine = client.get("/api/contacts", headers=ha).get_json()
    assert [c["name"] for c in mine] == ["Mine"]


def test_list_contacts_filters_by_status_and_company(client: FlaskClient) -> None:
    h = _auth(client)
    _create(client, h, name="A", company="Acme", status="to_reach_out")
    _create(client, h, name="B", company="Beta", status="referred")
    by_status = client.get("/api/contacts?status=referred", headers=h).get_json()
    assert [c["name"] for c in by_status] == ["B"]
    by_company = client.get("/api/contacts?company=Acme", headers=h).get_json()
    assert [c["name"] for c in by_company] == ["A"]


def test_get_contact_detail_includes_empty_interactions(client: FlaskClient) -> None:
    h = _auth(client)
    created = _create(client, h)
    detail = client.get(f"/api/contacts/{created['id']}", headers=h).get_json()
    assert detail["id"] == created["id"]
    assert detail["notes"] == ""
    assert detail["interactions"] == []


def test_update_contact_edits_fields_and_status(client: FlaskClient) -> None:
    h = _auth(client)
    created = _create(client, h)
    resp = client.patch(
        f"/api/contacts/{created['id']}",
        headers=h,
        json={"status": "reached_out", "title": "Senior Recruiter", "email": "d@acme.com"},
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["status"] == "reached_out"
    assert body["title"] == "Senior Recruiter"
    assert body["email"] == "d@acme.com"


def test_create_contact_bad_relationship_422(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.post(
        "/api/contacts", headers=h, json={"name": "X", "relationship": "not-a-thing"}
    )
    assert resp.status_code == 422


def test_delete_contact_removes(client: FlaskClient) -> None:
    h = _auth(client)
    created = _create(client, h)
    assert client.delete(f"/api/contacts/{created['id']}", headers=h).status_code == 204
    assert client.get(f"/api/contacts/{created['id']}", headers=h).status_code == 404


def test_contact_cross_user_404_on_get_patch_delete(client: FlaskClient) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    created = _create(client, ha)
    cid = created["id"]
    assert client.get(f"/api/contacts/{cid}", headers=hb).status_code == 404
    assert (
        client.patch(f"/api/contacts/{cid}", headers=hb, json={"status": "closed"}).status_code
        == 404
    )
    assert client.delete(f"/api/contacts/{cid}", headers=hb).status_code == 404


def test_create_contact_foreign_application_id_422(client: FlaskClient, app: Any) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    job_id = _make_job(app)
    application_id = _track(client, ha, job_id)
    resp = client.post(
        "/api/contacts", headers=hb, json={"name": "X", "application_id": application_id}
    )
    assert resp.status_code == 422


def test_create_contact_own_application_id_201(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    job_id = _make_job(app)
    application_id = _track(client, h, job_id)
    body = _create(client, h, application_id=application_id)
    assert body["application_id"] == application_id


def test_update_contact_foreign_favorite_company_id_422(client: FlaskClient) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    favorite = client.post("/api/favorites", headers=ha, json={"company": "Acme"}).get_json()
    created = _create(client, hb)
    resp = client.patch(
        f"/api/contacts/{created['id']}",
        headers=hb,
        json={"favorite_company_id": favorite["id"]},
    )
    assert resp.status_code == 422
