"""Urgent = unread + has a proposed_action; the unread-count endpoint returns both."""

from typing import Any

from flask.testing import FlaskClient

from jae.core.models import EmailMessage, User
from jae.extensions import db


def _auth(client: FlaskClient, email: str = "a@example.com") -> dict[str, str]:
    r = client.post(
        "/api/auth/register",
        json={"email": email, "password": "hunter2length", "display_name": "A"},
    ).get_json()
    return {"Authorization": f"Bearer {r['access']}"}


def _seed(app: Any, user_id: int) -> None:
    with app.app_context():
        # classified + proposed_action  -> unread AND urgent
        db.session.add(
            EmailMessage(
                user_id=user_id,
                from_addr="x@y.com",
                from_domain="y.com",
                received_at=db.func.now(),
                status="classified",
                proposed_action={"kind": "review"},
            )
        )
        # classified, no proposed_action -> unread, NOT urgent
        # (proposed_action omitted, not passed as None: the JSON column's Python-side default
        # yields a real SQL NULL, whereas an explicit `proposed_action=None` would instead bind
        # the JSON literal 'null' -- see mapped_column(JSON, default=None) in core/models.py.)
        db.session.add(
            EmailMessage(
                user_id=user_id,
                from_addr="x@y.com",
                from_domain="y.com",
                received_at=db.func.now(),
                status="classified",
            )
        )
        # new -> unread, NOT urgent
        db.session.add(
            EmailMessage(
                user_id=user_id,
                from_addr="x@y.com",
                from_domain="y.com",
                received_at=db.func.now(),
                status="new",
            )
        )
        # actioned + proposed_action -> NOT unread, NOT urgent
        db.session.add(
            EmailMessage(
                user_id=user_id,
                from_addr="x@y.com",
                from_domain="y.com",
                received_at=db.func.now(),
                status="actioned",
                proposed_action={"kind": "move_stage", "target_stage_id": 1},
            )
        )
        db.session.commit()


def test_unread_count_endpoint_returns_both(client: FlaskClient, app: Any) -> None:
    h = _auth(client)
    with app.app_context():
        user_id = db.session.query(User).filter_by(email="a@example.com").one().id
    _seed(app, user_id)
    body = client.get("/api/emails/unread-count", headers=h).get_json()
    assert body == {"count": 3, "urgent": 1}
