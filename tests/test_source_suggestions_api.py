"""Tests for the company-request queue: submit/list (user-scoped, company_name + dedup),
pending/approve/reject (admin-gated), and the approve mapping that promotes a request into a
global JobSource from the admin-supplied source_type/key."""

from typing import Any

from flask.testing import FlaskClient


def _auth(client: FlaskClient, email: str = "a@example.com") -> dict[str, str]:
    r = client.post(
        "/api/auth/register",
        json={"email": email, "password": "hunter2length", "display_name": "A"},
    ).get_json()
    return {"Authorization": f"Bearer {r['access']}"}


def _make_admin(app: Any, email: str) -> None:
    from jae.core.models import User
    from jae.extensions import db

    with app.app_context():
        user = db.session.query(User).filter_by(email=email).one()
        user.is_admin = True
        db.session.commit()


def _auth_admin(client: FlaskClient, app: Any, email: str = "admin@example.com") -> dict[str, str]:
    headers = _auth(client, email)
    _make_admin(app, email)
    return headers


def test_submit_company_name_only_creates_pending(client: FlaskClient) -> None:
    h = _auth(client)
    body = client.post(
        "/api/source-suggestions",
        headers=h,
        json={"company_name": "Acme Inc"},
    ).get_json()
    assert body["status"] == "pending"
    assert body["company_name"] == "Acme Inc"
    assert body["careers_url"] is None
    assert body["source_type"] is None
    assert body["key"] is None
    assert body["resulting_job_source_id"] is None
    assert body["reviewed_at"] is None


def test_submit_with_careers_url(client: FlaskClient) -> None:
    h = _auth(client)
    body = client.post(
        "/api/source-suggestions",
        headers=h,
        json={"company_name": "Acme Inc", "careers_url": "https://acme.com/careers"},
    ).get_json()
    assert body["careers_url"] == "https://acme.com/careers"


def test_submit_missing_company_name_is_422(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.post("/api/source-suggestions", headers=h, json={})
    assert resp.status_code == 422


def test_submit_empty_company_name_is_422(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.post("/api/source-suggestions", headers=h, json={"company_name": ""})
    assert resp.status_code == 422


def test_submit_dedup_on_company_name_is_409(client: FlaskClient) -> None:
    h = _auth(client)
    first = client.post("/api/source-suggestions", headers=h, json={"company_name": "Acme Inc"})
    assert first.status_code == 201
    # Case-insensitive dedup against the caller's own pending requests.
    second = client.post("/api/source-suggestions", headers=h, json={"company_name": "acme inc"})
    assert second.status_code == 409


def test_list_own_is_user_scoped_and_newest_first(client: FlaskClient) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    client.post("/api/source-suggestions", headers=ha, json={"company_name": "One"})
    client.post("/api/source-suggestions", headers=ha, json={"company_name": "Two"})
    client.post("/api/source-suggestions", headers=hb, json={"company_name": "Other"})

    body_a = client.get("/api/source-suggestions", headers=ha).get_json()
    assert [item["company_name"] for item in body_a] == ["Two", "One"]

    body_b = client.get("/api/source-suggestions", headers=hb).get_json()
    assert [item["company_name"] for item in body_b] == ["Other"]


def test_pending_requires_admin(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.get("/api/source-suggestions/pending", headers=h)
    assert resp.status_code == 403


def test_approve_requires_admin(client: FlaskClient) -> None:
    h = _auth(client)
    created = client.post(
        "/api/source-suggestions", headers=h, json={"company_name": "Acme Inc"}
    ).get_json()
    resp = client.post(
        f"/api/source-suggestions/{created['id']}/approve",
        headers=h,
        json={"source_type": "greenhouse", "key": "acme"},
    )
    assert resp.status_code == 403


def test_reject_requires_admin(client: FlaskClient) -> None:
    h = _auth(client)
    created = client.post(
        "/api/source-suggestions", headers=h, json={"company_name": "Acme Inc"}
    ).get_json()
    resp = client.post(f"/api/source-suggestions/{created['id']}/reject", headers=h)
    assert resp.status_code == 403


def test_admin_sees_pending_from_all_users(client: FlaskClient, app: Any) -> None:
    h_user = _auth(client, "user@example.com")
    h_admin = _auth_admin(client, app)
    client.post("/api/source-suggestions", headers=h_user, json={"company_name": "Acme Inc"})
    body = client.get("/api/source-suggestions/pending", headers=h_admin).get_json()
    assert any(item["company_name"] == "Acme Inc" for item in body)


def test_admin_approve_maps_and_creates_global_job_source(client: FlaskClient, app: Any) -> None:
    h_user = _auth(client, "user@example.com")
    h_admin = _auth_admin(client, app)
    created = client.post(
        "/api/source-suggestions",
        headers=h_user,
        json={"company_name": "Acme Inc", "careers_url": "https://boards.greenhouse.io/acme"},
    ).get_json()

    approved = client.post(
        f"/api/source-suggestions/{created['id']}/approve",
        headers=h_admin,
        json={
            "source_type": "greenhouse",
            "key": "acme",
            "label": "Acme Inc",
            "config": {"slug": "acme"},
        },
    ).get_json()
    assert approved["status"] == "approved"
    assert approved["source_type"] == "greenhouse"
    assert approved["key"] == "acme"
    assert approved["label"] == "Acme Inc"
    assert approved["resulting_job_source_id"] is not None
    assert approved["reviewed_at"] is not None

    with app.app_context():
        from jae.core.models import JobSource
        from jae.extensions import db

        source = db.session.get(JobSource, approved["resulting_job_source_id"])
        assert source is not None
        assert source.user_id is None
        assert source.key == "acme"
        assert source.source_type == "greenhouse"
        assert source.config == {"slug": "acme"}
        assert source.is_active is True


def test_admin_approve_requires_source_type_and_key(client: FlaskClient, app: Any) -> None:
    h_user = _auth(client, "user@example.com")
    h_admin = _auth_admin(client, app)
    created = client.post(
        "/api/source-suggestions", headers=h_user, json={"company_name": "Acme Inc"}
    ).get_json()
    resp = client.post(f"/api/source-suggestions/{created['id']}/approve", headers=h_admin, json={})
    assert resp.status_code == 422


def test_admin_approve_unknown_source_type_is_422(client: FlaskClient, app: Any) -> None:
    h_user = _auth(client, "user@example.com")
    h_admin = _auth_admin(client, app)
    created = client.post(
        "/api/source-suggestions", headers=h_user, json={"company_name": "Acme Inc"}
    ).get_json()
    resp = client.post(
        f"/api/source-suggestions/{created['id']}/approve",
        headers=h_admin,
        json={"source_type": "not-a-real-adapter", "key": "acme"},
    )
    assert resp.status_code == 422


def test_admin_approve_duplicate_global_is_409(client: FlaskClient, app: Any) -> None:
    with app.app_context():
        from jae.core.models import JobSource
        from jae.extensions import db

        db.session.add(JobSource(user_id=None, key="acme", source_type="greenhouse", config={}))
        db.session.commit()

    h_user = _auth(client, "user@example.com")
    h_admin = _auth_admin(client, app)
    created = client.post(
        "/api/source-suggestions", headers=h_user, json={"company_name": "Acme Inc"}
    ).get_json()
    resp = client.post(
        f"/api/source-suggestions/{created['id']}/approve",
        headers=h_admin,
        json={"source_type": "greenhouse", "key": "acme"},
    )
    assert resp.status_code == 409


def test_admin_approve_twice_is_409(client: FlaskClient, app: Any) -> None:
    h_user = _auth(client, "user@example.com")
    h_admin = _auth_admin(client, app)
    created = client.post(
        "/api/source-suggestions", headers=h_user, json={"company_name": "Acme Inc"}
    ).get_json()
    first = client.post(
        f"/api/source-suggestions/{created['id']}/approve",
        headers=h_admin,
        json={"source_type": "greenhouse", "key": "acme"},
    )
    assert first.status_code == 200
    second = client.post(
        f"/api/source-suggestions/{created['id']}/approve",
        headers=h_admin,
        json={"source_type": "greenhouse", "key": "acme2"},
    )
    assert second.status_code == 409


def test_admin_reject_sets_rejected_and_note(client: FlaskClient, app: Any) -> None:
    h_user = _auth(client, "user@example.com")
    h_admin = _auth_admin(client, app)
    created = client.post(
        "/api/source-suggestions", headers=h_user, json={"company_name": "Acme Inc"}
    ).get_json()

    rejected = client.post(
        f"/api/source-suggestions/{created['id']}/reject",
        headers=h_admin,
        json={"note": "Not a real careers page."},
    ).get_json()
    assert rejected["status"] == "rejected"
    assert rejected["note"] == "Not a real careers page."
    assert rejected["reviewed_at"] is not None
    assert rejected["resulting_job_source_id"] is None

    # Rejected requests no longer appear in the pending queue.
    pending = client.get("/api/source-suggestions/pending", headers=h_admin).get_json()
    assert all(item["id"] != created["id"] for item in pending)
