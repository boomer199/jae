"""Discovery pipeline: collect active sources -> fetch -> stage RawJob -> normalize/filter
-> dedup -> enrich -> persist Job -> per-source stats -> finalize ImportRun -> deterministic
scoring pass over the run's newly discovered jobs.

Fetch is fanned out, DB writes are not. adapter.fetch() calls are network-bound, so they now
run concurrently across a bounded thread pool (_FETCH_WORKERS) instead of serializing one
source at a time — with 500+ sources, sequential network fetches were the bottleneck. Each
worker gets a plain-data _SourceSnapshot, never the live ORM JobSource: touching an
expired/lazy attribute on a shared SQLAlchemy Session from a worker thread would lazy-load
and race the main thread's own session use (the Phase-3 cross-thread-ORM lesson). Every DB
write still happens on the calling thread, one source at a time, as fetches complete
(concurrent.futures.as_completed drives the process phase serially) — SQLAlchemy sessions
(SQLite's in particular) aren't safe to share across threads, and RunDeduper's cross-source
dedup state must stay single-threaded too. Enrichment is the other fan-out, unchanged: it's
pure network I/O with no DB or session access (dict in, dict out), so its per-job page
fetches ARE fanned out across their own bounded thread pool — otherwise an aggregator that
returns hundreds of description-less jobs (Simplify) would freeze the run on serial fetches.
The enriched dicts come back to this thread for the actual Job inserts. background.py already
runs a full call to run_discovery() on its own daemon thread. Each source commits
independently, so a mid-run failure on one source (fetch OR process) never loses the sources
that already completed. The Phase 3 deterministic scoring pass at the end is free/local (no
paid call) and best-effort: it never fails the run, matching the Phase 2 lesson that a
downstream step's failure shouldn't lose an otherwise-successful import.
"""

import dataclasses
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from typing import Any

from jae.core.models import ImportRun, ImportRunSource, Job, JobSource, RawJob
from jae.extensions import db
from jae.scraping import registry
from jae.scraping.base import DEFAULT_MAX_ITEMS, FetchOptions, RawJobData
from jae.scraping.dedup import RunDeduper
from jae.scraping.enrich import enrich_job_dict
from jae.scraping.normalize import keep, to_candidate

get_adapter = registry.get

# Enrichment fetches each thin job's apply page for an og:description. These are independent
# network reads (no DB), so they run concurrently; the pool caps how many are in flight.
_ENRICH_WORKERS = 8

# Source fetches are independent network reads too (one round-trip per source, no DB); fan
# them out so 500+ sources don't serialize on network latency. Bounded to stay a polite
# fan-out rather than a thundering herd against ATSes we don't control.
_FETCH_WORKERS = 12


@dataclasses.dataclass(frozen=True)
class _SourceSnapshot:
    """Plain-data stand-in for a JobSource, handed to adapter.fetch() from a worker thread.

    Adapters only ever read source.key / source.config (see scraping/adapters/*.py), so this
    snapshot exposes exactly those plus id/source_type — adapter.fetch(snapshot, opts) works
    unchanged. Built on the main thread from an already-loaded JobSource *before* the fetch
    pool is created; workers never touch the ORM or db.session.
    """

    id: int
    key: str
    source_type: str
    config: dict[str, Any]


def _collect_sources(user_id: int) -> list[JobSource]:
    return (
        db.session.query(JobSource)
        .filter(JobSource.is_active.is_(True))
        .filter((JobSource.user_id.is_(None)) | (JobSource.user_id == user_id))
        .order_by(JobSource.id)
        .all()
    )


def _snapshot_and_opts(source: JobSource) -> tuple[_SourceSnapshot, FetchOptions]:
    """Runs on the main thread: reads the live JobSource once and freezes what a fetch needs."""
    try:
        max_items = int(source.config.get("max_items") or DEFAULT_MAX_ITEMS)
    except (TypeError, ValueError):
        max_items = DEFAULT_MAX_ITEMS
    opts = FetchOptions(max_items=max(1, max_items))
    snapshot = _SourceSnapshot(
        id=source.id,
        key=source.key,
        source_type=source.source_type,
        config=dict(source.config or {}),
    )
    return snapshot, opts


def _fetch_source(
    snapshot: _SourceSnapshot, opts: FetchOptions
) -> tuple[int, list[RawJobData] | None, str | None]:
    """Runs on a worker thread: snapshot in, plain data out — no ORM, no db.session. Never
    raises: an adapter failure becomes an (id, None, message) result so one bad source can't
    kill the pool or the sources fetching alongside it."""
    try:
        adapter = get_adapter(snapshot.source_type)
        return (snapshot.id, adapter.fetch(snapshot, opts), None)
    except Exception as exc:
        return (snapshot.id, None, str(exc)[:2000])


def run_discovery(user_id: int, *, progress: dict[str, Any] | None = None) -> int:
    run = ImportRun(user_id=user_id, status="running")
    db.session.add(run)
    db.session.commit()

    sources = _collect_sources(user_id)
    sources_by_id = {source.id: source for source in sources}
    total = len(sources)
    if progress is not None:
        progress.update({"done": 0, "total": total, "stage": "fetching"})

    seen_hashes = {
        h for (h,) in db.session.query(Job.dedup_hash).filter(Job.user_id == user_id).all()
    }
    deduper = RunDeduper(seen_hashes)

    # Snapshot every source's plain data on the main thread before any worker thread starts.
    to_fetch = [_snapshot_and_opts(source) for source in sources]

    done = 0
    with ThreadPoolExecutor(max_workers=_FETCH_WORKERS) as pool:
        futures = [pool.submit(_fetch_source, snapshot, opts) for snapshot, opts in to_fetch]
        for future in as_completed(futures):
            source_id, raw_items, error_message = future.result()
            _process_fetched(
                run, sources_by_id[source_id], user_id, raw_items, error_message, deduper
            )
            done += 1
            if progress is not None:
                progress.update({"done": done, "total": total, "stage": "processing"})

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


def _process_fetched(
    run: ImportRun,
    source: JobSource,
    user_id: int,
    raw_items: list[RawJobData] | None,
    error_message: str | None,
    deduper: RunDeduper,
) -> None:
    """Runs on the main thread once this source's fetch has completed: stage RawJobs,
    normalize/filter, dedup (RunDeduper stays serial — one source at a time here), enrich,
    persist Jobs, write the per-source stat row, set last_run_at/last_status, and commit.

    A fetch failure (error_message set) skips straight to an error stat row. A process-phase
    failure (DB, normalize, enrich) rolls back and records its own error row. Either way, one
    source's failure never stops the others — matching the original per-source isolation.
    """
    if error_message is not None:
        db.session.add(
            ImportRunSource(
                import_run_id=run.id,
                job_source_id=source.id,
                errors=1,
                error_detail=error_message,
            )
        )
        source.last_run_at = datetime.now(UTC)
        source.last_status = "error"
        db.session.commit()
        return

    assert raw_items is not None  # error_message is None iff _fetch_source returned items
    start = time.monotonic()
    try:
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
