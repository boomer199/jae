"""Tests for the moderated source-suggestion queue: submit/list (user-scoped), pending/approve/
reject (admin-gated), and the approve promotion into a global JobSource."""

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


def test_submit_valid_creates_pending(client: FlaskClient) -> None:
    h = _auth(client)
    body = client.post(
        "/api/source-suggestions",
        headers=h,
        json={"source_type": "greenhouse", "key": "acme", "label": "Acme Inc"},
    ).get_json()
    assert body["status"] == "pending"
    assert body["source_type"] == "greenhouse"
    assert body["key"] == "acme"
    assert body["label"] == "Acme Inc"
    assert body["resulting_job_source_id"] is None
    assert body["reviewed_at"] is None


def test_submit_unknown_source_type_is_422(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.post(
        "/api/source-suggestions",
        headers=h,
        json={"source_type": "not-a-real-adapter", "key": "acme"},
    )
    assert resp.status_code == 422


def test_submit_empty_key_is_422(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.post(
        "/api/source-suggestions",
        headers=h,
        json={"source_type": "greenhouse", "key": ""},
    )
    assert resp.status_code == 422


def test_submit_duplicate_of_existing_global_source_is_409(client: FlaskClient, app: Any) -> None:
    with app.app_context():
        from jae.core.models import JobSource
        from jae.extensions import db

        db.session.add(JobSource(user_id=None, key="acme", source_type="greenhouse", config={}))
        db.session.commit()

    h = _auth(client)
    resp = client.post(
        "/api/source-suggestions",
        headers=h,
        json={"source_type": "greenhouse", "key": "acme"},
    )
    assert resp.status_code == 409


def test_submit_duplicate_pending_for_same_user_is_409(client: FlaskClient) -> None:
    h = _auth(client)
    first = client.post(
        "/api/source-suggestions",
        headers=h,
        json={"source_type": "greenhouse", "key": "acme"},
    )
    assert first.status_code == 201
    second = client.post(
        "/api/source-suggestions",
        headers=h,
        json={"source_type": "greenhouse", "key": "acme"},
    )
    assert second.status_code == 409


def test_list_own_is_user_scoped_and_newest_first(client: FlaskClient) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    client.post(
        "/api/source-suggestions", headers=ha, json={"source_type": "greenhouse", "key": "one"}
    )
    client.post(
        "/api/source-suggestions", headers=ha, json={"source_type": "greenhouse", "key": "two"}
    )
    client.post(
        "/api/source-suggestions", headers=hb, json={"source_type": "greenhouse", "key": "other"}
    )

    body_a = client.get("/api/source-suggestions", headers=ha).get_json()
    assert [item["key"] for item in body_a] == ["two", "one"]

    body_b = client.get("/api/source-suggestions", headers=hb).get_json()
    assert [item["key"] for item in body_b] == ["other"]


def test_pending_requires_admin(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.get("/api/source-suggestions/pending", headers=h)
    assert resp.status_code == 403


def test_approve_requires_admin(client: FlaskClient) -> None:
    h = _auth(client)
    created = client.post(
        "/api/source-suggestions", headers=h, json={"source_type": "greenhouse", "key": "acme"}
    ).get_json()
    resp = client.post(f"/api/source-suggestions/{created['id']}/approve", headers=h)
    assert resp.status_code == 403


def test_reject_requires_admin(client: FlaskClient) -> None:
    h = _auth(client)
    created = client.post(
        "/api/source-suggestions", headers=h, json={"source_type": "greenhouse", "key": "acme"}
    ).get_json()
    resp = client.post(f"/api/source-suggestions/{created['id']}/reject", headers=h)
    assert resp.status_code == 403


def test_admin_sees_pending_from_all_users(client: FlaskClient, app: Any) -> None:
    h_user = _auth(client, "user@example.com")
    h_admin = _auth_admin(client, app)
    client.post(
        "/api/source-suggestions",
        headers=h_user,
        json={"source_type": "greenhouse", "key": "acme"},
    )
    body = client.get("/api/source-suggestions/pending", headers=h_admin).get_json()
    assert any(item["key"] == "acme" for item in body)


def test_admin_approve_creates_global_job_source_and_flips_status(
    client: FlaskClient, app: Any
) -> None:
    h_user = _auth(client, "user@example.com")
    h_admin = _auth_admin(client, app)
    created = client.post(
        "/api/source-suggestions",
        headers=h_user,
        json={"source_type": "greenhouse", "key": "acme", "config": {"slug": "acme"}},
    ).get_json()

    approved = client.post(
        f"/api/source-suggestions/{created['id']}/approve", headers=h_admin
    ).get_json()
    assert approved["status"] == "approved"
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


def test_admin_approve_twice_is_409(client: FlaskClient, app: Any) -> None:
    h_user = _auth(client, "user@example.com")
    h_admin = _auth_admin(client, app)
    created = client.post(
        "/api/source-suggestions",
        headers=h_user,
        json={"source_type": "greenhouse", "key": "acme"},
    ).get_json()
    first = client.post(f"/api/source-suggestions/{created['id']}/approve", headers=h_admin)
    assert first.status_code == 200
    second = client.post(f"/api/source-suggestions/{created['id']}/approve", headers=h_admin)
    assert second.status_code == 409


def test_admin_reject_sets_rejected_and_note(client: FlaskClient, app: Any) -> None:
    h_user = _auth(client, "user@example.com")
    h_admin = _auth_admin(client, app)
    created = client.post(
        "/api/source-suggestions",
        headers=h_user,
        json={"source_type": "greenhouse", "key": "acme"},
    ).get_json()

    rejected = client.post(
        f"/api/source-suggestions/{created['id']}/reject",
        headers=h_admin,
        json={"note": "Duplicate of an existing source."},
    ).get_json()
    assert rejected["status"] == "rejected"
    assert rejected["note"] == "Duplicate of an existing source."
    assert rejected["reviewed_at"] is not None
    assert rejected["resulting_job_source_id"] is None

    # Rejected suggestions no longer appear in the pending queue.
    pending = client.get("/api/source-suggestions/pending", headers=h_admin).get_json()
    assert all(item["id"] != created["id"] for item in pending)
