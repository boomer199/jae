"""Per-user overlay on the shared job catalog: the lazy get-or-create for job_user_state and the
portable-SQL collapse/backfill (extracted from the Alembic revision so it is unit-testable) that
folds the legacy per-user `job` rows into one global catalog + per-user overlay rows."""

from sqlalchemy import select, text
from sqlalchemy.engine import Connection

from jae.core.models import JobUserState
from jae.extensions import db


def get_or_create_job_user_state(user_id: int, job_id: int) -> JobUserState:
    """Return the (user, catalog job) overlay row, creating a default one (review_status="new")
    on first score/triage. Flushed so the caller gets a persistent id without committing."""
    state = db.session.scalar(
        select(JobUserState).where(
            JobUserState.user_id == user_id, JobUserState.job_id == job_id
        )
    )
    if state is None:
        state = JobUserState(user_id=user_id, job_id=job_id)
        db.session.add(state)
        db.session.flush()
    return state


def backfill_shared_catalog(bind: Connection) -> None:
    """Collapse the legacy per-user `job` rows into the shared global catalog + per-user overlay.

    Runs DURING the Alembic upgrade while `job` still carries `user_id` + the per-user columns and
    the new `job_user_state` table already exists. Portable set-based SQL (SQLite dev + Postgres
    prod); idempotent (re-running never duplicates overlay rows or double-repoints FKs). Steps:
    canonical id per dedup_hash = MIN(id); one overlay row per legacy job → canonical; repoint
    application/notification_log FKs → canonical; fold location_is_us onto canonical; delete the
    non-canonical job rows; promote user-owned job_source rows to global (user_id NULL)."""

    # 1. One overlay row per legacy job row, pointing at that hash's canonical (MIN id) catalog
    #    row. NOT EXISTS guard makes a re-run a no-op (the unique (user_id, job_id) already holds).
    bind.execute(
        text(
            "INSERT INTO job_user_state "
            "(user_id, job_id, review_status, role_type_id, deterministic_score, "
            "deterministic_breakdown, ai_score, ai_explanation, ai_strengths, ai_concerns, "
            "ai_flags, scored_at, created_at, updated_at) "
            "SELECT j.user_id, "
            "(SELECT MIN(j2.id) FROM job j2 WHERE j2.dedup_hash = j.dedup_hash), "
            "j.review_status, j.role_type_id, j.deterministic_score, j.deterministic_breakdown, "
            "j.ai_score, j.ai_explanation, j.ai_strengths, j.ai_concerns, j.ai_flags, "
            "j.scored_at, j.discovered_at, j.updated_at "
            "FROM job j "
            "WHERE NOT EXISTS ("
            "  SELECT 1 FROM job_user_state jus "
            "  WHERE jus.user_id = j.user_id AND jus.job_id = "
            "    (SELECT MIN(j2.id) FROM job j2 WHERE j2.dedup_hash = j.dedup_hash)"
            ")"
        )
    )

    # 2. Fold location_is_us (a posting property) onto the canonical row: any non-null sibling,
    #    preferring a verified-US (True) value. ORDER BY ... LIMIT 1 is portable across both DBs
    #    (avoids Postgres's lack of MAX(boolean)).
    bind.execute(
        text(
            "UPDATE job SET location_is_us = ("
            "  SELECT j2.location_is_us FROM job j2 "
            "  WHERE j2.dedup_hash = job.dedup_hash AND j2.location_is_us IS NOT NULL "
            "  ORDER BY j2.location_is_us DESC LIMIT 1"
            ") "
            "WHERE job.id = (SELECT MIN(j3.id) FROM job j3 WHERE j3.dedup_hash = job.dedup_hash) "
            "AND EXISTS ("
            "  SELECT 1 FROM job j2 "
            "  WHERE j2.dedup_hash = job.dedup_hash AND j2.location_is_us IS NOT NULL"
            ")"
        )
    )

    # 3. Repoint child FKs to the canonical id BEFORE deleting non-canonical rows (map old
    #    job_id -> dedup_hash -> canonical). Idempotent: once collapsed the map is identity.
    for child in ("application", "notification_log"):
        bind.execute(
            text(
                f"UPDATE {child} SET job_id = ("
                f"  SELECT MIN(j2.id) FROM job j2 WHERE j2.dedup_hash = "
                f"    (SELECT j.dedup_hash FROM job j WHERE j.id = {child}.job_id)"
                f") "
                f"WHERE {child}.job_id IN (SELECT id FROM job)"
            )
        )

    # 4. Delete the non-canonical job rows (keep MIN id per dedup_hash). Idempotent no-op re-run.
    bind.execute(
        text(
            "DELETE FROM job WHERE id <> "
            "(SELECT MIN(j2.id) FROM job j2 WHERE j2.dedup_hash = job.dedup_hash)"
        )
    )

    # 5. Promote user-owned job_source rows to global (user_id NULL), deduping on (key,
    #    source_type): drop ones colliding with an existing global row, then keep MIN id among
    #    the remaining user-owned duplicates, then NULL the survivors. Idempotent once global.
    bind.execute(
        text(
            "DELETE FROM job_source WHERE user_id IS NOT NULL AND EXISTS ("
            "  SELECT 1 FROM job_source g "
            '  WHERE g.user_id IS NULL AND g."key" = job_source."key" '
            "    AND g.source_type = job_source.source_type"
            ")"
        )
    )
    bind.execute(
        text(
            "DELETE FROM job_source WHERE user_id IS NOT NULL AND id <> ("
            "  SELECT MIN(js2.id) FROM job_source js2 "
            '  WHERE js2.user_id IS NOT NULL AND js2."key" = job_source."key" '
            "    AND js2.source_type = job_source.source_type"
            ")"
        )
    )
    bind.execute(text("UPDATE job_source SET user_id = NULL WHERE user_id IS NOT NULL"))
