"""Tests for the 3-gate dedup engine: exact hash + company/title/description fuzzy match."""

import random
import string
import time
from typing import Any

from jae.scraping import dedup as dedup_module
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


def test_run_deduper_bounds_fuzzy_work_on_big_single_company_batch(monkeypatch: Any) -> None:
    """Perf regression: a 1500-candidate batch from ONE company (a big Workday/Greenhouse
    source) must not drive the fuzzy pass into O(n^2). Before the _BLOCK_CAP fix, every new
    candidate was fuzzy-compared against the entire, unboundedly-growing company block, so
    this same input took 10+ seconds; capped, it should be a small fraction of that."""
    n_unique = 1350
    # Titles collapse to the same token set (title Jaccard drops bare digits), so it's the
    # description gate that must keep these apart -- mirrors real Workday/Greenhouse postings
    # of the same title at different teams/locations with genuinely different bodies. Random
    # (seeded, for determinism) filler text keeps word-overlap between any two descriptions
    # near zero, well under DESC_JACCARD, so no pair is a true fuzzy duplicate.
    rng = random.Random(1234)
    unique_candidates = [
        _cand(
            "MegaCorp",
            f"Software Engineer {i}",
            "Remote",
            desc="".join(rng.choices(string.ascii_lowercase + " ", k=200)),
        )
        for i in range(n_unique)
    ]
    # Mix in exact intra-batch duplicates (identical company/title/location -> same hash),
    # like a feed that re-lists the same posting.
    candidates = unique_candidates + unique_candidates[:150]

    call_count = {"n": 0}
    real_is_fuzzy_dup = dedup_module._is_fuzzy_dup

    def counting_is_fuzzy_dup(a: dict[str, Any], b: dict[str, Any]) -> bool:
        call_count["n"] += 1
        return real_is_fuzzy_dup(a, b)

    monkeypatch.setattr(dedup_module, "_is_fuzzy_dup", counting_is_fuzzy_dup)

    run_deduper = RunDeduper(seen_hashes=set())
    start = time.monotonic()
    unique = run_deduper.add_source_batch(candidates)
    elapsed = time.monotonic() - start

    assert len(unique) == n_unique  # exact intra-batch dupes collapsed, all distinct roles kept

    # O(n * _BLOCK_CAP), not O(n^2): the fuzzy gate is only ever consulted against a capped
    # set of block reps per candidate, never the whole (up to 1350-deep) company block. The
    # O(n^2) worst case here is ~1350*1349/2 ~= 910k calls; the capped bound is well under that.
    assert call_count["n"] <= n_unique * dedup_module._BLOCK_CAP
    assert call_count["n"] < n_unique * (n_unique - 1) // 2
    assert elapsed < 5.0  # generous wall-time bound; the old O(n^2) pass took 10+ seconds here
