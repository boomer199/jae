"""Account deletion — delete_user removes a user and every owned row in FK-safe order (asserted
with SQLite foreign_keys=ON so a wrong delete order fails here like it would on Postgres), while
other users survive. Plus the self (DELETE /api/auth/me) and admin (DELETE /api/admin/users/<id>)
endpoints and their guards."""

from datetime import UTC, datetime

from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy import text

from jae.core.account import delete_user
from jae.core.models import (
    Application,
    EmailMessage,
    FavoriteCompany,
    FollowUp,
    Job,
    Note,
    NotificationChannel,
    NotificationLog,
    PreparedMaterial,
    ScoringDimension,
    ScoringProfile,
    StageTransition,
    User,
    WatchRule,
    WritingSample,
)
from jae.extensions import db
from jae.pipeline.stages import get_or_create_default_stages


def _register(client: FlaskClient, email: str) -> dict[str, str]:
    r = client.post(
        "/api/auth/register",
        json={"email": email, "password": "password123", "display_name": "X"},
    ).get_json()
    return {"Authorization": f"Bearer {r['access']}"}


def _uid(email: str) -> int:
    return int(db.session.query(User).filter_by(email=email).one().id)


def _seed(user_id: int, tag: str) -> None:
    """Create one row in each FK-tricky table for this user: an application with children, a
    notification channel + log (-> watch rule), a scoring profile + dimension, and an email
    message that references the application, its transition, and a stage."""
    job = Job(
        dedup_hash=f"h-{tag}",
        company="Co",
        title="T",
        location="SF",
        source_key="greenhouse",
        apply_url="u",
    )
    db.session.add(job)
    db.session.flush()
    stage = get_or_create_default_stages(user_id)[0]
    application = Application(user_id=user_id, job_id=job.id, stage_id=stage.id)
    db.session.add(application)
    db.session.flush()
    transition = StageTransition(application_id=application.id, to_stage_id=stage.id)
    db.session.add(transition)
    channel = NotificationChannel(
        user_id=user_id, type="slack", config_encrypted="x", config_hint="h"
    )
    db.session.add(channel)
    rule = WatchRule(user_id=user_id, name="w", scope="all")
    db.session.add(rule)
    profile = ScoringProfile(user_id=user_id)
    db.session.add(profile)
    db.session.flush()
    now = datetime.now(UTC)
    db.session.add_all(
        [
            Note(application_id=application.id, body="n"),
            FollowUp(
                user_id=user_id,
                application_id=application.id,
                kind="thank_you",
                title="t",
                due_at=now,
            ),
            PreparedMaterial(
                user_id=user_id,
                application_id=application.id,
                kind="cover_letter",
                model="m",
                prompt_version="v1",
            ),
            NotificationLog(
                user_id=user_id,
                channel_id=channel.id,
                job_id=job.id,
                rule_id=rule.id,
                status="sent",
            ),
            ScoringDimension(profile_id=profile.id, key="role_match", weight=1),
            EmailMessage(
                user_id=user_id,
                from_addr="a@b.co",
                from_domain="b.co",
                received_at=now,
                matched_application_id=application.id,
                applied_transition_id=transition.id,
                prev_stage_id=stage.id,
            ),
            FavoriteCompany(user_id=user_id, company="Acme"),
            WritingSample(user_id=user_id, kind="cover_letter", title="t", body="b"),
        ]
    )
    db.session.commit()


def test_delete_user_is_fk_safe_and_leaves_other_users(client: FlaskClient, app: Flask) -> None:
    _register(client, "gone@example.com")
    _register(client, "stay@example.com")
    with app.app_context():
        db.session.execute(text("PRAGMA foreign_keys=ON"))  # enforce FKs so a bad order fails here
        gone, stay = _uid("gone@example.com"), _uid("stay@example.com")
        _seed(gone, "gone")
        _seed(stay, "stay")

        delete_user(gone)  # must not raise an FK IntegrityError

        assert db.session.get(User, gone) is None
        assert db.session.get(User, stay) is not None
        assert db.session.query(Application).filter_by(user_id=gone).count() == 0
        assert db.session.query(Application).filter_by(user_id=stay).count() == 1
        assert db.session.query(EmailMessage).filter_by(user_id=gone).count() == 0
        assert db.session.query(WritingSample).filter_by(user_id=gone).count() == 0
        assert db.session.query(WritingSample).filter_by(user_id=stay).count() == 1
        # Application children are fully gone for the deleted user (only stay's remain).
        assert db.session.query(StageTransition).count() == 1
        assert db.session.query(ScoringDimension).count() == 1
        assert db.session.query(NotificationLog).count() == 1


def test_self_delete_endpoint(client: FlaskClient, app: Flask) -> None:
    headers = _register(client, "self@example.com")
    with app.app_context():
        uid = _uid("self@example.com")
    assert client.delete("/api/auth/me", headers=headers).status_code == 204
    with app.app_context():
        assert db.session.get(User, uid) is None


def _make_admin(app: Flask, email: str) -> None:
    with app.app_context():
        user = db.session.query(User).filter_by(email=email).one()
        user.is_admin = True
        db.session.commit()


def test_admin_delete_user_and_guards(client: FlaskClient, app: Flask) -> None:
    _register(client, "victim@example.com")
    admin_headers = _register(client, "admin@example.com")
    _make_admin(app, "admin@example.com")
    with app.app_context():
        victim = _uid("victim@example.com")
        me = _uid("admin@example.com")

    # Admin can delete another user.
    assert client.delete(f"/api/admin/users/{victim}", headers=admin_headers).status_code == 204
    with app.app_context():
        assert db.session.get(User, victim) is None
    # But not themselves via the admin console...
    assert client.delete(f"/api/admin/users/{me}", headers=admin_headers).status_code == 409
    # ...and a non-admin can't call it at all.
    plain = _register(client, "plain@example.com")
    with app.app_context():
        other = _uid("admin@example.com")
    assert client.delete(f"/api/admin/users/{other}", headers=plain).status_code == 403
