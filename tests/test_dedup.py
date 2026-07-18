"""Tests for the 3-gate dedup engine: exact hash + company/title/description fuzzy match."""

from typing import Any

from jae.scraping.base import RawJobData
from jae.scraping.dedup import RunDeduper, dedupe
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


def test_run_deduper_collapses_same_role_across_sources() -> None:
    desc = "Build backend services in Python and Go for our payments platform. " * 5
    a = _cand(
        "Stripe Inc", "Software Engineer Intern", "San Francisco, CA", desc=desc, src="greenhouse"
    )
    b = _cand("Stripe", "Software Engineer Intern", "San Francisco", desc=desc, src="simplify")

    run_deduper = RunDeduper(seen_hashes=set())
    out_a = run_deduper.add_source_batch([a])
    out_b = run_deduper.add_source_batch([b])

    assert out_a == [a]
    assert out_b == []


def test_run_deduper_keeps_distinct_roles_same_company() -> None:
    desc_backend = "We build resilient backend services and APIs in Go and Python. " * 5
    desc_ml = "We research and ship novel machine learning models for fraud detection. " * 5
    a = _cand("Stripe", "Backend Engineer", "SF", desc=desc_backend, src="greenhouse")
    b = _cand("Stripe", "ML Research Scientist", "SF", desc=desc_ml, src="simplify")

    run_deduper = RunDeduper(seen_hashes=set())
    out_a = run_deduper.add_source_batch([a])
    out_b = run_deduper.add_source_batch([b])

    assert out_a == [a]
    assert out_b == [b]


def test_run_deduper_exact_hash_still_spans_sources() -> None:
    a = _cand("Stripe", "SWE Intern", "SF", src="greenhouse")
    b = _cand("Stripe", "SWE Intern", "SF", src="simplify")  # same company+title+location

    run_deduper = RunDeduper(seen_hashes=set())
    out_a = run_deduper.add_source_batch([a])
    out_b = run_deduper.add_source_batch([b])

    assert out_a == [a]
    assert out_b == []
