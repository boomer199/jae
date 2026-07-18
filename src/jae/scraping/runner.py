"""Discovery pipeline: collect active sources -> fetch -> stage RawJob -> normalize/filter
-> dedup -> enrich -> persist Job -> per-source stats -> finalize ImportRun.

Sequential-persist by design: every DB write happens on the calling thread. SQLAlchemy
sessions (SQLite's in particular) aren't safe to share across threads, so rather than fan
adapter.fetch() calls out to a worker pool and hand results back to the main thread, Phase 2
processes one source at a time end-to-end. background.py already runs a full call to
run_discovery() on its own daemon thread, which is enough concurrency for one user's manual
"Run discovery" click; a bounded parallel-fetch pool is a Phase 5 upgrade if run latency
becomes a problem. Each source commits independently, so a mid-run failure on one source
never loses the sources that already completed.
"""

import dataclasses
import time
from datetime import UTC, datetime
from typing import Any

from jae.core.models import ImportRun, ImportRunSource, Job, JobSource, RawJob
from jae.extensions import db
from jae.scraping import registry
from jae.scraping.base import FetchOptions
from jae.scraping.dedup import dedupe
from jae.scraping.enrich import enrich_job_dict
from jae.scraping.normalize import keep, to_candidate

get_adapter = registry.get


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

    for i, source in enumerate(sources):
        _run_one_source(run, source, user_id, seen_hashes)
        if progress is not None:
            progress.update({"done": i + 1, "total": total, "stage": "processing"})

    run.status = "done"
    run.finished_at = datetime.now(UTC)
    db.session.commit()
    if progress is not None:
        progress.update({"done": total, "total": total, "stage": "done"})
    return run.id


def _run_one_source(run: ImportRun, source: JobSource, user_id: int, seen_hashes: set[str]) -> None:
    start = time.monotonic()
    try:
        adapter = get_adapter(source.source_type)
        raw_items = adapter.fetch(source, FetchOptions())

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
        unique = dedupe(candidates, seen_hashes)

        for cand in unique:
            enriched = enrich_job_dict(cand)
            db.session.add(Job(**enriched))
            seen_hashes.add(enriched["dedup_hash"])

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
