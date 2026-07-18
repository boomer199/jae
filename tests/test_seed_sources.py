"""Tests for the global JobSource starter catalog seeder."""

from flask import Flask

from jae.extensions import db


def test_seed_is_idempotent_and_global(app: Flask) -> None:
    from jae.core.models import JobSource
    from jae.scraping.seed_sources import seed_global_sources

    with app.app_context():
        n1 = seed_global_sources()
        assert n1 > 20
        total = db.session.query(JobSource).filter(JobSource.user_id.is_(None)).count()
        assert total == n1
        types = {s.source_type for s in db.session.query(JobSource).all()}
        assert {"greenhouse", "workday", "simplify"} <= types
        n2 = seed_global_sources()  # idempotent
        assert n2 == 0
        assert db.session.query(JobSource).count() == total
