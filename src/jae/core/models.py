"""SQLAlchemy ORM models — the user-scoped 7-table schema (user, settings, profile,
writing samples, role types, pipeline stages, tags)."""

from datetime import UTC, datetime

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text, UniqueConstraint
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


class UserSettings(db.Model):  # type: ignore[name-defined, misc]
    __tablename__ = "user_settings"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"), unique=True, index=True)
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
