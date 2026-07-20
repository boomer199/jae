"""Default pipeline-stage seeding: DEFAULT_STAGES + lazy per-key get-or-create (mirrors
scoring/profile.py's dimension-merge idempotency) and the first-open-stage lookup Track uses.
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
    """Ensure each of the 7 DEFAULT_STAGES keys exists for the user (adding only the ones
    missing, self-healing if one was later deleted), then return all of the user's stages
    ordered by `order`. Idempotent."""
    existing_keys = {key for (key,) in db.session.query(Stage.key).filter_by(user_id=user_id).all()}
    for entry in DEFAULT_STAGES:
        if entry["key"] in existing_keys:
            continue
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
