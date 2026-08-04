"""Default pipeline-stage seeding: DEFAULT_STAGES + seed-only-when-empty get-or-create (legacy
users with any existing stages keep them unchanged) and the first-open-stage lookup Track uses.
"""

from typing import TypedDict

from sqlalchemy import text
from sqlalchemy.engine import Connection

from jae.core.models import Stage
from jae.extensions import db


class _StageDefault(TypedDict):
    key: str
    display_name: str
    order: int
    group: str
    closed_reason: str | None


DEFAULT_STAGES: list[_StageDefault] = [
    {
        "key": "applied",
        "display_name": "Applied",
        "order": 0,
        "group": "open",
        "closed_reason": None,
    },
    {
        "key": "phone_screen",
        "display_name": "Phone Screen",
        "order": 1,
        "group": "open",
        "closed_reason": None,
    },
    {
        "key": "interview",
        "display_name": "Interview",
        "order": 2,
        "group": "open",
        "closed_reason": None,
    },
    {"key": "offer", "display_name": "Offer", "order": 3, "group": "open", "closed_reason": None},
    {
        "key": "rejected",
        "display_name": "Rejected",
        "order": 4,
        "group": "closed",
        "closed_reason": "rejected",
    },
    {
        "key": "withdrawn",
        "display_name": "Withdrawn",
        "order": 5,
        "group": "closed",
        "closed_reason": "withdrawn",
    },
    {
        "key": "accepted",
        "display_name": "Accepted",
        "order": 6,
        "group": "closed",
        "closed_reason": "accepted",
    },
    {
        "key": "ghosted",
        "display_name": "Ghosted",
        "order": 7,
        "group": "closed",
        "closed_reason": None,
    },
]


def get_or_create_default_stages(user_id: int) -> list[Stage]:
    """Seed-only-when-empty: if the user already has any Stage rows (including a legacy
    stage set that doesn't match DEFAULT_STAGES' keys), return them ordered by `order`
    unchanged — never merge missing default keys into an existing set. Only a user with
    zero stages gets the 8 DEFAULT_STAGES seeded. Idempotent."""
    existing = db.session.query(Stage).filter_by(user_id=user_id).order_by(Stage.order).all()
    if existing:
        return existing

    for entry in DEFAULT_STAGES:
        db.session.add(
            Stage(
                user_id=user_id,
                key=entry["key"],
                display_name=entry["display_name"],
                order=entry["order"],
                group_=entry["group"],
                closed_reason=entry["closed_reason"],
            )
        )
    db.session.commit()
    return db.session.query(Stage).filter_by(user_id=user_id).order_by(Stage.order).all()


def first_open_stage(user_id: int) -> Stage:
    """The lowest-`order` open-group stage for the user, seeding the defaults first if needed."""
    get_or_create_default_stages(user_id)
    stage = (
        db.session.query(Stage)
        .filter_by(user_id=user_id, group_="open")
        .order_by(Stage.order)
        .first()
    )
    assert stage is not None
    return stage


def ghosted_stage(user_id: int) -> Stage | None:
    """The user's Ghosted stage (reserved key="ghosted"), or None if they don't have one.
    Used by the staleness sweep and the email-revival hook to resolve the move target."""
    return db.session.query(Stage).filter_by(user_id=user_id, key="ghosted").one_or_none()


def backfill_ghosted_stages(bind: Connection) -> None:
    """Insert a Ghosted stage for every existing user that lacks one: key="ghosted",
    group="closed", closed_reason NULL, order = that user's max order + 1. Idempotent —
    users who already have a ghosted stage are skipped. Called by the Alembic data
    migration and covered directly by a unit test. Raw SQL (portable across SQLite/Postgres,
    with "order"/"group" quoted) so it stays correct regardless of ORM drift."""
    bind.execute(
        text(
            'INSERT INTO stage (user_id, key, display_name, "order", "group", closed_reason) '
            "SELECT s.user_id, 'ghosted', 'Ghosted', MAX(s.\"order\") + 1, 'closed', NULL "
            "FROM stage s "
            "WHERE s.user_id NOT IN (SELECT user_id FROM stage WHERE key = 'ghosted') "
            "GROUP BY s.user_id"
        )
    )
