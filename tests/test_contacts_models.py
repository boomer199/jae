"""Tests for the networking schema — Contact and ContactInteraction round-trip + defaults."""

from datetime import UTC, datetime

from flask import Flask

from jae.extensions import db


def _make_user(email: str = "a@example.com") -> int:
    from jae.core.models import User

    user = User(email=email, password_hash="x", display_name="A")
    db.session.add(user)
    db.session.flush()
    return user.id


def test_contact_roundtrips_with_defaults(app: Flask) -> None:
    from jae.core.models import Contact

    with app.app_context():
        user_id = _make_user()
        contact = Contact(user_id=user_id, name="Dana Recruiter")
        db.session.add(contact)
        db.session.commit()

        loaded = db.session.query(Contact).filter_by(user_id=user_id).one()
        assert loaded.name == "Dana Recruiter"
        assert loaded.company == ""
        assert loaded.title == ""
        assert loaded.relationship == "other"
        assert loaded.email == ""
        assert loaded.linkedin_url == ""
        assert loaded.notes == ""
        assert loaded.status == "to_reach_out"
        assert loaded.application_id is None
        assert loaded.favorite_company_id is None
        assert loaded.draft_subject == ""
        assert loaded.draft_body == ""
        assert loaded.created_at is not None
        assert loaded.updated_at is not None


def test_contact_interaction_roundtrips_reminder_and_note(app: Flask) -> None:
    from jae.core.models import Contact, ContactInteraction

    with app.app_context():
        user_id = _make_user()
        contact = Contact(user_id=user_id, name="Dana")
        db.session.add(contact)
        db.session.flush()

        note = ContactInteraction(
            user_id=user_id, contact_id=contact.id, kind="note", body="Met at a meetup."
        )
        reminder = ContactInteraction(
            user_id=user_id,
            contact_id=contact.id,
            kind="reminder",
            body="Ping about referral",
            due_at=datetime.now(UTC).replace(tzinfo=None),
            status="pending",
        )
        db.session.add_all([note, reminder])
        db.session.commit()

        rows = (
            db.session.query(ContactInteraction)
            .filter_by(contact_id=contact.id)
            .order_by(ContactInteraction.id)
            .all()
        )
        assert [r.kind for r in rows] == ["note", "reminder"]
        assert rows[0].due_at is None
        assert rows[0].status == "done"  # model default for a logged interaction
        assert rows[1].due_at is not None
        assert rows[1].status == "pending"
