"""Tests for the 3-gate dedup engine: exact hash + company/title/description fuzzy match."""

from typing import Any

from jae.scraping.base import RawJobData
from jae.scraping.dedup import dedupe
from jae.scraping.normalize import to_candidate


def _cand(
    company: str, title: str, location: str, desc: str = "", src: str = "greenhouse"
) -> dict[str, Any]:
    raw = RawJobData(
        company=company,
        title=title,
        location=location,
        apply_url="u",
        source_key=src,
        description=desc,
    )
    return to_candidate(raw, user_id=1)


def test_exact_dedup_against_seen() -> None:
    c = _cand("Stripe", "SWE Intern", "SF")
    out = dedupe([c], seen_hashes={c["dedup_hash"]})
    assert out == []


def test_within_batch_exact() -> None:
    a = _cand("Stripe", "SWE Intern", "SF")
    b = _cand("Stripe", "SWE Intern", "SF")
    assert len(dedupe([a, b], seen_hashes=set())) == 1


def test_title_gate_keeps_distinct_roles_same_company() -> None:
    # Same company + boilerplate description, DIFFERENT titles -> must NOT merge (critical gate).
    boiler = "We are a great company. " * 20
    a = _cand("Acme", "Backend Software Engineering Intern", "SF", desc=boiler)
    b = _cand("Acme", "Machine Learning Research Intern", "SF", desc=boiler)
    assert len(dedupe([a, b], seen_hashes=set())) == 2


def test_fuzzy_merges_same_role_across_sources() -> None:
    desc = "Build backend services in Python and Go. " * 10
    a = _cand("Stripe Inc", "Software Engineer Intern", "SF", desc=desc, src="greenhouse")
    b = _cand("Stripe", "Software Engineer Intern", "San Francisco", desc=desc, src="lever")
    assert len(dedupe([a, b], seen_hashes=set())) == 1
