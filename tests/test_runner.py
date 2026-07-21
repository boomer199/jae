"""Tests for the discovery runner: staging -> normalize/filter -> dedup -> enrich -> persist
-> stale-job delisting, fully offline via a fake adapter (no network)."""

from typing import Any

from flask import Flask

from jae.extensions import db


def test_run_discovery_stages_and_persists(app: Flask, monkeypatch: Any) -> None:
    from jae.core.models import ImportRun, ImportRunSource, Job, JobSource, RawJob, User
    from jae.scraping import runner
    from jae.scraping.base import RawJobData, SourceAdapter

    class FakeAdapter(SourceAdapter):
        source_type = "greenhouse"

        def fetch(self, source: Any, opts: Any) -> list[RawJobData]:
            return [
                RawJobData(
                    company="Acme",
                    title="SWE Intern",
                    location="SF",
                    apply_url="https://acme/1",
                    source_key="greenhouse",
                    description="x" * 200,
                ),
                RawJobData(
                    company="Acme",
                    title="Senior Engineer",
                    location="SF",
                    apply_url="u",
                    source_key="greenhouse",
                ),  # not an intern role, but discovery stores everything structurally valid
            ]

        def health_check(self, source: Any) -> bool:
            return True

    monkeypatch.setattr(runner, "get_adapter", lambda st: FakeAdapter())
    monkeypatch.setattr("jae.scraping.enrich.get_text", lambda *a, **k: "")

    with app.app_context():
        u = User(email="a@example.com", password_hash="x", display_name="A")
        db.session.add(u)
        db.session.flush()
        db.session.add(JobSource(key="acme", source_type="greenhouse", config={"slug": "acme"}))
        db.session.commit()

        run_id = runner.run_discovery(u.id)

        run = db.session.get(ImportRun, run_id)
        assert run is not None
        assert run.status == "done" and run.user_id == u.id
        jobs = db.session.query(Job).filter_by(user_id=u.id).all()
        titles = {j.title for j in jobs}
        assert len(jobs) == 2 and titles == {"SWE Intern", "Senior Engineer"}
        assert db.session.query(RawJob).filter_by(import_run_id=run_id).count() == 2
        stat = db.session.query(ImportRunSource).filter_by(import_run_id=run_id).one()
        assert stat.fetched == 2 and stat.added == 2

        # Phase 3: the run's tail scores every newly discovered job deterministically.
        for job in jobs:
            assert job.deterministic_score is not None
            assert 0 <= job.deterministic_score <= 100
            assert job.deterministic_breakdown is not None
            # 9 dims + the top-level "_gate" entry (no required dims on the default profile).
            assert len(job.deterministic_breakdown) == 10


def test_run_discovery_survives_a_deterministic_scoring_failure(
    app: Flask, monkeypatch: Any
) -> None:
    """A scoring bug must never take down an otherwise-successful discovery run."""
    from jae.core.models import ImportRun, JobSource, User
    from jae.scoring import deterministic
    from jae.scraping import runner
    from jae.scraping.base import RawJobData, SourceAdapter

    class FakeAdapter(SourceAdapter):
        source_type = "greenhouse"

        def fetch(self, source: Any, opts: Any) -> list[RawJobData]:
            return [
                RawJobData(
                    company="Acme",
                    title="SWE Intern",
                    location="SF",
                    apply_url="https://acme/1",
                    source_key="greenhouse",
                )
            ]

        def health_check(self, source: Any) -> bool:
            return True

    def boom(user_id: int, *, only_unscored: bool = False) -> int:
        raise RuntimeError("scoring exploded")

    monkeypatch.setattr(runner, "get_adapter", lambda st: FakeAdapter())
    monkeypatch.setattr("jae.scraping.enrich.get_text", lambda *a, **k: "")
    monkeypatch.setattr(deterministic, "score_user_jobs", boom)

    with app.app_context():
        u = User(email="e@example.com", password_hash="x", display_name="E")
        db.session.add(u)
        db.session.flush()
        db.session.add(JobSource(key="acme", source_type="greenhouse", config={"slug": "acme"}))
        db.session.commit()

        run_id = runner.run_discovery(u.id)

        run = db.session.get(ImportRun, run_id)
        assert run is not None
        assert run.status == "done"


def test_second_run_dedupes_against_existing(app: Flask, monkeypatch: Any) -> None:
    from jae.core.models import Job, JobSource, User
    from jae.scraping import runner
    from jae.scraping.base import RawJobData, SourceAdapter

    class FakeAdapter(SourceAdapter):
        source_type = "greenhouse"

        def fetch(self, source: Any, opts: Any) -> list[RawJobData]:
            return [
                RawJobData(
                    company="Acme",
                    title="SWE Intern",
                    location="SF",
                    apply_url="https://acme/1",
                    source_key="greenhouse",
                    description="x" * 200,
                )
            ]

        def health_check(self, source: Any) -> bool:
            return True

    monkeypatch.setattr(runner, "get_adapter", lambda st: FakeAdapter())
    monkeypatch.setattr("jae.scraping.enrich.get_text", lambda *a, **k: "")
    with app.app_context():
        u = User(email="b@example.com", password_hash="x", display_name="B")
        db.session.add(u)
        db.session.flush()
        db.session.add(JobSource(key="acme", source_type="greenhouse", config={"slug": "acme"}))
        db.session.commit()
        runner.run_discovery(u.id)
        runner.run_discovery(u.id)
        assert db.session.query(Job).filter_by(user_id=u.id).count() == 1  # no duplicate


def test_max_items_per_source_config_override_and_fallback(app: Flask, monkeypatch: Any) -> None:
    """A source's config can override the firehose cap; missing/garbage values fall back to
    DEFAULT_MAX_ITEMS rather than truncating silently or raising.

    Fetches now run concurrently across sources, so results are captured keyed by source
    (rather than an ordered list) — the assertion is order-independent by construction."""
    from jae.core.models import JobSource, User
    from jae.scraping import runner
    from jae.scraping.base import DEFAULT_MAX_ITEMS, RawJobData, SourceAdapter

    captured_max_items: dict[str, int] = {}

    class FakeAdapter(SourceAdapter):
        source_type = "greenhouse"

        def fetch(self, source: Any, opts: Any) -> list[RawJobData]:
            captured_max_items[source.key] = opts.max_items
            return []

        def health_check(self, source: Any) -> bool:
            return True

    monkeypatch.setattr(runner, "get_adapter", lambda st: FakeAdapter())

    with app.app_context():
        u = User(email="c@example.com", password_hash="x", display_name="C")
        db.session.add(u)
        db.session.flush()
        db.session.add(
            JobSource(
                key="s-override",
                source_type="greenhouse",
                config={"slug": "s-override", "max_items": 50},
            )
        )
        db.session.add(
            JobSource(key="s-default", source_type="greenhouse", config={"slug": "s-default"})
        )
        db.session.add(
            JobSource(
                key="s-garbage",
                source_type="greenhouse",
                config={"slug": "s-garbage", "max_items": "lots"},
            )
        )
        db.session.commit()

        runner.run_discovery(u.id)

        assert captured_max_items == {
            "s-override": 50,
            "s-default": DEFAULT_MAX_ITEMS,
            "s-garbage": DEFAULT_MAX_ITEMS,
        }


def test_run_discovery_fetches_multiple_sources_concurrently(app: Flask, monkeypatch: Any) -> None:
    """Each source's jobs persist regardless of which order fetches complete in.

    Companies/titles/descriptions are all distinct across sources on purpose — this test is
    about the fetch/process plumbing, not dedup, so nothing here should trip the fuzzy-dedup
    gates (see test_dedup_spans_concurrently_fetched_sources for that behavior)."""
    from jae.core.models import ImportRunSource, Job, JobSource, User
    from jae.scraping import runner
    from jae.scraping.base import RawJobData, SourceAdapter

    companies = [
        "Acme Corp", "Globex Inc", "Initech LLC", "Umbrella Corp",
        "Stark Industries", "Wayne Enterprises", "Wonka Chocolate", "Cyberdyne Systems",
    ]  # fmt: skip

    class FakeAdapter(SourceAdapter):
        source_type = "greenhouse"

        def fetch(self, source: Any, opts: Any) -> list[RawJobData]:
            idx = int(source.key.removeprefix("s"))
            return [
                RawJobData(
                    company=companies[idx],
                    title=f"Engineer {idx}",
                    location="Remote",
                    apply_url=f"https://{source.key}/1",
                    source_key="greenhouse",
                    description=f"role {idx} " + "x" * 200,
                )
            ]

        def health_check(self, source: Any) -> bool:
            return True

    monkeypatch.setattr(runner, "get_adapter", lambda st: FakeAdapter())
    monkeypatch.setattr("jae.scraping.enrich.get_text", lambda *a, **k: "")

    with app.app_context():
        u = User(email="d@example.com", password_hash="x", display_name="D")
        db.session.add(u)
        db.session.flush()
        keys = [f"s{i}" for i in range(len(companies))]
        for key in keys:
            db.session.add(JobSource(key=key, source_type="greenhouse", config={"slug": key}))
        db.session.commit()

        run_id = runner.run_discovery(u.id)

        jobs = db.session.query(Job).filter_by(user_id=u.id).all()
        persisted_companies = {j.company for j in jobs}
        assert len(jobs) == len(keys)
        assert persisted_companies == set(companies)
        stats = db.session.query(ImportRunSource).filter_by(import_run_id=run_id).all()
        assert len(stats) == len(keys)
        assert all(s.errors == 0 and s.added == 1 for s in stats)


def test_run_discovery_isolates_a_fetch_error_per_source(app: Flask, monkeypatch: Any) -> None:
    """A source whose fetch raises is recorded as an ImportRunSource error and does not stop
    the other sources from being fetched, processed, and persisted."""
    from jae.core.models import ImportRun, ImportRunSource, Job, JobSource, User
    from jae.scraping import runner
    from jae.scraping.base import RawJobData, SourceAdapter

    class GoodAdapter(SourceAdapter):
        source_type = "greenhouse"

        def fetch(self, source: Any, opts: Any) -> list[RawJobData]:
            return [
                RawJobData(
                    company="Good Co",
                    title="Engineer",
                    location="Remote",
                    apply_url="https://good/1",
                    source_key="greenhouse",
                    description="x" * 200,
                )
            ]

        def health_check(self, source: Any) -> bool:
            return True

    class BoomAdapter(SourceAdapter):
        source_type = "lever"

        def fetch(self, source: Any, opts: Any) -> list[RawJobData]:
            raise RuntimeError("network exploded")

        def health_check(self, source: Any) -> bool:
            return True

    adapters = {"greenhouse": GoodAdapter(), "lever": BoomAdapter()}
    monkeypatch.setattr(runner, "get_adapter", lambda st: adapters[st])
    monkeypatch.setattr("jae.scraping.enrich.get_text", lambda *a, **k: "")

    with app.app_context():
        u = User(email="f@example.com", password_hash="x", display_name="F")
        db.session.add(u)
        db.session.flush()
        db.session.add(JobSource(key="good", source_type="greenhouse", config={}))
        db.session.add(JobSource(key="bad", source_type="lever", config={}))
        db.session.commit()

        run_id = runner.run_discovery(u.id)

        run = db.session.get(ImportRun, run_id)
        assert run is not None
        assert run.status == "done"

        jobs = db.session.query(Job).filter_by(user_id=u.id).all()
        assert len(jobs) == 1 and jobs[0].title == "Engineer"

        stats = db.session.query(ImportRunSource).filter_by(import_run_id=run_id).all()
        assert len(stats) == 2
        error_stats = [s for s in stats if s.errors]
        ok_stats = [s for s in stats if not s.errors]
        assert len(error_stats) == 1 and len(ok_stats) == 1
        assert error_stats[0].error_detail is not None
        assert "network exploded" in error_stats[0].error_detail
        assert ok_stats[0].added == 1

        bad_source = db.session.query(JobSource).filter_by(key="bad").one()
        good_source = db.session.query(JobSource).filter_by(key="good").one()
        assert bad_source.last_status == "error"
        assert good_source.last_status == "ok"


def test_dedup_spans_concurrently_fetched_sources(app: Flask, monkeypatch: Any) -> None:
    """An identical job (same company/title/location) returned by two different sources
    still dedupes down to a single persisted Job, even though the sources' fetches now run
    on different worker threads — RunDeduper's cross-source state lives on the main thread."""
    from jae.core.models import Job, JobSource, User
    from jae.scraping import runner
    from jae.scraping.base import RawJobData, SourceAdapter

    class DupAdapter(SourceAdapter):
        source_type = "greenhouse"

        def fetch(self, source: Any, opts: Any) -> list[RawJobData]:
            return [
                RawJobData(
                    company="Acme",
                    title="SWE Intern",
                    location="SF",
                    apply_url=f"https://acme/{source.key}",
                    source_key="greenhouse",
                    description="x" * 200,
                )
            ]

        def health_check(self, source: Any) -> bool:
            return True

    monkeypatch.setattr(runner, "get_adapter", lambda st: DupAdapter())
    monkeypatch.setattr("jae.scraping.enrich.get_text", lambda *a, **k: "")

    with app.app_context():
        u = User(email="g@example.com", password_hash="x", display_name="G")
        db.session.add(u)
        db.session.flush()
        db.session.add(JobSource(key="board-a", source_type="greenhouse", config={}))
        db.session.add(JobSource(key="board-b", source_type="greenhouse", config={}))
        db.session.commit()

        runner.run_discovery(u.id)

        jobs = db.session.query(Job).filter_by(user_id=u.id).all()
        assert len(jobs) == 1


def test_fetch_receives_a_plain_snapshot_not_a_live_jobsource(app: Flask, monkeypatch: Any) -> None:
    """The object handed to adapter.fetch() from the (worker-thread) fetch phase must be a
    plain-data snapshot, never the live ORM JobSource — touching an expired ORM attribute
    from a worker thread would lazy-load through the shared Session and race the main
    thread's own session use."""
    from jae.core.models import JobSource, User
    from jae.scraping import runner
    from jae.scraping.base import RawJobData, SourceAdapter

    captured: list[Any] = []

    class CapturingAdapter(SourceAdapter):
        source_type = "greenhouse"

        def fetch(self, source: Any, opts: Any) -> list[RawJobData]:
            captured.append(source)
            return []

        def health_check(self, source: Any) -> bool:
            return True

    monkeypatch.setattr(runner, "get_adapter", lambda st: CapturingAdapter())

    with app.app_context():
        u = User(email="h@example.com", password_hash="x", display_name="H")
        db.session.add(u)
        db.session.flush()
        db.session.add(JobSource(key="acme", source_type="greenhouse", config={"slug": "acme"}))
        db.session.commit()

        runner.run_discovery(u.id)

        assert len(captured) == 1
        snapshot = captured[0]
        assert not isinstance(snapshot, db.Model)
        assert snapshot.key == "acme"
        assert snapshot.config == {"slug": "acme"}
        assert type(snapshot).__name__ == "_SourceSnapshot"


def test_stale_job_delisted_when_source_stops_returning_it(app: Flask, monkeypatch: Any) -> None:
    """Run 1: source S returns jobs A and B. Run 2: source S returns only A. B should drop
    out (is_active False); A stays active with a bumped last_seen_at."""
    from jae.core.models import Job, JobSource, User
    from jae.scraping import runner
    from jae.scraping.base import RawJobData, SourceAdapter

    def job_a() -> RawJobData:
        return RawJobData(
            company="Acme",
            title="SWE Intern A",
            location="SF",
            apply_url="https://acme/a",
            source_key="greenhouse",
            description="x" * 200,
        )

    def job_b() -> RawJobData:
        return RawJobData(
            company="Acme",
            title="Backend Engineer B",
            location="SF",
            apply_url="https://acme/b",
            source_key="greenhouse",
            description="y" * 200,
        )

    responses = [[job_a(), job_b()], [job_a()]]

    class FakeAdapter(SourceAdapter):
        source_type = "greenhouse"

        def fetch(self, source: Any, opts: Any) -> list[RawJobData]:
            return responses.pop(0)

        def health_check(self, source: Any) -> bool:
            return True

    monkeypatch.setattr(runner, "get_adapter", lambda st: FakeAdapter())
    monkeypatch.setattr("jae.scraping.enrich.get_text", lambda *a, **k: "")

    with app.app_context():
        u = User(email="stale@example.com", password_hash="x", display_name="Stale")
        db.session.add(u)
        db.session.flush()
        db.session.add(JobSource(key="acme", source_type="greenhouse", config={"slug": "acme"}))
        db.session.commit()

        runner.run_discovery(u.id)
        a1 = db.session.query(Job).filter_by(user_id=u.id, title="SWE Intern A").one()
        b1 = db.session.query(Job).filter_by(user_id=u.id, title="Backend Engineer B").one()
        assert a1.is_active is True and b1.is_active is True
        assert a1.last_seen_at is not None
        last_seen_after_run1 = a1.last_seen_at

        runner.run_discovery(u.id)

        a2 = db.session.query(Job).filter_by(user_id=u.id, title="SWE Intern A").one()
        b2 = db.session.query(Job).filter_by(user_id=u.id, title="Backend Engineer B").one()
        assert a2.is_active is True
        assert a2.last_seen_at is not None and a2.last_seen_at >= last_seen_after_run1
        assert b2.is_active is False


def test_tracked_job_not_delisted_when_source_stops_returning_it(
    app: Flask, monkeypatch: Any
) -> None:
    """A job the user has already tracked must never be delisted, even once its source stops
    returning it — the review_status == 'new' guard keeps it out of the delist query."""
    from jae.core.models import Job, JobSource, User
    from jae.scraping import runner
    from jae.scraping.base import RawJobData, SourceAdapter

    def tracked_job() -> RawJobData:
        return RawJobData(
            company="Acme",
            title="Tracked Role",
            location="SF",
            apply_url="https://acme/t",
            source_key="greenhouse",
            description="x" * 200,
        )

    responses = [[tracked_job()], []]

    class FakeAdapter(SourceAdapter):
        source_type = "greenhouse"

        def fetch(self, source: Any, opts: Any) -> list[RawJobData]:
            return responses.pop(0)

        def health_check(self, source: Any) -> bool:
            return True

    monkeypatch.setattr(runner, "get_adapter", lambda st: FakeAdapter())
    monkeypatch.setattr("jae.scraping.enrich.get_text", lambda *a, **k: "")

    with app.app_context():
        u = User(email="tracked@example.com", password_hash="x", display_name="Tracked")
        db.session.add(u)
        db.session.flush()
        db.session.add(JobSource(key="acme", source_type="greenhouse", config={"slug": "acme"}))
        db.session.commit()

        runner.run_discovery(u.id)
        job = db.session.query(Job).filter_by(user_id=u.id, title="Tracked Role").one()
        job.review_status = "tracked"
        db.session.commit()

        runner.run_discovery(u.id)

        refreshed = db.session.query(Job).filter_by(user_id=u.id, title="Tracked Role").one()
        assert refreshed.review_status == "tracked"
        assert refreshed.is_active is True


def test_job_not_delisted_when_owning_source_errors_this_run(app: Flask, monkeypatch: Any) -> None:
    """A source that errors on a later run must not be able to delist the jobs it owns —
    succeeded_source_ids only includes sources whose fetch didn't error, so a partial/failed
    run can't wrongly nuke a source's previously-discovered jobs."""
    from jae.core.models import Job, JobSource, User
    from jae.scraping import runner
    from jae.scraping.base import RawJobData, SourceAdapter

    call_count = {"n": 0}

    class FlakyAdapter(SourceAdapter):
        source_type = "greenhouse"

        def fetch(self, source: Any, opts: Any) -> list[RawJobData]:
            call_count["n"] += 1
            if call_count["n"] == 1:
                return [
                    RawJobData(
                        company="Acme",
                        title="Flaky Role",
                        location="SF",
                        apply_url="https://acme/f",
                        source_key="greenhouse",
                        description="x" * 200,
                    )
                ]
            raise RuntimeError("source is down")

        def health_check(self, source: Any) -> bool:
            return True

    monkeypatch.setattr(runner, "get_adapter", lambda st: FlakyAdapter())
    monkeypatch.setattr("jae.scraping.enrich.get_text", lambda *a, **k: "")

    with app.app_context():
        u = User(email="flaky@example.com", password_hash="x", display_name="Flaky")
        db.session.add(u)
        db.session.flush()
        db.session.add(JobSource(key="acme", source_type="greenhouse", config={"slug": "acme"}))
        db.session.commit()

        runner.run_discovery(u.id)
        job = db.session.query(Job).filter_by(user_id=u.id, title="Flaky Role").one()
        assert job.is_active is True

        runner.run_discovery(u.id)  # source errors this time

        refreshed = db.session.query(Job).filter_by(user_id=u.id, title="Flaky Role").one()
        assert refreshed.is_active is True


def test_raw_job_staging_records_all_fetched_items(app: Flask, monkeypatch: Any) -> None:
    """RawJob staging is now one bulk_insert_mappings call (see runner._process_fetched)
    instead of one db.session.add() per item; it must still record every fetched item,
    including ones that later get deduped away -- RawJob staging happens before dedup."""
    from jae.core.models import JobSource, RawJob, User
    from jae.scraping import runner
    from jae.scraping.base import RawJobData, SourceAdapter

    n = 40

    class FakeAdapter(SourceAdapter):
        source_type = "greenhouse"

        def fetch(self, source: Any, opts: Any) -> list[RawJobData]:
            return [
                RawJobData(
                    company="BulkCo",
                    title=f"Role {i}",
                    location="Remote",
                    apply_url=f"https://bulkco/{i}",
                    source_key="greenhouse",
                    description="x" * 200,
                )
                for i in range(n)
            ]

        def health_check(self, source: Any) -> bool:
            return True

    monkeypatch.setattr(runner, "get_adapter", lambda st: FakeAdapter())
    monkeypatch.setattr("jae.scraping.enrich.get_text", lambda *a, **k: "")

    with app.app_context():
        u = User(email="bulk@example.com", password_hash="x", display_name="Bulk")
        db.session.add(u)
        db.session.flush()
        db.session.add(JobSource(key="bulkco", source_type="greenhouse", config={}))
        db.session.commit()

        run_id = runner.run_discovery(u.id)

        rows = db.session.query(RawJob).filter_by(import_run_id=run_id).all()
        assert len(rows) == n
        assert all(r.processed is True for r in rows)
        assert {r.payload["title"] for r in rows} == {f"Role {i}" for i in range(n)}


def test_enrichment_is_capped_per_source(app: Flask, monkeypatch: Any) -> None:
    """A source returning far more than _ENRICH_CAP description-less unique jobs only spends
    a network fetch (the enrich seam) on the first _ENRICH_CAP of them -- the rest still
    persist (with their existing, empty description) so a big description-less source (e.g.
    Workday, which withholds descriptions from its list API) can't stall the run."""
    from jae.core.models import Job, JobSource, User
    from jae.scraping import runner
    from jae.scraping.base import RawJobData, SourceAdapter

    n = runner._ENRICH_CAP + 40

    class FakeAdapter(SourceAdapter):
        source_type = "workday"

        def fetch(self, source: Any, opts: Any) -> list[RawJobData]:
            return [
                RawJobData(
                    company="CapCo",
                    title=f"Role {i}",
                    location="Remote",
                    apply_url=f"https://capco/{i}",
                    source_key="workday",
                    description="",  # description-less, like Workday's list API
                )
                for i in range(n)
            ]

        def health_check(self, source: Any) -> bool:
            return True

    call_count = {"n": 0}

    def counting_enrich(candidate: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
        call_count["n"] += 1
        return candidate

    monkeypatch.setattr(runner, "get_adapter", lambda st: FakeAdapter())
    monkeypatch.setattr(runner, "enrich_job_dict", counting_enrich)

    with app.app_context():
        u = User(email="cap@example.com", password_hash="x", display_name="Cap")
        db.session.add(u)
        db.session.flush()
        db.session.add(JobSource(key="capco", source_type="workday", config={}))
        db.session.commit()

        runner.run_discovery(u.id)

        assert call_count["n"] == runner._ENRICH_CAP
        jobs = db.session.query(Job).filter_by(user_id=u.id).all()
        assert len(jobs) == n  # every distinct role still persisted, just not all enriched


def test_job_still_returned_by_another_source_stays_active(app: Flask, monkeypatch: Any) -> None:
    """A job stops being returned by its owning source but an unrelated, successfully-fetched
    source returns the identical (company, title, location) this run: the job's dedup_hash
    lands in seen_hashes_this_run regardless of who contributed it, so it stays active."""
    from jae.core.models import Job, JobSource, User
    from jae.scraping import runner
    from jae.scraping.base import RawJobData, SourceAdapter

    def shared_job(apply_url: str) -> RawJobData:
        return RawJobData(
            company="Acme",
            title="Shared Role",
            location="SF",
            apply_url=apply_url,
            source_key="greenhouse",
            description="x" * 200,
        )

    # Run 1: only board-a returns the job. Run 2: board-a returns nothing, board-b returns
    # the identical (company, title, location) job — same dedup_hash, different source.
    board_a_responses = [[shared_job("https://a/1")], []]
    board_b_responses = [[], [shared_job("https://b/1")]]

    class SharedAdapter(SourceAdapter):
        source_type = "greenhouse"

        def fetch(self, source: Any, opts: Any) -> list[RawJobData]:
            if source.key == "board-a":
                return board_a_responses.pop(0)
            return board_b_responses.pop(0)

        def health_check(self, source: Any) -> bool:
            return True

    monkeypatch.setattr(runner, "get_adapter", lambda st: SharedAdapter())
    monkeypatch.setattr("jae.scraping.enrich.get_text", lambda *a, **k: "")

    with app.app_context():
        u = User(email="shared@example.com", password_hash="x", display_name="Shared")
        db.session.add(u)
        db.session.flush()
        db.session.add(JobSource(key="board-a", source_type="greenhouse", config={}))
        db.session.add(JobSource(key="board-b", source_type="greenhouse", config={}))
        db.session.commit()

        runner.run_discovery(u.id)
        job = db.session.query(Job).filter_by(user_id=u.id, title="Shared Role").one()
        assert job.is_active is True
        owning_source_id = job.job_source_id

        runner.run_discovery(u.id)

        refreshed = db.session.query(Job).filter_by(user_id=u.id, title="Shared Role").one()
        assert refreshed.is_active is True
        assert refreshed.job_source_id == owning_source_id  # ownership doesn't change
