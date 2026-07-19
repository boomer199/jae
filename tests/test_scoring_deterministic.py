"""Tests for the Task 4 deterministic aggregator + default profile seeding: idempotent profile
creation, the weighted-sum aggregation, the pure re-weight helper, and the batch runner.
"""

from typing import Any

from flask import Flask

from jae.extensions import db


def _make_user(email: str) -> Any:
    from jae.core.models import User

    user = User(email=email, password_hash="x", display_name="U")
    db.session.add(user)
    db.session.flush()
    return user


def test_get_or_create_default_profile_is_idempotent_with_nine_dims(app: Flask) -> None:
    from jae.core.models import ScoringDimension
    from jae.scoring.defaults import DEFAULT_DIMENSIONS
    from jae.scoring.profile import get_or_create_default_profile

    with app.app_context():
        user = _make_user("a@example.com")
        db.session.commit()

        p1 = get_or_create_default_profile(user.id)
        p2 = get_or_create_default_profile(user.id)
        assert p1.id == p2.id

        dims = db.session.query(ScoringDimension).filter_by(profile_id=p1.id).all()
        assert len(dims) == 9
        assert {d.key for d in dims} == {e["key"] for e in DEFAULT_DIMENSIONS}
        weights = {d.key: d.weight for d in dims}
        assert weights == {e["key"]: e["weight"] for e in DEFAULT_DIMENSIONS}


def test_build_context_pulls_facts_and_dimension_intents(app: Flask) -> None:
    from jae.core.models import CandidateProfile
    from jae.scoring.profile import build_context

    with app.app_context():
        user = _make_user("b@example.com")
        db.session.add(
            CandidateProfile(user_id=user.id, facts="Python\nDjango, remote only; US-based")
        )
        db.session.commit()

        ctx = build_context(user.id)
        assert "Python" in ctx.skills
        assert "Django" in ctx.skills
        assert len(ctx.profile_intents) == 9
        assert ctx.profile_intents["role_match"]  # non-empty default intent text


def test_build_context_empty_candidate_profile_yields_no_skills(app: Flask) -> None:
    from jae.scoring.profile import build_context

    with app.app_context():
        user = _make_user("c@example.com")
        db.session.commit()
        ctx = build_context(user.id)
        assert ctx.skills == []


def test_score_job_computes_exact_weighted_sum(app: Flask, monkeypatch: Any) -> None:
    from jae.core.models import Job, ScoringDimension, ScoringProfile
    from jae.scoring import deterministic
    from jae.scoring.registry import ScoreContext

    def fake_get(key: str) -> Any:
        raws = {"role_match": 80, "seniority_fit": 40, "comp": 10}
        return lambda job, config, ctx: raws[key]

    monkeypatch.setattr(deterministic.registry, "get", fake_get)

    with app.app_context():
        job = Job(user_id=1, dedup_hash="h", company="A", title="T")
        profile = ScoringProfile(user_id=1)
        dims = [
            ScoringDimension(profile_id=1, key="role_match", weight=20, config={}, position=0),
            ScoringDimension(profile_id=1, key="seniority_fit", weight=10, config={}, position=1),
            ScoringDimension(profile_id=1, key="comp", weight=0, config={}, position=2),
        ]
        ctx = ScoreContext()

        score, breakdown = deterministic.score_job(job, profile, dims, ctx)

        assert breakdown == {
            "role_match": {"raw": 80, "weight": 20},
            "seniority_fit": {"raw": 40, "weight": 10},
            "comp": {"raw": 10, "weight": 0},
        }
        # zero-weight "comp" excluded from the weighted average
        assert score == round((20 * 80 + 10 * 40) / (20 + 10))


def test_score_job_all_zero_weight_scores_zero_but_keeps_breakdown(
    app: Flask, monkeypatch: Any
) -> None:
    from jae.core.models import Job, ScoringDimension, ScoringProfile
    from jae.scoring import deterministic
    from jae.scoring.registry import ScoreContext

    monkeypatch.setattr(deterministic.registry, "get", lambda key: lambda j, c, x: 99)

    with app.app_context():
        job = Job(user_id=1, dedup_hash="h", company="A", title="T")
        profile = ScoringProfile(user_id=1)
        dims = [ScoringDimension(profile_id=1, key="role_match", weight=0, config={}, position=0)]

        score, breakdown = deterministic.score_job(job, profile, dims, ScoreContext())

        assert score == 0
        assert breakdown == {"role_match": {"raw": 99, "weight": 0}}


def test_recompute_from_breakdown_reweight_matches_hand_math() -> None:
    from jae.scoring.deterministic import recompute_from_breakdown

    breakdown = {
        "role_match": {"raw": 80, "weight": 20},
        "seniority_fit": {"raw": 40, "weight": 12},
    }

    base = recompute_from_breakdown(breakdown, {"role_match": 20, "seniority_fit": 12})
    assert base == round((20 * 80 + 12 * 40) / (20 + 12))

    doubled = recompute_from_breakdown(breakdown, {"role_match": 40, "seniority_fit": 12})
    assert doubled == round((40 * 80 + 12 * 40) / (40 + 12))
    assert doubled > base


def test_recompute_from_breakdown_empty_or_all_zero_is_zero() -> None:
    from jae.scoring.deterministic import recompute_from_breakdown

    assert recompute_from_breakdown({}, {}) == 0
    breakdown = {"role_match": {"raw": 80, "weight": 20}}
    assert recompute_from_breakdown(breakdown, {"role_match": 0}) == 0


def test_score_user_jobs_writes_scores_and_respects_only_unscored(app: Flask) -> None:
    from jae.core.models import Job
    from jae.scoring.deterministic import score_user_jobs

    with app.app_context():
        user = _make_user("d@example.com")
        db.session.add_all(
            [
                Job(
                    user_id=user.id,
                    dedup_hash="h1",
                    company="Acme",
                    title="Backend Engineer",
                    source_key="greenhouse",
                ),
                Job(
                    user_id=user.id,
                    dedup_hash="h2",
                    company="Acme",
                    title="Frontend Engineer",
                    source_key="greenhouse",
                ),
            ]
        )
        db.session.commit()

        scored = score_user_jobs(user.id)
        assert scored == 2

        jobs = db.session.query(Job).filter_by(user_id=user.id).all()
        for job in jobs:
            assert job.deterministic_score is not None
            assert 0 <= job.deterministic_score <= 100
            assert job.deterministic_breakdown is not None
            assert len(job.deterministic_breakdown) == 9

        db.session.add(
            Job(
                user_id=user.id,
                dedup_hash="h3",
                company="Acme",
                title="New Role",
                source_key="greenhouse",
            )
        )
        db.session.commit()

        scored_again = score_user_jobs(user.id, only_unscored=True)
        assert scored_again == 1
