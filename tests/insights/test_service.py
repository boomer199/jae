"""Tests for the insights aggregation service: per-section numbers over a seeded fixture, the
reached-stage/outcome derivations, weekly bucketing, small-N null suppression, and range filters."""

from datetime import UTC, datetime, timedelta

from tests.insights.conftest import (
    add_favorite,
    add_import_source,
    add_job,
    add_role_type,
    make_user,
    move,
    stage,
    track,
)

from jae.extensions import db
from jae.insights import service


def test_range_start_computes_window_or_none() -> None:
    now = datetime(2026, 8, 1, tzinfo=UTC)
    assert service.range_start("all", now) is None
    assert service.range_start("30d", now) == now - timedelta(days=30)
    assert service.range_start("90d", now) == now - timedelta(days=90)
    assert service.range_start("12mo", now) == now - timedelta(days=365)


def test_rate_and_median_suppress_below_min_n() -> None:
    assert service._rate(3, 3) is None  # denom < 5
    assert service._rate(2, 10) == 0.2
    assert service._median([1.0, 2.0]) is None  # < 5 samples
    assert service._median([1.0, 2.0, 3.0, 4.0, 5.0]) == 3.0


def test_funnel_reaches_stages_via_transition_history(app) -> None:
    with app.app_context():
        uid = make_user()
        now = datetime(2026, 8, 1, tzinfo=UTC)
        # 6 apps: all reach applied; 5 reach interview; 2 reach offer; 1 rejected after interview.
        for i in range(6):
            job = add_job(uid, discovered_at=now - timedelta(days=10))
            a = track(uid, job, created_at=now - timedelta(days=9))
            if i < 5:
                move(a, stage(uid, "phone_screen"), at=now - timedelta(days=8))
                move(a, stage(uid, "interview"), at=now - timedelta(days=7))
            if i < 2:
                move(a, stage(uid, "offer"), at=now - timedelta(days=6))
            if i == 4:
                # Rejected after interview — still counts as "reached interview" below.
                move(a, stage(uid, "rejected"), at=now - timedelta(days=5))
        db.session.commit()
        out = service.funnel_section(db.session, uid, service.range_start("90d", now), now)

    assert out["total_applications"] == 6
    reached = {s["key"]: s["reached_count"] for s in out["stages"]}
    assert reached["applied"] == 6
    assert reached["interview"] == 5  # includes the one later rejected
    assert reached["offer"] == 2
    assert out["outcomes"]["denominator"] == 6
    assert out["outcomes"]["interview_rate"] == round(5 / 6, 4)
    assert out["outcomes"]["rejection_rate"] == round(1 / 6, 4)


def test_funnel_empty_user_returns_zeros(app) -> None:
    with app.app_context():
        uid = make_user()
        db.session.commit()
        out = service.funnel_section(db.session, uid, None, datetime(2026, 8, 1, tzinfo=UTC))
    assert out["total_applications"] == 0
    assert out["outcomes"]["interview_rate"] is None
    assert out["stuck"] == []


def test_activity_buckets_by_week(app) -> None:
    with app.app_context():
        uid = make_user()
        now = datetime(2026, 8, 1, tzinfo=UTC)
        add_job(uid, discovered_at=now - timedelta(days=2))
        add_job(uid, discovered_at=now - timedelta(days=9))
        db.session.commit()
        out = service.activity_section(db.session, uid, service.range_start("30d", now), now)
    assert len(out["weeks"]) == len(out["discovered"])
    assert sum(out["discovered"]) == 2


def test_activity_advanced_counts_only_forward_moves(app) -> None:
    with app.app_context():
        uid = make_user()
        now = datetime(2026, 8, 1, tzinfo=UTC)
        job = add_job(uid, discovered_at=now - timedelta(days=10))
        # Track-in (from=None -> applied), then one forward move (applied -> interview), then
        # one closing move (interview -> rejected) — only the forward move should count.
        a = track(uid, job, created_at=now - timedelta(days=9))
        move(a, stage(uid, "interview"), at=now - timedelta(days=8))
        move(a, stage(uid, "rejected"), at=now - timedelta(days=7))
        db.session.commit()
        out = service.activity_section(db.session, uid, service.range_start("90d", now), now)
    assert sum(out["advanced"]) == 1


def test_scoring_distribution_calibration_and_threshold(app) -> None:
    with app.app_context():
        uid = make_user()
        now = datetime(2026, 8, 1, tzinfo=UTC)
        for score in (95, 92, 88, 40, 30):
            add_job(uid, ai_score=score, discovered_at=now - timedelta(days=3))
        db.session.commit()
        out = service.scoring_section(db.session, uid, service.range_start("90d", now), now)
    assert out["threshold"] == 70
    assert out["scored_count"] == 5
    assert out["above_threshold_count"] == 3
    assert sum(b["count"] for b in out["ai_distribution"]) == 5
    assert out["discovery_funnel"]["discovered"] == 5
    assert out["discovery_funnel"]["scored"] == 5
    # calibration buckets present with app counts (rates null when sparse)
    assert any(b["bucket"] == "85-100" for b in out["calibration"])


def test_scoring_calibration_includes_apps_whose_job_predates_range(app) -> None:
    with app.app_context():
        uid = make_user()
        now = datetime(2026, 8, 1, tzinfo=UTC)
        # Job discovered well before the 90d range, but its application was created in-range:
        # calibration should still count it (it filters on application date, not job date).
        job = add_job(uid, ai_score=90, discovered_at=now - timedelta(days=200))
        track(uid, job, created_at=now - timedelta(days=3))
        db.session.commit()
        out = service.scoring_section(db.session, uid, service.range_start("90d", now), now)
    bucket = next(b for b in out["calibration"] if b["bucket"] == "85-100")
    assert bucket["applications"] == 1


def test_sources_rollup(app) -> None:
    with app.app_context():
        uid = make_user()
        now = datetime(2026, 8, 1, tzinfo=UTC)
        for _ in range(3):
            add_job(
                uid, source_key="greenhouse", ai_score=80, discovered_at=now - timedelta(days=1)
            )
        add_job(uid, source_key="lever", ai_score=60, discovered_at=now - timedelta(days=1))
        db.session.commit()
        out = service.sources_section(db.session, uid, service.range_start("90d", now), now)
    rows = {r["source"]: r for r in out["sources"]}
    assert rows["greenhouse"]["jobs"] == 3
    assert rows["greenhouse"]["avg_ai_score"] == 80.0


def test_companies_and_roles(app) -> None:
    with app.app_context():
        uid = make_user()
        now = datetime(2026, 8, 1, tzinfo=UTC)
        for company in ("Acme", "Acme", "Globex"):
            job = add_job(uid, company=company, discovered_at=now - timedelta(days=2))
            track(uid, job, created_at=now - timedelta(days=1))
        db.session.commit()
        out = service.companies_section(db.session, uid, service.range_start("90d", now), now)
    top = {c["company"]: c["applications"] for c in out["top"]}
    assert top["Acme"] == 2
    assert out["favorites_total"] == 0


def test_sources_import_run_yield(app) -> None:
    with app.app_context():
        uid = make_user()
        now = datetime(2026, 8, 1, tzinfo=UTC)
        add_job(uid, source_key="greenhouse", discovered_at=now - timedelta(days=1))
        add_job(uid, source_key="greenhouse", discovered_at=now - timedelta(days=1))
        add_import_source(
            uid,
            "greenhouse",
            fetched=10,
            added=7,
            duplicates=2,
            errors=1,
            started_at=now - timedelta(days=1),
        )
        db.session.commit()
        out = service.sources_section(db.session, uid, service.range_start("90d", now), now)
    row = next(r for r in out["sources"] if r["source"] == "greenhouse")
    assert row["fetched"] == 10
    assert row["added"] == 7
    assert row["duplicates"] == 2
    assert row["errors"] == 1


def test_companies_by_role_funnel(app) -> None:
    with app.app_context():
        uid = make_user()
        now = datetime(2026, 8, 1, tzinfo=UTC)
        role = add_role_type(uid)
        apps = []
        for _ in range(3):
            job = add_job(uid, role_type_id=role.id, discovered_at=now - timedelta(days=5))
            apps.append(track(uid, job, created_at=now - timedelta(days=4)))
        move(apps[0], stage(uid, "phone_screen"), at=now - timedelta(days=3))
        move(apps[0], stage(uid, "interview"), at=now - timedelta(days=2))
        move(apps[0], stage(uid, "offer"), at=now - timedelta(days=1))
        move(apps[1], stage(uid, "phone_screen"), at=now - timedelta(days=3))
        move(apps[1], stage(uid, "interview"), at=now - timedelta(days=2))
        db.session.commit()
        out = service.companies_section(db.session, uid, service.range_start("90d", now), now)
    row = next(r for r in out["by_role"] if r["role"] == "SWE")
    assert row["applied"] == 3
    assert row["interview"] == 2
    assert row["offer"] == 1


def test_companies_favorites_converted(app) -> None:
    with app.app_context():
        uid = make_user()
        now = datetime(2026, 8, 1, tzinfo=UTC)
        job = add_job(uid, company="Acme", discovered_at=now - timedelta(days=2))
        track(uid, job, created_at=now - timedelta(days=1))
        add_favorite(uid, "Acme")
        add_favorite(uid, "Globex")
        db.session.commit()
        out = service.companies_section(db.session, uid, service.range_start("90d", now), now)
    assert out["favorites_total"] == 2
    assert out["favorites_converted"] == 1


def test_companies_reached_interview(app) -> None:
    with app.app_context():
        uid = make_user()
        now = datetime(2026, 8, 1, tzinfo=UTC)
        job = add_job(uid, company="Acme", discovered_at=now - timedelta(days=3))
        a = track(uid, job, created_at=now - timedelta(days=2))
        move(a, stage(uid, "phone_screen"), at=now - timedelta(days=1, hours=12))
        move(a, stage(uid, "interview"), at=now - timedelta(days=1))
        db.session.commit()
        out = service.companies_section(db.session, uid, service.range_start("90d", now), now)
    row = next(c for c in out["top"] if c["company"] == "Acme")
    assert row["reached_interview"] == 1


def test_spend_section_totals_and_series(app) -> None:
    from tests.insights.conftest import add_spend

    with app.app_context():
        uid = make_user()
        now = datetime(2026, 8, 1, tzinfo=UTC)
        add_spend(
            uid,
            source="ai_scoring",
            model="claude-sonnet-5",
            cost=0.10,
            job_count=5,
            created_at=now - timedelta(days=2),
        )
        add_spend(
            uid,
            source="materials",
            model="claude-sonnet-5",
            cost=0.05,
            created_at=now - timedelta(days=2),
        )
        db.session.commit()
        out = service.spend_section(db.session, uid, service.range_start("30d", now), now)
    assert round(out["total_usd"], 2) == 0.15
    assert {r["source"] for r in out["by_source"]} == {"ai_scoring", "materials"}
    assert out["efficiency"]["cost_per_job_scored"] == round(0.10 / 5, 4)


def test_spend_section_cost_per_application_is_range_scoped(app) -> None:
    from tests.insights.conftest import add_spend

    with app.app_context():
        uid = make_user()
        now = datetime(2026, 8, 1, tzinfo=UTC)
        add_spend(
            uid,
            source="materials",
            model="claude-sonnet-5",
            cost=0.30,
            created_at=now - timedelta(days=2),
        )
        for _ in range(2):
            job = add_job(uid, discovered_at=now - timedelta(days=3))
            track(uid, job, created_at=now - timedelta(days=2))
        old_job = add_job(uid, discovered_at=now - timedelta(days=210))
        track(uid, old_job, created_at=now - timedelta(days=200))
        db.session.commit()
        out = service.spend_section(db.session, uid, service.range_start("30d", now), now)
    materials_cost = next(r["usd"] for r in out["by_source"] if r["source"] == "materials")
    assert out["efficiency"]["cost_per_application"] == round(materials_cost / 2, 4)


def test_build_insights_returns_all_sections(app) -> None:
    with app.app_context():
        uid = make_user()
        out = service.build_insights(db.session, uid, "90d", now=datetime(2026, 8, 1, tzinfo=UTC))
    assert out["range"] == "90d"
    assert set(out) == {"range", "funnel", "activity", "scoring", "sources", "companies", "spend"}
