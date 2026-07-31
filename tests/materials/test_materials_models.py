"""Tests for the Phase 7 materials schema — ResumeDocument, CoverLetterTemplate,
PreparedMaterial: round-trip the docx bytes and the content JSON blob, plus the unique
constraint and the user_edited server_default."""

import pytest
from flask import Flask
from sqlalchemy.exc import IntegrityError

from jae.core.models import (
    Application,
    CoverLetterTemplate,
    Job,
    PreparedMaterial,
    ResumeDocument,
    Stage,
    User,
)
from jae.extensions import db


def _make_user_application(email: str = "a@example.com") -> tuple[User, Application]:
    user = User(email=email, password_hash="x", display_name="A")
    db.session.add(user)
    db.session.flush()
    job = Job(
        user_id=user.id,
        dedup_hash="hash1",
        company="Acme",
        title="Engineer",
        source_key="greenhouse",
    )
    stage = Stage(user_id=user.id, key="applied", display_name="Applied", order=0, group_="open")
    db.session.add_all([job, stage])
    db.session.flush()
    application = Application(user_id=user.id, job_id=job.id, stage_id=stage.id)
    db.session.add(application)
    db.session.flush()
    return user, application


def test_resume_document_roundtrips_docx_bytes(app: Flask) -> None:
    with app.app_context():
        user, _ = _make_user_application()
        docx_bytes = b"\x50\x4b\x03\x04 fake docx bytes"
        db.session.add(ResumeDocument(user_id=user.id, filename="resume.docx", docx=docx_bytes))
        db.session.commit()

        loaded = db.session.query(ResumeDocument).filter_by(user_id=user.id).one()
        assert loaded.filename == "resume.docx"
        assert loaded.docx == docx_bytes
        assert loaded.uploaded_at is not None


def test_cover_letter_template_roundtrips_docx_bytes(app: Flask) -> None:
    with app.app_context():
        user, _ = _make_user_application()
        docx_bytes = b"\x50\x4b\x03\x04 fake cover letter bytes"
        db.session.add(CoverLetterTemplate(user_id=user.id, docx=docx_bytes))
        db.session.commit()

        loaded = db.session.query(CoverLetterTemplate).filter_by(user_id=user.id).one()
        assert loaded.docx == docx_bytes
        assert loaded.uploaded_at is not None


def test_prepared_material_roundtrips_content_json_and_docx(app: Flask) -> None:
    with app.app_context():
        user, application = _make_user_application()
        content = {"text": "Dear hiring manager...", "map": {"para_1": "opening"}}
        docx_bytes = b"\x50\x4b\x03\x04 tailored resume bytes"
        db.session.add(
            PreparedMaterial(
                user_id=user.id,
                application_id=application.id,
                kind="cover_letter",
                content=content,
                docx=docx_bytes,
                model="claude-sonnet-5",
                prompt_version="v1",
                status="ok",
            )
        )
        db.session.commit()

        loaded = db.session.query(PreparedMaterial).filter_by(application_id=application.id).one()
        assert loaded.kind == "cover_letter"
        assert loaded.question is None
        assert loaded.content == content
        assert loaded.docx == docx_bytes
        assert loaded.pdf is None
        assert loaded.user_edited is False
        assert loaded.status == "ok"
        assert loaded.generated_at is not None


def test_resume_document_second_upload_for_same_user_raises_integrity_error(app: Flask) -> None:
    with app.app_context():
        user, _ = _make_user_application()
        db.session.add(ResumeDocument(user_id=user.id, filename="r1.docx", docx=b"one"))
        db.session.commit()

        db.session.add(ResumeDocument(user_id=user.id, filename="r2.docx", docx=b"two"))
        with pytest.raises(IntegrityError):
            db.session.commit()


def test_prepared_material_user_edited_defaults_false_when_omitted(app: Flask) -> None:
    with app.app_context():
        user, application = _make_user_application()
        db.session.add(
            PreparedMaterial(
                user_id=user.id,
                application_id=application.id,
                kind="qa",
                content={"text": "What draws you to this role?"},
                model="claude-sonnet-5",
                prompt_version="v1",
                status="ok",
            )
        )
        db.session.commit()

        loaded = db.session.query(PreparedMaterial).filter_by(application_id=application.id).one()
        assert loaded.user_edited is False
