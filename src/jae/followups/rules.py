"""Follow-up rule engine: DEFAULT_RULES + lazy per-user seeding (mirrors scoring/profile.py's
get-or-create) and apply_rules_on_stage_entry, called by the stage-move endpoint on every move.
"""

from datetime import UTC, datetime, timedelta
from typing import TypedDict

from jae.core.models import Application, FollowUp, FollowUpRule, JobUserState
from jae.extensions import db
from jae.pipeline.stages import get_or_create_default_stages


class _RuleDefault(TypedDict):
    name: str
    trigger_stage_key: str
    delay_days: int
    kind: str


DEFAULT_RULES: list[_RuleDefault] = [
    {
        "name": "Application nudge",
        "trigger_stage_key": "applied",
        "delay_days": 5,
        "kind": "nudge",
    },
    {
        "name": "Interview thank-you",
        "trigger_stage_key": "interview",
        "delay_days": 1,
        "kind": "thank_you",
    },
]


def get_or_create_default_rules(user_id: int) -> list[FollowUpRule]:
    """Seed-only-when-empty: a user with zero FollowUpRule rows gets the 2 DEFAULT_RULES
    seeded, resolving each trigger-stage key to that user's seeded Stage id. A user who
    already has any rules (default or custom) is returned unchanged. Idempotent."""
    existing = (
        db.session.query(FollowUpRule).filter_by(user_id=user_id).order_by(FollowUpRule.id).all()
    )
    if existing:
        return existing

    stages_by_key = {s.key: s.id for s in get_or_create_default_stages(user_id)}
    for entry in DEFAULT_RULES:
        stage_id = stages_by_key.get(entry["trigger_stage_key"])
        if stage_id is None:
            continue
        db.session.add(
            FollowUpRule(
                user_id=user_id,
                name=entry["name"],
                trigger_stage_id=stage_id,
                delay_days=entry["delay_days"],
                kind=entry["kind"],
            )
        )
    db.session.commit()
    return db.session.query(FollowUpRule).filter_by(user_id=user_id).order_by(FollowUpRule.id).all()


def apply_rules_on_stage_entry(application: Application, new_stage_id: int) -> int:
    """Create a FollowUp for each of the user's active rules whose trigger_stage_id ==
    new_stage_id and whose role_type_id is NULL or matches this application's role_type. The
    role_type is per-user now, so it's read from the (user, job) job_user_state overlay row
    (a missing row -> no role_type). Idempotent: skips a rule if a non-dismissed FollowUp already
    exists for (application_id, rule_id). Returns the number of FollowUps created."""
    state = (
        db.session.query(JobUserState)
        .filter_by(user_id=application.user_id, job_id=application.job_id)
        .one_or_none()
    )
    job_role_type_id = state.role_type_id if state is not None else None

    rules = (
        db.session.query(FollowUpRule)
        .filter_by(user_id=application.user_id, trigger_stage_id=new_stage_id, is_active=True)
        .all()
    )
    created = 0
    for rule in rules:
        if rule.role_type_id is not None and rule.role_type_id != job_role_type_id:
            continue
        existing = (
            db.session.query(FollowUp)
            .filter(
                FollowUp.application_id == application.id,
                FollowUp.rule_id == rule.id,
                FollowUp.status != "dismissed",
            )
            .first()
        )
        if existing is not None:
            continue
        db.session.add(
            FollowUp(
                user_id=application.user_id,
                application_id=application.id,
                rule_id=rule.id,
                kind=rule.kind,
                title=rule.name,
                due_at=datetime.now(UTC) + timedelta(days=rule.delay_days),
            )
        )
        created += 1
    if created:
        db.session.commit()
    return created
