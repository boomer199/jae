"""Tests for the Phase 5c email API: token-authed inbound ingestion (no JWT, constant-time,
404 on bad/absent token), the jwt-scoped emails inbox (list/detail/apply/dismiss/undo), and
intake settings (GET lazy-create, PUT toggles + token regeneration). No live AI call -- the
default test user has no Anthropic key, so ai.classify_email's own budget/key gate skips the
paid call without any patching; one test patches pipeline.process directly to assert wiring.
"""

import json
from typing import Any

from flask.testing import FlaskClient

from jae.core.models import Application, EmailMessage, Job, Stage, User
from jae.extensions import db


def _auth(client: FlaskClient, email: str = "a@example.com") -> dict[str, str]:
    r = client.post(
        "/api/auth/register",
        json={"email": email, "password": "hunter2length", "display_name": "A"},
    ).get_json()
    return {"Authorization": f"Bearer {r['access']}"}


def _inbound_token(client: FlaskClient, headers: dict[str, str]) -> str:
    resp = client.get("/api/email/settings", headers=headers)
    assert resp.status_code == 200
    token: str = resp.get_json()["inbound_token"]
    return token


def _user_id(app: Any, email: str) -> int:
    with app.app_context():
        user = db.session.query(User).filter_by(email=email).one()
        return user.id


def _seed_stages(app: Any, user_id: int) -> dict[str, int]:
    with app.app_context():
        stages = {
            "applied": Stage(
                user_id=user_id, key="applied", display_name="Applied", order=0, group_="open"
            ),
            "interview": Stage(
                user_id=user_id,
                key="interview",
                display_name="Interview",
                order=1,
                group_="open",
            ),
            "rejected": Stage(
                user_id=user_id,
                key="rejected",
                display_name="Rejected",
                order=2,
                group_="closed",
                closed_reason="rejected",
            ),
        }
        db.session.add_all(stages.values())
        db.session.commit()
        return {key: stage.id for key, stage in stages.items()}


def _make_application(
    app: Any, user_id: int, stage_id: int, *, company: str = "Stripe", dedup_hash: str = "h1"
) -> int:
    with app.app_context():
        job = Job(
            user_id=user_id,
            dedup_hash=dedup_hash,
            company=company,
            title="Engineer",
            source_key="greenhouse",
        )
        db.session.add(job)
        db.session.flush()
        application = Application(user_id=user_id, job_id=job.id, stage_id=stage_id)
        db.session.add(application)
        db.session.commit()
        return application.id


def _make_email(app: Any, user_id: int, **overrides: Any) -> int:
    from datetime import UTC, datetime

    defaults: dict[str, Any] = dict(
        user_id=user_id,
        from_addr="jobs@stripe.com",
        from_domain="stripe.com",
        subject="Update on your application",
        body_text="We regret to inform you the role has been filled.",
        received_at=datetime.now(UTC).replace(tzinfo=None),
    )
    defaults.update(overrides)
    with app.app_context():
        email = EmailMessage(**defaults)
        db.session.add(email)
        db.session.commit()
        return email.id


def _get_stage_id(app: Any, application_id: int) -> int:
    with app.app_context():
        application = db.session.get(Application, application_id)
        assert application is not None
        return application.stage_id


# ---------------------------------------------------------------------------
# POST /api/email/inbound
# ---------------------------------------------------------------------------


def test_inbound_no_jwt_required(client: FlaskClient) -> None:
    h = _auth(client)
    token = _inbound_token(client, h)
    resp = client.post(
        "/api/email/inbound",
        json={"token": token, "from": "jobs@stripe.com", "subject": "Hi", "body": "Body text"},
    )
    assert resp.status_code == 200


def test_inbound_valid_token_calls_pipeline_process(
    client: FlaskClient, app: Any, monkeypatch: Any
) -> None:
    from jae.api import email_inbound as email_inbound_api

    calls: list[int] = []
    monkeypatch.setattr(
        email_inbound_api.pipeline, "process", lambda email_id: calls.append(email_id)
    )

    h = _auth(client)
    token = _inbound_token(client, h)
    resp = client.post(
        "/api/email/inbound",
        json={"token": token, "from": "jobs@stripe.com", "subject": "Hi", "body": "Body text"},
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert calls == [body["id"]]

    with app.app_context():
        row = db.session.get(EmailMessage, body["id"])
        assert row is not None
        assert row.from_addr == "jobs@stripe.com"
        assert row.from_domain == "stripe.com"


def test_inbound_real_path_lands_a_row_with_no_ai_call(client: FlaskClient, app: Any) -> None:
    """No patching of pipeline.process or the AI SDK: the freshly-registered user has no
    Anthropic key, so ai.classify_email's own gate skips classification -- proving the real
    ingestion path persists a row without ever touching the network."""
    h = _auth(client, "real-path@example.com")
    token = _inbound_token(client, h)

    resp = client.post(
        "/api/email/inbound",
        json={
            "token": token,
            "from": "Recruiting <jobs@acme.com>",
            "subject": "Thanks for applying",
            "body": "We received your application.",
        },
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["status"] == "new"

    with app.app_context():
        row = db.session.get(EmailMessage, body["id"])
        assert row is not None
        assert row.from_addr == "jobs@acme.com"
        assert row.from_domain == "acme.com"
        assert row.subject == "Thanks for applying"
        assert row.classification is None


def test_inbound_bad_token_404(client: FlaskClient) -> None:
    resp = client.post(
        "/api/email/inbound",
        json={"token": "not-a-real-token", "from": "jobs@stripe.com", "subject": "Hi", "body": "x"},
    )
    assert resp.status_code == 404


def test_inbound_absent_token_404(client: FlaskClient) -> None:
    resp = client.post(
        "/api/email/inbound", json={"from": "jobs@stripe.com", "subject": "Hi", "body": "x"}
    )
    assert resp.status_code == 404


def test_inbound_non_ascii_token_404_not_500(client: FlaskClient) -> None:
    """hmac.compare_digest raises TypeError on non-ASCII str args -- a probing/malformed token
    must still 404 uniformly, never a 500 that leaks server internals or breaks the
    indistinguishable-from-unknown-token contract. Needs at least one real EmailIntakeSettings
    row in the table -- _resolve_user_id's loop only reaches compare_digest once there's
    something to compare against."""
    h = _auth(client)
    _inbound_token(client, h)  # seed a real EmailIntakeSettings row to compare against
    resp = client.post(
        "/api/email/inbound",
        json={"token": "töken", "from": "jobs@stripe.com", "subject": "Hi", "body": "x"},
    )
    assert resp.status_code == 404


def test_inbound_disabled_settings_stores_row_but_skips_classify_and_actions(
    client: FlaskClient, app: Any, monkeypatch: Any
) -> None:
    """enabled=False (the default) must still land the raw EmailMessage (status="new") but
    must never call ai.classify_email or run apply_actions -- no spend, no auto-apply."""
    from jae.core.models import SpendLog
    from jae.email_intake import pipeline

    h = _auth(client, "disabled-intake@example.com")
    uid = _user_id(app, "disabled-intake@example.com")
    stages = _seed_stages(app, uid)
    application_id = _make_application(app, uid, stages["applied"], company="Stripe")
    token = _inbound_token(client, h)  # lazily creates settings with enabled=False by default

    calls: list[int] = []
    monkeypatch.setattr(pipeline.ai, "classify_email", lambda *a, **k: calls.append(1) or None)

    resp = client.post(
        "/api/email/inbound",
        json={
            "token": token,
            "from": "jobs@stripe.com",
            "subject": "Your Stripe application",
            "body": "We regret to inform you the role has been filled.",
        },
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["status"] == "new"
    assert calls == []  # classify_email never called

    with app.app_context():
        row = db.session.get(EmailMessage, body["id"])
        assert row is not None
        assert row.status == "new"
        assert row.classification is None
        assert db.session.query(SpendLog).count() == 0

    assert _get_stage_id(app, application_id) == stages["applied"]  # unchanged


def test_inbound_over_length_subject_422(client: FlaskClient) -> None:
    h = _auth(client)
    token = _inbound_token(client, h)
    resp = client.post(
        "/api/email/inbound",
        json={"token": token, "from": "jobs@stripe.com", "subject": "x" * 999, "body": "Body"},
    )
    assert resp.status_code == 422


def test_inbound_over_length_body_422(client: FlaskClient) -> None:
    h = _auth(client)
    token = _inbound_token(client, h)
    resp = client.post(
        "/api/email/inbound",
        json={"token": token, "from": "jobs@stripe.com", "subject": "Hi", "body": "x" * 256_001},
    )
    assert resp.status_code == 422


def test_inbound_normal_length_subject_and_body_ok(client: FlaskClient) -> None:
    h = _auth(client)
    token = _inbound_token(client, h)
    resp = client.post(
        "/api/email/inbound",
        json={
            "token": token,
            "from": "jobs@stripe.com",
            "subject": "x" * 998,
            "body": "x" * 256_000,
        },
    )
    assert resp.status_code == 200


def test_inbound_enabled_settings_runs_classify(
    client: FlaskClient, app: Any, monkeypatch: Any
) -> None:
    """enabled=True must actually run the pipeline's classify step."""
    from jae.email_intake import pipeline

    h = _auth(client, "enabled-intake@example.com")
    put_resp = client.put("/api/email/settings", headers=h, json={"enabled": True})
    assert put_resp.status_code == 200
    token = put_resp.get_json()["inbound_token"]

    calls: list[int] = []
    monkeypatch.setattr(pipeline.ai, "classify_email", lambda *a, **k: calls.append(1) or None)

    resp = client.post(
        "/api/email/inbound",
        json={"token": token, "from": "jobs@stripe.com", "subject": "Hi", "body": "Body text"},
    )
    assert resp.status_code == 200
    assert calls == [1]


# ---------------------------------------------------------------------------
# GET /api/emails, GET /api/emails/<id>
# ---------------------------------------------------------------------------


def test_list_emails_empty(client: FlaskClient) -> None:
    h = _auth(client)
    assert client.get("/api/emails", headers=h).get_json() == []


def test_list_emails_newest_first_with_matched_app_summary(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    uid = _user_id(app, "a@example.com")
    stages = _seed_stages(app, uid)
    application_id = _make_application(app, uid, stages["applied"])

    from datetime import UTC, datetime, timedelta

    older = datetime.now(UTC).replace(tzinfo=None) - timedelta(hours=1)
    newer = datetime.now(UTC).replace(tzinfo=None)
    email_old = _make_email(app, uid, subject="Older", received_at=older)
    email_new = _make_email(
        app, uid, subject="Newer", received_at=newer, matched_application_id=application_id
    )

    resp = client.get("/api/emails", headers=h)
    assert resp.status_code == 200
    body = resp.get_json()
    assert [row["id"] for row in body] == [email_new, email_old]
    assert body[0]["matched_application"] == {"company": "Stripe", "title": "Engineer"}
    assert body[1]["matched_application"] is None


def test_list_emails_status_filter(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    uid = _user_id(app, "a@example.com")
    _make_email(app, uid, status="new")
    dismissed_id = _make_email(app, uid, status="dismissed")

    resp = client.get("/api/emails?status=dismissed", headers=h)
    assert resp.status_code == 200
    assert [row["id"] for row in resp.get_json()] == [dismissed_id]


def test_list_emails_isolated_per_user(client: FlaskClient, app: Any) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    uid_a = _user_id(app, "a@example.com")
    _make_email(app, uid_a)

    assert client.get("/api/emails", headers=ha).get_json() != []
    assert client.get("/api/emails", headers=hb).get_json() == []


def test_get_email_detail_includes_body(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    uid = _user_id(app, "a@example.com")
    email_id = _make_email(app, uid, body_text="Full body content here.")

    resp = client.get(f"/api/emails/{email_id}", headers=h)
    assert resp.status_code == 200
    assert resp.get_json()["body_text"] == "Full body content here."


def test_get_email_cross_user_404(client: FlaskClient, app: Any) -> None:
    _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    uid_a = _user_id(app, "a@example.com")
    email_id = _make_email(app, uid_a)

    assert client.get(f"/api/emails/{email_id}", headers=hb).status_code == 404


def test_get_email_classification_round_trips(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    uid = _user_id(app, "a@example.com")
    email_id = _make_email(
        app,
        uid,
        status="classified",
        classification={
            "type": "rejection",
            "importance": "high",
            "confidence": 0.95,
            "summary": "Not moving forward.",
        },
    )
    resp = client.get(f"/api/emails/{email_id}", headers=h)
    assert resp.get_json()["classification"] == {
        "type": "rejection",
        "importance": "high",
        "confidence": 0.95,
        "summary": "Not moving forward.",
    }


# ---------------------------------------------------------------------------
# GET /api/emails/unread-count
# ---------------------------------------------------------------------------


def test_unread_count_zero_when_none(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.get("/api/emails/unread-count", headers=h)
    assert resp.status_code == 200
    assert resp.get_json() == {"count": 0, "urgent": 0}


def test_unread_count_sums_new_and_classified_only(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    uid = _user_id(app, "a@example.com")
    _make_email(app, uid, status="new")
    _make_email(app, uid, status="new")
    _make_email(app, uid, status="classified")
    _make_email(app, uid, status="actioned")
    _make_email(app, uid, status="dismissed")

    resp = client.get("/api/emails/unread-count", headers=h)
    assert resp.status_code == 200
    assert resp.get_json() == {"count": 3, "urgent": 0}


def test_unread_count_isolated_per_user(client: FlaskClient, app: Any) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    uid_a = _user_id(app, "a@example.com")
    _make_email(app, uid_a, status="new")
    _make_email(app, uid_a, status="classified")

    assert client.get("/api/emails/unread-count", headers=ha).get_json() == {
        "count": 2,
        "urgent": 0,
    }
    assert client.get("/api/emails/unread-count", headers=hb).get_json() == {
        "count": 0,
        "urgent": 0,
    }


# ---------------------------------------------------------------------------
# PATCH /api/emails/<id>
# ---------------------------------------------------------------------------


def test_patch_apply_move_stage_moves_application(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    uid = _user_id(app, "a@example.com")
    stages = _seed_stages(app, uid)
    application_id = _make_application(app, uid, stages["applied"])
    email_id = _make_email(
        app,
        uid,
        status="classified",
        matched_application_id=application_id,
        proposed_action={"kind": "move_stage", "target_stage_id": stages["interview"]},
    )

    resp = client.patch(f"/api/emails/{email_id}", headers=h, json={"action": "apply"})
    assert resp.status_code == 200
    assert resp.get_json()["status"] == "actioned"
    assert _get_stage_id(app, application_id) == stages["interview"]

    with app.app_context():
        from jae.core.models import StageTransition

        transitions = (
            db.session.query(StageTransition).filter_by(application_id=application_id).all()
        )
        assert len(transitions) == 1
        assert transitions[0].to_stage_id == stages["interview"]


def test_patch_apply_move_stage_rejects_cross_user_matched_application(
    client: FlaskClient, app: Any
) -> None:
    """Defense-in-depth: even if an email's matched_application_id somehow points at another
    user's Application (never expected from the normal matcher, which only ever matches within
    the email's own user_id), applying it must 422 rather than move that other user's
    application."""
    ha = _auth(client, "a@example.com")
    _auth(client, "b@example.com")
    uid_a = _user_id(app, "a@example.com")
    uid_b = _user_id(app, "b@example.com")
    stages_a = _seed_stages(app, uid_a)
    stages_b = _seed_stages(app, uid_b)
    other_users_application_id = _make_application(app, uid_b, stages_b["applied"])
    email_id = _make_email(
        app,
        uid_a,
        status="classified",
        matched_application_id=other_users_application_id,
        proposed_action={"kind": "move_stage", "target_stage_id": stages_a["interview"]},
    )

    resp = client.patch(f"/api/emails/{email_id}", headers=ha, json={"action": "apply"})
    assert resp.status_code == 422
    assert _get_stage_id(app, other_users_application_id) == stages_b["applied"]  # untouched


def test_patch_apply_review_action_just_marks_actioned(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    uid = _user_id(app, "a@example.com")
    email_id = _make_email(app, uid, status="classified", proposed_action={"kind": "review"})

    resp = client.patch(f"/api/emails/{email_id}", headers=h, json={"action": "apply"})
    assert resp.status_code == 200
    assert resp.get_json()["status"] == "actioned"


def test_patch_apply_with_no_proposed_action_422(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    uid = _user_id(app, "a@example.com")
    email_id = _make_email(app, uid, status="new", proposed_action=None)

    resp = client.patch(f"/api/emails/{email_id}", headers=h, json={"action": "apply"})
    assert resp.status_code == 422


def test_patch_dismiss(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    uid = _user_id(app, "a@example.com")
    email_id = _make_email(app, uid, status="new")

    resp = client.patch(f"/api/emails/{email_id}", headers=h, json={"action": "dismiss"})
    assert resp.status_code == 200
    assert resp.get_json()["status"] == "dismissed"


def test_patch_undo_restores_prev_stage(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    uid = _user_id(app, "a@example.com")
    stages = _seed_stages(app, uid)
    application_id = _make_application(app, uid, stages["rejected"])

    with app.app_context():
        from jae.core.models import StageTransition

        transition = StageTransition(
            application_id=application_id,
            from_stage_id=stages["applied"],
            to_stage_id=stages["rejected"],
            note="Auto-closed from email: Not moving forward.",
        )
        db.session.add(transition)
        db.session.commit()
        transition_id = transition.id

    email_id = _make_email(
        app,
        uid,
        status="actioned",
        matched_application_id=application_id,
        auto_applied=True,
        applied_transition_id=transition_id,
        prev_stage_id=stages["applied"],
    )

    resp = client.patch(f"/api/emails/{email_id}", headers=h, json={"action": "undo"})
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["auto_applied"] is False
    assert _get_stage_id(app, application_id) == stages["applied"]


def test_patch_undo_when_not_auto_applied_422(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    uid = _user_id(app, "a@example.com")
    email_id = _make_email(app, uid, status="new", auto_applied=False)

    resp = client.patch(f"/api/emails/{email_id}", headers=h, json={"action": "undo"})
    assert resp.status_code == 422


def test_patch_invalid_action_422(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    uid = _user_id(app, "a@example.com")
    email_id = _make_email(app, uid, status="new")

    resp = client.patch(f"/api/emails/{email_id}", headers=h, json={"action": "explode"})
    assert resp.status_code == 422


def test_patch_email_cross_user_404(client: FlaskClient, app: Any) -> None:
    _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    uid_a = _user_id(app, "a@example.com")
    email_id = _make_email(app, uid_a, status="new")

    assert (
        client.patch(f"/api/emails/{email_id}", headers=hb, json={"action": "dismiss"}).status_code
        == 404
    )


# ---------------------------------------------------------------------------
# GET/PUT /api/email/settings
# ---------------------------------------------------------------------------


def test_get_settings_lazily_creates_and_returns_token(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.get("/api/email/settings", headers=h)
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["enabled"] is False
    assert body["auto_reject_enabled"] is False
    assert body["reject_confidence"] == 0.9
    assert body["inbound_token"]
    assert body["inbound_address"] == body["inbound_token"]
    assert body["imap_host"] == "imap.gmail.com"
    assert body["imap_port"] == 993
    assert body["imap_username"] is None
    assert body["imap_folder"] == "INBOX"
    assert body["imap_password_set"] is False
    assert body["imap_last_poll_at"] is None
    assert body["imap_last_status"] is None
    assert body["imap_last_error"] is None


def test_put_settings_toggles_auto_reject(client: FlaskClient) -> None:
    h = _auth(client)
    client.get("/api/email/settings", headers=h)
    resp = client.put(
        "/api/email/settings",
        headers=h,
        json={"enabled": True, "auto_reject_enabled": True, "reject_confidence": 0.8},
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["enabled"] is True
    assert body["auto_reject_enabled"] is True
    assert body["reject_confidence"] == 0.8


def test_put_settings_regenerate_token_changes_token(client: FlaskClient) -> None:
    h = _auth(client)
    before = client.get("/api/email/settings", headers=h).get_json()["inbound_token"]

    resp = client.put("/api/email/settings", headers=h, json={"regenerate_token": True})
    assert resp.status_code == 200
    after = resp.get_json()["inbound_token"]
    assert after != before

    # the old token must no longer authenticate inbound ingestion
    stale = client.post(
        "/api/email/inbound",
        json={"token": before, "from": "jobs@stripe.com", "subject": "Hi", "body": "x"},
    )
    assert stale.status_code == 404


def test_settings_isolated_per_user(client: FlaskClient) -> None:
    ha = _auth(client, "a@example.com")
    hb = _auth(client, "b@example.com")
    token_a = client.get("/api/email/settings", headers=ha).get_json()["inbound_token"]
    token_b = client.get("/api/email/settings", headers=hb).get_json()["inbound_token"]
    assert token_a != token_b

    client.put("/api/email/settings", headers=ha, json={"auto_reject_enabled": True})
    b_after = client.get("/api/email/settings", headers=hb).get_json()
    assert b_after["auto_reject_enabled"] is False


# ---------------------------------------------------------------------------
# PUT /api/email/settings -- IMAP mailbox fields (Phase 5d)
# ---------------------------------------------------------------------------


def test_put_imap_password_stored_encrypted_and_never_returned(
    client: FlaskClient, app: Any
) -> None:
    from jae.core import crypto
    from jae.core.models import EmailIntakeSettings, User

    h = _auth(client, "imap-pw@example.com")
    resp = client.put(
        "/api/email/settings",
        headers=h,
        json={
            "imap_username": "jobs@example.com",
            "imap_password": "app-password-secret",
            "imap_host": "imap.gmail.com",
            "imap_port": 993,
            "imap_folder": "INBOX",
        },
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["imap_username"] == "jobs@example.com"
    assert body["imap_password_set"] is True
    assert "imap_password" not in body
    assert "imap_password_encrypted" not in body
    assert "app-password-secret" not in json.dumps(body)

    with app.app_context():
        user = db.session.query(User).filter_by(email="imap-pw@example.com").one()
        row = db.session.query(EmailIntakeSettings).filter_by(user_id=user.id).one()
        assert row.imap_password_encrypted is not None
        assert row.imap_password_encrypted != "app-password-secret"
        assert crypto.decrypt(row.imap_password_encrypted) == "app-password-secret"

    # GET must also never leak it
    get_body = client.get("/api/email/settings", headers=h).get_json()
    assert get_body["imap_password_set"] is True
    assert "imap_password" not in get_body


def test_put_empty_imap_password_clears_it(client: FlaskClient, app: Any) -> None:
    from jae.core.models import EmailIntakeSettings, User

    h = _auth(client, "imap-clear@example.com")
    client.put(
        "/api/email/settings",
        headers=h,
        json={"imap_username": "jobs@example.com", "imap_password": "secret"},
    )
    resp = client.put("/api/email/settings", headers=h, json={"imap_password": ""})
    assert resp.status_code == 200
    assert resp.get_json()["imap_password_set"] is False

    with app.app_context():
        user = db.session.query(User).filter_by(email="imap-clear@example.com").one()
        row = db.session.query(EmailIntakeSettings).filter_by(user_id=user.id).one()
        assert row.imap_password_encrypted is None


def test_put_changing_imap_username_clears_watermark(client: FlaskClient, app: Any) -> None:
    from jae.core.models import EmailIntakeSettings, User

    h = _auth(client, "imap-watermark@example.com")
    client.put(
        "/api/email/settings",
        headers=h,
        json={"imap_username": "jobs@example.com", "imap_password": "secret"},
    )

    with app.app_context():
        user = db.session.query(User).filter_by(email="imap-watermark@example.com").one()
        user_id = user.id
        row = db.session.query(EmailIntakeSettings).filter_by(user_id=user_id).one()
        row.imap_last_uid = 42
        row.imap_uidvalidity = 100
        db.session.commit()

    # Unrelated field change must NOT clear the watermark.
    resp = client.put("/api/email/settings", headers=h, json={"enabled": True})
    assert resp.status_code == 200
    with app.app_context():
        row = db.session.query(EmailIntakeSettings).filter_by(user_id=user_id).one()
        assert row.imap_last_uid == 42
        assert row.imap_uidvalidity == 100

    # Changing imap_username must reset the watermark (new mailbox -> re-seed forward-only).
    resp = client.put("/api/email/settings", headers=h, json={"imap_username": "other@example.com"})
    assert resp.status_code == 200
    with app.app_context():
        row = db.session.query(EmailIntakeSettings).filter_by(user_id=user_id).one()
        assert row.imap_last_uid is None
        assert row.imap_uidvalidity is None


def test_put_changing_imap_host_clears_watermark(client: FlaskClient, app: Any) -> None:
    from jae.core.models import EmailIntakeSettings, User

    h = _auth(client, "imap-host@example.com")
    client.put(
        "/api/email/settings",
        headers=h,
        json={"imap_username": "jobs@example.com", "imap_password": "secret"},
    )
    with app.app_context():
        user = db.session.query(User).filter_by(email="imap-host@example.com").one()
        user_id = user.id
        row = db.session.query(EmailIntakeSettings).filter_by(user_id=user_id).one()
        row.imap_last_uid = 5
        row.imap_uidvalidity = 9
        db.session.commit()

    resp = client.put("/api/email/settings", headers=h, json={"imap_host": "imap.other.com"})
    assert resp.status_code == 200
    with app.app_context():
        row = db.session.query(EmailIntakeSettings).filter_by(user_id=user_id).one()
        assert row.imap_last_uid is None
        assert row.imap_uidvalidity is None


def test_put_changing_imap_folder_clears_watermark(client: FlaskClient, app: Any) -> None:
    from jae.core.models import EmailIntakeSettings, User

    h = _auth(client, "imap-folder@example.com")
    client.put(
        "/api/email/settings",
        headers=h,
        json={"imap_username": "jobs@example.com", "imap_password": "secret"},
    )
    with app.app_context():
        user = db.session.query(User).filter_by(email="imap-folder@example.com").one()
        user_id = user.id
        row = db.session.query(EmailIntakeSettings).filter_by(user_id=user_id).one()
        row.imap_last_uid = 5
        row.imap_uidvalidity = 9
        db.session.commit()

    resp = client.put("/api/email/settings", headers=h, json={"imap_folder": "Jobs"})
    assert resp.status_code == 200
    with app.app_context():
        row = db.session.query(EmailIntakeSettings).filter_by(user_id=user_id).one()
        assert row.imap_last_uid is None
        assert row.imap_uidvalidity is None


def test_put_null_imap_username_clears_it_and_resets_watermark(
    client: FlaskClient, app: Any
) -> None:
    """imap_username is allow_none=True (JSON null, not ""), so explicit null is the clear
    path -- it must null out the stored username and, like any username change, reset the
    UID watermark since it points at a different mailbox."""
    from jae.core.models import EmailIntakeSettings, User

    h = _auth(client, "imap-clear-username@example.com")
    client.put(
        "/api/email/settings",
        headers=h,
        json={"imap_username": "jobs@example.com", "imap_password": "secret"},
    )
    with app.app_context():
        user = db.session.query(User).filter_by(email="imap-clear-username@example.com").one()
        user_id = user.id
        row = db.session.query(EmailIntakeSettings).filter_by(user_id=user_id).one()
        row.imap_last_uid = 42
        row.imap_uidvalidity = 100
        db.session.commit()

    resp = client.put("/api/email/settings", headers=h, json={"imap_username": None})
    assert resp.status_code == 200
    assert resp.get_json()["imap_username"] is None

    with app.app_context():
        row = db.session.query(EmailIntakeSettings).filter_by(user_id=user_id).one()
        assert row.imap_username is None
        assert row.imap_last_uid is None
        assert row.imap_uidvalidity is None


def test_put_imap_settings_isolated_per_user(client: FlaskClient) -> None:
    ha = _auth(client, "imap-iso-a@example.com")
    hb = _auth(client, "imap-iso-b@example.com")

    client.put(
        "/api/email/settings",
        headers=ha,
        json={"imap_username": "a-jobs@example.com", "imap_password": "secret-a"},
    )

    b_settings = client.get("/api/email/settings", headers=hb).get_json()
    assert b_settings["imap_username"] is None
    assert b_settings["imap_password_set"] is False


# ---------------------------------------------------------------------------
# POST /api/email/settings/test
# ---------------------------------------------------------------------------


def test_post_settings_test_ok(client: FlaskClient, monkeypatch: Any) -> None:
    from jae.api import email_settings as email_settings_api

    monkeypatch.setattr(
        email_settings_api.mailbox, "test_connection", lambda settings: (True, None)
    )
    h = _auth(client, "imap-test-ok@example.com")
    resp = client.post("/api/email/settings/test", headers=h)
    assert resp.status_code == 200
    assert resp.get_json() == {"ok": True, "error": None}


def test_post_settings_test_failure(client: FlaskClient, monkeypatch: Any) -> None:
    from jae.api import email_settings as email_settings_api

    monkeypatch.setattr(
        email_settings_api.mailbox,
        "test_connection",
        lambda settings: (False, "LOGIN failed"),
    )
    h = _auth(client, "imap-test-fail@example.com")
    resp = client.post("/api/email/settings/test", headers=h)
    assert resp.status_code == 200
    assert resp.get_json() == {"ok": False, "error": "LOGIN failed"}


# ---------------------------------------------------------------------------
# POST /api/email/settings/sync
# ---------------------------------------------------------------------------


def test_post_settings_sync_returns_ingested_count(client: FlaskClient, monkeypatch: Any) -> None:
    from jae.api import email_settings as email_settings_api

    monkeypatch.setattr(email_settings_api, "run_email_poll", lambda app, user_id: 3)
    h = _auth(client, "imap-sync@example.com")
    resp = client.post("/api/email/settings/sync", headers=h)
    assert resp.status_code == 200
    assert resp.get_json() == {"ingested": 3}
