"""Tests for the Phase 5c email address parser and application matcher."""

from flask import Flask

from jae.core.models import Application, Job, Stage, User
from jae.email_intake import match, parse
from jae.extensions import db


def test_parse_address_name_and_addr() -> None:
    assert parse.parse_address("Recruiting <jobs@stripe.com>") == ("jobs@stripe.com", "stripe.com")


def test_parse_address_bare() -> None:
    assert parse.parse_address("jobs@Stripe.com") == ("jobs@stripe.com", "stripe.com")


def _make_user(app: Flask, email: str = "match-a@example.com") -> User:
    user = User(email=email, password_hash="x", display_name="A")
    db.session.add(user)
    db.session.flush()
    return user


def _make_job_and_application(
    user: User,
    *,
    company: str,
    apply_url: str,
    stage_group: str = "open",
    dedup_hash: str = "hash1",
) -> Application:
    job = Job(
        user_id=user.id,
        dedup_hash=dedup_hash,
        company=company,
        title="Engineer",
        source_key="greenhouse",
        apply_url=apply_url,
    )
    stage = Stage(
        user_id=user.id,
        key=f"stage-{dedup_hash}",
        display_name="Stage",
        order=0,
        group_=stage_group,
    )
    db.session.add_all([job, stage])
    db.session.flush()
    application = Application(user_id=user.id, job_id=job.id, stage_id=stage.id)
    db.session.add(application)
    db.session.flush()
    return application


def test_match_applications_by_apply_url_host(app: Flask) -> None:
    with app.app_context():
        user = _make_user(app)
        application = _make_job_and_application(
            user,
            company="Stripe",
            apply_url="https://boards.greenhouse.io/stripe/jobs/12345",
        )
        # A different company with a non-matching apply_url host should not show up.
        _make_job_and_application(
            user,
            company="Other Co",
            apply_url="https://jobs.lever.co/otherco/1",
            dedup_hash="hash2",
        )

        matches = match.match_applications(
            user.id, from_domain="boards.greenhouse.io", from_addr="jobs@stripe.com", subject=""
        )
        assert [m.id for m in matches] == [application.id]


def test_match_applications_by_apply_url_host_strips_www(app: Flask) -> None:
    with app.app_context():
        user = _make_user(app)
        application = _make_job_and_application(
            user,
            company="Acme",
            apply_url="https://www.acme.com/careers/123",
        )

        matches = match.match_applications(
            user.id, from_domain="acme.com", from_addr="jobs@acme.com", subject=""
        )
        assert [m.id for m in matches] == [application.id]


def test_match_applications_by_company_in_subject(app: Flask) -> None:
    with app.app_context():
        user = _make_user(app)
        application = _make_job_and_application(
            user,
            company="Stripe",
            apply_url="https://someatsvendor.example/apply/1",
        )

        matches = match.match_applications(
            user.id,
            from_domain="mail.someunrelateddomain.example",
            from_addr="noreply@mail.someunrelateddomain.example",
            subject="Your Stripe application status",
        )
        assert [m.id for m in matches] == [application.id]


def test_match_applications_company_in_subject_requires_word_boundary(app: Flask) -> None:
    """ "Meta" must not match inside "metadata" -- only a whole-word occurrence counts."""
    with app.app_context():
        user = _make_user(app)
        _make_job_and_application(
            user,
            company="Meta",
            apply_url="https://someatsvendor.example/apply/1",
        )

        no_match = match.match_applications(
            user.id,
            from_domain="mail.someunrelateddomain.example",
            from_addr="noreply@mail.someunrelateddomain.example",
            subject="Your metadata report is ready",
        )
        assert no_match == []

        matches = match.match_applications(
            user.id,
            from_domain="mail.someunrelateddomain.example",
            from_addr="noreply@mail.someunrelateddomain.example",
            subject="Update from Meta on your application",
        )
        assert len(matches) == 1


def test_match_applications_no_match_returns_empty(app: Flask) -> None:
    with app.app_context():
        user = _make_user(app)
        _make_job_and_application(
            user,
            company="Stripe",
            apply_url="https://boards.greenhouse.io/stripe/jobs/12345",
        )

        matches = match.match_applications(
            user.id,
            from_domain="totallyunrelated.example",
            from_addr="noreply@totallyunrelated.example",
            subject="Newsletter",
        )
        assert matches == []


def test_open_apps_excludes_closed_group(app: Flask) -> None:
    with app.app_context():
        user = _make_user(app)
        open_app = _make_job_and_application(
            user, company="Stripe", apply_url="https://a.example/1", stage_group="open"
        )
        _make_job_and_application(
            user,
            company="Stripe",
            apply_url="https://a.example/2",
            stage_group="closed",
            dedup_hash="hash2",
        )

        matches = match.match_applications(
            user.id, from_domain="a.example", from_addr="x@a.example", subject=""
        )
        open_matches = match.open_apps(matches)
        assert [m.id for m in open_matches] == [open_app.id]


def test_best_open_match_returns_single_open_app(app: Flask) -> None:
    with app.app_context():
        user = _make_user(app)
        application = _make_job_and_application(
            user, company="Stripe", apply_url="https://a.example/1", stage_group="open"
        )

        matches = match.match_applications(
            user.id, from_domain="a.example", from_addr="x@a.example", subject=""
        )
        best = match.best_open_match(matches)
        assert best is not None
        assert best.id == application.id


def test_best_open_match_returns_none_when_multiple_open(app: Flask) -> None:
    with app.app_context():
        user = _make_user(app)
        _make_job_and_application(
            user, company="Stripe", apply_url="https://a.example/1", stage_group="open"
        )
        _make_job_and_application(
            user,
            company="Stripe",
            apply_url="https://a.example/2",
            stage_group="open",
            dedup_hash="hash2",
        )

        matches = match.match_applications(
            user.id, from_domain="a.example", from_addr="x@a.example", subject=""
        )
        best = match.best_open_match(matches)
        assert best is None


def test_best_open_match_returns_none_when_empty() -> None:
    assert match.best_open_match([]) is None
