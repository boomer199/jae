"""Seed helpers for insights service/API tests: a user with jobs (catalog Job + job_user_state
overlay), applications, stage transitions, matched emails, spend, and materials, so aggregation
numbers are assertable."""

from datetime import UTC, datetime

from jae.core.models import (
    Application,
    EmailMessage,
    FavoriteCompany,
    ImportRun,
    ImportRunSource,
    Job,
    JobSource,
    RoleType,
    ScoringProfile,
    SpendLog,
    Stage,
    StageTransition,
    User,
)
from jae.extensions import db
from jae.jobs.overlay import get_or_create_job_user_state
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
    role_type_id: int | None = None,
) -> Job:
    """Create a catalog Job plus this user's job_user_state overlay row in one call, so the
    many section tests below (written against the pre-shared-catalog per-user Job columns)
    keep working unchanged: catalog-only fields (company/title/source_key/discovered_at) land
    on Job, per-user fields (review_status/scores/role_type_id) land on the overlay."""
    job = Job(
        dedup_hash=f"h{db.session.query(Job).count()}",
        company=company,
        title="Engineer",
        source_key=source_key,
        discovered_at=discovered_at or datetime.now(UTC),
    )
    db.session.add(job)
    db.session.flush()
    state = get_or_create_job_user_state(user_id, job.id)
    state.review_status = review_status
    state.ai_score = ai_score
    state.deterministic_score = deterministic_score
    state.scored_at = discovered_at if ai_score is not None else None
    state.role_type_id = role_type_id
    db.session.flush()
    return job


def add_role_type(user_id: int, key: str = "swe", display_name: str = "SWE") -> RoleType:
    role = RoleType(user_id=user_id, key=key, display_name=display_name)
    db.session.add(role)
    db.session.flush()
    return role


def add_favorite(user_id: int, company: str) -> FavoriteCompany:
    fav = FavoriteCompany(user_id=user_id, company=company)
    db.session.add(fav)
    db.session.flush()
    return fav


def add_import_source(
    source_type: str = "greenhouse",
    *,
    fetched: int,
    added: int,
    duplicates: int,
    errors: int,
    started_at: datetime,
) -> ImportRunSource:
    """Seed a JobSource + ImportRun + linking ImportRunSource row, for source-effectiveness
    tests exercising the ImportRun/ImportRunSource yield-stats join. Both JobSource and
    ImportRun are global now (shared-catalog refactor dropped their user_id columns -- the
    crawl is one shared pass for every user), so this helper takes no user_id."""
    source = JobSource(key=source_type, source_type=source_type)
    db.session.add(source)
    db.session.flush()
    run = ImportRun(started_at=started_at)
    db.session.add(run)
    db.session.flush()
    irs = ImportRunSource(
        import_run_id=run.id,
        job_source_id=source.id,
        fetched=fetched,
        added=added,
        duplicates=duplicates,
        errors=errors,
    )
    db.session.add(irs)
    db.session.flush()
    return irs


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
    get_or_create_job_user_state(user_id, job.id).review_status = "tracked"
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
