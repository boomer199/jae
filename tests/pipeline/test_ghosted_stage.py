"""Ghosted stage: the seeder now includes it, and backfill_ghosted_stages adds it to a
legacy user idempotently at max(order)+1."""

from jae.core.models import Stage, User
from jae.extensions import db
from jae.pipeline.stages import (
    backfill_ghosted_stages,
    get_or_create_default_stages,
    ghosted_stage,
)


def _user(email: str = "g@example.com") -> User:
    user = User(email=email, password_hash="x", display_name="G")
    db.session.add(user)
    db.session.commit()
    return user


def test_seeder_includes_ghosted(app):
    with app.app_context():
        user = _user()
        stages = get_or_create_default_stages(user.id)
        ghosted = ghosted_stage(user.id)
        assert ghosted is not None
        assert ghosted.group_ == "closed"
        assert ghosted.closed_reason is None
        assert len(stages) == 8


def test_backfill_adds_ghosted_to_legacy_user_idempotently(app):
    with app.app_context():
        user = _user("legacy@example.com")
        get_or_create_default_stages(user.id)
        db.session.delete(ghosted_stage(user.id))  # simulate a pre-ghosting user
        db.session.commit()
        assert ghosted_stage(user.id) is None

        backfill_ghosted_stages(db.session.connection())
        db.session.commit()

        restored = ghosted_stage(user.id)
        assert restored is not None
        assert restored.group_ == "closed"
        assert restored.closed_reason is None
        assert restored.order == 7  # other stages are 0..6

        backfill_ghosted_stages(db.session.connection())  # idempotent
        db.session.commit()
        assert db.session.query(Stage).filter_by(user_id=user.id, key="ghosted").count() == 1
