"""Tests for the Phase 3 scoring schema — ScoringProfile, ScoringDimension, SpendLog."""

from flask import Flask

from jae.extensions import db


def test_scoring_profile_and_dimensions_roundtrip(app: Flask) -> None:
    from jae.core.models import ScoringDimension, ScoringProfile, User

    with app.app_context():
        user = User(email="a@example.com", password_hash="x", display_name="A")
        db.session.add(user)
        db.session.flush()
        profile = ScoringProfile(user_id=user.id)
        db.session.add(profile)
        db.session.flush()
        db.session.add(
            ScoringDimension(
                profile_id=profile.id,
                key="role_match",
                weight=20,
                intent_text="target backend roles",
                config={"include_titles": ["engineer"]},
                position=0,
            )
        )
        db.session.add(
            ScoringDimension(
                profile_id=profile.id,
                key="seniority_fit",
                weight=12,
                position=1,
            )
        )
        db.session.commit()

        loaded = db.session.query(ScoringProfile).filter_by(user_id=user.id).one()
        assert loaded.ai_threshold == 70
        assert loaded.per_run_cap == 200
        assert loaded.ai_model is None
        assert loaded.role_type_id is None
        assert loaded.created_at is not None
        assert loaded.updated_at is not None

        dims = (
            db.session.query(ScoringDimension)
            .filter_by(profile_id=profile.id)
            .order_by(ScoringDimension.position)
            .all()
        )
        assert len(dims) == 2
        assert dims[0].key == "role_match"
        assert dims[0].weight == 20
        assert dims[0].config == {"include_titles": ["engineer"]}
        assert dims[1].intent_text == ""
        assert dims[1].config == {}


def test_scoring_dimension_unique_per_profile_key(app: Flask) -> None:
    from sqlalchemy.exc import IntegrityError

    from jae.core.models import ScoringDimension, ScoringProfile, User

    with app.app_context():
        user = User(email="b@example.com", password_hash="x", display_name="B")
        db.session.add(user)
        db.session.flush()
        profile = ScoringProfile(user_id=user.id)
        db.session.add(profile)
        db.session.flush()
        for _ in range(2):
            db.session.add(
                ScoringDimension(profile_id=profile.id, key="role_match", weight=20, position=0)
            )
        raised = False
        try:
            db.session.commit()
        except IntegrityError:
            raised = True
        assert raised


def test_scoring_profile_unique_per_user_role_type(app: Flask) -> None:
    """The (user_id, role_type_id) unique constraint applies to per-role profiles; the
    single default profile (role_type_id NULL) is kept unique by app-level
    get_or_create, not the DB constraint — NULLs are distinct in standard SQL."""
    from sqlalchemy.exc import IntegrityError

    from jae.core.models import RoleType, ScoringProfile, User

    with app.app_context():
        user = User(email="c@example.com", password_hash="x", display_name="C")
        db.session.add(user)
        db.session.flush()
        role = RoleType(user_id=user.id, key="backend", display_name="Backend")
        db.session.add(role)
        db.session.flush()
        db.session.add(ScoringProfile(user_id=user.id, role_type_id=role.id))
        db.session.add(ScoringProfile(user_id=user.id, role_type_id=role.id))
        raised = False
        try:
            db.session.commit()
        except IntegrityError:
            raised = True
        assert raised


def test_spend_log_roundtrip(app: Flask) -> None:
    from jae.core.models import SpendLog, User

    with app.app_context():
        user = User(email="d@example.com", password_hash="x", display_name="D")
        db.session.add(user)
        db.session.flush()
        db.session.add(
            SpendLog(
                user_id=user.id,
                source="ai_scoring",
                model="claude-haiku-4-5",
                input_tokens=1200,
                output_tokens=400,
                cost_usd=0.0032,
                job_count=3,
            )
        )
        db.session.commit()

        loaded = db.session.query(SpendLog).filter_by(user_id=user.id).one()
        assert loaded.source == "ai_scoring"
        assert loaded.model == "claude-haiku-4-5"
        assert loaded.input_tokens == 1200
        assert loaded.output_tokens == 400
        assert isinstance(loaded.cost_usd, float)
        assert loaded.cost_usd == 0.0032
        assert loaded.job_count == 3
        assert loaded.import_run_id is None
        assert loaded.created_at is not None
