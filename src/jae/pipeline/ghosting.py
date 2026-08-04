"""Ghosting automation core: revive_if_ghosted moves an inbound-matched application out of the
Ghosted stage back to where it was ghosted from; sweep_ghosted moves idle open applications in.
Both are gated by PipelineAutomationSettings.ghosting_enabled and never fire follow-up rules."""

from datetime import UTC, datetime, timedelta

from jae.core.models import Application, Stage, StageTransition
from jae.extensions import db
from jae.pipeline.automation_settings import get_or_create_pipeline_automation_settings
from jae.pipeline.stages import first_open_stage, ghosted_stage


def _restore_stage_id(application_id: int, ghosted_id: int, user_id: int) -> int:
    """The stage to revive into: the from_stage of the most-recent transition INTO ghosted,
    else the user's first open stage."""
    transition = (
        db.session.query(StageTransition)
        .filter(
            StageTransition.application_id == application_id,
            StageTransition.to_stage_id == ghosted_id,
        )
        .order_by(StageTransition.created_at.desc(), StageTransition.id.desc())
        .first()
    )
    if transition is not None and transition.from_stage_id is not None:
        return transition.from_stage_id
    return first_open_stage(user_id).id


def revive_if_ghosted(user_id: int, matched_apps: list[Application]) -> Application | None:
    """If ghosting is enabled and one of `matched_apps` currently sits in the Ghosted stage,
    move it back to its pre-ghost stage (recording a StageTransition) and return it; else None.
    Does NOT commit -- the caller commits as part of its own transaction."""
    settings = get_or_create_pipeline_automation_settings(user_id)
    if not settings.ghosting_enabled:
        return None
    ghosted = ghosted_stage(user_id)
    if ghosted is None:
        return None
    application = next((a for a in matched_apps if a.stage_id == ghosted.id), None)
    if application is None:
        return None

    restore_id = _restore_stage_id(application.id, ghosted.id, user_id)
    application.stage_id = restore_id
    application.stage_entered_at = datetime.now(UTC)
    db.session.add(
        StageTransition(
            application_id=application.id,
            from_stage_id=ghosted.id,
            to_stage_id=restore_id,
            note="Revived by inbound email",
        )
    )
    return application


def sweep_ghosted(user_id: int) -> int:
    """Move every open (group != "closed") application whose stage_entered_at is at least
    ghosting_days old into the Ghosted stage, recording a StageTransition each. Returns the
    number moved. No-op (returns 0) when ghosting is disabled or the user has no Ghosted
    stage. Does NOT fire follow-up rules. Commits its own work."""
    settings = get_or_create_pipeline_automation_settings(user_id)
    if not settings.ghosting_enabled:
        return 0
    ghosted = ghosted_stage(user_id)
    if ghosted is None:
        return 0

    cutoff = datetime.now(UTC) - timedelta(days=settings.ghosting_days)
    candidates = (
        db.session.query(Application)
        .join(Stage, Application.stage_id == Stage.id)
        .filter(
            Application.user_id == user_id,
            Stage.group_ != "closed",
            Application.stage_entered_at <= cutoff,
        )
        .all()
    )
    for application in candidates:
        old_stage_id = application.stage_id
        application.stage_id = ghosted.id
        application.stage_entered_at = datetime.now(UTC)
        db.session.add(
            StageTransition(
                application_id=application.id,
                from_stage_id=old_stage_id,
                to_stage_id=ghosted.id,
                note=f"Auto-ghosted after {settings.ghosting_days} days idle",
            )
        )
    if candidates:
        db.session.commit()
    return len(candidates)
