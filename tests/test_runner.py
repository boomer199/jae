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
                ),  # filtered out (not intern)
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
        assert len(jobs) == 1 and jobs[0].title == "SWE Intern"  # senior role filtered out
        assert db.session.query(RawJob).filter_by(import_run_id=run_id).count() == 2
        stat = db.session.query(ImportRunSource).filter_by(import_run_id=run_id).one()
        assert stat.fetched == 2 and stat.added == 1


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
