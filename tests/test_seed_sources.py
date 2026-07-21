"""Tests for the global JobSource starter catalog seeder."""

from flask import Flask

from jae.extensions import db


def test_seed_is_idempotent_and_global(app: Flask) -> None:
    from jae.core.models import JobSource
    from jae.scraping.seed_sources import seed_global_sources

    with app.app_context():
        n1 = seed_global_sources()
        assert n1 >= 800
        total = db.session.query(JobSource).filter(JobSource.user_id.is_(None)).count()
        assert total == n1
        types = {s.source_type for s in db.session.query(JobSource).all()}
        assert {"greenhouse", "workday", "simplify"} <= types
        n2 = seed_global_sources()  # idempotent
        assert n2 == 0
        assert db.session.query(JobSource).count() == total


def test_seed_merges_vendored_catalog_with_hand_curated(app: Flask) -> None:
    """Vendored companies.json entries and hand-curated tiers both land, deduped."""
    from jae.core.models import JobSource
    from jae.scraping.seed_sources import seed_global_sources

    with app.app_context():
        seed_global_sources()

        # A vendored-only company (not in the hand-curated tiers) made it in.
        figma = (
            db.session.query(JobSource)
            .filter_by(user_id=None, key="figma", source_type="greenhouse")
            .one()
        )
        assert figma.config["slug"] == "figma"

        # The example from the task: a vendored Cloudflare greenhouse source.
        cloudflare = (
            db.session.query(JobSource)
            .filter_by(user_id=None, key="cloudflare", source_type="greenhouse")
            .one()
        )
        assert cloudflare.config["slug"] == "cloudflare"

        # Prestigious quant/consulting sources this task added: Jane Street (already
        # vendored, on Greenhouse) and Chicago Trading Company (newly vendored, live-verified).
        jane_street = (
            db.session.query(JobSource)
            .filter_by(user_id=None, key="janestreet", source_type="greenhouse")
            .one()
        )
        assert jane_street.config["name"] == "Jane Street"
        ctc = (
            db.session.query(JobSource)
            .filter_by(user_id=None, key="chicagotrading", source_type="greenhouse")
            .one()
        )
        assert ctc.config["name"] == "Chicago Trading Company"

        # Hand-curated tiers (Workday, VC boards, direct, aggregators) still present.
        workday_keys = {
            key
            for (key,) in db.session.query(JobSource.key).filter_by(
                user_id=None, source_type="workday"
            )
        }
        # Vendored, live-verified Workday tenants (banks/finance/F500) from workday_tenants.json.
        assert {
            "nvidia",
            "salesforce",
            "accenture",
            "morganstanley",
            "citi",
            "blackrock",
        } <= workday_keys
        direct_keys = {
            key
            for (key,) in db.session.query(JobSource.key).filter_by(
                user_id=None, source_type="direct"
            )
        }
        assert {"amazon", "google", "microsoft", "apple", "tesla", "meta"} <= direct_keys
        aggregator_types = {
            source_type
            for (source_type,) in db.session.query(JobSource.source_type)
            .filter_by(user_id=None)
            .filter(JobSource.source_type.in_(["muse", "remotive", "remoteok", "hn", "simplify"]))
            .distinct()
        }
        assert aggregator_types == {"muse", "remotive", "remoteok", "hn", "simplify"}

        # No duplicate (key, source_type) rows were created.
        rows = db.session.query(JobSource.key, JobSource.source_type).filter_by(user_id=None)
        pairs = [(key, source_type) for key, source_type in rows]
        assert len(pairs) == len(set(pairs))
