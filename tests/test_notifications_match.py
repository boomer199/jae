"""Tests for the WORD-1/WORD-2 keyword watch matcher: matches(), in_scope(), preview_count()."""

from flask import Flask

from jae.core.models import FavoriteCompany, Job, JobSource, User, WatchRule
from jae.extensions import db
from jae.notifications.match import in_scope, matches, preview_count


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
) -> WatchRule:
    rule = WatchRule(
        user_id=user_id,
        name="rule",
        title_keywords=title_keywords,
        description_keywords=description_keywords,
        scope=scope,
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
) -> Job:
    job = Job(
        user_id=user_id,
        dedup_hash=f"h-{title}-{company}-{job_source_id}",
        company=company,
        title=title,
        description=description,
        source_key="gh",
        job_source_id=job_source_id,
        is_active=is_active,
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


def test_matches_empty_title_keywords_is_false(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, [], ["distributed"])
        job = _make_job(user.id)
        assert matches(job, rule) is False


def test_matches_empty_description_keywords_is_false(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, ["rust"], [])
        job = _make_job(user.id)
        assert matches(job, rule) is False


def test_matches_empty_both_is_false(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, [], [])
        job = _make_job(user.id)
        assert matches(job, rule) is False


def test_matches_any_of_multiple_title_keywords(app: Flask) -> None:
    with app.app_context():
        user = _make_user()
        rule = _make_rule(user.id, ["golang", "rust"], ["distributed"])
        job = _make_job(user.id)
        assert matches(job, rule) is True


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


def test_preview_count_isolated_per_user(app: Flask) -> None:
    with app.app_context():
        user_a = _make_user("pc-a@example.com")
        user_b = _make_user("pc-b@example.com")
        rule_a = _make_rule(user_a.id, ["rust"], ["distributed"], scope="all")
        _make_job(user_b.id, title="Rust Engineer", description="distributed systems")
        assert preview_count(user_a.id, rule_a) == 0
