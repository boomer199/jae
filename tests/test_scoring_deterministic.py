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
        assert ctx.profile == {}


def test_build_context_structured_profile_populates_skills_and_profile(app: Flask) -> None:
    from jae.core.models import CandidateProfile
    from jae.scoring.profile import build_context

    structured = {
        "languages": {"expert": ["Python"], "proficient": ["TypeScript"], "familiar": ["Go"]},
        "frameworks_and_tools": {"expert": ["Django"], "proficient": ["React"]},
        "locations": {"preferred": ["Remote"]},
        "work_style": {"deal_breakers": ["no equity"]},
    }
    with app.app_context():
        user = _make_user("d@example.com")
        db.session.add(
            CandidateProfile(
                user_id=user.id, facts="ignored-fallback", structured_profile=structured
            )
        )
        db.session.commit()

        ctx = build_context(user.id)
        assert set(ctx.skills) == {"Python", "TypeScript", "Go", "Django", "React"}
        assert ctx.profile == structured
        # facts-based fallback heuristic is NOT used when a structured_profile is present.
        assert "ignored-fallback" not in ctx.skills


def test_score_job_computes_exact_weighted_sum(app: Flask, monkeypatch: Any) -> None:
    from jae.core.models import Job, ScoringDimension, ScoringProfile
    from jae.scoring import deterministic
    from jae.scoring.registry import ScoreContext

    def fake_get(key: str) -> Any:
        raws = {"role_match": 80, "seniority_fit": 40, "comp": 10}
        return lambda job, config, ctx: raws[key]

    monkeypatch.setattr(deterministic.registry, "get", fake_get)

    with app.app_context():
        job = Job(dedup_hash="h", company="A", title="T")
        profile = ScoringProfile(user_id=1)
        dims = [
            ScoringDimension(profile_id=1, key="role_match", weight=20, config={}, position=0),
            ScoringDimension(profile_id=1, key="seniority_fit", weight=10, config={}, position=1),
            ScoringDimension(profile_id=1, key="comp", weight=0, config={}, position=2),
        ]
        ctx = ScoreContext()

        score, breakdown = deterministic.score_job(job, profile, dims, ctx)

        assert breakdown == {
            "role_match": {"raw": 80, "weight": 20, "required": False, "min_raw": 50},
            "seniority_fit": {"raw": 40, "weight": 10, "required": False, "min_raw": 50},
            "comp": {"raw": 10, "weight": 0, "required": False, "min_raw": 50},
            "_gate": {"passed": True, "required_keys": []},
        }
        # zero-weight "comp" excluded from the weighted average
        assert score == round((20 * 80 + 10 * 40) / (20 + 10))


def test_score_job_all_zero_weight_falls_back_to_neutral_but_keeps_breakdown(
    app: Flask, monkeypatch: Any
) -> None:
    from jae.core.models import Job, ScoringDimension, ScoringProfile
    from jae.scoring import deterministic
    from jae.scoring.defaults import NEUTRAL
    from jae.scoring.registry import ScoreContext

    monkeypatch.setattr(deterministic.registry, "get", lambda key: lambda j, c, x: 99)

    with app.app_context():
        job = Job(dedup_hash="h", company="A", title="T")
        profile = ScoringProfile(user_id=1)
        dims = [ScoringDimension(profile_id=1, key="role_match", weight=0, config={}, position=0)]

        score, breakdown = deterministic.score_job(job, profile, dims, ScoreContext())

        # weight_total == 0 (the only dim has weight 0) -> no dimension actually contributes to
        # the average, so this falls back to NEUTRAL, not 0.
        assert score == NEUTRAL
        assert breakdown == {
            "role_match": {"raw": 99, "weight": 0, "required": False, "min_raw": 50},
            "_gate": {"passed": True, "required_keys": []},
        }


def test_score_job_excludes_none_dims_so_lone_signal_dominates(
    app: Flask, monkeypatch: Any
) -> None:
    """A job that only matches the one dimension the user actually configured should score near
    100 -- the other 8 unconfigured (no-signal / None) dimensions must be excluded from the
    weighted average entirely, not dilute it toward 50 the way the old NEUTRAL fallback did."""
    from jae.core.models import Job, ScoringDimension, ScoringProfile
    from jae.scoring import deterministic
    from jae.scoring.registry import ScoreContext

    def fake_get(key: str) -> Any:
        if key == "role_match":
            return lambda job, config, ctx: 100
        return lambda job, config, ctx: None

    monkeypatch.setattr(deterministic.registry, "get", fake_get)

    with app.app_context():
        job = Job(dedup_hash="h", company="A", title="T")
        profile = ScoringProfile(user_id=1)
        dims = [
            ScoringDimension(profile_id=1, key="role_match", weight=20, config={}, position=0),
            ScoringDimension(profile_id=1, key="seniority_fit", weight=12, config={}, position=1),
            ScoringDimension(profile_id=1, key="location", weight=12, config={}, position=2),
        ]

        score, breakdown = deterministic.score_job(job, profile, dims, ScoreContext())

        assert score == 100
        assert breakdown == {
            "role_match": {"raw": 100, "weight": 20, "required": False, "min_raw": 50},
            "seniority_fit": {"raw": None, "weight": 12, "required": False, "min_raw": 50},
            "location": {"raw": None, "weight": 12, "required": False, "min_raw": 50},
            "_gate": {"passed": True, "required_keys": []},
        }


def test_score_job_all_none_dims_falls_back_to_neutral(app: Flask, monkeypatch: Any) -> None:
    """When every dimension has no signal at all (all None), there is nothing to average --
    fall back to NEUTRAL (50) rather than crashing on a zero-denominator or scoring 0."""
    from jae.core.models import Job, ScoringDimension, ScoringProfile
    from jae.scoring import deterministic
    from jae.scoring.defaults import NEUTRAL
    from jae.scoring.registry import ScoreContext

    monkeypatch.setattr(deterministic.registry, "get", lambda key: lambda j, c, x: None)

    with app.app_context():
        job = Job(dedup_hash="h", company="A", title="T")
        profile = ScoringProfile(user_id=1)
        dims = [
            ScoringDimension(profile_id=1, key="role_match", weight=20, config={}, position=0),
            ScoringDimension(profile_id=1, key="seniority_fit", weight=12, config={}, position=1),
        ]

        score, breakdown = deterministic.score_job(job, profile, dims, ScoreContext())

        assert score == NEUTRAL
        assert breakdown == {
            "role_match": {"raw": None, "weight": 20, "required": False, "min_raw": 50},
            "seniority_fit": {"raw": None, "weight": 12, "required": False, "min_raw": 50},
            "_gate": {"passed": True, "required_keys": []},
        }


def test_score_job_no_required_dims_is_unbanded_full_range(app: Flask, monkeypatch: Any) -> None:
    """(a) With zero required dimensions the gate is a no-op: score is exactly the plain
    weighted average (unchanged full 0-100 behavior), never rescaled into a band. Picking a base
    of 10 makes this unambiguous -- a pass-band would put it at 60 + round(10*0.4) = 64 and a
    fail-band would put it at round(10*0.59) = 6; neither matches the plain-average 10."""
    from jae.core.models import Job, ScoringDimension, ScoringProfile
    from jae.scoring import deterministic
    from jae.scoring.registry import ScoreContext

    monkeypatch.setattr(deterministic.registry, "get", lambda key: lambda j, c, x: 10)

    with app.app_context():
        job = Job(dedup_hash="h", company="A", title="T")
        profile = ScoringProfile(user_id=1)
        dims = [ScoringDimension(profile_id=1, key="role_match", weight=20, config={}, position=0)]

        score, breakdown = deterministic.score_job(job, profile, dims, ScoreContext())

        assert score == 10
        assert breakdown["_gate"] == {"passed": True, "required_keys": []}


def test_score_job_required_dim_pass_bands_score_into_60_100(app: Flask, monkeypatch: Any) -> None:
    """(b) A job that passes its required dimension(s) lands in 60-100, ranked within that band
    by the "quality" (non-required) dimensions' weighted average."""
    from jae.core.models import Job, ScoringDimension, ScoringProfile
    from jae.scoring import deterministic
    from jae.scoring.registry import ScoreContext

    def fake_get(key: str) -> Any:
        raws = {"role_match": 100, "seniority_fit": 20}
        return lambda job, config, ctx: raws[key]

    monkeypatch.setattr(deterministic.registry, "get", fake_get)

    with app.app_context():
        job = Job(dedup_hash="h", company="A", title="T")
        profile = ScoringProfile(user_id=1)
        dims = [
            ScoringDimension(
                profile_id=1,
                key="role_match",
                weight=20,
                config={"required": True, "min_raw": 50},
                position=0,
            ),
            ScoringDimension(profile_id=1, key="seniority_fit", weight=10, config={}, position=1),
        ]

        score, breakdown = deterministic.score_job(job, profile, dims, ScoreContext())

        assert breakdown["_gate"] == {"passed": True, "required_keys": ["role_match"]}
        assert breakdown["role_match"] == {
            "raw": 100,
            "weight": 20,
            "required": True,
            "min_raw": 50,
        }
        # role_match is excluded from the "scoring" average -- only seniority_fit (raw 20)
        # contributes to base, which then gets rescaled into the 60-100 pass band.
        base = 20
        assert score == 60 + round(base * 40 / 100)
        assert 60 <= score <= 100


def test_score_job_required_dim_fail_caps_score_at_59(app: Flask, monkeypatch: Any) -> None:
    """(c) A job that fails a required dimension is capped in 0-59 no matter how good its other
    "quality" dimensions look -- a hard requirement can't be out-averaged."""
    from jae.core.models import Job, ScoringDimension, ScoringProfile
    from jae.scoring import deterministic
    from jae.scoring.registry import ScoreContext

    def fake_get(key: str) -> Any:
        raws = {"role_match": 10, "seniority_fit": 90}
        return lambda job, config, ctx: raws[key]

    monkeypatch.setattr(deterministic.registry, "get", fake_get)

    with app.app_context():
        job = Job(dedup_hash="h", company="A", title="T")
        profile = ScoringProfile(user_id=1)
        dims = [
            ScoringDimension(
                profile_id=1,
                key="role_match",
                weight=20,
                config={"required": True, "min_raw": 50},
                position=0,
            ),
            ScoringDimension(profile_id=1, key="seniority_fit", weight=10, config={}, position=1),
        ]

        score, breakdown = deterministic.score_job(job, profile, dims, ScoreContext())

        assert breakdown["_gate"] == {"passed": False, "required_keys": ["role_match"]}
        base = 90
        assert score == round(base * 59 / 100)
        assert score <= 59


def test_score_job_required_dim_with_no_signal_fails_the_gate(app: Flask, monkeypatch: Any) -> None:
    """A required dimension that has no signal at all (raw=None -- e.g. the job has no
    description to check) must fail the gate exactly like a too-low raw, not pass by default."""
    from jae.core.models import Job, ScoringDimension, ScoringProfile
    from jae.scoring import deterministic
    from jae.scoring.registry import ScoreContext

    monkeypatch.setattr(deterministic.registry, "get", lambda key: lambda j, c, x: None)

    with app.app_context():
        job = Job(dedup_hash="h", company="A", title="T")
        profile = ScoringProfile(user_id=1)
        dims = [
            ScoringDimension(
                profile_id=1,
                key="role_match",
                weight=20,
                config={"required": True, "min_raw": 50},
                position=0,
            ),
        ]

        score, breakdown = deterministic.score_job(job, profile, dims, ScoreContext())

        assert breakdown["_gate"] == {"passed": False, "required_keys": ["role_match"]}
        assert score <= 59


def test_score_job_required_role_and_seniority_gate_only_lets_swe_interns_through(
    app: Flask,
) -> None:
    """End-to-end with the real (non-mocked) dimension registry: role_match required (SWE
    titles) + seniority_fit required (intern) -- only a SWE internship clears 60; a senior SWE
    role or a non-SWE role is capped below 60, per the spec example."""
    import jae.scoring.dimensions  # noqa: F401 -- populates the registry
    from jae.core.models import Job, ScoringDimension, ScoringProfile
    from jae.scoring import deterministic
    from jae.scoring.registry import ScoreContext

    with app.app_context():
        profile = ScoringProfile(user_id=1)
        dims = [
            ScoringDimension(
                profile_id=1,
                key="role_match",
                weight=20,
                config={
                    "include_titles": ["software engineer"],
                    "required": True,
                    "min_raw": 60,
                },
                position=0,
            ),
            ScoringDimension(
                profile_id=1,
                key="seniority_fit",
                weight=12,
                config={"desired_levels": ["intern"], "required": True, "min_raw": 60},
                position=1,
            ),
            ScoringDimension(profile_id=1, key="recency", weight=10, config={}, position=2),
        ]
        ctx = ScoreContext()

        swe_intern = Job(dedup_hash="h1", company="A", title="Software Engineer Intern")
        score, _ = deterministic.score_job(swe_intern, profile, dims, ctx)
        assert score >= 60

        senior_swe = Job(dedup_hash="h2", company="A", title="Senior Software Engineer")
        score, _ = deterministic.score_job(senior_swe, profile, dims, ctx)
        assert score < 60

        non_swe_intern = Job(dedup_hash="h3", company="A", title="Marketing Intern")
        score, _ = deterministic.score_job(non_swe_intern, profile, dims, ctx)
        assert score < 60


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


def test_recompute_from_breakdown_empty_or_all_zero_falls_back_to_neutral() -> None:
    from jae.scoring.defaults import NEUTRAL
    from jae.scoring.deterministic import recompute_from_breakdown

    assert recompute_from_breakdown({}, {}) == NEUTRAL
    breakdown = {"role_match": {"raw": 80, "weight": 20}}
    assert recompute_from_breakdown(breakdown, {"role_match": 0}) == NEUTRAL


def test_recompute_from_breakdown_excludes_null_raw_entries() -> None:
    """A stored breakdown entry with raw=None (no signal) must be excluded from the re-weight,
    matching score_job's aggregation -- otherwise re-weighting would coerce None to 0 and drag
    the live re-rank preview toward the bottom for jobs missing data on an unconfigured dim."""
    from jae.scoring.deterministic import recompute_from_breakdown

    breakdown = {
        "role_match": {"raw": 100, "weight": 20},
        "location": {"raw": None, "weight": 20},
    }
    assert recompute_from_breakdown(breakdown, {"role_match": 20, "location": 20}) == 100


def test_recompute_from_breakdown_reproduces_the_required_gate_band() -> None:
    """(d) recompute_from_breakdown must replicate the SAME gate/banding score_job would
    produce, purely from each entry's stored required/min_raw/raw -- so the frontend live-rerank
    preview matches the server without re-running any dimension logic."""
    from jae.scoring.deterministic import recompute_from_breakdown

    passing = {
        "role_match": {"raw": 100, "weight": 20, "required": True, "min_raw": 50},
        "seniority_fit": {"raw": 20, "weight": 12, "required": False, "min_raw": 50},
        "_gate": {"passed": True, "required_keys": ["role_match"]},
    }
    score = recompute_from_breakdown(passing, {"seniority_fit": 12})
    assert score == 60 + round(20 * 40 / 100)
    assert 60 <= score <= 100

    failing = {
        "role_match": {"raw": 10, "weight": 20, "required": True, "min_raw": 50},
        "seniority_fit": {"raw": 90, "weight": 12, "required": False, "min_raw": 50},
        "_gate": {"passed": False, "required_keys": ["role_match"]},
    }
    score = recompute_from_breakdown(failing, {"seniority_fit": 12})
    assert score == round(90 * 59 / 100)
    assert score <= 59

    # A required dim with no signal (null raw) fails the gate just like a too-low raw, and
    # boosting the scoring dim's weight can't rescue it out of the fail band.
    missing_signal = {
        "role_match": {"raw": None, "weight": 20, "required": True, "min_raw": 50},
        "seniority_fit": {"raw": 90, "weight": 12, "required": False, "min_raw": 50},
    }
    assert recompute_from_breakdown(missing_signal, {"seniority_fit": 999}) <= 59


def test_recompute_from_breakdown_round_trips_score_job_exactly(
    app: Flask, monkeypatch: Any
) -> None:
    """recompute_from_breakdown fed the exact breakdown + weights score_job just produced must
    reproduce the exact same banded score -- the property the live-preview UI relies on."""
    from jae.core.models import Job, ScoringDimension, ScoringProfile
    from jae.scoring import deterministic
    from jae.scoring.registry import ScoreContext

    def fake_get(key: str) -> Any:
        raws = {"role_match": 100, "seniority_fit": 20}
        return lambda job, config, ctx: raws[key]

    monkeypatch.setattr(deterministic.registry, "get", fake_get)

    with app.app_context():
        job = Job(dedup_hash="h", company="A", title="T")
        profile = ScoringProfile(user_id=1)
        dims = [
            ScoringDimension(
                profile_id=1,
                key="role_match",
                weight=20,
                config={"required": True, "min_raw": 50},
                position=0,
            ),
            ScoringDimension(profile_id=1, key="seniority_fit", weight=12, config={}, position=1),
        ]

        score, breakdown = deterministic.score_job(job, profile, dims, ScoreContext())

    weights = {d.key: d.weight for d in dims}
    assert deterministic.recompute_from_breakdown(breakdown, weights) == score


def test_score_user_jobs_writes_scores_and_respects_only_unscored(app: Flask) -> None:
    """Scores catalog jobs into this user's job_user_state overlay -- never onto the shared
    Job row, which no longer even has a deterministic_score column."""
    from jae.core.models import Job, JobUserState
    from jae.scoring.deterministic import score_user_jobs

    with app.app_context():
        user = _make_user("d@example.com")
        db.session.add_all(
            [
                Job(dedup_hash="h1", company="Acme", title="Backend Engineer", source_key="gh"),
                Job(dedup_hash="h2", company="Acme", title="Frontend Engineer", source_key="gh"),
            ]
        )
        db.session.commit()

        scored = score_user_jobs(user.id)
        assert scored == 2

        jobs = db.session.query(Job).order_by(Job.dedup_hash).all()
        states = {
            s.job_id: s for s in db.session.query(JobUserState).filter_by(user_id=user.id).all()
        }
        assert len(states) == 2
        for job in jobs:
            state = states[job.id]
            assert state.deterministic_score is not None
            assert 0 <= state.deterministic_score <= 100
            assert state.deterministic_breakdown is not None
            # 9 dims + the top-level "_gate" entry (no required dims on the default profile, so
            # it's a no-op: {"passed": True, "required_keys": []}).
            assert len(state.deterministic_breakdown) == 10
            assert state.deterministic_breakdown["_gate"] == {"passed": True, "required_keys": []}

        db.session.add(Job(dedup_hash="h3", company="Acme", title="New Role", source_key="gh"))
        db.session.commit()

        scored_again = score_user_jobs(user.id, only_unscored=True)
        assert scored_again == 1


def test_score_user_jobs_only_unscored_includes_a_row_with_a_null_score(app: Flask) -> None:
    """The target set is "overlay row missing OR deterministic_score IS NULL" -- a job that
    already has an overlay row (e.g. from triage) but hasn't been scored yet must still be
    picked up by only_unscored=True, not just brand-new (no-overlay-row-at-all) jobs."""
    from jae.core.models import Job
    from jae.jobs.overlay import get_or_create_job_user_state
    from jae.scoring.deterministic import score_user_jobs

    with app.app_context():
        user = _make_user("e@example.com")
        job = Job(dedup_hash="h1", company="Acme", title="Backend Engineer", source_key="gh")
        db.session.add(job)
        db.session.commit()

        state = get_or_create_job_user_state(user.id, job.id)
        state.review_status = "shortlisted"
        db.session.commit()
        assert state.deterministic_score is None

        scored = score_user_jobs(user.id, only_unscored=True)
        assert scored == 1
        db.session.refresh(state)
        assert state.deterministic_score is not None
        # triage state set before scoring survives the write.
        assert state.review_status == "shortlisted"


def test_score_user_jobs_is_scoped_per_user(app: Flask) -> None:
    """Scoring for one user must never create or touch another user's overlay rows on the
    same shared catalog job."""
    from jae.core.models import Job, JobUserState
    from jae.scoring.deterministic import score_user_jobs

    with app.app_context():
        user_a = _make_user("f@example.com")
        user_b = _make_user("g@example.com")
        job = Job(dedup_hash="h1", company="Acme", title="Backend Engineer", source_key="gh")
        db.session.add(job)
        db.session.commit()

        scored = score_user_jobs(user_a.id)
        assert scored == 1

        assert (
            db.session.query(JobUserState).filter_by(user_id=user_a.id, job_id=job.id).one()
        ).deterministic_score is not None
        assert (
            db.session.query(JobUserState).filter_by(user_id=user_b.id, job_id=job.id).one_or_none()
        ) is None


def test_score_user_jobs_only_unscored_false_rescores_everything_in_the_cap(
    app: Flask, monkeypatch: Any
) -> None:
    """only_unscored=False re-scores every active job in the (still-capped) target set, even
    ones whose overlay already carries a deterministic_score."""
    from jae.core.models import Job
    from jae.scoring import deterministic
    from jae.scoring.deterministic import score_user_jobs

    with app.app_context():
        user = _make_user("h@example.com")
        db.session.add_all(
            [
                Job(dedup_hash="h1", company="Acme", title="Backend Engineer", source_key="gh"),
                Job(dedup_hash="h2", company="Acme", title="Frontend Engineer", source_key="gh"),
            ]
        )
        db.session.commit()

        assert score_user_jobs(user.id, only_unscored=True) == 2
        # Nothing left unscored for this user...
        assert score_user_jobs(user.id, only_unscored=True) == 0
        # ...but a full re-score still visits both, bounded by SCORE_BATCH_CAP.
        monkeypatch.setattr(deterministic, "SCORE_BATCH_CAP", 1)
        assert score_user_jobs(user.id, only_unscored=False) == 1
