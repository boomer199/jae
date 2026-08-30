"""Discovery pipeline: collect active sources -> fetch -> stage RawJob -> normalize/filter
-> dedup -> enrich -> persist Job -> per-source stats -> finalize ImportRun.

The crawl is global (shared catalog): run_global_discovery has no user in scope at all --
every active JobSource is fetched, dedup is against the whole catalog's Job.dedup_hash set,
and persisted Jobs carry no user_id. Per-user deterministic/AI scoring and notification are
no longer part of discovery; they run later, per user, over the shared catalog (see
jae.jobs.overlay / JobUserState and the Phase 3+ scoring/notification modules).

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
runs a full call to run_global_discovery() on its own daemon thread. Each source commits
independently, so a mid-run failure on one source (fetch OR process) never loses the sources
that already completed.

Per-source process-phase cost is bounded so a single big single-company source (1000+ Workday/
Greenhouse postings) can't stall the run's tail: RawJob staging is one bulk_insert_mappings
call instead of one db.session.add() per item; RunDeduper's fuzzy pass caps how many reps of a
company block it compares each new candidate against (dedup._BLOCK_CAP — see dedup.py) instead
of scanning the whole, unboundedly-growing block; and enrichment only spends a network fetch on
the first _ENRICH_CAP description-less unique candidates per source (_split_for_enrichment) —
the rest persist with whatever description they already have.

Stale-job delisting: a source that stops returning a job it used to should make that job drop
out of the shared catalog (Job.is_active -> False) without a partial/stuck run ever wrongly
delisting everything. Two run-level accumulators, threaded through _process_fetched and built
up as sources complete, carry that safety: seen_hashes_this_run (every candidate dedup_hash any
successfully-fetched source returned this run) and succeeded_source_ids (sources whose fetch
+ normalize didn't blow up). _delist_stale_jobs then only flips is_active False for a job
when its OWNING source (job_source_id) is in succeeded_source_ids AND its hash is absent from
seen_hashes_this_run — so a source this run never reached, or one whose fetch/normalize
errored, can't touch jobs it owns, and a job any OTHER source still returns stays active
regardless of who originally owns it. Delisting is now catalog-global: it no longer looks at
any per-user triage state (that moved to JobUserState).
"""

import dataclasses
import time
from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select

from jae.core.models import ImportRun, ImportRunSource, Job, JobSource, RawJob
from jae.extensions import db
from jae.scraping import registry
from jae.scraping.base import DEFAULT_MAX_ITEMS, FetchOptions, RawJobData
from jae.scraping.dedup import RunDeduper
from jae.scraping.enrich import enrich_job_dict, needs_enrichment
from jae.scraping.normalize import keep, to_candidate

get_adapter = registry.get

# Enrichment fetches each thin job's apply page for an og:description. These are independent
# network reads (no DB), so they run concurrently; the pool caps how many are in flight.
_ENRICH_WORKERS = 8

# Source fetches are independent network reads too (one round-trip per source, no DB); fan
# them out so 500+ sources don't serialize on network latency. Bounded to stay a polite
# fan-out rather than a thundering herd against ATSes we don't control.
_FETCH_WORKERS = 12

# A single source can return hundreds of description-less unique jobs (Workday withholds
# descriptions from its list API; aggregators like Simplify often do too). Enriching every
# one of them serially fetches an apply page per job — on a 1000+-job source that stalls the
# run even with _ENRICH_WORKERS fan-out. Cap how many description-less jobs one source's
# _process_fetched will spend a network call enriching per run; the rest persist with
# whatever description they already have (possibly empty) and can pick up an og:description
# on a later run once this source's most-recent postings are already enriched.
_ENRICH_CAP = 60

# SQLite (and other backends) cap how many bound parameters a single statement can carry
# (SQLite's default SQLITE_MAX_VARIABLE_NUMBER is 32766) — comfortably above one source's own
# batch (DEFAULT_MAX_ITEMS=1500) but not above a whole run's accumulated hash set once 500+
# sources are in play. Every `.in_()`/`.notin_()` built from a run- or source-scale collection
# chunks through this to stay well under that ceiling regardless of backend.
_SQL_IN_CHUNK = 500


def _chunked[T](items: Iterable[T], size: int = _SQL_IN_CHUNK) -> Iterator[list[T]]:
    chunk: list[T] = []
    for item in items:
        chunk.append(item)
        if len(chunk) == size:
            yield chunk
            chunk = []
    if chunk:
        yield chunk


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


def _collect_sources() -> list[JobSource]:
    """Every active JobSource, catalog-wide — discovery has no user in scope anymore."""
    return (
        db.session.query(JobSource)
        .filter(JobSource.is_active.is_(True))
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


def run_global_discovery(*, progress: dict[str, Any] | None = None) -> int:
    """Run one global discovery crawl over every active JobSource and persist into the shared
    catalog. Not scoped to any user — per-user scoring/notification happen separately, later,
    over the resulting catalog rows."""
    run = ImportRun(status="running")
    db.session.add(run)
    db.session.commit()

    sources = _collect_sources()
    sources_by_id = {source.id: source for source in sources}
    total = len(sources)
    if progress is not None:
        progress.update({"done": 0, "total": total, "stage": "fetching"})

    seen_hashes = {h for (h,) in db.session.query(Job.dedup_hash).all()}
    deduper = RunDeduper(seen_hashes)

    # Run-level delisting accumulators — see the module docstring's "Stale-job delisting"
    # section. run_started_at stamps every last_seen_at touch this run with one consistent
    # timestamp rather than a slightly-different now() per source.
    run_started_at = datetime.now(UTC)
    seen_hashes_this_run: set[str] = set()
    succeeded_source_ids: set[int] = set()

    # Snapshot every source's plain data on the main thread before any worker thread starts.
    to_fetch = [_snapshot_and_opts(source) for source in sources]

    done = 0
    with ThreadPoolExecutor(max_workers=_FETCH_WORKERS) as pool:
        futures = [pool.submit(_fetch_source, snapshot, opts) for snapshot, opts in to_fetch]
        for future in as_completed(futures):
            source_id, raw_items, error_message = future.result()
            _process_fetched(
                run,
                sources_by_id[source_id],
                raw_items,
                error_message,
                deduper,
                run_started_at,
                seen_hashes_this_run,
                succeeded_source_ids,
            )
            done += 1
            if progress is not None:
                progress.update({"done": done, "total": total, "stage": "processing"})

    _delist_stale_jobs(succeeded_source_ids, seen_hashes_this_run)

    run.status = "done"
    run.finished_at = datetime.now(UTC)
    db.session.commit()
    # Keep the write-only RawJob staging table bounded: prune payloads older than the retention
    # window each run, so the raw scrape audit trail can't grow the DB without limit.
    _prune_old_raw_jobs()
    if progress is not None:
        progress.update({"done": total, "total": total, "stage": "done"})
    return run.id


# How many days of raw scrape payloads to keep in the RawJob staging table for debugging. RawJob
# is write-only (nothing reads it after normalization into Job), so anything older is pure disk.
RAW_JOB_RETENTION_DAYS = 3


def _prune_old_raw_jobs() -> int:
    """Delete staged RawJob rows whose import run started more than RAW_JOB_RETENTION_DAYS ago,
    keeping the staging table to the last few days for debugging. Returns the number deleted.
    Uses a naive UTC cutoff so the comparison matches the tz-stripped values SQLite stores."""
    cutoff = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=RAW_JOB_RETENTION_DAYS)
    old_runs = select(ImportRun.id).where(ImportRun.started_at < cutoff)
    deleted = (
        db.session.query(RawJob)
        .filter(RawJob.import_run_id.in_(old_runs))
        .delete(synchronize_session=False)
    )
    db.session.commit()
    return int(deleted)


def _delist_stale_jobs(succeeded_source_ids: set[int], seen_hashes_this_run: set[str]) -> None:
    """End-of-run safety gate: flips is_active False only for a job whose OWNING source
    (job_source_id) succeeded this run AND whose dedup_hash no source returned this run. A
    partial/stuck run that only reached a handful of sources leaves every other source's jobs
    untouched (their job_source_id is absent from succeeded_source_ids); a job any OTHER
    source still returns this run stays active (its hash is in seen_hashes_this_run,
    independent of who owns it). This is catalog-global — it no longer looks at any per-user
    triage state (that moved to JobUserState).

    seen_hashes_this_run can run into the hundreds of thousands across a 500+-source run, so
    it's never embedded in a SQL IN/NOT IN clause (SQLite's bound-parameter ceiling): the
    candidate set is pulled with a plain SELECT (bounded by how many active jobs succeeded
    sources own) and the run's hash set is excluded in Python instead.
    """
    if not succeeded_source_ids:
        return
    candidates: list[tuple[int, str]] = []
    for source_id_chunk in _chunked(succeeded_source_ids):
        rows = (
            db.session.query(Job.id, Job.dedup_hash)
            .filter(
                Job.is_active.is_(True),
                Job.job_source_id.in_(source_id_chunk),
            )
            .all()
        )
        candidates.extend((job_id, dedup_hash) for job_id, dedup_hash in rows)
    stale_ids = [
        job_id for job_id, dedup_hash in candidates if dedup_hash not in seen_hashes_this_run
    ]
    if not stale_ids:
        return
    for id_chunk in _chunked(stale_ids):
        db.session.query(Job).filter(Job.id.in_(id_chunk)).update(
            {"is_active": False}, synchronize_session=False
        )
    db.session.commit()


def _split_for_enrichment(
    unique: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Split *unique* into (to_enrich, passthrough): the first _ENRICH_CAP candidates that
    actually need a network fetch (see enrich.needs_enrichment) go to to_enrich; everything
    else -- candidates with a real description already, and description-less candidates past
    the cap -- goes to passthrough untouched."""
    to_enrich: list[dict[str, Any]] = []
    passthrough: list[dict[str, Any]] = []
    for cand in unique:
        if len(to_enrich) < _ENRICH_CAP and needs_enrichment(cand):
            to_enrich.append(cand)
        else:
            passthrough.append(cand)
    return to_enrich, passthrough


def _process_fetched(
    run: ImportRun,
    source: JobSource,
    raw_items: list[RawJobData] | None,
    error_message: str | None,
    deduper: RunDeduper,
    run_started_at: datetime,
    seen_hashes_this_run: set[str],
    succeeded_source_ids: set[int],
) -> None:
    """Runs on the main thread once this source's fetch has completed: stage RawJobs,
    normalize/filter, dedup (RunDeduper stays serial — one source at a time here), enrich,
    persist Jobs, write the per-source stat row, set last_run_at/last_status, and commit.

    A fetch failure (error_message set) skips straight to an error stat row and never touches
    seen_hashes_this_run/succeeded_source_ids — an errored source can't keep its own jobs
    alive nor anyone else's. On success, candidates are normalized and folded into both
    accumulators FIRST, before any DB write: a later failure in this same try block (DB,
    enrich) rolls back the transaction but can't undo those in-memory set updates, so the
    delist gate still sees accurately what this source's fetch actually returned even if
    persisting it blew up. A normalize failure (to_candidate/keep raising) skips both
    accumulators entirely, same as a fetch error — its candidates were never established.
    Either way, one source's failure never stops the others — matching the original
    per-source isolation; a process-phase failure rolls back and records its own error row.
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
        candidates = [to_candidate(item) for item in raw_items if keep(item)]
        candidate_hashes = {c["dedup_hash"] for c in candidates}
        succeeded_source_ids.add(source.id)
        seen_hashes_this_run.update(candidate_hashes)

        # One bulk insert instead of one db.session.add() per item: a 1000+-job source used to
        # mean 1000+ individual ORM inserts here just to stage the raw payloads.
        db.session.bulk_insert_mappings(
            RawJob,
            [
                {
                    "import_run_id": run.id,
                    "source_key": item.source_key,
                    "payload": dataclasses.asdict(item),
                    "processed": True,
                }
                for item in raw_items
            ],
        )

        unique = deduper.add_source_batch(candidates)

        # Jobs already in the catalog (from a prior run, or persisted earlier this run by
        # another source) that this source re-returned aren't re-persisted by the deduper --
        # bump their last_seen_at (and reactivate, in case a previous run had delisted them)
        # so they don't look stale to _delist_stale_jobs. Chunked: one source's own batch can
        # already approach DEFAULT_MAX_ITEMS, close enough to some backends' bound-parameter
        # ceilings to be worth staying under deliberately (see _SQL_IN_CHUNK).
        for hash_chunk in _chunked(candidate_hashes):
            db.session.query(Job).filter(Job.dedup_hash.in_(hash_chunk)).update(
                {"last_seen_at": run_started_at, "is_active": True}, synchronize_session=False
            )

        # Enrich concurrently (network-only), then persist serially on this thread. Only the
        # first _ENRICH_CAP description-less candidates get a network fetch (see _ENRICH_CAP);
        # the rest pass through unchanged so a big description-less source can't stall the run.
        to_enrich, passthrough = _split_for_enrichment(unique)
        if to_enrich:
            with ThreadPoolExecutor(max_workers=min(_ENRICH_WORKERS, len(to_enrich))) as pool:
                enriched_all = list(pool.map(enrich_job_dict, to_enrich)) + passthrough
        else:
            enriched_all = passthrough
        for enriched in enriched_all:
            db.session.add(
                Job(
                    **enriched,
                    job_source_id=source.id,
                    is_active=True,
                    last_seen_at=run_started_at,
                )
            )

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
