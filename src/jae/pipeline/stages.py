"""Default pipeline-stage seeding: DEFAULT_STAGES + seed-only-when-empty get-or-create (legacy
users with any existing stages keep them unchanged) and the first-open-stage lookup Track uses.
"""

from typing import TypedDict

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
]


def get_or_create_default_stages(user_id: int) -> list[Stage]:
    """Seed-only-when-empty: if the user already has any Stage rows (including a legacy
    stage set that doesn't match DEFAULT_STAGES' keys), return them ordered by `order`
    unchanged — never merge missing default keys into an existing set. Only a user with
    zero stages gets the 7 DEFAULT_STAGES seeded. Idempotent."""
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
