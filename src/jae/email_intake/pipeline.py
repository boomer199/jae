"""Email intake pipeline: parse -> match -> budget-gated classify -> guardrail actions, run
inline and best-effort so a downstream failure never loses the already-persisted raw
EmailMessage; also the reversible undo for a guardrail auto-close.
"""

import secrets
from dataclasses import asdict
from datetime import UTC, datetime

import structlog

from jae.core.models import Application, EmailIntakeSettings, EmailMessage, StageTransition
from jae.email_intake import actions, ai, match, parse
from jae.extensions import db
from jae.pipeline import ghosting

_log = structlog.get_logger("jae.email_intake")


def get_or_create_intake(user_id: int) -> EmailIntakeSettings:
    """Return the user's EmailIntakeSettings row, lazily creating the disabled default (with a
    freshly minted inbound_token) if missing. Idempotent."""
    row = db.session.query(EmailIntakeSettings).filter_by(user_id=user_id).one_or_none()
    if row is None:
        row = EmailIntakeSettings(user_id=user_id, inbound_token=secrets.token_urlsafe(32))
        db.session.add(row)
        db.session.commit()
    return row


def ingest(
    user_id: int,
    *,
    from_field: str,
    subject: str,
    body: str,
    received_at: datetime | None = None,
    source_uid: int | None = None,
    source_uidvalidity: int | None = None,
) -> EmailMessage:
    """Create + persist one EmailMessage row from a raw inbound message (parsing `from_field`
    into from_addr/from_domain), then run it through `process` end to end. Shared by the
    token-authed HTTP endpoint (api.email_inbound, which always leaves source_uid/
    source_uidvalidity None) and the Phase 5d IMAP poller (scheduler.jobs.run_email_poll,
    which passes the fetched message's UID/UIDVALIDITY) so both transports funnel through the
    same ingestion shape. The (user_id, source_uidvalidity, source_uid) unique constraint on
    EmailMessage is the durable idempotency key for IMAP-sourced rows -- callers that care
    about not double-ingesting a re-fetched UID should check for an existing row first (see
    run_email_poll), since this function itself will raise IntegrityError on a collision
    rather than silently deduping."""
    from_addr, from_domain = parse.parse_address(from_field)
    email = EmailMessage(
        user_id=user_id,
        from_addr=from_addr,
        from_domain=from_domain,
        subject=subject,
        body_text=body,
        received_at=received_at or datetime.now(UTC),
        source_uid=source_uid,
        source_uidvalidity=source_uidvalidity,
    )
    db.session.add(email)
    db.session.commit()

    process(email.id)

    refreshed = db.session.get(EmailMessage, email.id)
    assert refreshed is not None
    return refreshed


def process(email_id: int) -> None:
    """Best-effort entry point for one stored EmailMessage: parse the sender domain, match it
    to applications, classify (budget-gated -- may skip), then apply the guardrail. Any error
    is logged and rolled back to the last safe commit; the raw email row is never lost."""
    email = db.session.get(EmailMessage, email_id)
    if email is None:
        return
    try:
        _process(email)
    except Exception:
        db.session.rollback()
        _log.warning("email_pipeline_error", email_id=email_id, exc_info=True)


def _process(email: EmailMessage) -> None:
    if not email.from_domain:
        _, domain = parse.parse_address(email.from_addr)
        email.from_domain = domain

    matched_apps = match.match_applications(
        email.user_id, email.from_domain, email.from_addr, email.subject
    )
    revived = ghosting.revive_if_ghosted(email.user_id, matched_apps)
    matched_app = revived or match.best_open_match(matched_apps)
    if matched_app is None and len(matched_apps) == 1:
        matched_app = matched_apps[0]
    email.matched_application_id = matched_app.id if matched_app is not None else None
    db.session.commit()

    settings = get_or_create_intake(email.user_id)
    if not settings.enabled:
        # The user hasn't opted in yet -- store the raw, matched row for later but never spend
        # on classification or run the auto-apply guardrail while intake is off.
        email.status = "new"
        db.session.commit()
        return

    classification = ai.classify_email(email.user_id, email, matched_app)
    if classification is None:
        email.status = "new"
        db.session.commit()
        return

    # Persist the classification + a safe default status before running the guardrail, so a
    # later stage/notify failure can only roll back the guardrail's own effect -- never the
    # classification the paid call already produced.
    email.classification = asdict(classification)
    email.status = "classified"
    db.session.commit()

    try:
        actions.apply_actions(email, classification, matched_apps, settings)
        db.session.commit()
    except Exception:
        db.session.rollback()
        _log.warning("email_actions_error", email_id=email.id, exc_info=True)


def undo_auto_apply(email: EmailMessage) -> None:
    """Reverse a guardrail auto-close: move the matched application back to prev_stage_id via a
    new StageTransition, and clear auto_applied. No-op unless the email was actually
    auto-applied and both prev_stage_id and the matched application still exist.

    Guarded against stomping a later manual move: if the application is no longer sitting in
    the stage the auto-close itself moved it to (i.e. someone moved it again since), undo just
    clears auto_applied without touching the current stage."""
    if (
        not email.auto_applied
        or email.prev_stage_id is None
        or email.matched_application_id is None
    ):
        return
    application = db.session.get(Application, email.matched_application_id)
    if application is None:
        return

    if email.applied_transition_id is not None:
        transition = db.session.get(StageTransition, email.applied_transition_id)
        if transition is not None and application.stage_id != transition.to_stage_id:
            email.auto_applied = False
            db.session.commit()
            return

    old_stage_id = application.stage_id
    application.stage_id = email.prev_stage_id
    application.stage_entered_at = datetime.now(UTC)
    db.session.add(
        StageTransition(
            application_id=application.id,
            from_stage_id=old_stage_id,
            to_stage_id=email.prev_stage_id,
            note="Undo auto-close from email",
        )
    )
    email.auto_applied = False
    db.session.commit()
