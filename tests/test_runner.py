"""Tests for the discovery runner: staging -> normalize/filter -> dedup -> enrich -> persist,
fully offline via a fake adapter (no network)."""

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
    DEFAULT_MAX_ITEMS rather than truncating silently or raising."""
    from jae.core.models import JobSource, User
    from jae.scraping import runner
    from jae.scraping.base import DEFAULT_MAX_ITEMS, RawJobData, SourceAdapter

    captured_max_items: list[int] = []

    class FakeAdapter(SourceAdapter):
        source_type = "greenhouse"

        def fetch(self, source: Any, opts: Any) -> list[RawJobData]:
            captured_max_items.append(opts.max_items)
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

        assert captured_max_items == [50, DEFAULT_MAX_ITEMS, DEFAULT_MAX_ITEMS]
