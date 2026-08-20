"""Tests for Task 7: materials cost estimate, the threaded background run (résumé/cover-letter/
qa dispatch, PreparedMaterial + SpendLog persistence), and the run/progress/list/download API
endpoints -- AI calls and DOCX->PDF rendering are stubbed/monkeypatched throughout, no network
calls and no LibreOffice dependency."""

import time
from io import BytesIO
from typing import Any
from unittest.mock import patch

import docx
from flask.testing import FlaskClient

from jae.materials import background as materials_background
from jae.materials import estimate as materials_estimate
from jae.materials import letter, resume

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _auth(client: FlaskClient, email: str = "a@example.com") -> dict[str, str]:
    r = client.post(
        "/api/auth/register",
        json={"email": email, "password": "hunter2length", "display_name": "A"},
    ).get_json()
    return {"Authorization": f"Bearer {r['access']}"}


def _user_id(app: Any, email: str) -> int:
    with app.app_context():
        from jae.core.models import User
        from jae.extensions import db

        return db.session.query(User).filter_by(email=email).one().id


def _add_api_key(client: FlaskClient, headers: dict[str, str]) -> None:
    resp = client.put(
        "/api/settings/api-key", headers=headers, json={"key": "sk-ant-faketestkeyfaketestkey"}
    )
    assert resp.status_code == 200


def _make_docx_bytes(text: str = "Jane Doe -- Software Engineer") -> bytes:
    document = docx.Document()
    document.add_paragraph(text)
    buf = BytesIO()
    document.save(buf)
    return buf.getvalue()


def _add_application(app: Any, user_id: int, dedup_hash: str) -> int:
    with app.app_context():
        from jae.core.models import Application, Job, Stage
        from jae.extensions import db

        stage = db.session.query(Stage).filter_by(user_id=user_id).one_or_none()
        if stage is None:
            stage = Stage(
                user_id=user_id, key="applied", display_name="Applied", order=0, group_="open"
            )
            db.session.add(stage)
            db.session.flush()
        job = Job(
            dedup_hash=dedup_hash,
            company="Acme Corp",
            title="Backend Engineer",
            description="Build APIs at scale.",
            source_key="greenhouse",
        )
        db.session.add(job)
        db.session.flush()
        application = Application(user_id=user_id, job_id=job.id, stage_id=stage.id)
        db.session.add(application)
        db.session.commit()
        return application.id


def _add_resume_document(app: Any, user_id: int, base_docx: bytes) -> None:
    with app.app_context():
        from jae.core.models import ResumeDocument
        from jae.extensions import db

        db.session.add(ResumeDocument(user_id=user_id, filename="resume.docx", docx=base_docx))
        db.session.commit()


def _add_candidate_profile(app: Any, user_id: int, resume_text: str) -> None:
    with app.app_context():
        from jae.core.models import CandidateProfile
        from jae.extensions import db

        db.session.add(
            CandidateProfile(
                user_id=user_id,
                resume_text=resume_text,
                structured_profile={"identity": {"name": "Jane Doe"}},
            )
        )
        db.session.commit()


def _add_writing_sample(app: Any, user_id: int, kind: str, title: str, body: str) -> None:
    with app.app_context():
        from jae.core.models import WritingSample
        from jae.extensions import db

        db.session.add(WritingSample(user_id=user_id, kind=kind, title=title, body=body))
        db.session.commit()


def _wait_for_done(
    client: FlaskClient, headers: dict[str, str], token: str, timeout: float = 5.0
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        resp = client.get(f"/api/materials/run/{token}", headers=headers)
        assert resp.status_code == 200
        body = resp.get_json()
        if body["status"] in ("done", "error"):
            return body
        time.sleep(0.02)
    raise AssertionError(f"materials run token {token!r} did not finish within {timeout}s")


# ---------------------------------------------------------------------------
# estimate.estimate_material (function level, no network)
# ---------------------------------------------------------------------------


def test_estimate_material_resume_costs_less_than_letter_two_call_kinds(app: Any) -> None:
    with app.app_context():
        from jae.core.models import User, UserSettings
        from jae.extensions import db

        user = User(email="est@example.com", password_hash="x", display_name="E")
        db.session.add(user)
        db.session.flush()
        db.session.add(UserSettings(user_id=user.id, default_model_drafting="claude-sonnet-5"))
        db.session.commit()

        resume_est = materials_estimate.estimate_material(user.id, "tailored_resume")
        letter_est = materials_estimate.estimate_material(user.id, "cover_letter")
        qa_est = materials_estimate.estimate_material(user.id, "qa")

        assert resume_est == {
            "kind": "tailored_resume",
            "model": "claude-sonnet-5",
            "est_cost_usd": resume_est["est_cost_usd"],
        }
        assert resume_est["est_cost_usd"] > 0.0
        assert letter_est["est_cost_usd"] > resume_est["est_cost_usd"]
        assert qa_est["est_cost_usd"] == letter_est["est_cost_usd"]


def test_estimate_material_falls_back_to_default_model_with_no_settings_row(app: Any) -> None:
    with app.app_context():
        from jae.core.models import User
        from jae.extensions import db

        user = User(email="nosettings@example.com", password_hash="x", display_name="N")
        db.session.add(user)
        db.session.commit()

        est = materials_estimate.estimate_material(user.id, "qa")
        assert est["model"] == materials_estimate.DEFAULT_MODEL


# ---------------------------------------------------------------------------
# GET /api/materials/estimate
# ---------------------------------------------------------------------------


def test_materials_estimate_endpoint_no_anthropic_call(client: FlaskClient) -> None:
    h = _auth(client)
    with patch("jae.scoring.ai.anthropic.Anthropic") as mock_client:
        resp = client.get("/api/materials/estimate?kind=tailored_resume", headers=h)
        mock_client.assert_not_called()

    assert resp.status_code == 200
    body = resp.get_json()
    assert body["kind"] == "tailored_resume"
    assert body["model"] == "claude-sonnet-5"
    assert body["est_cost_usd"] > 0.0


def test_materials_estimate_endpoint_invalid_kind_422(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.get("/api/materials/estimate?kind=not_a_kind", headers=h)
    assert resp.status_code == 422


def test_materials_estimate_endpoint_missing_kind_422(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.get("/api/materials/estimate", headers=h)
    assert resp.status_code == 422


# ---------------------------------------------------------------------------
# Full run flow: POST run -> 202+token -> progress running->done -> list -> download
# ---------------------------------------------------------------------------


def test_full_resume_run_flow_list_and_download(
    client: FlaskClient, app: Any, monkeypatch: Any
) -> None:
    h = _auth(client, "runner@example.com")
    uid = _user_id(app, "runner@example.com")
    _add_api_key(client, h)
    application_id = _add_application(app, uid, "resume-flow")
    _add_resume_document(app, uid, _make_docx_bytes())

    monkeypatch.setattr(
        materials_background.scoring_ai, "make_client", lambda key, provider="anthropic": object()
    )

    canned = resume.TailorResult(
        docx=b"tailored-docx-bytes",
        bullet_map=[{"index": 2, "before": "old", "after": "new"}],
        usage=(120, 45),
    )

    def fake_tailor_resume(
        client_: Any, base_docx: bytes, job: Any, profile: dict[str, Any], *, model: str
    ) -> resume.TailorResult:
        return canned

    monkeypatch.setattr(materials_background.resume, "tailor_resume", fake_tailor_resume)

    run_resp = client.post(
        f"/api/applications/{application_id}/materials/run",
        headers=h,
        json={"kind": "tailored_resume"},
    )
    assert run_resp.status_code == 202
    token = run_resp.get_json()["token"]

    progress = _wait_for_done(client, h, token)
    assert progress["status"] == "done"
    material_id = progress["material_id"]
    assert material_id is not None

    listing = client.get(f"/api/applications/{application_id}/materials", headers=h)
    assert listing.status_code == 200
    items = listing.get_json()
    assert len(items) == 1
    assert items[0]["id"] == material_id
    assert items[0]["kind"] == "tailored_resume"
    assert items[0]["status"] == "ok"
    assert items[0]["model"] == "claude-sonnet-5"

    docx_download = client.get(f"/api/materials/{material_id}/download", headers=h)
    assert docx_download.status_code == 200
    assert docx_download.data == b"tailored-docx-bytes"
    assert docx_download.headers["Content-Type"].startswith(DOCX_MIME)

    with app.app_context():
        from jae.core.models import SpendLog
        from jae.extensions import db

        logs = db.session.query(SpendLog).filter_by(user_id=uid, source="materials").all()
        assert len(logs) == 1
        assert logs[0].model == "claude-sonnet-5"
        assert logs[0].input_tokens == 120
        assert logs[0].output_tokens == 45
        assert logs[0].job_count == 1
        assert logs[0].cost_usd > 0


# ---------------------------------------------------------------------------
# Gating: 422 no key, 422 no base résumé, 409 already running
# ---------------------------------------------------------------------------


def test_run_returns_422_when_no_api_key(client: FlaskClient, app: Any) -> None:
    h = _auth(client, "nokey@example.com")
    uid = _user_id(app, "nokey@example.com")
    application_id = _add_application(app, uid, "nokey")

    with patch("jae.api.materials.materials_background.start_run") as sr:
        resp = client.post(
            f"/api/applications/{application_id}/materials/run",
            headers=h,
            json={"kind": "tailored_resume"},
        )
        assert resp.status_code == 422
        sr.assert_not_called()


def test_run_resume_kind_without_base_resume_returns_422(client: FlaskClient, app: Any) -> None:
    h = _auth(client, "noresume@example.com")
    uid = _user_id(app, "noresume@example.com")
    _add_api_key(client, h)
    application_id = _add_application(app, uid, "noresume")

    with patch("jae.api.materials.materials_background.start_run") as sr:
        resp = client.post(
            f"/api/applications/{application_id}/materials/run",
            headers=h,
            json={"kind": "tailored_resume"},
        )
        assert resp.status_code == 422
        sr.assert_not_called()


def test_run_cover_letter_kind_does_not_require_base_resume(client: FlaskClient, app: Any) -> None:
    h = _auth(client, "letteronly@example.com")
    uid = _user_id(app, "letteronly@example.com")
    _add_api_key(client, h)
    application_id = _add_application(app, uid, "letteronly")

    with patch("jae.api.materials.materials_background.start_run", return_value="tok-letter") as sr:
        resp = client.post(
            f"/api/applications/{application_id}/materials/run",
            headers=h,
            json={"kind": "cover_letter"},
        )
        assert resp.status_code == 202
        sr.assert_called_once()


def test_run_qa_kind_without_question_returns_422(client: FlaskClient, app: Any) -> None:
    h = _auth(client, "noquestion@example.com")
    uid = _user_id(app, "noquestion@example.com")
    _add_api_key(client, h)
    application_id = _add_application(app, uid, "noquestion")

    with patch("jae.api.materials.materials_background.start_run") as sr:
        resp = client.post(
            f"/api/applications/{application_id}/materials/run",
            headers=h,
            json={"kind": "qa"},
        )
        assert resp.status_code == 422
        sr.assert_not_called()


def test_run_qa_kind_blank_question_returns_422(client: FlaskClient, app: Any) -> None:
    h = _auth(client, "blankquestion@example.com")
    uid = _user_id(app, "blankquestion@example.com")
    _add_api_key(client, h)
    application_id = _add_application(app, uid, "blankquestion")

    with patch("jae.api.materials.materials_background.start_run") as sr:
        resp = client.post(
            f"/api/applications/{application_id}/materials/run",
            headers=h,
            json={"kind": "qa", "question": "   "},
        )
        assert resp.status_code == 422
        sr.assert_not_called()


def test_run_qa_kind_overlong_question_returns_422(client: FlaskClient, app: Any) -> None:
    h = _auth(client, "longquestion@example.com")
    uid = _user_id(app, "longquestion@example.com")
    _add_api_key(client, h)
    application_id = _add_application(app, uid, "longquestion")

    with patch("jae.api.materials.materials_background.start_run") as sr:
        resp = client.post(
            f"/api/applications/{application_id}/materials/run",
            headers=h,
            json={"kind": "qa", "question": "x" * 4001},
        )
        assert resp.status_code == 422
        sr.assert_not_called()


def test_run_qa_kind_with_valid_question_returns_202(client: FlaskClient, app: Any) -> None:
    h = _auth(client, "validquestion@example.com")
    uid = _user_id(app, "validquestion@example.com")
    _add_api_key(client, h)
    application_id = _add_application(app, uid, "validquestion")

    with patch(
        "jae.api.materials.materials_background.start_run", return_value="tok-qa-valid"
    ) as sr:
        resp = client.post(
            f"/api/applications/{application_id}/materials/run",
            headers=h,
            json={"kind": "qa", "question": "Why do you want this role?"},
        )
        assert resp.status_code == 202
        sr.assert_called_once()


def test_run_returns_409_when_already_running(client: FlaskClient, app: Any) -> None:
    h = _auth(client, "busy@example.com")
    uid = _user_id(app, "busy@example.com")
    _add_api_key(client, h)
    application_id = _add_application(app, uid, "busy")

    materials_background._RUNNING_USERS.add(uid)
    try:
        resp = client.post(
            f"/api/applications/{application_id}/materials/run",
            headers=h,
            json={"kind": "cover_letter"},
        )
        assert resp.status_code == 409
    finally:
        materials_background._RUNNING_USERS.discard(uid)


# ---------------------------------------------------------------------------
# Multi-user isolation
# ---------------------------------------------------------------------------


def test_second_user_cannot_run_against_first_users_application(
    client: FlaskClient, app: Any
) -> None:
    _auth(client, "owner@example.com")
    hb = _auth(client, "intruder@example.com")
    uid_a = _user_id(app, "owner@example.com")
    application_id = _add_application(app, uid_a, "owned-app")

    resp = client.post(
        f"/api/applications/{application_id}/materials/run",
        headers=hb,
        json={"kind": "cover_letter"},
    )
    assert resp.status_code == 404

    listing = client.get(f"/api/applications/{application_id}/materials", headers=hb)
    assert listing.status_code == 404


def test_second_user_cannot_download_first_users_material(client: FlaskClient, app: Any) -> None:
    ha = _auth(client, "docowner@example.com")
    hb = _auth(client, "docintruder@example.com")
    uid_a = _user_id(app, "docowner@example.com")
    application_id = _add_application(app, uid_a, "dl-app")

    with app.app_context():
        from jae.core.models import PreparedMaterial
        from jae.extensions import db

        material = PreparedMaterial(
            user_id=uid_a,
            application_id=application_id,
            kind="tailored_resume",
            content={},
            docx=b"secret-docx",
            model="claude-sonnet-5",
            prompt_version="v1",
        )
        db.session.add(material)
        db.session.commit()
        material_id = material.id

    own = client.get(f"/api/materials/{material_id}/download", headers=ha)
    assert own.status_code == 200
    assert own.data == b"secret-docx"

    other = client.get(f"/api/materials/{material_id}/download", headers=hb)
    assert other.status_code == 404


def test_download_unknown_material_404(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.get("/api/materials/999999/download", headers=h)
    assert resp.status_code == 404


def test_run_progress_unknown_token_404(client: FlaskClient) -> None:
    h = _auth(client)
    resp = client.get("/api/materials/run/does-not-exist", headers=h)
    assert resp.status_code == 404


def test_run_progress_scoped_to_owning_user(client: FlaskClient, app: Any) -> None:
    ha = _auth(client, "progowner@example.com")
    hb = _auth(client, "progintruder@example.com")
    uid_a = _user_id(app, "progowner@example.com")

    materials_background._RUNS["tok-scoped-materials"] = {
        "status": "running",
        "stage": "generating",
        "material_id": None,
        "user_id": uid_a,
    }
    try:
        own = client.get("/api/materials/run/tok-scoped-materials", headers=ha)
        assert own.status_code == 200

        other = client.get("/api/materials/run/tok-scoped-materials", headers=hb)
        assert other.status_code == 404
    finally:
        materials_background._RUNS.pop("tok-scoped-materials", None)


# ---------------------------------------------------------------------------
# background.run_materials (function level): kind dispatch, wiring, error paths
# ---------------------------------------------------------------------------


def _settings_with_key(app: Any, user_id: int) -> None:
    with app.app_context():
        from jae.core import crypto
        from jae.core.models import UserSettings
        from jae.extensions import db

        settings = UserSettings(user_id=user_id, default_model_drafting="claude-sonnet-5")
        settings.anthropic_api_key_encrypted = crypto.encrypt("sk-ant-test")
        settings.anthropic_api_key_last4 = "test"
        db.session.add(settings)
        db.session.commit()


def _make_user(app: Any, email: str) -> int:
    with app.app_context():
        from jae.core.models import User
        from jae.extensions import db

        user = User(email=email, password_hash="x", display_name="U")
        db.session.add(user)
        db.session.commit()
        return user.id


def test_run_materials_raises_without_api_key(app: Any) -> None:
    uid = _make_user(app, "runnokey@example.com")
    application_id = _add_application(app, uid, "runnokey")

    with app.app_context():
        import pytest

        with pytest.raises(materials_background.NoApiKeyError):
            materials_background.run_materials(uid, application_id, "cover_letter")


def test_run_materials_resume_kind_raises_without_base_resume(app: Any) -> None:
    uid = _make_user(app, "runnobase@example.com")
    _settings_with_key(app, uid)
    application_id = _add_application(app, uid, "runnobase")

    with app.app_context():
        import pytest

        with pytest.raises(materials_background.NoBaseResumeError):
            materials_background.run_materials(uid, application_id, "tailored_resume")


def test_run_materials_folds_resume_text_into_profile_and_builds_samples(
    app: Any, monkeypatch: Any
) -> None:
    """Task 6's generate_grounded requires profile["resume_text"]; the samples list must be
    built as [{kind, title, body}] from every WritingSample row -- both wiring details called
    out explicitly in the Task 7 brief."""
    uid = _make_user(app, "wiring@example.com")
    _settings_with_key(app, uid)
    application_id = _add_application(app, uid, "wiring")
    _add_candidate_profile(app, uid, "Experienced backend engineer resume text.")
    _add_writing_sample(app, uid, "cover_letter", "Sample A", "I write like this.")

    captured: dict[str, Any] = {}

    def fake_generate_grounded(
        client: Any,
        *,
        kind: str,
        job: Any,
        profile: dict[str, Any],
        samples: list[dict[str, str]],
        question: str | None = None,
        model: str,
    ) -> letter.GroundedResult:
        captured["profile"] = profile
        captured["samples"] = samples
        return letter.GroundedResult(
            sentences=[letter.GroundedSentence(text="Hello.", source_title="Sample A", score=0.9)],
            dropped=0,
            usage=(80, 20),
            paragraphs=["Hello."],
        )

    def fake_render_cover_letter(paragraphs: list[str], profile: dict[str, Any], job: Any) -> bytes:
        return b"letter-docx"

    monkeypatch.setattr(
        materials_background.scoring_ai, "make_client", lambda key, provider="anthropic": object()
    )
    monkeypatch.setattr(materials_background.letter, "generate_grounded", fake_generate_grounded)
    monkeypatch.setattr(
        materials_background.letter, "render_cover_letter", fake_render_cover_letter
    )

    with app.app_context():
        material_id = materials_background.run_materials(uid, application_id, "cover_letter")

        from jae.core.models import PreparedMaterial, SpendLog
        from jae.extensions import db

        material = db.session.get(PreparedMaterial, material_id)
        assert material is not None
        assert material.kind == "cover_letter"
        assert material.docx == b"letter-docx"
        assert material.content["text"] == "Hello."
        assert material.content["kept"] == 1
        assert material.content["dropped"] == 0

        logs = db.session.query(SpendLog).filter_by(user_id=uid, source="materials").all()
        assert len(logs) == 1
        assert logs[0].input_tokens == 80
        assert logs[0].output_tokens == 20

    assert captured["profile"]["resume_text"] == "Experienced backend engineer resume text."
    assert captured["samples"] == [
        {"kind": "cover_letter", "title": "Sample A", "body": "I write like this."}
    ]


def test_run_materials_qa_kind_persists_question_and_text_no_docx(
    app: Any, monkeypatch: Any
) -> None:
    uid = _make_user(app, "qa@example.com")
    _settings_with_key(app, uid)
    application_id = _add_application(app, uid, "qa-app")

    def fake_generate_grounded(
        client: Any,
        *,
        kind: str,
        job: Any,
        profile: dict[str, Any],
        samples: list[dict[str, str]],
        question: str | None = None,
        model: str,
    ) -> letter.GroundedResult:
        assert kind == "qa"
        assert question == "Why us?"
        return letter.GroundedResult(
            sentences=[letter.GroundedSentence(text="Because.", source_title="", score=0.8)],
            dropped=1,
            usage=(50, 15),
            paragraphs=["Because."],
        )

    monkeypatch.setattr(
        materials_background.scoring_ai, "make_client", lambda key, provider="anthropic": object()
    )
    monkeypatch.setattr(materials_background.letter, "generate_grounded", fake_generate_grounded)

    with app.app_context():
        material_id = materials_background.run_materials(
            uid, application_id, "qa", question="Why us?"
        )

        from jae.core.models import PreparedMaterial
        from jae.extensions import db

        material = db.session.get(PreparedMaterial, material_id)
        assert material is not None
        assert material.kind == "qa"
        assert material.question == "Why us?"
        assert material.content["text"] == "Because."
        assert material.content["kept"] == 1
        assert material.content["dropped"] == 1
        assert material.docx is None


def test_run_materials_second_run_same_kind_replaces_not_duplicates(
    app: Any, monkeypatch: Any
) -> None:
    """The spec says re-generate REPLACES the stored material (version history is out of
    scope) -- a second run of the same kind must leave exactly one PreparedMaterial row, not
    two, and it must be the newer content."""
    uid = _make_user(app, "replace@example.com")
    _settings_with_key(app, uid)
    application_id = _add_application(app, uid, "replace-app")

    call_n = {"n": 0}

    def fake_generate_grounded(
        client: Any,
        *,
        kind: str,
        job: Any,
        profile: dict[str, Any],
        samples: list[dict[str, str]],
        question: str | None = None,
        model: str,
    ) -> letter.GroundedResult:
        call_n["n"] += 1
        return letter.GroundedResult(
            sentences=[
                letter.GroundedSentence(
                    text=f"Draft number {call_n['n']}.", source_title="", score=0.9
                )
            ],
            dropped=0,
            usage=(10, 5),
            paragraphs=[f"Draft number {call_n['n']}."],
        )

    def fake_render_cover_letter(paragraphs: list[str], profile: dict[str, Any], job: Any) -> bytes:
        return b"letter-docx"

    monkeypatch.setattr(
        materials_background.scoring_ai, "make_client", lambda key, provider="anthropic": object()
    )
    monkeypatch.setattr(materials_background.letter, "generate_grounded", fake_generate_grounded)
    monkeypatch.setattr(
        materials_background.letter, "render_cover_letter", fake_render_cover_letter
    )

    with app.app_context():
        from jae.core.models import PreparedMaterial
        from jae.extensions import db

        materials_background.run_materials(uid, application_id, "cover_letter")
        second_id = materials_background.run_materials(uid, application_id, "cover_letter")

        # SQLite may or may not reuse the deleted row's id -- the invariant that matters is
        # "exactly one row, holding the latest content", not id stability.
        rows = (
            db.session.query(PreparedMaterial)
            .filter_by(user_id=uid, application_id=application_id, kind="cover_letter")
            .all()
        )
        assert len(rows) == 1
        assert rows[0].id == second_id
        assert rows[0].content["text"] == "Draft number 2."


def test_run_materials_unpriced_model_raises_before_any_call(app: Any, monkeypatch: Any) -> None:
    uid = _make_user(app, "unpriced@example.com")
    with app.app_context():
        from jae.core import crypto
        from jae.core.models import UserSettings
        from jae.extensions import db

        settings = UserSettings(user_id=uid, default_model_drafting="some-unpriced-model")
        settings.anthropic_api_key_encrypted = crypto.encrypt("sk-ant-test")
        settings.anthropic_api_key_last4 = "test"
        db.session.add(settings)
        db.session.commit()
    application_id = _add_application(app, uid, "unpriced")

    make_client_calls: list[str] = []
    monkeypatch.setattr(
        materials_background.scoring_ai,
        "make_client",
        lambda key, provider="anthropic": make_client_calls.append(key) or object(),
    )

    with app.app_context():
        import pytest

        from jae.core.models import SpendLog
        from jae.extensions import db

        with pytest.raises(materials_background.UnknownModelError):
            materials_background.run_materials(uid, application_id, "cover_letter")

        assert make_client_calls == []
        assert db.session.query(SpendLog).filter_by(user_id=uid).count() == 0


def test_start_run_guards_against_a_concurrent_run_for_the_same_user(app: Any) -> None:
    materials_background._RUNNING_USERS.add(998877)
    try:
        import pytest

        with pytest.raises(materials_background.AlreadyRunningError):
            materials_background.start_run(app, 998877, 1, "cover_letter")
    finally:
        materials_background._RUNNING_USERS.discard(998877)


def test_progress_returns_none_for_unknown_token(app: Any) -> None:
    assert materials_background.progress("no-such-token") is None


# ---------------------------------------------------------------------------
# GET /api/materials -- cross-application library (metadata only, joined to Job)
# ---------------------------------------------------------------------------


def _add_prepared_material(
    app: Any,
    user_id: int,
    application_id: int,
    *,
    kind: str = "cover_letter",
    status: str = "ok",
    question: str | None = None,
    docx: bytes | None = b"docx-bytes",
    content: dict[str, Any] | None = None,
) -> int:
    with app.app_context():
        from jae.core.models import PreparedMaterial
        from jae.extensions import db

        material = PreparedMaterial(
            user_id=user_id,
            application_id=application_id,
            kind=kind,
            question=question,
            content=content or {"text": "Because I care."},
            docx=docx,
            model="claude-sonnet-5",
            prompt_version="v1",
            status=status,
        )
        db.session.add(material)
        db.session.commit()
        return material.id


def test_list_materials_returns_only_callers_rows(client: FlaskClient, app: Any) -> None:
    ha = _auth(client, "libowner@example.com")
    _auth(client, "libintruder@example.com")
    uid_a = _user_id(app, "libowner@example.com")
    uid_b = _user_id(app, "libintruder@example.com")
    app_a = _add_application(app, uid_a, "lib-a")
    app_b = _add_application(app, uid_b, "lib-b")
    mine = _add_prepared_material(app, uid_a, app_a)
    _add_prepared_material(app, uid_b, app_b)

    resp = client.get("/api/materials", headers=ha)
    assert resp.status_code == 200
    items = resp.get_json()
    assert [item["id"] for item in items] == [mine]


def test_list_materials_includes_application_company_and_role(
    client: FlaskClient, app: Any
) -> None:
    h = _auth(client, "libmeta@example.com")
    uid = _user_id(app, "libmeta@example.com")
    application_id = _add_application(app, uid, "lib-meta")
    _add_prepared_material(app, uid, application_id, kind="qa", question="Why us?")

    resp = client.get("/api/materials", headers=h)
    assert resp.status_code == 200
    item = resp.get_json()[0]
    # _add_application creates a Job with company "Acme Corp" / title "Backend Engineer".
    assert item["company"] == "Acme Corp"
    assert item["title"] == "Backend Engineer"
    assert item["kind"] == "qa"
    assert item["question"] == "Why us?"
    assert item["status"] == "ok"
    assert item["application_id"] == application_id


def test_list_materials_excludes_docx_and_content_blobs(client: FlaskClient, app: Any) -> None:
    h = _auth(client, "libblob@example.com")
    uid = _user_id(app, "libblob@example.com")
    application_id = _add_application(app, uid, "lib-blob")
    _add_prepared_material(
        app, uid, application_id, docx=b"secret-docx", content={"text": "secret text"}
    )

    resp = client.get("/api/materials", headers=h)
    assert resp.status_code == 200
    item = resp.get_json()[0]
    assert "docx" not in item
    assert "content" not in item
    assert set(item) == {
        "id",
        "application_id",
        "kind",
        "status",
        "generated_at",
        "user_edited",
        "question",
        "company",
        "title",
    }


def test_list_materials_empty_when_none(client: FlaskClient) -> None:
    h = _auth(client, "libempty@example.com")
    resp = client.get("/api/materials", headers=h)
    assert resp.status_code == 200
    assert resp.get_json() == []


def test_list_materials_newest_first(client: FlaskClient, app: Any) -> None:
    h = _auth(client, "libsort@example.com")
    uid = _user_id(app, "libsort@example.com")
    application_id = _add_application(app, uid, "lib-sort")
    first = _add_prepared_material(app, uid, application_id, kind="cover_letter")
    second = _add_prepared_material(app, uid, application_id, kind="tailored_resume")

    with app.app_context():
        from datetime import UTC, datetime, timedelta

        from jae.core.models import PreparedMaterial
        from jae.extensions import db

        base = datetime(2026, 8, 1, tzinfo=UTC)
        db.session.get(PreparedMaterial, first).generated_at = base
        db.session.get(PreparedMaterial, second).generated_at = base + timedelta(hours=1)
        db.session.commit()

    resp = client.get("/api/materials", headers=h)
    assert resp.status_code == 200
    assert [item["id"] for item in resp.get_json()] == [second, first]
