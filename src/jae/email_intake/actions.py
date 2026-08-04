"""Email auto-status guardrail: auto-reject fires ONLY for a high-confidence rejection matching
exactly one open application, with the user's opt-in — everything else is proposed (never
applied) so an active application can never be silently lost.
"""

from datetime import UTC, datetime

import structlog

from jae.core.models import (
    Application,
    EmailIntakeSettings,
    EmailMessage,
    Job,
    NotificationChannel,
    Stage,
    StageTransition,
)
from jae.email_intake import match
from jae.email_intake.ai import Classification
from jae.extensions import db
from jae.notifications import notifier
from jae.notifications.settings import get_or_create_notification_settings
from jae.pipeline.stages import get_or_create_default_stages

_log = structlog.get_logger("jae.email_intake")

# Classification types that always warrant surfacing to the user, even without auto-reject.
_PROPOSAL_TYPES = {"interview_invite", "offer", "request_info"}

# type -> the DEFAULT_STAGES key of an obviously-implied open target stage for the proposed
# move; types with no obvious target (request_info, other, rejection-not-auto-applied) fall
# back to a plain "review" proposal.
_TARGET_STAGE_KEY: dict[str, str] = {
    "interview_invite": "interview",
    "offer": "offer",
}


def apply_actions(
    email: EmailMessage,
    classification: Classification,
    matched_apps: list[Application],
    settings: EmailIntakeSettings,
) -> None:
    """The guardrail. Auto-reject requires ALL of: classification.type == "rejection",
    confidence >= settings.reject_confidence, exactly one of matched_apps is still open, and
    settings.auto_reject_enabled is True. Otherwise the classification is proposed (interview/
    offer/request_info, or importance high) or simply lands classified for triage."""
    open_matches = match.open_apps(matched_apps)
    auto_reject = (
        classification.type == "rejection"
        and classification.confidence >= settings.reject_confidence
        and len(open_matches) == 1
        and settings.auto_reject_enabled is True
    )

    if auto_reject:
        _auto_reject(email, classification, open_matches[0])
    elif classification.type in _PROPOSAL_TYPES or classification.importance == "high":
        _propose(email, classification)
    else:
        email.status = "classified"


def _auto_reject(
    email: EmailMessage, classification: Classification, application: Application
) -> None:
    rejected_stage = _rejected_stage(email.user_id)
    if rejected_stage is None:
        # No stage is actually labeled "rejected" for this user -- auto-closing into an
        # arbitrary closed stage (e.g. "withdrawn"/"accepted") would misrepresent the outcome,
        # so fall back to a plain proposal instead of applying anything.
        _propose(email, classification)
        return

    prev_stage_id = application.stage_id
    application.stage_id = rejected_stage.id
    application.stage_entered_at = datetime.now(UTC)
    transition = StageTransition(
        application_id=application.id,
        from_stage_id=prev_stage_id,
        to_stage_id=rejected_stage.id,
        note=f"Auto-closed from email: {classification.summary}",
    )
    db.session.add(transition)
    db.session.flush()  # assign transition.id before it's stamped onto the email row

    email.matched_application_id = application.id
    email.auto_applied = True
    email.applied_transition_id = transition.id
    email.prev_stage_id = prev_stage_id
    email.status = "actioned"

    _notify(email.user_id, f"Auto-closed {_company_for(application)}: {classification.summary}")


def _propose(email: EmailMessage, classification: Classification) -> None:
    target_stage_id = None
    stage_key = _TARGET_STAGE_KEY.get(classification.type)
    if stage_key is not None and email.matched_application_id is not None:
        stages = get_or_create_default_stages(email.user_id)
        target_stage_id = next((s.id for s in stages if s.key == stage_key), None)

    email.proposed_action = (
        {"kind": "move_stage", "target_stage_id": target_stage_id}
        if target_stage_id is not None
        else {"kind": "review"}
    )
    email.status = "classified"

    if get_or_create_notification_settings(email.user_id).notify_urgent_emails:
        _notify(
            email.user_id,
            f"⚠️ Action needed ({classification.type}): {classification.summary}",
        )


def _rejected_stage(user_id: int) -> Stage | None:
    """The stage to auto-close a rejection into: prefer closed_reason == "rejected" (the
    semantic signal), then a stage keyed "rejected" (covers a legacy/custom stage set that
    never set closed_reason). None if neither exists -- get_or_create_default_stages never
    merges missing keys into a legacy stage set, and picking an arbitrary closed stage (e.g.
    "withdrawn"/"accepted") as a fallback would misrepresent the outcome, so the caller must
    fall back to a plain proposal instead of auto-applying anything."""
    stages = get_or_create_default_stages(user_id)
    for stage in stages:
        if stage.closed_reason == "rejected":
            return stage
    for stage in stages:
        if stage.key == "rejected":
            return stage
    return None


def _company_for(application: Application) -> str:
    job = db.session.get(Job, application.job_id)
    return job.company if job is not None else "an application"


def _notify(user_id: int, text: str) -> None:
    """Best-effort fan-out to the user's active notification channels; never raises."""
    try:
        channels = (
            db.session.query(NotificationChannel).filter_by(user_id=user_id, is_active=True).all()
        )
        for channel in channels:
            notifier.send_to_channel(channel, text)
    except Exception:
        _log.warning("email_notify_error", user_id=user_id, exc_info=True)
