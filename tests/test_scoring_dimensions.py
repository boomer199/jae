"""Table-driven tests for the 9 deterministic dimension scorers (Task 3): one behavioral case
per dimension plus a parametrized missing-data (neutral) case across all 9.
"""

from typing import Any

import pytest

from jae.core.models import Job
from jae.scoring import registry
from jae.scoring.defaults import NEUTRAL
from jae.scoring.registry import ScoreContext

# Importing the dimensions package is what populates the registry; import it once here so every
# test in this module can resolve dimension fns purely by key.
import jae.scoring.dimensions  # noqa: F401  isort:skip


def make_job(**overrides: Any) -> Job:
    defaults: dict[str, Any] = {
        "user_id": 1,
        "dedup_hash": "h",
        "company": "",
        "title": "",
        "location": "",
        "description": "",
        "compensation": "",
        "apply_url": "",
        "source_key": "greenhouse",
        "date_posted": None,
    }
    defaults.update(overrides)
    return Job(**defaults)


EMPTY_JOB = make_job()
EMPTY_CTX = ScoreContext()

ALL_KEYS = [
    "role_match",
    "seniority_fit",
    "skills_match",
    "location",
    "comp",
    "company_fit",
    "recency",
    "source_quality",
    "application_friction",
]


def test_registry_has_all_nine_keys() -> None:
    assert sorted(registry.all_keys()) == sorted(ALL_KEYS)


# source_quality always has signal (presence/length of description IS the signal), so it never
# returns None -- excluded from the blanket no-signal parametrization below.
NO_SIGNAL_KEYS = [k for k in ALL_KEYS if k != "source_quality"]


@pytest.mark.parametrize("key", NO_SIGNAL_KEYS)
def test_none_on_missing_data(key: str) -> None:
    """A dimension with nothing configured and no job data has no signal: it returns None so the
    aggregator excludes it from the weighted average, rather than dragging the score toward a
    hardcoded neutral value."""
    fn = registry.get(key)
    assert fn(EMPTY_JOB, {}, EMPTY_CTX) is None


def test_role_match_rewards_the_best_matching_term_not_every_term() -> None:
    """A job needs to match ONE configured target term well, not every configured term --
    the old `hits / len(terms)` formula under-scored real matches whenever the user had
    configured more than one include_title."""
    fn = registry.get("role_match")
    config = {"include_titles": ["senior software engineer"]}

    full = make_job(title="Senior Software Engineer", description="")
    assert fn(full, config, EMPTY_CTX) == 100

    partial = make_job(title="Software Engineer", description="")
    assert fn(partial, config, EMPTY_CTX) == round(100 * 2 / 3)

    none = make_job(title="Marketing Manager", description="run campaigns")
    assert fn(none, config, EMPTY_CTX) == 0


def test_role_match_swe_title_scores_high_unrelated_title_scores_low() -> None:
    fn = registry.get("role_match")
    config = {"include_titles": ["software engineer"]}

    swe = make_job(title="Software Engineer Intern", description="")
    assert fn(swe, config, EMPTY_CTX) >= 60

    unrelated = make_job(title="Peloton Expert", description="Sell fitness memberships")
    assert fn(unrelated, config, EMPTY_CTX) < 60


def test_role_match_description_only_match_counts_for_less_than_title_match() -> None:
    fn = registry.get("role_match")
    config = {"include_titles": ["python backend"]}

    desc_only = make_job(
        title="Engineer", description="You will work as a python backend engineer."
    )
    assert fn(desc_only, config, EMPTY_CTX) == 60

    title_match = make_job(title="Python Backend Engineer", description="")
    assert fn(title_match, config, EMPTY_CTX) == 100
    assert fn(title_match, config, EMPTY_CTX) > fn(desc_only, config, EMPTY_CTX)


def test_role_match_no_config_and_no_intent_is_none() -> None:
    fn = registry.get("role_match")
    job = make_job(title="Software Engineer")
    assert fn(job, {}, EMPTY_CTX) is None


def test_role_match_uses_profile_intent_keywords() -> None:
    fn = registry.get("role_match")
    ctx = ScoreContext(profile_intents={"role_match": "I want platform infrastructure work"})
    job = make_job(title="Platform Infrastructure Engineer")
    assert fn(job, {}, ctx) > 0


def test_seniority_fit_intern_and_senior_mismatch() -> None:
    fn = registry.get("seniority_fit")
    config = {"desired_levels": ["intern"]}

    intern_job = make_job(title="Software Engineer Intern")
    assert fn(intern_job, config, EMPTY_CTX) == 100

    senior_job = make_job(title="Senior Staff Engineer")
    assert fn(senior_job, config, EMPTY_CTX) == 0


def test_skills_match_scales_with_include_overlap_and_drops_on_exclude() -> None:
    fn = registry.get("skills_match")
    config = {"include": ["python", "django"], "exclude": ["php"]}

    both = make_job(description="We use python and django here")
    assert fn(both, config, EMPTY_CTX) == 100

    one = make_job(description="We use python here")
    assert fn(one, config, EMPTY_CTX) == 50

    excluded = make_job(description="We use python, django, and legacy php")
    assert fn(excluded, config, EMPTY_CTX) == 80

    none_match = make_job(description="We use ruby here")
    assert fn(none_match, config, EMPTY_CTX) == 0


def test_skills_match_uses_candidate_skills_from_context() -> None:
    fn = registry.get("skills_match")
    ctx = ScoreContext(skills=["sql"])
    job = make_job(description="Must know sql well")
    assert fn(job, {"include": []}, ctx) == 100


def test_location_honors_remote_ok_and_preferred() -> None:
    fn = registry.get("location")
    config = {"remote_ok": True, "preferred": ["Austin"], "acceptable": ["Denver"]}

    remote = make_job(location="Remote (US)")
    assert fn(remote, config, EMPTY_CTX) == 100

    preferred = make_job(location="Austin, TX")
    assert fn(preferred, config, EMPTY_CTX) == 100

    acceptable = make_job(location="Denver, CO")
    assert fn(acceptable, config, EMPTY_CTX) == 75

    mismatch = make_job(location="Chicago, IL")
    assert fn(mismatch, config, EMPTY_CTX) == 20

    remote_disallowed = make_job(location="Remote")
    remote_disallowed_config = {"remote_ok": False, "preferred": ["Austin"]}
    assert fn(remote_disallowed, remote_disallowed_config, EMPTY_CTX) != 100


def test_location_no_preferred_or_acceptable_configured_is_none() -> None:
    fn = registry.get("location")
    job = make_job(location="Austin, TX")
    assert fn(job, {"remote_ok": True}, EMPTY_CTX) is None


def test_comp_meets_floor_scales_below_and_none_when_absent() -> None:
    fn = registry.get("comp")
    config = {"comp_floor": 120000}

    above = make_job(compensation="$130,000 - $150,000")
    assert fn(above, config, EMPTY_CTX) == 100

    below = make_job(compensation="$60,000")
    assert fn(below, config, EMPTY_CTX) == 50

    no_comp = make_job(compensation="")
    assert fn(no_comp, config, EMPTY_CTX) is None

    no_floor = make_job(compensation="$200,000")
    assert fn(no_floor, {"comp_floor": None}, EMPTY_CTX) is None


def test_comp_handles_a_non_numeric_floor_without_crashing() -> None:
    """A bad comp_floor config value (e.g. saved as a non-numeric string, or the wrong JSON
    type entirely) must not 500 /deterministic/run -- treated the same as no floor configured
    (no signal) rather than letting float() raise past the dimension scorer."""
    fn = registry.get("comp")
    job = make_job(compensation="$130,000")
    assert fn(job, {"comp_floor": "not-a-number"}, EMPTY_CTX) is None
    assert fn(job, {"comp_floor": {"bad": "shape"}}, EMPTY_CTX) is None


def test_company_fit_preferred_boosts_avoid_penalizes() -> None:
    fn = registry.get("company_fit")
    config = {"preferred": ["climate"], "avoid_industries": ["gambling"]}

    preferred = make_job(company="Acme", description="We fight climate change")
    assert fn(preferred, config, EMPTY_CTX) == 75

    avoided = make_job(company="Acme", description="Online gambling platform")
    assert fn(avoided, config, EMPTY_CTX) == 15

    neither = make_job(company="Acme", description="general software")
    assert fn(neither, config, EMPTY_CTX) == NEUTRAL


def test_recency_fresh_high_stale_low_unparseable_none() -> None:
    from datetime import date, timedelta

    fn = registry.get("recency")

    fresh = make_job(date_posted=date.today().isoformat())
    assert fn(fresh, {}, EMPTY_CTX) == 100

    stale = make_job(date_posted=(date.today() - timedelta(days=60)).isoformat())
    assert fn(stale, {}, EMPTY_CTX) == 0

    mid = make_job(date_posted=(date.today() - timedelta(days=16)).isoformat())
    assert 0 < fn(mid, {}, EMPTY_CTX) < 100

    unknown = make_job(date_posted=None)
    assert fn(unknown, {}, EMPTY_CTX) is None

    garbage = make_job(date_posted="not-a-date")
    assert fn(garbage, {}, EMPTY_CTX) is None


def test_source_quality_full_desc_high_thin_stub_low() -> None:
    fn = registry.get("source_quality")

    full = make_job(description="x" * 500)
    assert fn(full, {}, EMPTY_CTX) == 100

    stub = make_job(description="short blurb")
    assert fn(stub, {}, EMPTY_CTX) == 20

    mid = make_job(description="y" * 250)
    assert 20 < fn(mid, {}, EMPTY_CTX) < 100


def test_source_quality_never_returns_none() -> None:
    """Unlike the other 8 dimensions, source_quality always has signal: the presence/absence of
    a description IS the measurement, so a totally empty description still scores a real (low)
    int rather than being excluded from the weighted average."""
    fn = registry.get("source_quality")
    empty = make_job(description="")
    result = fn(empty, {}, EMPTY_CTX)
    assert result is not None
    assert result == 20


def test_application_friction_quick_apply_high_long_form_low() -> None:
    fn = registry.get("application_friction")

    quick = make_job(apply_url="https://boards.greenhouse.io/acme/jobs/1")
    assert fn(quick, {}, EMPTY_CTX) == 90

    friction = make_job(
        apply_url="https://acme.example.com/careers",
        description="A cover letter required for consideration.",
    )
    assert fn(friction, {}, EMPTY_CTX) == 25

    undetectable = make_job(
        apply_url="https://acme.example.com/careers", description="general posting text"
    )
    assert fn(undetectable, {}, EMPTY_CTX) is None
