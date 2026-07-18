"""Tests for intern/geo title filters and the RawJobData -> Job candidate normalizer."""

from jae.scraping.base import RawJobData
from jae.scraping.filters import location_ok, title_is_excluded, title_is_internish
from jae.scraping.normalize import keep, to_candidate


def test_intern_word_boundary() -> None:
    assert title_is_internish("Software Engineering Intern")
    assert title_is_internish("Summer 2027 Co-op")
    assert not title_is_internish(
        "International Trade Analyst"
    )  # 'Intern' substring must NOT match
    assert not title_is_internish("Senior Backend Engineer")


def test_excluded_and_location() -> None:
    assert title_is_excluded("Staff Software Engineer")
    assert location_ok("Remote")
    assert location_ok("San Francisco, CA")
    assert not location_ok("London, United Kingdom")


def test_to_candidate_hashes() -> None:
    raw = RawJobData(
        company="Stripe Inc.",
        title="SWE Intern",
        location="SF",
        apply_url="u",
        source_key="greenhouse",
    )
    c = to_candidate(raw, user_id=1)
    assert c["user_id"] == 1 and len(c["dedup_hash"]) == 64
    assert c["company"] == "Stripe Inc." and c["review_status"] == "new"


def test_keep_stores_any_structurally_valid_role() -> None:
    # keep() is a wide net now: role/industry/seniority/geography are Phase-3 scoring
    # signals, not a discovery-time gate. A senior non-engineering role in a non-US
    # location must still be kept.
    senior_non_us = RawJobData(
        company="Databricks",
        title="Senior Sales Director",
        location="London, UK",
        apply_url="u",
        source_key="greenhouse",
    )
    assert keep(senior_non_us)

    mid_fulltime = RawJobData(
        company="Acme Corp",
        title="Backend Software Engineer II",
        location="Berlin, Germany",
        apply_url="u",
        source_key="lever",
    )
    assert keep(mid_fulltime)


def test_keep_drops_empty_title_or_company() -> None:
    assert not keep(
        RawJobData(company="Acme", title="", location="", apply_url="u", source_key="x")
    )
    assert not keep(
        RawJobData(company="", title="Engineer", location="", apply_url="u", source_key="x")
    )
    assert not keep(
        RawJobData(company="   ", title="   ", location="", apply_url="u", source_key="x")
    )
