"""Discovery pipeline: collect active sources -> fetch -> stage RawJob -> normalize/filter
-> dedup -> enrich -> persist Job -> per-source stats -> finalize ImportRun -> deterministic
scoring pass over the run's newly discovered jobs.

Sequential-persist by design: every DB write happens on the calling thread. SQLAlchemy
sessions (SQLite's in particular) aren't safe to share across threads, so rather than fan
adapter.fetch() calls out to a worker pool and hand results back to the main thread, Phase 2
processes one source at a time end-to-end. Enrichment is the one exception: it is pure
network I/O with no DB or session access (dict in, dict out), so its per-job page fetches
ARE fanned out across a bounded thread pool — otherwise an aggregator that returns hundreds
of description-less jobs (Simplify) would freeze the run on serial fetches. The enriched
dicts come back to this thread for the actual Job inserts. background.py already runs a full
call to run_discovery() on its own daemon thread. Each source commits independently, so a
mid-run failure on one source never loses the sources that already completed. The Phase 3
deterministic scoring pass at the end is free/local (no paid call) and best-effort: it never
fails the run, matching the Phase 2 lesson that a downstream step's failure shouldn't lose an
otherwise-successful import.
"""

import dataclasses
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any

from jae.core.models import ImportRun, ImportRunSource, Job, JobSource, RawJob
from jae.extensions import db
from jae.scraping import registry
from jae.scraping.base import DEFAULT_MAX_ITEMS, FetchOptions
from jae.scraping.dedup import RunDeduper
from jae.scraping.enrich import enrich_job_dict
from jae.scraping.normalize import keep, to_candidate

get_adapter = registry.get

# Enrichment fetches each thin job's apply page for an og:description. These are independent
# network reads (no DB), so they run concurrently; the pool caps how many are in flight.
_ENRICH_WORKERS = 8


def _collect_sources(user_id: int) -> list[JobSource]:
    return (
        db.session.query(JobSource)
        .filter(JobSource.is_active.is_(True))
        .filter((JobSource.user_id.is_(None)) | (JobSource.user_id == user_id))
        .order_by(JobSource.id)
        .all()
    )


def run_discovery(user_id: int, *, progress: dict[str, Any] | None = None) -> int:
    run = ImportRun(user_id=user_id, status="running")
    db.session.add(run)
    db.session.commit()

    sources = _collect_sources(user_id)
    total = len(sources)
    if progress is not None:
        progress.update({"done": 0, "total": total, "stage": "fetching"})

    seen_hashes = {
        h for (h,) in db.session.query(Job.dedup_hash).filter(Job.user_id == user_id).all()
    }
    deduper = RunDeduper(seen_hashes)

    for i, source in enumerate(sources):
        _run_one_source(run, source, user_id, deduper)
        if progress is not None:
            progress.update({"done": i + 1, "total": total, "stage": "processing"})

    run.status = "done"
    run.finished_at = datetime.now(UTC)
    db.session.commit()
    _score_new_jobs(user_id)
    if progress is not None:
        progress.update({"done": total, "total": total, "stage": "done"})
    return run.id


def _score_new_jobs(user_id: int) -> None:
    """Run the free deterministic pass over this user's newly discovered jobs. Best-effort: a
    scoring failure is logged, never fails the discovery run (import is local to dodge a
    scraping<->scoring import cycle)."""
    import structlog

    from jae.scoring import deterministic

    try:
        deterministic.score_user_jobs(user_id, only_unscored=True)
    except Exception:
        structlog.get_logger("jae.scraping").warning(
            "deterministic_scoring_error", user_id=user_id, exc_info=True
        )


def _run_one_source(run: ImportRun, source: JobSource, user_id: int, deduper: RunDeduper) -> None:
    start = time.monotonic()
    try:
        adapter = get_adapter(source.source_type)
        try:
            max_items = int(source.config.get("max_items") or DEFAULT_MAX_ITEMS)
        except (TypeError, ValueError):
            max_items = DEFAULT_MAX_ITEMS
        opts = FetchOptions(max_items=max(1, max_items))
        raw_items = adapter.fetch(source, opts)

        for item in raw_items:
            db.session.add(
                RawJob(
                    import_run_id=run.id,
                    source_key=item.source_key,
                    payload=dataclasses.asdict(item),
                    processed=True,
                )
            )

        candidates = [to_candidate(item, user_id) for item in raw_items if keep(item)]
        unique = deduper.add_source_batch(candidates)

        # Enrich concurrently (network-only), then persist serially on this thread.
        if unique:
            with ThreadPoolExecutor(max_workers=min(_ENRICH_WORKERS, len(unique))) as pool:
                enriched_all = list(pool.map(enrich_job_dict, unique))
        else:
            enriched_all = []
        for enriched in enriched_all:
            db.session.add(Job(**enriched))

        db.session.add(
            ImportRunSource(
                import_run_id=run.id,
                job_source_id=source.id,
                fetched=len(raw_items),
                added=len(unique),
                duplicates=len(candidates) - len(unique),
                duration_ms=int((time.monotonic() - start) * 1000),
            )
        )
        source.last_run_at = datetime.now(UTC)
        source.last_status = "ok" if raw_items else "partial"
        db.session.commit()
    except Exception as exc:
        db.session.rollback()
        db.session.add(
            ImportRunSource(
                import_run_id=run.id,
                job_source_id=source.id,
                errors=1,
                error_detail=str(exc)[:2000],
                duration_ms=int((time.monotonic() - start) * 1000),
            )
        )
        source.last_run_at = datetime.now(UTC)
        source.last_status = "error"
        db.session.commit()
