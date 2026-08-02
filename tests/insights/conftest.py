"""Seed helpers for insights service/API tests: a user with jobs, applications, stage
transitions, matched emails, spend, and materials, so aggregation numbers are assertable."""

from datetime import UTC, datetime

from jae.core.models import (
    Application,
    EmailMessage,
    Job,
    ScoringProfile,
    SpendLog,
    Stage,
    StageTransition,
    User,
)
from jae.extensions import db
from jae.pipeline.stages import get_or_create_default_stages


def make_user(email: str = "insights@example.com") -> int:
    user = User(email=email, password_hash="x", display_name="I")
    db.session.add(user)
    db.session.flush()
    db.session.add(ScoringProfile(user_id=user.id, ai_threshold=70))
    get_or_create_default_stages(user.id)
    db.session.commit()
    return user.id


def stage(user_id: int, key: str) -> Stage:
    return db.session.query(Stage).filter_by(user_id=user_id, key=key).one()


def add_job(
    user_id: int,
    *,
    company: str = "Acme",
    ai_score: int | None = None,
    deterministic_score: int | None = None,
    source_key: str = "greenhouse",
    discovered_at: datetime | None = None,
    review_status: str = "new",
) -> Job:
    job = Job(
        user_id=user_id,
        dedup_hash=f"h{db.session.query(Job).count()}",
        company=company,
        title="Engineer",
        source_key=source_key,
        review_status=review_status,
        ai_score=ai_score,
        deterministic_score=deterministic_score,
        scored_at=discovered_at if ai_score is not None else None,
        discovered_at=discovered_at or datetime.now(UTC),
    )
    db.session.add(job)
    db.session.flush()
    return job


def track(user_id: int, job: Job, *, created_at: datetime | None = None) -> Application:
    """Track a job: application at the first open stage + an initial StageTransition."""
    first_open = (
        db.session.query(Stage)
        .filter_by(user_id=user_id, group_="open")
        .order_by(Stage.order)
        .first()
    )
    app = Application(
        user_id=user_id,
        job_id=job.id,
        stage_id=first_open.id,
        created_at=created_at or datetime.now(UTC),
        stage_entered_at=created_at or datetime.now(UTC),
    )
    db.session.add(app)
    db.session.flush()
    db.session.add(
        StageTransition(
            application_id=app.id,
            from_stage_id=None,
            to_stage_id=first_open.id,
            created_at=created_at or datetime.now(UTC),
        )
    )
    job.review_status = "tracked"
    db.session.flush()
    return app


def move(app: Application, to_stage: Stage, *, at: datetime | None = None) -> None:
    when = at or datetime.now(UTC)
    db.session.add(
        StageTransition(
            application_id=app.id,
            from_stage_id=app.stage_id,
            to_stage_id=to_stage.id,
            created_at=when,
        )
    )
    app.stage_id = to_stage.id
    app.stage_entered_at = when
    db.session.flush()


def add_email(user_id: int, app: Application, *, kind: str, received_at: datetime) -> None:
    db.session.add(
        EmailMessage(
            user_id=user_id,
            from_addr="hr@acme.com",
            from_domain="acme.com",
            subject="re",
            received_at=received_at,
            matched_application_id=app.id,
            classification={"type": kind, "importance": "high", "confidence": 0.9},
        )
    )
    db.session.flush()


def add_spend(
    user_id: int,
    *,
    source: str,
    model: str,
    cost: float,
    job_count: int = 1,
    created_at: datetime | None = None,
) -> None:
    db.session.add(
        SpendLog(
            user_id=user_id,
            source=source,
            model=model,
            input_tokens=100,
            output_tokens=50,
            cost_usd=cost,
            job_count=job_count,
            created_at=created_at or datetime.now(UTC),
        )
    )
    db.session.flush()
