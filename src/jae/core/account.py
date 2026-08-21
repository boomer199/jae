"""Full account deletion — remove a user and every row they own, in foreign-key-safe order
(children before parents). SQLite doesn't enforce FKs by default, so this hand-ordered sequence
(not a green SQLite test) is what keeps the delete valid on Postgres in prod. The shared catalog
(job / job_source / import_run) is global and never touched."""

from typing import Any

from sqlalchemy import select

from jae.core.models import (
    Application,
    ApplicationTag,
    BudgetSettings,
    CandidateProfile,
    EmailIntakeSettings,
    EmailMessage,
    FavoriteCompany,
    FollowUp,
    FollowUpRule,
    JobUserState,
    Note,
    NotificationChannel,
    NotificationLog,
    NotificationSettings,
    PipelineAutomationSettings,
    PreparedMaterial,
    ResumeDocument,
    RoleType,
    ScoringDimension,
    ScoringProfile,
    SourceSuggestion,
    SpendLog,
    Stage,
    StageTransition,
    Tag,
    User,
    UserSettings,
    WatchRule,
    WritingSample,
)
from jae.extensions import db


def delete_user(user_id: int) -> None:
    """Delete the user and all their owned rows. Ordered children-first so no delete violates a
    foreign key: email_message references application/stage_transition/stage, scoring_dimension ->
    scoring_profile -> role_type, and the application children (tags/notes/transitions/follow-ups/
    materials) go before applications, which go before stages/tags."""
    session = db.session
    app_ids = select(Application.id).where(Application.user_id == user_id)
    profile_ids = select(ScoringProfile.id).where(ScoringProfile.user_id == user_id)

    def wipe(model: Any, condition: Any) -> None:
        session.query(model).filter(condition).delete(synchronize_session=False)

    # Rows that point AT applications / stage_transitions / channels / profiles — delete first.
    wipe(EmailMessage, EmailMessage.user_id == user_id)  # -> application, stage_transition, stage
    wipe(NotificationLog, NotificationLog.user_id == user_id)  # -> channel, watch_rule
    wipe(ScoringDimension, ScoringDimension.profile_id.in_(profile_ids))
    wipe(ApplicationTag, ApplicationTag.application_id.in_(app_ids))
    wipe(Note, Note.application_id.in_(app_ids))
    wipe(StageTransition, StageTransition.application_id.in_(app_ids))
    wipe(FollowUp, FollowUp.user_id == user_id)  # -> application, follow_up_rule
    wipe(PreparedMaterial, PreparedMaterial.user_id == user_id)  # -> application

    # Their parents.
    wipe(Application, Application.user_id == user_id)  # -> stage, job
    wipe(FollowUpRule, FollowUpRule.user_id == user_id)  # -> stage
    wipe(NotificationChannel, NotificationChannel.user_id == user_id)
    wipe(WatchRule, WatchRule.user_id == user_id)
    wipe(ScoringProfile, ScoringProfile.user_id == user_id)  # -> role_type
    wipe(Stage, Stage.user_id == user_id)
    wipe(Tag, Tag.user_id == user_id)
    wipe(RoleType, RoleType.user_id == user_id)

    # Remaining user-owned rows with no further dependents (settings/profile/materials/etc.).
    for model in (
        JobUserState,
        FavoriteCompany,
        SpendLog,
        SourceSuggestion,
        WritingSample,
        CandidateProfile,
        ResumeDocument,
        UserSettings,
        EmailIntakeSettings,
        NotificationSettings,
        PipelineAutomationSettings,
        BudgetSettings,
    ):
        wipe(model, model.user_id == user_id)

    wipe(User, User.id == user_id)
    session.commit()
