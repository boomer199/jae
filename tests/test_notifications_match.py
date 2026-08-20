"""Tests for the WORD-1/WORD-2 keyword watch matcher: matches(), in_scope(), preview_count()."""

from unittest.mock import Mock

import pytest
from flask import Flask

from jae.core.models import FavoriteCompany, Job, JobSource, User, WatchRule
from jae.extensions import db
from jae.notifications import location_ai
from jae.notifications.match import (
    evaluate_conditions,
    in_scope,
    is_foreign_location,
    is_us_location,
    location_ok,
    matches,
    preview_count,
)


def _make_user(email: str = "a@example.com") -> User:
    user = User(email=email, password_hash="x", display_name="A")
    db.session.add(user)
    db.session.flush()
    return user


def _make_rule(
    user_id: int,
    title_keywords: list[str],
    description_keywords: list[str],
    scope: str = "all",
    location_filter: str | None = None,
    advanced_conditions: dict | None = None,
) -> WatchRule:
    rule = WatchRule(
        user_id=user_id,
        name="rule",
        title_keywords=title_keywords,
        description_keywords=description_keywords,
        scope=scope,
        location_filter=location_filter,
        advanced_conditions=advanced_conditions,
    )
    db.session.add(rule)
    db.session.flush()
    return rule


def _make_job(
    user_id: int,
    title: str = "Senior Rust Engineer",
    description: str = "Build distributed systems in Rust and Go.",
    company: str = "Acme",
    job_source_id: int | None = None,
    is_active: bool = True,
    location: str = "",
) -> Job:
    """A catalog Job -- shared globally, so `user_id` is unused here; kept as the leading
    positional param so every call site below (predating the shared-catalog refactor) still
    reads the same, even though matches()/in_scope()/location_ok()/preview_count() only ever
    touch catalog-only job fields."""
    del user_id
    job = Job(
        dedup_hash=f"h-{title}-{company}-{job_source_id}",
        company=company,
        title=title,
        description=description,
        source_key="gh",
        job_source_id=job_source_id,
        is_active=is_active,
        location=location,
    )
    db.session.add(job)
    db.session.flush()
    return job


# -- matches() truth table --------------------------------------------------


def test_matches_title_and_description_both_hit(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, ["rust"], ["distributed"])
        job = _make_job(user.id)
        assert matches(job, rule) is True


def test_matches_title_only_no_match(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, ["rust"], ["kubernetes"])
        job = _make_job(user.id)
        assert matches(job, rule) is False


def test_matches_description_only_no_match(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, ["python"], ["distributed"])
        job = _make_job(user.id)
        assert matches(job, rule) is False


def test_matches_neither_no_match(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, ["python"], ["kubernetes"])
        job = _make_job(user.id)
        assert matches(job, rule) is False


def test_matches_case_insensitive(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, ["RUST"], ["DISTRIBUTED"])
        job = _make_job(user.id)
        assert matches(job, rule) is True


def test_matches_empty_title_keywords_matches_any_title_if_description_hits(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, [], ["distributed"])
        job = _make_job(user.id, title="Anything At All")
        assert matches(job, rule) is True


def test_matches_empty_title_keywords_still_requires_description_hit(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, [], ["kubernetes"])
        job = _make_job(user.id)  # description has no "kubernetes"
        assert matches(job, rule) is False


def test_matches_empty_description_keywords_matches_any_description_if_title_hits(
    app: Flask,
) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, ["rust"], [])
        job = _make_job(user.id, description="Nothing relevant here at all.")
        assert matches(job, rule) is True


def test_matches_empty_description_keywords_still_requires_title_hit(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, ["python"], [])
        job = _make_job(user.id)  # title has no "python"
        assert matches(job, rule) is False


def test_matches_empty_both_matches_everything(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, [], [])
        job = _make_job(user.id, title="Anything", description="Whatever")
        assert matches(job, rule) is True


def test_matches_any_of_multiple_title_keywords(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, ["golang", "rust"], ["distributed"])
        job = _make_job(user.id)
        assert matches(job, rule) is True


# -- advanced_conditions tree -------------------------------------------------

# The canonical example from the spec: (title~engineer OR title~developer) AND description~python
_AND_OR_TREE = {
    "op": "and",
    "children": [
        {
            "op": "or",
            "children": [
                {"field": "title", "contains": "engineer"},
                {"field": "title", "contains": "developer"},
            ],
        },
        {"field": "description", "contains": "python"},
    ],
}


def test_matches_null_advanced_conditions_uses_legacy_keyword_behavior(app: Flask) -> None:
    """A NULL advanced_conditions must leave the simple title/description keyword match exactly
    as it was -- backward compatible."""
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, ["rust"], ["distributed"], advanced_conditions=None)
        job = _make_job(user.id)  # title "Senior Rust Engineer", desc "...distributed..."
        assert rule.advanced_conditions is None
        assert matches(job, rule) is True
        # And a keyword miss still misses under the legacy path.
        miss = _make_rule(user.id, ["rust"], ["kubernetes"])
        assert matches(job, miss) is False


def test_matches_advanced_and_or_tree_hits(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, [], [], advanced_conditions=_AND_OR_TREE)
        job = _make_job(
            user.id, title="Backend Engineer", description="We build services in Python."
        )
        assert matches(job, rule) is True


def test_matches_advanced_and_or_tree_or_branch_hits_via_developer(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, [], [], advanced_conditions=_AND_OR_TREE)
        job = _make_job(user.id, title="Software Developer", description="Python and Django.")
        assert matches(job, rule) is True


def test_matches_advanced_and_or_tree_misses_when_and_branch_fails(app: Flask) -> None:
    """The OR branch hits (title has "engineer") but the AND requires description~python,
    which this description lacks -- so the whole tree is False."""
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, [], [], advanced_conditions=_AND_OR_TREE)
        job = _make_job(user.id, title="Backend Engineer", description="We build services in Go.")
        assert matches(job, rule) is False


def test_matches_advanced_and_or_tree_misses_when_or_branch_fails(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, [], [], advanced_conditions=_AND_OR_TREE)
        job = _make_job(user.id, title="Product Manager", description="Loves Python.")
        assert matches(job, rule) is False


def test_matches_advanced_overrides_legacy_keywords(app: Flask) -> None:
    """When advanced_conditions is set, the simple title/description keyword lists are ignored
    entirely (even a contradictory pair) -- the tree is the sole source of truth."""
    with app.app_context():
        user = _make_user()
        rule = _make_rule(
            user.id,
            ["nonexistent-title-kw"],
            ["nonexistent-desc-kw"],
            advanced_conditions={"field": "title", "contains": "engineer"},
        )
        job = _make_job(user.id, title="Staff Engineer", description="whatever")
        assert matches(job, rule) is True


def test_matches_advanced_company_and_location_fields(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(
            user.id,
            [],
            [],
            advanced_conditions={
                "op": "and",
                "children": [
                    {"field": "company", "contains": "acme"},
                    {"field": "location", "contains": "austin"},
                ],
            },
        )
        hit = _make_job(user.id, company="Acme Corp", location="Austin, TX")
        miss = _make_job(user.id, company="Other Co", location="Austin, TX")
        assert matches(hit, rule) is True
        assert matches(miss, rule) is False


def test_evaluate_conditions_is_case_insensitive(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        job = _make_job(user.id, title="Senior RUST Engineer")
        assert evaluate_conditions({"field": "title", "contains": "rust"}, job) is True


def test_preview_count_reflects_advanced_rule(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, [], [], scope="all", advanced_conditions=_AND_OR_TREE)
        # hit: engineer + python
        _make_job(user.id, title="Backend Engineer", description="Python services", company="A")
        # hit: developer + python
        _make_job(user.id, title="Frontend Developer", description="python + react", company="B")
        # AND branch miss: no python in description
        _make_job(user.id, title="Backend Engineer", description="Go services", company="C")
        # OR branch miss: neither engineer nor developer in title
        _make_job(user.id, title="Product Manager", description="python", company="D")
        assert preview_count(user.id, rule) == 2


# -- in_scope() ---------------------------------------------------------------


def test_in_scope_all_always_true(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, ["rust"], ["distributed"], scope="all")
        job = _make_job(user.id, company="Nobody Heard Of", job_source_id=None)
        assert in_scope(job, rule, favorite_source_ids=set(), favorite_companies=set()) is True


def test_in_scope_favorites_by_source_id(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, ["rust"], ["distributed"], scope="favorites")
        job = _make_job(user.id, company="Acme", job_source_id=42)
        assert in_scope(job, rule, favorite_source_ids={42}, favorite_companies=set()) is True


def test_in_scope_favorites_by_company_name_case_insensitive(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, ["rust"], ["distributed"], scope="favorites")
        job = _make_job(user.id, company="Acme", job_source_id=None)
        result = in_scope(job, rule, favorite_source_ids=set(), favorite_companies={"acme"})
        assert result is True


def test_in_scope_favorites_no_match(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, ["rust"], ["distributed"], scope="favorites")
        job = _make_job(user.id, company="Someone Else", job_source_id=7)
        result = in_scope(job, rule, favorite_source_ids={99}, favorite_companies={"acme"})
        assert result is False


# -- preview_count() ------------------------------------------------------------


def test_preview_count_counts_matching_active_jobs_scope_all(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, ["rust"], ["distributed"], scope="all")
        _make_job(user.id, title="Rust Engineer", description="distributed systems")
        _make_job(user.id, title="Rust Engineer 2", description="distributed systems too")
        _make_job(user.id, title="Python Engineer", description="distributed systems")
        assert preview_count(user.id, rule) == 2


def test_preview_count_empty_title_keywords_matches_regardless_of_title(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, [], ["distributed"], scope="all")
        _make_job(user.id, title="Rust Engineer", description="distributed systems")
        _make_job(user.id, title="Totally Different Title", description="distributed systems")
        _make_job(user.id, title="Python Engineer", description="no relevant hit")
        assert preview_count(user.id, rule) == 2


def test_preview_count_empty_description_keywords_matches_regardless_of_description(
    app: Flask,
) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, ["rust"], [], scope="all")
        _make_job(user.id, title="Rust Engineer", description="distributed systems")
        _make_job(user.id, title="Rust Engineer 2", description="whatever, no keyword here")
        _make_job(user.id, title="Python Engineer", description="distributed systems")
        assert preview_count(user.id, rule) == 2


def test_preview_count_both_empty_matches_every_active_job_in_scope(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, [], [], scope="all")
        _make_job(user.id, title="Rust Engineer", description="distributed systems")
        _make_job(user.id, title="Anything", description="Whatever")
        _make_job(user.id, title="Nothing Special", description="No keywords here", is_active=False)
        assert preview_count(user.id, rule) == 2  # the inactive job is still excluded


def test_preview_count_excludes_inactive_jobs(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, ["rust"], ["distributed"], scope="all")
        _make_job(
            user.id, title="Rust Engineer", description="distributed systems", is_active=False
        )
        assert preview_count(user.id, rule) == 0


def test_preview_count_scoped_to_favorites(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        source = JobSource(key="acme-workday", source_type="workday")
        db.session.add(source)
        db.session.flush()
        db.session.add(FavoriteCompany(user_id=user.id, company="Acme", job_source_id=source.id))
        db.session.commit()

        rule = _make_rule(user.id, ["rust"], ["distributed"], scope="favorites")
        _make_job(
            user.id,
            title="Rust Engineer",
            description="distributed systems",
            company="Acme",
            job_source_id=source.id,
        )
        _make_job(
            user.id,
            title="Rust Engineer 2",
            description="distributed systems",
            company="Other Co",
            job_source_id=None,
        )
        assert preview_count(user.id, rule) == 1


def test_preview_count_shared_catalog_job_counts_for_any_users_scope_all_rule(
    app: Flask,
) -> None:
    """Post-shared-catalog: jobs are no longer owned per user, so a scope="all" rule from any
    user matches any active catalog job regardless of who (if anyone) triggered its creation --
    isolation now comes entirely from WatchRule/FavoriteCompany ownership, not job ownership."""
    with app.app_context():
        user_a = _make_user("pc-a@example.com")
        user_b = _make_user("pc-b@example.com")
        rule_a = _make_rule(user_a.id, ["rust"], ["distributed"], scope="all")
        rule_b = _make_rule(user_b.id, ["rust"], ["distributed"], scope="all")
        _make_job(user_b.id, title="Rust Engineer", description="distributed systems")
        assert preview_count(user_a.id, rule_a) == 1
        assert preview_count(user_b.id, rule_b) == 1


def test_preview_count_excludes_foreign_job_for_us_only_rule(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, ["rust"], ["distributed"], scope="all", location_filter="us")
        _make_job(
            user.id,
            title="Rust Engineer",
            description="distributed systems",
            location="London, UK",
        )
        _make_job(
            user.id,
            title="Rust Engineer 2",
            description="distributed systems",
            location="Austin, TX",
        )
        assert preview_count(user.id, rule) == 1


def test_preview_count_sql_prefilter_matches_naive_python_over_all_jobs(app: Flask) -> None:
    """Proves the SQL keyword pre-filter (_keyword_prefiltered) is a SUPERSET of matches(): a
    naive count computed by loading every active job as a full Python object and running
    matches()/in_scope()/location_ok() directly (no SQL narrowing at all) must equal
    preview_count()'s pre-filtered result on the same fixture. The fixture deliberately
    includes near-misses (title keyword present but not description, description keyword
    present but not title, keyword absent from both, keyword only inside another word) so a
    prefilter that wrongly excluded a qualifying row -- or wrongly included the "neither"
    case in the final count -- would be caught."""
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, ["rust", "golang"], ["distributed", "kubernetes"])
        _make_job(user.id, title="Senior Rust Engineer", description="distributed systems")
        _make_job(user.id, title="Golang Developer", description="runs on kubernetes")
        _make_job(user.id, title="Rust Engineer", description="no relevant hits here")
        _make_job(user.id, title="Backend Engineer", description="distributed tracing")
        _make_job(user.id, title="Frontend Engineer", description="React and CSS")
        _make_job(user.id, title="Crustacean Researcher", description="marine biology")
        _make_job(
            user.id,
            title="Rust Engineer",
            description="distributed",
            company="Inactive Co",
            is_active=False,
        )

        naive_jobs = db.session.query(Job).filter_by(is_active=True).all()
        naive_count = sum(
            1
            for job in naive_jobs
            if matches(job, rule)
            and in_scope(job, rule, favorite_source_ids=set(), favorite_companies=set())
            and location_ok(job, rule)
        )

        assert preview_count(user.id, rule) == naive_count
        assert naive_count == 2  # only the first two jobs hit both a title AND description kw


# -- is_us_location() / is_foreign_location() truth table ---------------------


def test_is_us_location_state_abbr_and_city() -> None:
    assert is_us_location("US, CA, Santa Clara") is True


def test_is_us_location_remote_usa() -> None:
    assert is_us_location("Remote - USA") is True


def test_is_us_location_full_state_and_country_phrase() -> None:
    assert is_us_location("Austin, Texas, United States") is True


def test_is_us_location_city_and_state_abbr() -> None:
    assert is_us_location("New York, NY") is True


def test_is_us_location_bare_city_name() -> None:
    assert is_us_location("San Francisco") is True


def test_is_us_location_austin_tx_not_via_us_substring_inside_austin() -> None:
    # Must be true (Austin is a US city / TX is a state), but NOT because "us" is a raw
    # substring of "Austin" -- the delimited-token check must reject that false hit. Prove
    # the rejection directly: a city with no "us"/state/city signal of its own, but which
    # contains "us" as a raw (non-delimited) substring, must NOT register as a US signal.
    assert is_us_location("Austin, TX") is True
    assert is_us_location("Brussels") is False  # contains "us" as a raw substring only


def test_is_us_location_houston_tx_not_via_us_substring_inside_houston() -> None:
    assert is_us_location("Houston, TX") is True


def test_is_us_location_london_uk_is_false() -> None:
    assert is_us_location("London, UK") is False


def test_is_us_location_ambiguous_or_blank_is_false() -> None:
    assert is_us_location("Hybrid") is False
    assert is_us_location("3 Locations") is False
    assert is_us_location("") is False


def test_is_us_location_ontario_ca_true_via_state_abbr() -> None:
    # ", CA" is treated as the California abbreviation -- the deliberate asymmetry.
    assert is_us_location("Ontario, CA") is True


def test_is_foreign_location_london_uk() -> None:
    assert is_foreign_location("London, UK") is True


def test_is_foreign_location_toronto_canada() -> None:
    assert is_foreign_location("Toronto, Canada") is True


def test_is_foreign_location_bengaluru_india() -> None:
    assert is_foreign_location("Bengaluru, India") is True


def test_is_foreign_location_sao_paulo_brazil() -> None:
    assert is_foreign_location("São Paulo, Brazil") is True


def test_is_foreign_location_ambiguous_or_blank_is_false() -> None:
    assert is_foreign_location("Hybrid") is False
    assert is_foreign_location("3 Locations") is False
    assert is_foreign_location("") is False


def test_is_foreign_location_ontario_ca_is_false() -> None:
    # "ca" here is the California abbreviation, not Canada -- is_foreign_location has no
    # positive foreign signal for it (only the bare, unqualified "ontario, canada" phrase).
    assert is_foreign_location("Ontario, CA") is False


# -- tightened US detector: comma-preceded state abbrs, delimited "usa", region terms --------


def test_is_us_location_comma_preceded_state_abbrs_still_us() -> None:
    assert is_us_location("US, CA, Santa Clara") is True
    assert is_us_location("Austin, TX") is True
    assert is_us_location("New York, NY") is True
    assert is_us_location("San Francisco , CA, USA") is True


def test_is_us_location_full_state_names_and_bare_cities_still_us() -> None:
    assert is_us_location("California") is True
    assert is_us_location("Washington") is True
    assert is_us_location("San Francisco") is True


def test_is_us_location_remote_usa_delimited_token() -> None:
    assert is_us_location("Remote - USA") is True


def test_is_us_location_state_abbr_requires_comma_not_bare_substring() -> None:
    # "de" in "Rio de Janeiro" must not read as Delaware; no comma precedes it.
    assert is_us_location("Rio de Janeiro, Brazil") is False
    # "la" in "La Paz" must not read as Louisiana; no comma precedes it. Bolivia isn't in the
    # foreign list either, so this only asserts the false US signal is gone -- not that the
    # location is classed foreign.
    assert is_us_location("La Paz, Bolivia") is False
    # "al" in "Al Ain" must not read as Alabama; no comma precedes it.
    assert is_us_location("Al Ain, UAE") is False
    # "in" in "Remote in Europe" must not read as Indiana; no comma precedes it.
    assert is_us_location("Remote in Europe") is False
    # "or" in "London or Berlin" must not read as Oregon; no comma precedes it.
    assert is_us_location("London or Berlin") is False


def test_is_us_location_usa_delimited_not_raw_substring() -> None:
    # "usa" must not fire from inside "Jerusalem" or "Nusa Dua".
    assert is_us_location("Jerusalem, Israel") is False
    assert is_us_location("Nusa Dua") is False


def test_is_us_location_comma_preceded_abbr_regression_cities_and_states() -> None:
    assert is_us_location("Milwaukee, WI") is True
    assert is_us_location("Indianapolis, IN") is True  # via the comma-preceded ", IN"
    assert is_us_location("Paris, TX") is True
    assert is_us_location("Ontario, CA") is True


def test_is_foreign_location_new_region_terms() -> None:
    assert is_foreign_location("Remote in Europe") is True
    assert is_foreign_location("EMEA") is True
    assert is_foreign_location("APAC") is True
    assert is_foreign_location("LATAM") is True


def test_is_foreign_location_uae() -> None:
    assert is_foreign_location("Al Ain, UAE") is True


def test_is_foreign_location_still_true_for_existing_signals_after_tightening() -> None:
    assert is_foreign_location("Rio de Janeiro, Brazil") is True
    assert is_foreign_location("London or Berlin") is True
    assert is_foreign_location("Jerusalem, Israel") is True


def test_location_ok_us_only_rule_drops_now_correctly_classified_foreign_jobs(
    app: Flask,
) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, ["rust"], ["distributed"], location_filter="us")
        for i, location in enumerate(
            (
                "Rio de Janeiro, Brazil",
                "Al Ain, UAE",
                "Remote in Europe",
                "London or Berlin",
                "Jerusalem, Israel",
            )
        ):
            job = _make_job(user.id, title=f"Rust Engineer {i}", location=location)
            assert location_ok(job, rule) is False, location


def test_location_ok_us_only_rule_keeps_real_us_locations(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, ["rust"], ["distributed"], location_filter="us")
        for i, location in enumerate(
            (
                "US, CA, Santa Clara",
                "Austin, TX",
                "New York, NY",
                "San Francisco , CA, USA",
                "Remote - USA",
                "California",
                "Washington",
                "San Francisco",
                "Milwaukee, WI",
                "Indianapolis, IN",
                "Paris, TX",
                "Ontario, CA",
            )
        ):
            job = _make_job(user.id, title=f"Rust Engineer {i}", location=location)
            assert location_ok(job, rule) is True, location


# -- location_ok() -------------------------------------------------------------


def test_location_ok_no_filter_keeps_everything(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, ["rust"], ["distributed"], location_filter=None)
        job_uk = _make_job(user.id, title="A", location="London, UK")
        job_us = _make_job(user.id, title="B", location="Austin, TX")
        job_blank = _make_job(user.id, title="C", location="")
        assert location_ok(job_uk, rule) is True
        assert location_ok(job_us, rule) is True
        assert location_ok(job_blank, rule) is True


def test_location_ok_us_filter_drops_foreign_job(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, ["rust"], ["distributed"], location_filter="us")
        job = _make_job(user.id, location="London, UK")
        assert location_ok(job, rule) is False


def test_location_ok_us_filter_keeps_us_job(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, ["rust"], ["distributed"], location_filter="us")
        job = _make_job(user.id, location="Austin, TX")
        assert location_ok(job, rule) is True


def test_location_ok_us_filter_keeps_ambiguous_job(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, ["rust"], ["distributed"], location_filter="us")
        job = _make_job(user.id, location="Hybrid")
        assert location_ok(job, rule) is True


def test_location_ok_us_filter_keeps_blank_job(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, ["rust"], ["distributed"], location_filter="us")
        job = _make_job(user.id, location="")
        assert location_ok(job, rule) is True


# -- location_ok() honors a cached AI verdict, but never calls the AI itself -------------------


def test_location_ok_ambiguous_honors_cached_verdict_true(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, ["rust"], ["distributed"], location_filter="us")
        job = _make_job(user.id, location="Hybrid")
        job.location_is_us = True
        assert location_ok(job, rule) is True


def test_location_ok_ambiguous_honors_cached_verdict_false(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, ["rust"], ["distributed"], location_filter="us")
        job = _make_job(user.id, location="Hybrid")
        job.location_is_us = False
        assert location_ok(job, rule) is False


def test_location_ok_ambiguous_no_cached_verdict_stays_lenient(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, ["rust"], ["distributed"], location_filter="us")
        job = _make_job(user.id, location="3 Locations")
        assert job.location_is_us is None
        assert location_ok(job, rule) is True


def test_preview_count_honors_cached_location_is_us_false(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, ["rust"], ["distributed"], scope="all", location_filter="us")
        job = _make_job(
            user.id,
            title="Rust Engineer",
            description="distributed systems",
            location="Hybrid",
        )
        job.location_is_us = False
        assert preview_count(user.id, rule) == 0


def test_preview_count_never_calls_ai_for_ambiguous_location(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, ["rust"], ["distributed"], scope="all", location_filter="us")
        _make_job(
            user.id,
            title="Rust Engineer",
            description="distributed systems",
            location="Hybrid",
        )
        verify_spy = Mock()
        monkeypatch.setattr(location_ai, "verify_us_location", verify_spy)

        count = preview_count(user.id, rule)

        assert count == 1  # ambiguous, no cached verdict -- lenient keep, no AI call
        verify_spy.assert_not_called()
