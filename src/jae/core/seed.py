"""Seeds a new user's default pipeline stages (new/applied/interview/offer/closed)."""

from jae.core.models import Stage
from jae.extensions import db

_DEFAULT_STAGES = [
    ("new", "New", "open"),
    ("applied", "Applied", "open"),
    ("interview", "Interview", "interview"),
    ("offer", "Offer", "offer"),
    ("closed", "Closed", "closed"),
]


def seed_default_stages(user_id: int) -> None:
    for order, (key, name, group) in enumerate(_DEFAULT_STAGES):
        db.session.add(
            Stage(user_id=user_id, key=key, display_name=name, order=order, group_=group)
        )
