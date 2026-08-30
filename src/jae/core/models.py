"""SQLAlchemy ORM models — the user-scoped 7-table Phase 1 schema (user, settings, profile,
writing samples, role types, pipeline stages, tags), the Phase 2 discovery schema
(job sources, import runs, raw jobs, jobs), the Phase 3 scoring schema
(scoring profiles, dimensions, spend log), the Phase 4a pipeline schema
(application, stage transition, application tag, note), the Phase 4b follow-up schema
(follow-up rules, follow-ups), the Phase 5a budget/schedule schema (budget settings,
schedule settings), the Phase 5b favorites/watch/notifications schema (favorite
company, watch rule, notification channel, notification log), the Phase 5c email
intake schema (email message, email intake settings), the Phase 5d IMAP bridge
schema (imap_* fields on email intake settings, notification settings), the
Phase 7 materials schema (résumé document, cover letter template, prepared material), and the
moderated source-suggestion queue (user.is_admin, source_suggestion)."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    false,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from jae.extensions import db


def _utcnow() -> datetime:
    return datetime.now(UTC)


class AppMeta(db.Model):  # type: ignore[name-defined, misc]
    """Key-value store proving the migration chain end to end."""

    __tablename__ = "app_meta"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(255), unique=True)
    value: Mapped[str] = mapped_column(String(255), default="")


class User(db.Model):  # type: ignore[name-defined, misc]
    __tablename__ = "user"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    display_name: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    # False for password signups until they click the verify link; True for Google signups
    # (Google verified the address) and for all pre-existing users (backfilled in the migration).
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())


class UserSettings(db.Model):  # type: ignore[name-defined, misc]
    __tablename__ = "user_settings"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"), unique=True, index=True)
    # Which AI provider the encrypted key belongs to: "anthropic" (default, Claude SDK), "openai",
    # or "xai" (Grok). The *_api_key_* columns store whichever provider's key — reused as generic
    # key storage so existing Anthropic keys keep working unchanged (provider defaults anthropic).
    ai_provider: Mapped[str] = mapped_column(
        String(16), default="anthropic", server_default="anthropic"
    )
    anthropic_api_key_encrypted: Mapped[str | None] = mapped_column(Text, default=None)
    anthropic_api_key_last4: Mapped[str | None] = mapped_column(String(8), default=None)
    default_model_scoring: Mapped[str] = mapped_column(String(64), default="claude-haiku-4-5")
    default_model_drafting: Mapped[str] = mapped_column(String(64), default="claude-sonnet-5")
    timezone: Mapped[str] = mapped_column(String(64), default="UTC")


class CandidateProfile(db.Model):  # type: ignore[name-defined, misc]
    __tablename__ = "candidate_profile"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"), unique=True, index=True)
    facts: Mapped[str] = mapped_column(Text, default="")
    resume_text: Mapped[str] = mapped_column(Text, default="")
    structured_profile: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(default=_utcnow, onupdate=_utcnow)


class WritingSample(db.Model):  # type: ignore[name-defined, misc]
    __tablename__ = "writing_sample"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"), index=True)
    kind: Mapped[str] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(String(255))
    body: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)


class RoleType(db.Model):  # type: ignore[name-defined, misc]
    __tablename__ = "role_type"
    __table_args__ = (UniqueConstraint("user_id", "key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"), index=True)
    key: Mapped[str] = mapped_column(String(64))
    display_name: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Stage(db.Model):  # type: ignore[name-defined, misc]
    __tablename__ = "stage"
    __table_args__ = (UniqueConstraint("user_id", "key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"), index=True)
    key: Mapped[str] = mapped_column(String(64))
    display_name: Mapped[str] = mapped_column(String(255))
    order: Mapped[int] = mapped_column(Integer, default=0)
    group_: Mapped[str] = mapped_column("group", String(16))
    closed_reason: Mapped[str | None] = mapped_column(String(16), default=None)


class Tag(db.Model):  # type: ignore[name-defined, misc]
    __tablename__ = "tag"
    __table_args__ = (UniqueConstraint("user_id", "name"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    color: Mapped[str] = mapped_column(String(16), default="#6E5DE7")


class JobSource(db.Model):  # type: ignore[name-defined, misc]
    """A discoverable job source (global catalog row when user_id is NULL, else user-owned)."""

    __tablename__ = "job_source"
    __table_args__ = (UniqueConstraint("user_id", "key", "source_type"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("user.id"), index=True, default=None)
    key: Mapped[str] = mapped_column(String(128))
    source_type: Mapped[str] = mapped_column(String(32), index=True)
    config: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    last_status: Mapped[str | None] = mapped_column(String(16), default=None)
    notes: Mapped[str] = mapped_column(Text, default="")


class SourceSuggestion(db.Model):  # type: ignore[name-defined, misc]
    """A user's request to add a company to the global catalog: the user submits a simple
    company_name (+ optional careers_url); an admin maps it to a source_type/key at approval time,
    which promotes it to a global JobSource (user_id=None) picked up by the next hourly crawl."""

    __tablename__ = "source_suggestion"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"), index=True)
    company_name: Mapped[str] = mapped_column(String(255), default="", server_default="")
    careers_url: Mapped[str | None] = mapped_column(Text, default=None)
    source_type: Mapped[str | None] = mapped_column(String(32), default=None)
    key: Mapped[str | None] = mapped_column(String(128), default=None)
    label: Mapped[str] = mapped_column(String(255), default="")
    config: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(16), default="pending", server_default="pending")
    note: Mapped[str] = mapped_column(Text, default="")
    resulting_job_source_id: Mapped[int | None] = mapped_column(
        ForeignKey("job_source.id"), default=None
    )
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)


class ImportRun(db.Model):  # type: ignore[name-defined, misc]
    """One global discovery run; parent of RawJobs and per-source stat rows. The crawl is global
    (shared catalog) so no user scoping — triggered_by stays (scheduled/manual)."""

    __tablename__ = "import_run"
    id: Mapped[int] = mapped_column(primary_key=True)
    started_at: Mapped[datetime] = mapped_column(default=_utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    triggered_by: Mapped[str] = mapped_column(String(16), default="manual")
    status: Mapped[str] = mapped_column(String(16), default="running")


class ImportRunSource(db.Model):  # type: ignore[name-defined, misc]
    """Per-source yield stats for one run (backs the Data Sources page + staleness guard)."""

    __tablename__ = "import_run_source"
    id: Mapped[int] = mapped_column(primary_key=True)
    import_run_id: Mapped[int] = mapped_column(ForeignKey("import_run.id"), index=True)
    job_source_id: Mapped[int] = mapped_column(ForeignKey("job_source.id"), index=True)
    fetched: Mapped[int] = mapped_column(Integer, default=0)
    added: Mapped[int] = mapped_column(Integer, default=0)
    duplicates: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[int] = mapped_column(Integer, default=0)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    error_detail: Mapped[str | None] = mapped_column(Text, default=None)


class RawJob(db.Model):  # type: ignore[name-defined, misc]
    """Two-level staging: the raw fetched item, before normalization into a Job."""

    __tablename__ = "raw_job"
    id: Mapped[int] = mapped_column(primary_key=True)
    import_run_id: Mapped[int] = mapped_column(ForeignKey("import_run.id"), index=True)
    source_key: Mapped[str] = mapped_column(String(128))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    processed: Mapped[bool] = mapped_column(Boolean, default=False)


class Job(db.Model):  # type: ignore[name-defined, misc]
    """One row per unique posting in the shared global catalog (deduped globally on dedup_hash).
    Per-user triage/scores now live on JobUserState; job_source_id is the source that produced the
    row; is_active/last_seen_at back global stale-job delisting (runner._delist_stale_jobs) — a job
    stops surfacing once every owning source stops returning it. location_is_us is a posting
    property (AI-verified once, shared)."""

    __tablename__ = "job"
    # Catalog constraints/indexes: dedup_hash is now globally unique (correctness-critical across
    # users); ix_job_active_discovered backs the global discovery read path, ix_job_source_key the
    # per-source lookups. The per-user ranked-inbox composite indexes moved to job_user_state.
    __table_args__ = (
        UniqueConstraint("dedup_hash", name="uq_job_dedup_hash"),
        Index("ix_job_active_discovered", "is_active", "discovered_at"),
        Index("ix_job_source_key", "source_key"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    dedup_hash: Mapped[str] = mapped_column(String(64))
    company: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(String(512))
    location: Mapped[str] = mapped_column(Text, default="")
    description: Mapped[str] = mapped_column(Text, default="")
    requirements: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    compensation: Mapped[str] = mapped_column(String(255), default="")
    apply_url: Mapped[str] = mapped_column(Text, default="")
    source_key: Mapped[str] = mapped_column(String(128))
    source_job_id: Mapped[str] = mapped_column(String(255), default="")
    date_posted: Mapped[str | None] = mapped_column(String(32), default=None)
    discovered_at: Mapped[datetime] = mapped_column(default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=_utcnow, onupdate=_utcnow)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    job_source_id: Mapped[int | None] = mapped_column(
        ForeignKey("job_source.id"), index=True, default=None
    )
    # None = not yet AI-verified for a US-only watch rule; set once by
    # notifications.location_ai.verify_us_location and cached from then on (see
    # notifications.engine._notify_after_run and notifications.match.location_ok).
    location_is_us: Mapped[bool | None] = mapped_column(Boolean, default=None)


class JobUserState(db.Model):  # type: ignore[name-defined, misc]
    """Per-user overlay on the shared job catalog: triage state + deterministic/AI scores for
    (user, catalog job). Rows created lazily on first score/triage. Replaces the per-user
    columns that used to live on Job."""

    __tablename__ = "job_user_state"
    __table_args__ = (
        UniqueConstraint("user_id", "job_id", name="uq_job_user_state_user_job"),
        Index("ix_jus_user_status_det", "user_id", "review_status", "deterministic_score"),
        Index("ix_jus_user_status_ai", "user_id", "review_status", "ai_score"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"), index=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("job.id"), index=True)
    review_status: Mapped[str] = mapped_column(String(16), default="new", server_default="new")
    role_type_id: Mapped[int | None] = mapped_column(ForeignKey("role_type.id"), default=None)
    deterministic_score: Mapped[int | None] = mapped_column(Integer, default=None)
    deterministic_breakdown: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    ai_score: Mapped[int | None] = mapped_column(Integer, default=None)
    ai_explanation: Mapped[str | None] = mapped_column(Text, default=None)
    ai_strengths: Mapped[list[Any] | None] = mapped_column(JSON, default=None)
    ai_concerns: Mapped[list[Any] | None] = mapped_column(JSON, default=None)
    ai_flags: Mapped[list[Any] | None] = mapped_column(JSON, default=None)
    scored_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=_utcnow, onupdate=_utcnow)


class ScoringProfile(db.Model):  # type: ignore[name-defined, misc]
    """A user's deterministic+AI scoring configuration; single default (role_type_id NULL) today,
    per-role profiles designed-in for later."""

    __tablename__ = "scoring_profile"
    __table_args__ = (UniqueConstraint("user_id", "role_type_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"), index=True)
    role_type_id: Mapped[int | None] = mapped_column(ForeignKey("role_type.id"), default=None)
    ai_threshold: Mapped[int] = mapped_column(Integer, default=70)
    ai_model: Mapped[str | None] = mapped_column(String(64), default=None)
    per_run_cap: Mapped[int] = mapped_column(Integer, default=200)
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=_utcnow, onupdate=_utcnow)


class ScoringDimension(db.Model):  # type: ignore[name-defined, misc]
    """One weighted dimension (e.g. `role_match`) within a ScoringProfile; stores the raw config
    and UI intent text alongside the weight so re-weighting never re-derives config."""

    __tablename__ = "scoring_dimension"
    __table_args__ = (UniqueConstraint("profile_id", "key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("scoring_profile.id"), index=True)
    key: Mapped[str] = mapped_column(String(64))
    weight: Mapped[int] = mapped_column(Integer)
    intent_text: Mapped[str] = mapped_column(Text, default="")
    config: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    position: Mapped[int] = mapped_column(Integer, default=0)


class SpendLog(db.Model):  # type: ignore[name-defined, misc]
    """Append-only audit trail of paid Anthropic calls; one row per AI-scoring batch run."""

    __tablename__ = "spend_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"), index=True)
    source: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(64))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    job_count: Mapped[int] = mapped_column(Integer, default=0)
    import_run_id: Mapped[int | None] = mapped_column(ForeignKey("import_run.id"), default=None)
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)


class Application(db.Model):  # type: ignore[name-defined, misc]
    """A user's tracked application for one Job, sitting at one pipeline Stage; the anchor
    row for StageTransition history, ApplicationTag links, and Notes."""

    __tablename__ = "application"
    __table_args__ = (UniqueConstraint("user_id", "job_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"), index=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("job.id"), index=True)
    stage_id: Mapped[int] = mapped_column(ForeignKey("stage.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=_utcnow, onupdate=_utcnow)
    stage_entered_at: Mapped[datetime] = mapped_column(default=_utcnow)


class StageTransition(db.Model):  # type: ignore[name-defined, misc]
    """One recorded move in an Application's stage history; from_stage_id is NULL for the
    initial track-in transition."""

    __tablename__ = "stage_transition"
    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("application.id"), index=True)
    from_stage_id: Mapped[int | None] = mapped_column(ForeignKey("stage.id"), default=None)
    to_stage_id: Mapped[int] = mapped_column(ForeignKey("stage.id"))
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)


class ApplicationTag(db.Model):  # type: ignore[name-defined, misc]
    """Join table linking an Application to one of the user's Tags; composite PK keeps a
    (application, tag) pair unique."""

    __tablename__ = "application_tag"
    application_id: Mapped[int] = mapped_column(ForeignKey("application.id"), primary_key=True)
    tag_id: Mapped[int] = mapped_column(ForeignKey("tag.id"), primary_key=True)


class Note(db.Model):  # type: ignore[name-defined, misc]
    """A timestamped free-text note attached to an Application."""

    __tablename__ = "note"
    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("application.id"), index=True)
    body: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)


class FollowUpRule(db.Model):  # type: ignore[name-defined, misc]
    """A user's rule for auto-creating a FollowUp when an Application enters trigger_stage_id
    (role_type_id NULL = all roles); lazily seeded via followups.rules."""

    __tablename__ = "follow_up_rule"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    trigger_stage_id: Mapped[int] = mapped_column(ForeignKey("stage.id"))
    delay_days: Mapped[int] = mapped_column(Integer, default=0)
    kind: Mapped[str] = mapped_column(String(32))
    role_type_id: Mapped[int | None] = mapped_column(ForeignKey("role_type.id"), default=None)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)


class BudgetSettings(db.Model):  # type: ignore[name-defined, misc]
    """A user's monthly autonomous-AI spend cap; budget 0 (the default) means scheduled runs
    do zero AI scoring. Lazily seeded via budget.get_or_create_budget."""

    __tablename__ = "budget_settings"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"), unique=True, index=True)
    monthly_budget_usd: Mapped[float] = mapped_column(Float, default=0.0)
    hard_stop: Mapped[bool] = mapped_column(Boolean, default=True)
    alert_threshold_pct: Mapped[int] = mapped_column(Integer, default=80)
    updated_at: Mapped[datetime] = mapped_column(default=_utcnow, onupdate=_utcnow)


class FollowUp(db.Model):  # type: ignore[name-defined, misc]
    """A due/pending/done/dismissed follow-up action on an Application; rule_id is NULL for
    manually-added follow-ups. draft_subject/draft_body are filled in by Phase 4b's later
    AI-drafting run, never auto-sent."""

    __tablename__ = "follow_up"
    __table_args__ = (Index("ix_follow_up_user_status_due", "user_id", "status", "due_at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"), index=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("application.id"), index=True)
    rule_id: Mapped[int | None] = mapped_column(ForeignKey("follow_up_rule.id"), default=None)
    kind: Mapped[str] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(String(255))
    due_at: Mapped[datetime] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    draft_subject: Mapped[str] = mapped_column(String(255), default="")
    draft_body: Mapped[str] = mapped_column(Text, default="")
    drafted_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)


class FavoriteCompany(db.Model):  # type: ignore[name-defined, misc]
    """A user-starred company; job_source_id is set when starred from a job so Tier A can
    scope discovery to it, but stays NULL when starred by name alone."""

    __tablename__ = "favorite_company"
    __table_args__ = (UniqueConstraint("user_id", "company"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"), index=True)
    company: Mapped[str] = mapped_column(String(255))
    job_source_id: Mapped[int | None] = mapped_column(
        ForeignKey("job_source.id"), index=True, default=None
    )
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)


class Contact(db.Model):  # type: ignore[name-defined, misc]
    """A user's networking contact (recruiter/referrer/employee/friend). company is a free-text
    join key (there is no first-class Company table), with optional nullable anchors to a tracked
    Application or FavoriteCompany. draft_subject/draft_body hold the latest AI outreach draft."""

    __tablename__ = "contact"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    company: Mapped[str] = mapped_column(String(255), default="")
    title: Mapped[str] = mapped_column(String(255), default="")
    relationship: Mapped[str] = mapped_column(String(32), default="other")
    email: Mapped[str] = mapped_column(String(255), default="")
    linkedin_url: Mapped[str] = mapped_column(String(512), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default="to_reach_out")
    application_id: Mapped[int | None] = mapped_column(
        ForeignKey("application.id"), index=True, default=None
    )
    favorite_company_id: Mapped[int | None] = mapped_column(
        ForeignKey("favorite_company.id"), index=True, default=None
    )
    draft_subject: Mapped[str] = mapped_column(String(255), default="")
    draft_body: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=_utcnow, onupdate=_utcnow)


class ContactInteraction(db.Model):  # type: ignore[name-defined, misc]
    """A logged touchpoint OR a future reminder on a Contact, in one table (the FollowUp shape):
    due_at is set only for reminders (status pending -> done/dismissed); a null due_at is a logged
    past interaction. The timeline orders by created_at desc."""

    __tablename__ = "contact_interaction"
    __table_args__ = (
        Index("ix_contact_interaction_user_status_due", "user_id", "status", "due_at"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"), index=True)
    contact_id: Mapped[int] = mapped_column(ForeignKey("contact.id"), index=True)
    kind: Mapped[str] = mapped_column(String(32))
    body: Mapped[str] = mapped_column(Text, default="")
    due_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    status: Mapped[str] = mapped_column(String(16), default="done")
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)


class WatchRule(db.Model):  # type: ignore[name-defined, misc]
    """A user's WORD-1 (title) / WORD-2 (description) keyword watch, scoped to favorites or
    all jobs, fanning out to one or more NotificationChannels via channel_ids.
    location_filter "us" (nullable, default None = no filter) applies match.location_ok's
    lenient US-only policy on top of the keyword/scope match. advanced_conditions (nullable
    JSON boolean tree) overrides the simple title/description keyword match when set; NULL
    keeps the fully backward-compatible two-field keyword behavior (see match.matches)."""

    __tablename__ = "watch_rule"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    title_keywords: Mapped[list[str]] = mapped_column(JSON, default=list)
    description_keywords: Mapped[list[str]] = mapped_column(JSON, default=list)
    scope: Mapped[str] = mapped_column(String(16))
    channel_ids: Mapped[list[int]] = mapped_column(JSON, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)
    location_filter: Mapped[str | None] = mapped_column(String(16), default=None)
    advanced_conditions: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)


class NotificationChannel(db.Model):  # type: ignore[name-defined, misc]
    """A user's notification destination (Slack today); config_encrypted is a Fernet-encrypted
    JSON blob (the webhook), config_hint is the only masked form ever returned to the client."""

    __tablename__ = "notification_channel"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"), index=True)
    type: Mapped[str] = mapped_column(String(16))
    config_encrypted: Mapped[str] = mapped_column(Text)
    config_hint: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    quiet_start: Mapped[str | None] = mapped_column(String(8), default=None)
    quiet_end: Mapped[str | None] = mapped_column(String(8), default=None)
    timezone: Mapped[str] = mapped_column(String(64), default="UTC")
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)


class NotificationLog(db.Model):  # type: ignore[name-defined, misc]
    """The dedup ledger: one row per (channel, job) notification attempt, so a job never pings
    the same channel twice across passes; rule_id is NULL if the rule was later deleted."""

    __tablename__ = "notification_log"
    __table_args__ = (UniqueConstraint("channel_id", "job_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"), index=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("notification_channel.id"), index=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("job.id"), index=True)
    rule_id: Mapped[int | None] = mapped_column(ForeignKey("watch_rule.id"), default=None)
    status: Mapped[str] = mapped_column(String(16))
    error: Mapped[str | None] = mapped_column(Text, default=None)
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)


class EmailMessage(db.Model):  # type: ignore[name-defined, misc]
    """An inbound email ingested via the token-authed endpoint; matched_application_id/
    classification/proposed_action are filled in by the email_intake pipeline.
    applied_transition_id/prev_stage_id back a reversible auto-close undo. source_uid/
    source_uidvalidity (Phase 5d, nullable -- only set for IMAP-sourced messages; the
    token-authed HTTP endpoint always leaves both None) are the durable per-message
    idempotency key: the unique constraint on (user_id, source_uidvalidity, source_uid) makes
    re-ingesting the same IMAP message impossible by construction, even across a crash/commit
    gap that leaves the watermark stale. NULLs are distinct in a multi-column unique
    constraint in both SQLite and Postgres, so any number of HTTP-sourced rows (source_uid
    NULL) for the same user remain unconstrained."""

    __tablename__ = "email_message"
    __table_args__ = (
        Index("ix_email_message_user_status_created", "user_id", "status", "created_at"),
        UniqueConstraint(
            "user_id",
            "source_uidvalidity",
            "source_uid",
            name="uq_email_message_user_source_uid",
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"), index=True)
    from_addr: Mapped[str] = mapped_column(String(255))
    from_domain: Mapped[str] = mapped_column(String(255))
    subject: Mapped[str] = mapped_column(String(998), default="")
    body_text: Mapped[str] = mapped_column(Text, default="")
    received_at: Mapped[datetime] = mapped_column(DateTime)
    source_uid: Mapped[int | None] = mapped_column(Integer, default=None)
    source_uidvalidity: Mapped[int | None] = mapped_column(Integer, default=None)
    matched_application_id: Mapped[int | None] = mapped_column(
        ForeignKey("application.id"), default=None
    )
    classification: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    status: Mapped[str] = mapped_column(String(16), default="new")
    proposed_action: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    auto_applied: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    applied_transition_id: Mapped[int | None] = mapped_column(
        ForeignKey("stage_transition.id"), default=None
    )
    prev_stage_id: Mapped[int | None] = mapped_column(ForeignKey("stage.id"), default=None)
    created_at: Mapped[datetime] = mapped_column(default=_utcnow)


class EmailIntakeSettings(db.Model):  # type: ignore[name-defined, misc]
    """A user's email-intake configuration: enabled/auto_reject_enabled gate the pipeline's
    ingestion and auto-close guardrail; inbound_token authenticates POST /api/email/inbound
    (no server default — existing rows are seeded lazily via get_or_create_intake). The imap_*
    columns (Phase 5d) configure the read-only mailbox poll: imap_last_uid/imap_uidvalidity are
    the UID dedup watermark, imap_last_poll_at/imap_last_status/imap_last_error are written by
    the scheduler tick after every poll. Polling is gated on enabled + imap_username +
    imap_password_encrypted all being set -- no separate IMAP on/off switch."""

    __tablename__ = "email_intake_settings"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"), unique=True, index=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    auto_reject_enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false()
    )
    inbound_token: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    reject_confidence: Mapped[float] = mapped_column(Float, default=0.9)
    imap_host: Mapped[str] = mapped_column(
        String(255), default="imap.gmail.com", server_default="imap.gmail.com"
    )
    imap_port: Mapped[int] = mapped_column(Integer, default=993, server_default="993")
    imap_username: Mapped[str | None] = mapped_column(String(255), default=None)
    imap_password_encrypted: Mapped[str | None] = mapped_column(Text, default=None)
    imap_folder: Mapped[str] = mapped_column(String(255), default="INBOX", server_default="INBOX")
    imap_last_uid: Mapped[int | None] = mapped_column(Integer, default=None)
    imap_uidvalidity: Mapped[int | None] = mapped_column(Integer, default=None)
    imap_last_poll_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    imap_last_status: Mapped[str | None] = mapped_column(String(16), default=None)
    imap_last_error: Mapped[str | None] = mapped_column(Text, default=None)
    updated_at: Mapped[datetime] = mapped_column(default=_utcnow, onupdate=_utcnow)


class NotificationSettings(db.Model):  # type: ignore[name-defined, misc]
    """A user's live notification cadence prefs; notify_interval_minutes/last_notify_at drive
    the scheduler's per-user notify cadence gate (one of a discrete {15..120} set of minutes).
    heartbeat_enabled/heartbeat_hour/last_heartbeat_at drive the opt-in daily watch heartbeat
    (notifications.heartbeat) -- a per-favorite Slack status sent once a day at heartbeat_hour
    (in the user's UserSettings.timezone) even when there are 0 new matches, so a stalled watch
    never fails silently. Lazily seeded via
    notifications.settings.get_or_create_notification_settings."""

    __tablename__ = "notification_settings"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"), unique=True, index=True)
    notify_interval_minutes: Mapped[int] = mapped_column(Integer, default=30, server_default="30")
    last_notify_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    notify_urgent_emails: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    heartbeat_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    heartbeat_hour: Mapped[int] = mapped_column(Integer, default=18, server_default="18")
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    updated_at: Mapped[datetime] = mapped_column(default=_utcnow, onupdate=_utcnow)


class PipelineAutomationSettings(db.Model):  # type: ignore[name-defined, misc]
    """A user's pipeline-automation prefs: ghosting_enabled turns on both the staleness sweep
    (move an untouched open application to the Ghosted stage after ghosting_days idle) and the
    inbound-email revival that moves a ghosted application back. Lazily seeded via
    pipeline.automation_settings.get_or_create_pipeline_automation_settings."""

    __tablename__ = "pipeline_automation_settings"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"), unique=True, index=True)
    ghosting_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    ghosting_days: Mapped[int] = mapped_column(Integer, default=21, server_default="21")
    updated_at: Mapped[datetime] = mapped_column(default=_utcnow, onupdate=_utcnow)


class ResumeDocument(db.Model):  # type: ignore[name-defined, misc]
    """A user's single base résumé DOCX (unique per user), the source material tailored-résumé
    generation drafts from."""

    __tablename__ = "resume_document"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"), unique=True, index=True)
    filename: Mapped[str] = mapped_column(String(255))
    docx: Mapped[bytes] = mapped_column(LargeBinary)
    uploaded_at: Mapped[datetime] = mapped_column(default=_utcnow)


class PreparedMaterial(db.Model):  # type: ignore[name-defined, misc]
    """One generated application material (tailored résumé, cover letter, or Q&A answer) for a
    user's Application; content holds the {text, map} JSON, docx holds the generated DOCX (the
    deliverable), and user_edited flips true once the user hand-edits the generated text."""

    __tablename__ = "prepared_material"
    __table_args__ = (Index("ix_prepared_material_user_application", "user_id", "application_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"), index=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("application.id"), index=True)
    kind: Mapped[str] = mapped_column(String(32))
    question: Mapped[str | None] = mapped_column(Text, default=None)
    content: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    docx: Mapped[bytes | None] = mapped_column(LargeBinary, default=None)
    model: Mapped[str] = mapped_column(String(64))
    prompt_version: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), default="ok")
    user_edited: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    generated_at: Mapped[datetime] = mapped_column(default=_utcnow)
